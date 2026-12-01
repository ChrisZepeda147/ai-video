#!/usr/bin/env python3
"""Mix and match: any audio from library/audio + any B-roll from library/broll.

B-roll is the Dark Luxury pack (clips named "Dark Luxury (N).mp4", picked by N).
Audio is the stripped-video mp3s (picked by name, part of a name, or any file path).

    python scripts/mix_montage.py list-audio --search night
    python scripts/mix_montage.py list-clips
    python scripts/mix_montage.py make                                   # random unused audio, all clips
    python scripts/mix_montage.py make --audio "Evening" --clips 12,45,100-120
    python scripts/mix_montage.py make --audio "Evening" --audio "Freedom" --clips 1-50 --clip-count 15
    python scripts/mix_montage.py make --count 5 --lut "Dark Luxury (2)"  # 5 videos, 5 fresh audios
    python scripts/mix_montage.py make --plan downloads/mixes/2026-11-27/evening.plan.json   # re-render a saved mix

Every render writes <name>.plan.json next to the mp4. Edit it (swap clips, starts, lengths) and pass --plan.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

Project_Root = Path(__file__).resolve().parent.parent
Library_Root = Project_Root / "library"
Broll_Root = Library_Root / "broll"
Audio_Root = Library_Root / "audio"
Lut_Root = Library_Root / "luts"
Output_Root = Project_Root / "downloads" / "mixes"
Used_Path = Project_Root / "data" / "mix_used.json"
Duration_Cache_Path = Project_Root / "data" / "mix_duration_cache.json"
Hook_Bank_Path = Project_Root / "content" / "hook_lines.json"

Frame_Width = 1080
Frame_Height = 1920
Frame_Rate = 30
Audio_Exts = {".mp3", ".m4a", ".wav", ".aac", ".flac", ".ogg"}
Clip_Number_Re = re.compile(r"\((\d+)\)")
# House look: dark tone with a dark blue tint. On by default; --no-grade turns it off.
Grade_Filter = (
    "eq=brightness=-0.038:contrast=1.08:saturation=0.88:gamma=0.912,"
    "colorbalance=rs=-0.02:gs=0.0:bs=0.05:rm=-0.015:gm=0.0:bm=0.03:rh=0.0:bh=0.01"
)


@dataclass
class Segment_Plan:
    Clip_Name: str
    Start_Sec: float
    Length_Sec: float


@dataclass
class Mix_Plan:
    Audio_Path: str
    Audio_Sec: float
    Lut_Name: str | None
    Segments: list[Segment_Plan]
    Grade_On: bool = True
    Captions_On: bool = True
    Hook_Text: str | None = None
    Hook_Pos: list[int] | None = None  # [x, y] top-left of the hook block; random per video


# ---------- tools ----------


def Toolchain_Apply() -> None:
    sys.path.insert(0, str(Project_Root / "scripts"))
    try:
        from toolchain_env import apply_to_os_environ

        apply_to_os_environ()
    except ImportError:
        pass


def Json_Load(File_Path: Path, Default_Value: dict) -> dict:
    if not File_Path.is_file():
        return Default_Value
    return json.loads(File_Path.read_text(encoding="utf-8"))


def Json_Save(File_Path: Path, Data_Value: dict) -> None:
    File_Path.parent.mkdir(parents=True, exist_ok=True)
    File_Path.write_text(json.dumps(Data_Value, indent=2, ensure_ascii=False), encoding="utf-8")


class Duration_Cache:
    def __init__(self) -> None:
        self.Cache_Data = Json_Load(Duration_Cache_Path, {})
        self.Cache_Dirty = False

    def Duration_Get(self, Media_Path: Path) -> float:
        Cache_Key = f"{Media_Path.name}|{Media_Path.stat().st_size}"
        if Cache_Key not in self.Cache_Data:
            Probe_Out = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(Media_Path)],
                capture_output=True,
                text=True,
                check=True,
            )
            self.Cache_Data[Cache_Key] = float(Probe_Out.stdout.strip())
            self.Cache_Dirty = True
        return self.Cache_Data[Cache_Key]

    def Cache_Save(self) -> None:
        if self.Cache_Dirty:
            Json_Save(Duration_Cache_Path, self.Cache_Data)


def Used_Load() -> dict:
    Used_Data = Json_Load(Used_Path, {})
    Used_Data.setdefault("Audio_Used", [])
    Used_Data.setdefault("Clip_Uses", {})
    Used_Data.setdefault("Hook_Uses", {})
    return Used_Data


# ---------- library lookups ----------


def Clip_Number(Clip_Path: Path) -> int | None:
    Number_Match = Clip_Number_Re.search(Clip_Path.stem)
    return int(Number_Match.group(1)) if Number_Match else None


def Clip_All() -> list[Path]:
    Clip_List = [c for c in Broll_Root.rglob("*.mp4")]
    return sorted(Clip_List, key=lambda c: (Clip_Number(c) or 10**9, c.name))


def Clip_Select(Clip_Spec: str | None) -> list[Path]:
    """Spec: '12,45,100-120' (numbers), names/parts of names, or empty for all."""
    Clip_List = Clip_All()
    if not Clip_List:
        raise SystemExit(f"No clips in {Broll_Root}")
    if not Clip_Spec:
        return Clip_List
    By_Number = {Clip_Number(c): c for c in Clip_List}
    Picked_List: list[Path] = []
    for Spec_Part in (p.strip() for p in Clip_Spec.split(",") if p.strip()):
        Range_Match = re.fullmatch(r"(\d+)\s*-\s*(\d+)", Spec_Part)
        if Range_Match:
            Range_Low, Range_High = sorted((int(Range_Match.group(1)), int(Range_Match.group(2))))
            Picked_List += [By_Number[n] for n in range(Range_Low, Range_High + 1) if n in By_Number]
        elif Spec_Part.isdigit():
            if int(Spec_Part) not in By_Number:
                raise SystemExit(f"No clip number {Spec_Part}")
            Picked_List.append(By_Number[int(Spec_Part)])
        else:
            Name_Match = [c for c in Clip_List if Spec_Part.lower() in c.stem.lower()]
            if not Name_Match:
                raise SystemExit(f"No clip matching {Spec_Part!r}")
            Picked_List += Name_Match
    return list(dict.fromkeys(Picked_List))


def Audio_All() -> list[Path]:
    return sorted(a for a in Audio_Root.rglob("*") if a.suffix.lower() in Audio_Exts)


def Audio_Key(Audio_Path: Path) -> str:
    try:
        return Audio_Path.resolve().relative_to(Audio_Root.resolve()).as_posix()
    except ValueError:
        return Audio_Path.resolve().as_posix()


def Audio_Find(Audio_Name: str) -> Path:
    Direct_Path = Path(Audio_Name)
    if Direct_Path.is_file():
        return Direct_Path
    Audio_List = Audio_All()
    Exact_Match = [a for a in Audio_List if a.stem.lower() == Audio_Name.lower()]
    if Exact_Match:
        return Exact_Match[0]
    Part_Match = [a for a in Audio_List if Audio_Name.lower() in a.stem.lower()]
    if len(Part_Match) == 1:
        return Part_Match[0]
    if not Part_Match:
        raise SystemExit(f"No audio matching {Audio_Name!r}. Try: list-audio --search ...")
    Match_Names = ", ".join(a.stem for a in Part_Match[:10])
    raise SystemExit(f"{len(Part_Match)} audios match {Audio_Name!r}: {Match_Names}. Be more specific.")


def Audio_Fresh_Pick(Count_Value: int, Used_Data: dict, Allow_Reuse: bool, Rng: random.Random) -> list[Path]:
    Audio_List = Audio_All()
    Used_Set = set() if Allow_Reuse else set(Used_Data["Audio_Used"])
    Fresh_List = [a for a in Audio_List if Audio_Key(a) not in Used_Set]
    if len(Fresh_List) < Count_Value:
        raise SystemExit(f"Only {len(Fresh_List)} unused audios left. Pass --allow-reuse or fewer --count.")
    return Rng.sample(Fresh_List, Count_Value)


def Lut_Find(Lut_Name: str | None) -> Path | None:
    if not Lut_Name or Lut_Name.lower() == "none":
        return None
    Lut_List = sorted(l for l in Lut_Root.rglob("*") if l.suffix.lower() == ".cube")
    Lut_Match = [l for l in Lut_List if l.stem.lower() == Lut_Name.lower()] or [
        l for l in Lut_List if Lut_Name.lower() in l.stem.lower()
    ]
    if not Lut_Match:
        raise SystemExit(f"No LUT matching {Lut_Name!r}. Have: {', '.join(l.stem for l in Lut_List)}")
    return Lut_Match[0]


# ---------- captions ----------

Transcript_Root = Project_Root / "data" / "mix_transcripts"
Whisper_Model_Name = "small"
Caption_Font_Size = 64
# Extra dim on everything outside the caption text so the ungraded letters stand out (1.0 = no dim).
Caption_Dim_Factor = 0.6
Caption_Dim_Filter = f"colorchannelmixer=rr={Caption_Dim_Factor}:gg={Caption_Dim_Factor}:bb={Caption_Dim_Factor}"
# Inside the letters: video mixed toward white so text stays readable on dark shots (0 = true video, 1 = solid white).
Caption_Lift_Amount = 0.6
Caption_Lift_Value = f"val*{1 - Caption_Lift_Amount:.2f}+{round(255 * Caption_Lift_Amount)}"
Caption_Lift_Filter = f"lutrgb=r='{Caption_Lift_Value}':g='{Caption_Lift_Value}':b='{Caption_Lift_Value}'"
Caption_Words_Max = 1
Caption_Gap_Break_Sec = 0.45
# Below this many spoken words per second the audio counts as music-only and gets a hook line instead.
Speech_Words_Per_Sec_Min = 0.6
# Hook line: left-aligned, wrapped to short stacked lines, at a random spot (top-left corner of the block).
Hook_Line_Chars_Max = 12
Hook_Margin_Left = 90
Hook_X_Range = (70, 90)  # left side of the frame (user: no centered hooks, 2026-12-01)
Hook_Y_Range = (260, 1450)  # keeps clear of TikTok's top bar and bottom caption/buttons


def Hook_Pos_Pick(Rng: random.Random) -> list[int]:
    return [Rng.randint(*Hook_X_Range), Rng.randint(*Hook_Y_Range)]


def Hook_Wrap(Hook_Text: str) -> str:
    """Break the hook into short lines (ASS line break) so it stacks instead of running across one line."""
    Line_List: list[str] = []
    Current_Line = ""
    for Word_Text in Hook_Text.split():
        if Current_Line and len(Current_Line) + 1 + len(Word_Text) > Hook_Line_Chars_Max:
            Line_List.append(Current_Line)
            Current_Line = Word_Text
        else:
            Current_Line = f"{Current_Line} {Word_Text}".strip()
    if Current_Line:
        Line_List.append(Current_Line)
    return r"\N".join(Line_List)


def Transcript_Get(Audio_Path: Path) -> dict:
    """Word timings for an audio file, cached in data/mix_transcripts/."""
    Cache_Path = Transcript_Root / f"{Slug_Make(Audio_Path.stem)}-{Audio_Path.stat().st_size}.json"
    if Cache_Path.is_file():
        return json.loads(Cache_Path.read_text(encoding="utf-8"))
    import numpy
    from faster_whisper import WhisperModel

    print(f"  transcribing {Audio_Path.name} ...", flush=True)
    # Decode with ffmpeg (16 kHz mono float) so faster-whisper never touches PyAV.
    Pcm_Bytes = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(Audio_Path), "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
        capture_output=True,
        check=True,
    ).stdout
    Audio_Samples = numpy.frombuffer(Pcm_Bytes, dtype=numpy.float32)
    Whisper_Model = WhisperModel(Whisper_Model_Name, device="cpu", compute_type="int8")
    Segment_Iter, _ = Whisper_Model.transcribe(Audio_Samples, word_timestamps=True, vad_filter=True)
    Word_List = [
        {"Word_Text": w.word.strip(), "Start_Sec": round(w.start, 3), "End_Sec": round(w.end, 3)}
        for s in Segment_Iter
        for w in (s.words or [])
        if w.word.strip()
    ]
    Transcript_Data = {"Words": Word_List}
    Json_Save(Cache_Path, Transcript_Data)
    return Transcript_Data


def Phrase_Build(Word_List: list[dict]) -> list[dict]:
    """Group words into short phrases; break on punctuation, long pauses, or Caption_Words_Max."""
    Phrase_List: list[dict] = []
    Current_Words: list[dict] = []
    for Word_Index, Word_Item in enumerate(Word_List):
        Current_Words.append(Word_Item)
        Next_Item = Word_List[Word_Index + 1] if Word_Index + 1 < len(Word_List) else None
        Ends_Clause = Word_Item["Word_Text"][-1:] in ".,!?;:"
        Long_Gap = Next_Item is not None and Next_Item["Start_Sec"] - Word_Item["End_Sec"] > Caption_Gap_Break_Sec
        if Next_Item is None or Ends_Clause or Long_Gap or len(Current_Words) >= Caption_Words_Max:
            Phrase_List.append(
                {
                    "Phrase_Text": " ".join(w["Word_Text"] for w in Current_Words),
                    "Start_Sec": Current_Words[0]["Start_Sec"],
                    "End_Sec": Current_Words[-1]["End_Sec"],
                }
            )
            Current_Words = []
    for Phrase_Index, Phrase_Item in enumerate(Phrase_List[:-1]):
        Next_Start = Phrase_List[Phrase_Index + 1]["Start_Sec"]
        Phrase_Item["End_Sec"] = min(Next_Start, Phrase_Item["End_Sec"] + 0.3)
    if Phrase_List:
        Phrase_List[-1]["End_Sec"] += 0.4
    return Phrase_List


def Ass_Time(Seconds_Value: float) -> str:
    Centi_Total = max(0, int(round(Seconds_Value * 100)))
    Hours_Value, Centi_Rest = divmod(Centi_Total, 360000)
    Minutes_Value, Centi_Rest = divmod(Centi_Rest, 6000)
    Secs_Value, Centi_Value = divmod(Centi_Rest, 100)
    return f"{Hours_Value}:{Minutes_Value:02d}:{Secs_Value:02d}.{Centi_Value:02d}"


def Speech_Is_Present(Audio_Path: Path, Audio_Sec: float) -> bool:
    Word_Count = len(Transcript_Get(Audio_Path)["Words"])
    return Word_Count / max(Audio_Sec, 1.0) >= Speech_Words_Per_Sec_Min


def Hook_Pick(Used_Data: dict, Rng: random.Random) -> str:
    """Least-used line from content/hook_lines.json (fallback when no --hook is given)."""
    Hook_List = Json_Load(Hook_Bank_Path, {"Hook_Lines": []})["Hook_Lines"]
    if not Hook_List:
        raise SystemExit(f"No speech in audio and no hook lines in {Hook_Bank_Path}. Pass --hook.")
    Hook_Uses = Used_Data["Hook_Uses"]
    return min(Hook_List, key=lambda h: (Hook_Uses.get(h, 0), Rng.random()))


def Captions_Ass_Write(
    Audio_Path: Path, Audio_Sec: float, Ass_Path: Path, Hook_Text: str | None = None, Hook_Pos: list[int] | None = None
) -> int:
    """Centered bold uppercase captions, no outline or shadow, one word at a time as it is spoken.
    The file is drawn white-on-black as a mask: the text shows the ungraded video, the rest gets the grade.
    With Hook_Text (music-only audio): that line stays on screen the whole video instead, stacked and left-aligned."""
    if Hook_Text:
        Phrase_List = [{"Phrase_Text": Hook_Text, "Start_Sec": 0.0, "End_Sec": Audio_Sec}]
    else:
        Phrase_List = Phrase_Build(Transcript_Get(Audio_Path)["Words"])
    Header_Text = (
        "[Script Info]\nScriptType: v4.00+\n"
        f"PlayResX: {Frame_Width}\nPlayResY: {Frame_Height}\nWrapStyle: 0\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
        "MarginR, MarginV, Encoding\n"
        f"Style: Caption,Arial,{Caption_Font_Size},&H00FFFFFF,&H000000FF,&H00000000,&H64000000,"
        "-1,0,0,0,100,100,0,0,1,0,0,5,90,90,0,1\n"
        f"Style: Hook,Arial,{Caption_Font_Size},&H00FFFFFF,&H000000FF,&H00000000,&H64000000,"
        f"-1,0,0,0,100,100,0,0,1,0,0,7,{Hook_Margin_Left},90,0,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    Event_Lines = []
    for Phrase_Item in Phrase_List:
        if Phrase_Item["Start_Sec"] >= Audio_Sec:
            continue
        Phrase_Text = Phrase_Item["Phrase_Text"].upper().replace("{", "(").replace("}", ")")
        Style_Name = "Hook" if Hook_Text else "Caption"
        if Hook_Text:
            Pos_Tag = f"{{\\pos({Hook_Pos[0]},{Hook_Pos[1]})}}" if Hook_Pos else ""
            Phrase_Text = Pos_Tag + Hook_Wrap(Phrase_Text)
        Start_Text = Ass_Time(Phrase_Item["Start_Sec"])
        End_Text = Ass_Time(min(Phrase_Item["End_Sec"], Audio_Sec))
        Event_Lines.append(f"Dialogue: 0,{Start_Text},{End_Text},{Style_Name},,0,0,0,,{Phrase_Text}")
    Ass_Path.write_text(Header_Text + "\n".join(Event_Lines) + "\n", encoding="utf-8")
    return len(Event_Lines)


# ---------- planning + render ----------


def Segment_Build(
    Clip_Pool: list[Path],
    Total_Sec: float,
    Args_Value: argparse.Namespace,
    Used_Data: dict,
    Durations: Duration_Cache,
    Rng: random.Random,
) -> list[Segment_Plan]:
    Clip_Uses = Used_Data["Clip_Uses"]
    if Args_Value.order == "given":
        Clip_Order = list(Clip_Pool)
    else:
        Clip_Order = sorted(Clip_Pool, key=lambda c: (Clip_Uses.get(c.name, 0), Rng.random()))
    if Args_Value.clip_count:
        Clip_Order = Clip_Order[: Args_Value.clip_count]
        if Args_Value.order != "given":
            Rng.shuffle(Clip_Order)
    Segment_List: list[Segment_Plan] = []
    Filled_Sec = 0.0
    Clip_Index = 0
    # Stop once video covers audio + 0.1s; a higher bar let the tail land where no cut (>=0.5s) fits and raised.
    while Filled_Sec < Total_Sec + 0.1:
        Clip_Path = Clip_Order[Clip_Index % len(Clip_Order)]
        Clip_Index += 1
        Clip_Sec = Durations.Duration_Get(Clip_Path)
        if Args_Value.full_clips:
            Length_Sec = min(Clip_Sec - 0.05, Total_Sec - Filled_Sec + 0.6)
            Segment_List.append(Segment_Plan(Clip_Path.name, 0.0, round(Length_Sec, 3)))
            Filled_Sec += Length_Sec
            continue
        Length_Sec = min(Rng.uniform(Args_Value.cut_min, Args_Value.cut_max), Clip_Sec - 0.1, Total_Sec - Filled_Sec + 0.6)
        if Length_Sec < 0.5:
            if Clip_Index > len(Clip_Order) * 4:
                raise SystemExit("Clips too short to fill the audio.")
            continue
        Start_Sec = Rng.uniform(0.0, max(0.0, Clip_Sec - Length_Sec - 0.05))
        Segment_List.append(Segment_Plan(Clip_Path.name, round(Start_Sec, 3), round(Length_Sec, 3)))
        Filled_Sec += Length_Sec
    return Segment_List


def Video_Filter(Lut_Path: Path | None, Grade_On: bool) -> str:
    Filter_Text = (
        f"scale={Frame_Width}:{Frame_Height}:force_original_aspect_ratio=increase,"
        f"crop={Frame_Width}:{Frame_Height},setsar=1,fps={Frame_Rate}"
    )
    if Lut_Path:
        Lut_Escaped = Lut_Path.as_posix().replace(":", r"\:").replace("'", r"\'")
        Filter_Text += f",lut3d='{Lut_Escaped}'"
    if Grade_On:
        Filter_Text += "," + Grade_Filter
    return Filter_Text + ",format=yuv420p"


def Final_Filter_Args(Captions_On: bool, Grade_On: bool, Audio_Sec: float) -> list[str]:
    """Final-pass video args. With captions + grade: caption text is a window to the ungraded video, the rest is graded."""
    if Captions_On and Grade_On:
        Mask_Source = f"color=c=black:s={Frame_Width}x{Frame_Height}:r={Frame_Rate}:d={Audio_Sec + 1:.3f}"
        Graph_Text = (
            f"[0:v]split[Base][Raw];[Base]{Grade_Filter},{Caption_Dim_Filter}[Graded];"
            f"{Mask_Source},ass=captions.ass,format=gray[Mask];"
            f"[Raw]{Caption_Lift_Filter}[Lifted];"
            "[Lifted][Mask]alphamerge[Text];"
            "[Graded][Text]overlay=format=auto,format=yuv420p[Out]"
        )
        return ["-filter_complex", Graph_Text, "-map", "[Out]", "-map", "1:a"]
    Filter_List = ([Grade_Filter] if Grade_On else []) + (["ass=captions.ass"] if Captions_On else [])
    Vf_Args = ["-vf", ",".join(Filter_List + ["format=yuv420p"])] if Filter_List else []
    return ["-map", "0:v", "-map", "1:a", *Vf_Args]


def Video_Render(Plan_Value: Mix_Plan, Output_Path: Path) -> None:
    """Encode each cut to a small 1080x1920 part, then concat + add audio (keeps RAM low on 4K sources)."""
    Clip_Lookup = {c.name: c for c in Clip_All()}
    Lut_Path = Lut_Find(Plan_Value.Lut_Name)
    # Parts stay ungraded; the final pass grades everything except the caption text.
    Filter_Text = Video_Filter(Lut_Path, False)
    Work_Dir = Path(tempfile.mkdtemp(prefix="mix_"))
    try:
        Part_Lines = []
        for Part_Index, Segment_Item in enumerate(Plan_Value.Segments):
            Clip_Path = Clip_Lookup.get(Segment_Item.Clip_Name)
            if not Clip_Path:
                raise SystemExit(f"Clip not in library: {Segment_Item.Clip_Name}")
            Part_Path = Work_Dir / f"part_{Part_Index:04d}.mp4"
            print(f"  part {Part_Index + 1}/{len(Plan_Value.Segments)}  {Segment_Item.Clip_Name}", flush=True)
            subprocess.run(
                [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-ss", str(Segment_Item.Start_Sec), "-t", str(Segment_Item.Length_Sec), "-i", str(Clip_Path),
                    "-an", "-vf", Filter_Text,
                    "-c:v", "libx264", "-preset", "medium", "-crf", "18",
                    str(Part_Path),
                ],
                check=True,
            )
            Part_Lines.append(f"file '{Part_Path.as_posix()}'")
        List_Path = Work_Dir / "parts.txt"
        List_Path.write_text("\n".join(Part_Lines), encoding="utf-8")
        Output_Path = Output_Path.resolve()
        Output_Path.parent.mkdir(parents=True, exist_ok=True)
        if Plan_Value.Captions_On:
            Caption_Count = Captions_Ass_Write(Path(Plan_Value.Audio_Path), Plan_Value.Audio_Sec, Work_Dir / "captions.ass", Plan_Value.Hook_Text, Plan_Value.Hook_Pos)
            print(f"  captions: {'hook: ' + Plan_Value.Hook_Text if Plan_Value.Hook_Text else str(Caption_Count) + ' phrases'}", flush=True)
        Final_Args = Final_Filter_Args(Plan_Value.Captions_On, Plan_Value.Grade_On, Plan_Value.Audio_Sec)
        subprocess.run(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-f", "concat", "-safe", "0", "-i", str(List_Path),
                "-i", str(Path(Plan_Value.Audio_Path).resolve()),
                *Final_Args,
                "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-c:a", "aac", "-b:a", "192k",
                "-t", str(Plan_Value.Audio_Sec), "-movflags", "+faststart",
                str(Output_Path),
            ],
            check=True,
            cwd=Work_Dir,
        )
    finally:
        shutil.rmtree(Work_Dir, ignore_errors=True)


def Plan_Load(Plan_Path: Path) -> Mix_Plan:
    Plan_Data = json.loads(Plan_Path.read_text(encoding="utf-8"))
    return Mix_Plan(
        Audio_Path=Plan_Data["Audio_Path"],
        Audio_Sec=Plan_Data["Audio_Sec"],
        Lut_Name=Plan_Data.get("Lut_Name"),
        Grade_On=Plan_Data.get("Grade_On", True),
        Captions_On=Plan_Data.get("Captions_On", True),
        Hook_Text=Plan_Data.get("Hook_Text"),
        Hook_Pos=Plan_Data.get("Hook_Pos"),
        Segments=[Segment_Plan(**s) for s in Plan_Data["Segments"]],
    )


def Slug_Make(Text_Value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", Text_Value.lower()).strip("-")[:60] or "mix"


def Output_Path_Pick(Args_Value: argparse.Namespace, Audio_Path: Path, Mix_Index: int, Mix_Total: int) -> Path:
    Out_Is_File = bool(Args_Value.out) and Path(Args_Value.out).suffix.lower() == ".mp4"
    if Out_Is_File and Mix_Total == 1:
        return Path(Args_Value.out)
    Out_Dir = Path(Args_Value.out) if Args_Value.out else Output_Root / date.today().isoformat()
    Base_Path = Out_Dir / f"{Slug_Make(Audio_Path.stem)}.mp4"
    Suffix_Index = 2
    while Base_Path.exists():
        Base_Path = Out_Dir / f"{Slug_Make(Audio_Path.stem)}-{Suffix_Index}.mp4"
        Suffix_Index += 1
    return Base_Path


def Plan_Print(Plan_Value: Mix_Plan) -> None:
    Clip_Set = {s.Clip_Name for s in Plan_Value.Segments}
    print(f"Audio: {Path(Plan_Value.Audio_Path).name} ({Plan_Value.Audio_Sec:.1f}s)  LUT: {Plan_Value.Lut_Name or 'none'}  Grade: {'dark blue' if Plan_Value.Grade_On else 'off'}")
    if Plan_Value.Hook_Text:
        print(f"Hook: {Plan_Value.Hook_Text}")
    print(f"Segments: {len(Plan_Value.Segments)} from {len(Clip_Set)} clips")
    for Segment_Item in Plan_Value.Segments:
        print(f"  {Segment_Item.Start_Sec:7.2f} +{Segment_Item.Length_Sec:4.2f}s  {Segment_Item.Clip_Name}")


def Mix_Finish(Plan_Value: Mix_Plan, Output_Path: Path, Args_Value: argparse.Namespace, Used_Data: dict) -> None:
    Video_Render(Plan_Value, Output_Path)
    Plan_Data = asdict(Plan_Value)
    Json_Save(Output_Path.with_suffix(".plan.json"), Plan_Data)
    print(f"Wrote {Output_Path}")
    if Args_Value.no_mark:
        return
    Audio_Used_Key = Audio_Key(Path(Plan_Value.Audio_Path))
    if Audio_Used_Key not in Used_Data["Audio_Used"]:
        Used_Data["Audio_Used"].append(Audio_Used_Key)
    for Segment_Item in Plan_Value.Segments:
        Used_Data["Clip_Uses"][Segment_Item.Clip_Name] = Used_Data["Clip_Uses"].get(Segment_Item.Clip_Name, 0) + 1
    if Plan_Value.Hook_Text:
        Used_Data["Hook_Uses"][Plan_Value.Hook_Text] = Used_Data["Hook_Uses"].get(Plan_Value.Hook_Text, 0) + 1
    Json_Save(Used_Path, Used_Data)


# ---------- commands ----------


def Command_List_Audio(Args_Value: argparse.Namespace) -> int:
    Used_Set = set(Used_Load()["Audio_Used"])
    Durations = Duration_Cache()
    for Audio_Path in Audio_All():
        if Args_Value.search and Args_Value.search.lower() not in Audio_Path.stem.lower():
            continue
        Is_Used = Audio_Key(Audio_Path) in Used_Set
        if Args_Value.unused and Is_Used:
            continue
        Length_Text = f"{Durations.Duration_Get(Audio_Path):6.1f}s" if Args_Value.durations else ""
        print(f"{'used ' if Is_Used else '     '}{Length_Text}  {Audio_Path.stem}")
    Durations.Cache_Save()
    return 0


def Command_List_Clips(Args_Value: argparse.Namespace) -> int:
    Clip_Uses = Used_Load()["Clip_Uses"]
    Durations = Duration_Cache()
    for Clip_Path in Clip_Select(Args_Value.clips):
        Length_Text = f"{Durations.Duration_Get(Clip_Path):6.1f}s" if Args_Value.durations else ""
        print(f"{Clip_Number(Clip_Path) or '-':>5}  uses={Clip_Uses.get(Clip_Path.name, 0):<3} {Length_Text}  {Clip_Path.name}")
    Durations.Cache_Save()
    Lut_List = sorted(l.stem for l in Lut_Root.rglob("*") if l.suffix.lower() == ".cube")
    print(f"\nLUTs: {', '.join(Lut_List) or 'none'}")
    return 0


def Command_Make(Args_Value: argparse.Namespace) -> int:
    Used_Data = Used_Load()
    if Args_Value.plan:
        Plan_Value = Plan_Load(Path(Args_Value.plan))
        if Args_Value.lut:
            Plan_Value.Lut_Name = None if Args_Value.lut.lower() == "none" else Args_Value.lut
        if Args_Value.no_grade:
            Plan_Value.Grade_On = False
        if Args_Value.no_captions:
            Plan_Value.Captions_On = False
        if Args_Value.hook:
            Plan_Value.Hook_Text = Args_Value.hook
        if Plan_Value.Hook_Text and not Plan_Value.Hook_Pos:
            Plan_Value.Hook_Pos = Hook_Pos_Pick(random.Random(Args_Value.seed))
        Plan_Print(Plan_Value)
        if not Args_Value.dry_run:
            Out_Path = Path(Args_Value.out) if Args_Value.out else Path(Args_Value.plan).with_name(Path(Args_Value.plan).name.replace(".plan.json", "-v2.mp4"))
            Mix_Finish(Plan_Value, Out_Path, Args_Value, Used_Data)
        return 0

    Rng = random.Random(Args_Value.seed)
    if Args_Value.audio:
        Audio_List = [Audio_Find(a) for a in Args_Value.audio]
    else:
        Audio_List = Audio_Fresh_Pick(Args_Value.count, Used_Data, Args_Value.allow_reuse, Rng)
    Clip_Pool = Clip_Select(Args_Value.clips)
    Lut_Find(Args_Value.lut)
    Durations = Duration_Cache()
    try:
        for Mix_Index, Audio_Path in enumerate(Audio_List):
            Audio_Sec = Durations.Duration_Get(Audio_Path)
            Segment_List = Segment_Build(Clip_Pool, Audio_Sec, Args_Value, Used_Data, Durations, Rng)
            Plan_Value = Mix_Plan(str(Audio_Path.resolve()), round(Audio_Sec, 3), Args_Value.lut, Segment_List, not Args_Value.no_grade, not Args_Value.no_captions)
            if Plan_Value.Captions_On and not Args_Value.dry_run:
                if Args_Value.hook:
                    Plan_Value.Hook_Text = Args_Value.hook
                elif not Speech_Is_Present(Audio_Path, Audio_Sec):
                    Plan_Value.Hook_Text = Hook_Pick(Used_Data, Rng)
                if Plan_Value.Hook_Text:
                    Plan_Value.Hook_Pos = Hook_Pos_Pick(Rng)
            print(f"\n=== Mix {Mix_Index + 1}/{len(Audio_List)}")
            Plan_Print(Plan_Value)
            if Args_Value.dry_run:
                continue
            Output_Path = Output_Path_Pick(Args_Value, Audio_Path, Mix_Index, len(Audio_List))
            Mix_Finish(Plan_Value, Output_Path, Args_Value, Used_Data)
    finally:
        Durations.Cache_Save()
    return 0


def Args_Parse(Argv: list[str] | None) -> argparse.Namespace:
    Parser_Main = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    Sub_Parsers = Parser_Main.add_subparsers(dest="command", required=True)

    Audio_Parser = Sub_Parsers.add_parser("list-audio", help="List audios in library/audio")
    Audio_Parser.add_argument("--search")
    Audio_Parser.add_argument("--unused", action="store_true")
    Audio_Parser.add_argument("--durations", action="store_true", help="Show lengths (probes each file once)")

    Clips_Parser = Sub_Parsers.add_parser("list-clips", help="List B-roll clips and LUTs")
    Clips_Parser.add_argument("--clips", help="Filter, e.g. 1-50 or a name part")
    Clips_Parser.add_argument("--durations", action="store_true")

    Make_Parser = Sub_Parsers.add_parser("make", help="Render one or more mixes")
    Make_Parser.add_argument("--audio", action="append", help="Audio name, part of a name, or path. Repeat for one video per audio")
    Make_Parser.add_argument("--count", type=int, default=1, help="Without --audio: how many videos (fresh audio each)")
    Make_Parser.add_argument("--clips", help="Clip numbers/ranges/names, e.g. 12,45,100-120 (default all)")
    Make_Parser.add_argument("--clip-count", type=int, help="Use only N clips from the selection")
    Make_Parser.add_argument("--order", choices=["random", "given"], default="random", help="given = use clips in --clips order")
    Make_Parser.add_argument("--no-captions", action="store_true", help="Skip the centered word captions")
    Make_Parser.add_argument("--hook", help="One on-screen line for the whole video (used instead of word captions). Auto-picked from content/hook_lines.json when the audio has no speech")
    Make_Parser.add_argument("--no-grade", action="store_true", help="Skip the default dark blue grade")
    Make_Parser.add_argument("--full-clips", action="store_true", help="Play each clip whole from its start; only the last clip is trimmed to end with the audio")
    Make_Parser.add_argument("--cut-min", type=float, default=2.0)
    Make_Parser.add_argument("--cut-max", type=float, default=3.0)
    Make_Parser.add_argument("--lut", help="LUT name from library/luts (default none)")
    Make_Parser.add_argument("--plan", help="Re-render a saved .plan.json (edit it to swap clips)")
    Make_Parser.add_argument("--seed", type=int)
    Make_Parser.add_argument("--out", help="Output .mp4 (one mix) or folder (several)")
    Make_Parser.add_argument("--allow-reuse", action="store_true", help="Random pick may choose used audio")
    Make_Parser.add_argument("--dry-run", action="store_true", help="Print plan only")
    Make_Parser.add_argument("--no-mark", action="store_true", help="Do not record audio/clips as used")
    return Parser_Main.parse_args(Argv)


def main(Argv: list[str] | None = None) -> int:
    Args_Value = Args_Parse(Argv)
    Toolchain_Apply()
    Command_Map = {"list-audio": Command_List_Audio, "list-clips": Command_List_Clips, "make": Command_Make}
    return Command_Map[Args_Value.command](Args_Value)


if __name__ == "__main__":
    raise SystemExit(main())
