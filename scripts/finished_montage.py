#!/usr/bin/env python3
"""Simple montage from caption-clean/finished: one audio + B-roll cuts, no quality gates.

Clips in finished/ are already cleaned and hand-picked, so nothing is validated here.

    python scripts/finished_montage.py --pool Cars
    python scripts/finished_montage.py --pool Cars/Audi --audio "Evening"
    python scripts/finished_montage.py --pool Cars --dry-run
"""

from __future__ import annotations

import argparse
import json
import random
import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

Project_Root = Path(__file__).resolve().parent.parent
Finished_Root = Project_Root / "caption-clean" / "finished"
Used_Path = Project_Root / "data" / "finished_used.json"
Output_Root = Project_Root / "downloads" / "finished-montage"

Frame_Width = 1080
Frame_Height = 1920
Frame_Rate = 30


@dataclass
class Segment_Plan:
    Clip_Path: Path
    Start_Sec: float
    Length_Sec: float


def Toolchain_Apply() -> None:
    sys.path.insert(0, str(Project_Root / "scripts"))
    try:
        from toolchain_env import apply_to_os_environ

        apply_to_os_environ()
    except ImportError:
        pass


def Media_Duration(Media_Path: Path) -> float:
    Probe_Out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(Media_Path)],
        capture_output=True,
        text=True,
        check=True,
    )
    return float(Probe_Out.stdout.strip())


def Path_Key(Media_Path: Path) -> str:
    return Media_Path.relative_to(Finished_Root).as_posix()


def Used_Load() -> dict:
    if not Used_Path.is_file():
        return {"Audio_Used": [], "Clip_Uses": {}}
    Used_Data = json.loads(Used_Path.read_text(encoding="utf-8"))
    Used_Data.setdefault("Audio_Used", [])
    Used_Data.setdefault("Clip_Uses", {})
    return Used_Data


def Used_Save(Used_Data: dict) -> None:
    Used_Path.parent.mkdir(parents=True, exist_ok=True)
    Used_Path.write_text(json.dumps(Used_Data, indent=2, ensure_ascii=False), encoding="utf-8")


def Audio_Pick(Pool_Dir: Path, Audio_Name: str | None, Used_Data: dict, Rng: random.Random) -> Path:
    Audio_All = sorted(Pool_Dir.rglob("*.mp3"))
    if Audio_Name:
        Name_Match = [a for a in Audio_All if a.stem.lower() == Audio_Name.lower() or Path_Key(a) == Audio_Name]
        if not Name_Match:
            Name_Match = [a for a in Audio_All if Audio_Name.lower() in a.stem.lower()]
        if not Name_Match:
            raise SystemExit(f"No audio matching {Audio_Name!r} in {Pool_Dir}")
        return Name_Match[0]
    Used_Set = set(Used_Data["Audio_Used"])
    Audio_Fresh = [a for a in Audio_All if Path_Key(a) not in Used_Set]
    if not Audio_Fresh:
        raise SystemExit(f"All {len(Audio_All)} audios in {Pool_Dir} are used. Pass --audio or --allow-reuse.")
    return Rng.choice(Audio_Fresh)


def Segment_Build(
    Clip_Pool: list[Path],
    Total_Sec: float,
    Cut_Min: float,
    Cut_Max: float,
    Used_Data: dict,
    Rng: random.Random,
) -> list[Segment_Plan]:
    Clip_Uses = Used_Data["Clip_Uses"]
    Clip_Order = sorted(Clip_Pool, key=lambda c: (Clip_Uses.get(Path_Key(c), 0), Rng.random()))
    Duration_Cache: dict[Path, float] = {}
    Segment_List: list[Segment_Plan] = []
    Filled_Sec = 0.0
    Clip_Index = 0
    while Filled_Sec < Total_Sec:
        Clip_Path = Clip_Order[Clip_Index % len(Clip_Order)]
        Clip_Index += 1
        if Clip_Path not in Duration_Cache:
            Duration_Cache[Clip_Path] = Media_Duration(Clip_Path)
        Clip_Sec = Duration_Cache[Clip_Path]
        Length_Sec = min(Rng.uniform(Cut_Min, Cut_Max), Clip_Sec - 0.1, Total_Sec - Filled_Sec + 0.2)
        if Length_Sec < 0.5:
            continue
        Start_Sec = Rng.uniform(0.0, max(0.0, Clip_Sec - Length_Sec - 0.05))
        Segment_List.append(Segment_Plan(Clip_Path, round(Start_Sec, 3), round(Length_Sec, 3)))
        Filled_Sec += Length_Sec
    return Segment_List


def Video_Render(Segment_List: list[Segment_Plan], Audio_Path: Path, Output_Path: Path) -> None:
    Command_Args = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
    for Segment_Item in Segment_List:
        Command_Args += ["-ss", str(Segment_Item.Start_Sec), "-t", str(Segment_Item.Length_Sec), "-i", str(Segment_Item.Clip_Path)]
    Command_Args += ["-i", str(Audio_Path)]
    Filter_Parts = []
    for Input_Index in range(len(Segment_List)):
        Filter_Parts.append(
            f"[{Input_Index}:v]scale={Frame_Width}:{Frame_Height}:force_original_aspect_ratio=increase,"
            f"crop={Frame_Width}:{Frame_Height},setsar=1,fps={Frame_Rate},format=yuv420p[v{Input_Index}]"
        )
    Concat_Inputs = "".join(f"[v{i}]" for i in range(len(Segment_List)))
    Filter_Parts.append(f"{Concat_Inputs}concat=n={len(Segment_List)}:v=1:a=0[vout]")
    Command_Args += [
        "-filter_complex", ";".join(Filter_Parts),
        "-map", "[vout]", "-map", f"{len(Segment_List)}:a",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18",
        "-c:a", "aac", "-b:a", "192k",
        "-shortest", "-movflags", "+faststart",
        str(Output_Path),
    ]
    Output_Path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(Command_Args, check=True)


def Slug_Make(Text_Value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", Text_Value.lower()).strip("-")[:60] or "montage"


def Args_Parse(Argv: list[str] | None) -> argparse.Namespace:
    Parser_Main = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    Parser_Main.add_argument("--pool", default="", help="Folder under finished/ for B-roll and audio, e.g. Cars or Cars/Audi")
    Parser_Main.add_argument("--audio", help="Audio name (stem) or finished-relative path; default picks an unused one")
    Parser_Main.add_argument("--audio-pool", help="Separate folder under finished/ to pick audio from")
    Parser_Main.add_argument("--cut-min", type=float, default=2.0)
    Parser_Main.add_argument("--cut-max", type=float, default=3.0)
    Parser_Main.add_argument("--seed", type=int)
    Parser_Main.add_argument("--out", help="Output .mp4 path")
    Parser_Main.add_argument("--allow-reuse", action="store_true", help="Allow picking an already-used audio")
    Parser_Main.add_argument("--dry-run", action="store_true", help="Print the plan only")
    Parser_Main.add_argument("--no-mark", action="store_true", help="Do not record audio/clips as used")
    return Parser_Main.parse_args(Argv)


def main(Argv: list[str] | None = None) -> int:
    Args_Value = Args_Parse(Argv)
    Toolchain_Apply()
    Rng = random.Random(Args_Value.seed)
    Pool_Dir = Finished_Root / Args_Value.pool
    if not Pool_Dir.is_dir():
        raise SystemExit(f"Pool folder not found: {Pool_Dir}")
    Audio_Dir = Finished_Root / Args_Value.audio_pool if Args_Value.audio_pool else Pool_Dir

    Used_Data = Used_Load()
    Pick_Data = {"Audio_Used": [], "Clip_Uses": Used_Data["Clip_Uses"]} if Args_Value.allow_reuse else Used_Data
    Audio_Path = Audio_Pick(Audio_Dir, Args_Value.audio, Pick_Data, Rng)
    Audio_Sec = Media_Duration(Audio_Path)

    Clip_Pool = [c for c in sorted(Pool_Dir.rglob("*.mp4")) if c.with_suffix("") != Audio_Path.with_suffix("")]
    if not Clip_Pool:
        raise SystemExit(f"No B-roll clips in {Pool_Dir}")
    Segment_List = Segment_Build(Clip_Pool, Audio_Sec, Args_Value.cut_min, Args_Value.cut_max, Used_Data, Rng)

    print(f"Audio: {Path_Key(Audio_Path)} ({Audio_Sec:.1f}s)")
    print(f"Segments: {len(Segment_List)} from {len({s.Clip_Path for s in Segment_List})} clips (pool {len(Clip_Pool)})")
    for Segment_Item in Segment_List:
        print(f"  {Segment_Item.Start_Sec:6.2f} +{Segment_Item.Length_Sec:4.2f}s  {Path_Key(Segment_Item.Clip_Path)}")
    if Args_Value.dry_run:
        return 0

    Output_Path = (
        Path(Args_Value.out)
        if Args_Value.out
        else Output_Root / date.today().isoformat() / f"{Slug_Make(Audio_Path.stem)}.mp4"
    )
    Video_Render(Segment_List, Audio_Path, Output_Path)
    print(f"Wrote {Output_Path}")

    if not Args_Value.no_mark:
        Audio_Key = Path_Key(Audio_Path)
        if Audio_Key not in Used_Data["Audio_Used"]:
            Used_Data["Audio_Used"].append(Audio_Key)
        for Segment_Item in Segment_List:
            Clip_Key = Path_Key(Segment_Item.Clip_Path)
            Used_Data["Clip_Uses"][Clip_Key] = Used_Data["Clip_Uses"].get(Clip_Key, 0) + 1
        Used_Save(Used_Data)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
