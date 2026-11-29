#!/usr/bin/env python3
"""
Post one video to TikTok, YouTube Shorts, Instagram Reels, and Facebook Reels
through each site's web uploader, in Chrome, with saved profiles.

Login is automatic from data/publishing/browser-accounts.json.
The only prompt is the caption, and only when none was passed and no
<video>.caption.txt (or .post.txt) sits next to the file.

Examples:
  python scripts/social_upload.py status
  python scripts/social_upload.py login
  python scripts/social_upload.py post downloads/mixes/2026-11-28/clip.mp4 --caption "Stay locked in" --hashtags "#fyp #motivation"
  python scripts/social_upload.py post clip.mp4 --schedule "2026-11-29 13:00" --platforms tiktok,youtube,instagram,facebook
  python scripts/social_upload.py post-batch downloads/mixes/2026-11-30/batch.json
  python scripts/social_upload.py run-due

Platforms run in parallel, one process per Chrome profile (scheduled Facebook +
Instagram share the Meta Planner lane). --serial runs them one at a time.
post-batch takes a JSON list of {Video_Path, Caption_Text, Hashtag_Text, Schedule_Text};
each platform lane posts the videos one by one.
  python scripts/social_upload.py install-task

--schedule uses TikTok and YouTube's own schedulers.
Facebook and Instagram scheduled posts go through Meta Business Suite
(the Planner at business.facebook.com), signed in with the Facebook Chrome
profile, onto No Unused Time and nounusedtime.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import facebook_browser_upload as Facebook_Mod  # noqa: E402
import instagram_browser_upload as Instagram_Mod  # noqa: E402
import meta_planner_upload as Meta_Mod  # noqa: E402
import social_accounts as Accounts  # noqa: E402
import social_caption as Caption_Mod  # noqa: E402
import social_queue as Queue_Mod  # noqa: E402
import social_schedule as Schedule_Mod  # noqa: E402
import social_session as Session_Mod  # noqa: E402
import tiktok_browser_upload as Tiktok_Mod  # noqa: E402
import youtube_browser_upload as Youtube_Mod  # noqa: E402

Task_Name = "AiVideo-Social-Post"
Project_Root = Path(__file__).resolve().parent.parent


def Log_Print(Platform_Name: str, Message_Text: str) -> None:
    print(f"[{Platform_Name}] {Message_Text}", flush=True)


def Platform_List_Parse(Text_Value: str) -> list[str]:
    Names = [Part.strip().lower() for Part in Text_Value.split(",") if Part.strip()]
    Bad_Names = [Name for Name in Names if Name not in Accounts.Platform_List]
    if Bad_Names or not Names:
        raise SystemExit(f"Platforms must be one or more of: {', '.join(Accounts.Platform_List)}")
    return [Name for Name in Accounts.Platform_List if Name in set(Names)]


def Caption_Collect(Video_Path: Path, Caption_Text: str, Hashtag_Text: str, No_Caption: bool) -> str:
    Joined_Text = Caption_Mod.Caption_Join(Caption_Text, Hashtag_Text)
    if Joined_Text:
        return Joined_Text
    Sidecar_Text = Caption_Mod.Caption_Sidecar_Read(Video_Path)
    if Sidecar_Text:
        Log_Print("caption", "using the caption file next to the video")
        return Sidecar_Text
    if No_Caption:
        return ""
    if not sys.stdin.isatty():
        raise SystemExit(
            "Caption missing. Pass --caption, add a .caption.txt next to the video, or run this in a terminal and type it."
        )
    print("Caption missing. Type the post caption, then Enter.", flush=True)
    return input("> ").strip()


def Tiktok_Post(Video_Path: Path, Caption_Text: str, Schedule_Text: str, Profile_Name: str) -> int:
    When_Text = ""
    if Schedule_Text:
        When_Value = Schedule_Mod.Schedule_Parse(Schedule_Text)
        Fitted = Schedule_Mod.Schedule_Tiktok_Fit(When_Value, dt.datetime.now())
        if Fitted != When_Value.replace(second=0, microsecond=0):
            Log_Print("tiktok", f"schedule moved to {Fitted.strftime('%Y-%m-%d %H:%M')} (5-minute steps)")
        When_Text = Fitted.strftime("%Y-%m-%d %H:%M")
    Args = argparse.Namespace(
        video=str(Video_Path),
        profile=Profile_Name,
        caption=" ".join(Caption_Text.split()),
        hashtags="",
        privacy="everyone",
        schedule=When_Text,
        review=False,
        keep_open=False,
        check=False,
    )
    return Tiktok_Mod.Upload_Run(Args)


def Queue_Platform(
    Video_Path: Path,
    Caption_Text: str,
    Platform_Name: str,
    Schedule_Text: str,
    Profile_Name: str,
    Caption_Skip: bool,
) -> int:
    Job_ID = Queue_Mod.Queue_Add(
        Video_Path,
        Caption_Text,
        Platform_Name,
        Schedule_Text,
        Profile_Name,
        Caption_Skip=Caption_Skip,
    )
    Log_Print(Platform_Name, f"queued {Job_ID} for {Schedule_Text}")
    return 0


def Platform_Post(
    Platform_Name: str,
    Video_Path: Path,
    Caption_Text: str,
    Schedule_Text: str,
    Profile_Name: str,
    Caption_Skip: bool,
) -> int:
    if Platform_Name == "tiktok":
        return Tiktok_Post(Video_Path, Caption_Text, Schedule_Text, Profile_Name)
    if Platform_Name == "youtube":
        return Youtube_Mod.Upload_Run(Video_Path, Caption_Text, Schedule_Text, Profile_Name)
    if Platform_Name == "instagram" and Schedule_Text:
        return Queue_Platform(Video_Path, Caption_Text, Platform_Name, Schedule_Text, Profile_Name, Caption_Skip)
    if Platform_Name == "instagram":
        return Instagram_Mod.Upload_Run(Video_Path, Caption_Text, "", Profile_Name)
    Code = Facebook_Mod.Upload_Run(Video_Path, Caption_Text, Schedule_Text, Profile_Name)
    if Code == 3 and Schedule_Text:
        return Queue_Platform(Video_Path, Caption_Text, Platform_Name, Schedule_Text, Profile_Name, Caption_Skip)
    return Code


Meta_Names = {"facebook", "instagram"}


def Lane_Split(Platforms: list[str], Scheduled: bool) -> list[list[str]]:
    """One lane per Chrome profile. Scheduled Facebook + Instagram share the Meta Planner lane."""
    Meta_Lane = [Name for Name in Platforms if Name in Meta_Names] if Scheduled else []
    Lanes = [Meta_Lane] if Meta_Lane else []
    Lanes += [[Name] for Name in Platforms if Name not in Meta_Lane]
    return Lanes


def Lanes_Spawn(Argv_Base: list[str], Lanes: list[list[str]]) -> int:
    """Runs each lane as its own process at the same time; each lane posts its videos one by one."""
    Script_Path = str(Path(__file__).resolve())
    Process_List = []
    for Lane in Lanes:
        Lane_Argv = [sys.executable, Script_Path, *Argv_Base, "--platforms", ",".join(Lane), "--serial"]
        Log_Print("lanes", f"start {'+'.join(Lane)}")
        Process_List.append((Lane, subprocess.Popen(Lane_Argv)))
    Exit_Code = 0
    for Lane, Process_Obj in Process_List:
        Lane_Code = Process_Obj.wait()
        Log_Print("lanes", f"{'+'.join(Lane)} exit {Lane_Code}")
        Exit_Code = Exit_Code or Lane_Code
    return Exit_Code


def Post_Run(Args: argparse.Namespace) -> int:
    Video_Path = Path(Args.video).resolve()
    if not Video_Path.is_file():
        raise SystemExit(f"Not a video file: {Video_Path}")
    Platforms = Platform_List_Parse(Args.platforms)
    Caption_Text = Caption_Collect(Video_Path, Args.caption, Args.hashtags, Args.no_caption)
    if Args.schedule:
        Schedule_Mod.Schedule_Parse(Args.schedule)
    Lanes = Lane_Split(Platforms, bool(Args.schedule))
    if not Args.serial and len(Lanes) > 1:
        Argv_Base = ["post", str(Video_Path), "--caption", Caption_Text, "--schedule", Args.schedule, "--profile", Args.profile]
        if Args.no_caption:
            Argv_Base.append("--no-caption")
        return Lanes_Spawn(Argv_Base, Lanes)
    return Post_One(Video_Path, Caption_Text, Platforms, Args.schedule, Args.profile, Args.no_caption)


def Batch_Load(Batch_Path: Path) -> list[dict]:
    """JSON list of {Video_Path, Caption_Text, Hashtag_Text, Schedule_Text}. Paths are relative to the repo root."""
    Item_List = json.loads(Batch_Path.read_text(encoding="utf-8"))
    for Item in Item_List:
        Video_Path = (Project_Root / Item["Video_Path"]).resolve()
        if not Video_Path.is_file():
            raise SystemExit(f"Not a video file: {Video_Path}")
        if Item.get("Schedule_Text"):
            Schedule_Mod.Schedule_Parse(Item["Schedule_Text"])
        Item["Video_Path"] = str(Video_Path)
    return Item_List


def Batch_Run(Args: argparse.Namespace) -> int:
    Batch_Path = Path(Args.batch_file).resolve()
    Item_List = Batch_Load(Batch_Path)
    Platforms = Platform_List_Parse(Args.platforms)
    Scheduled = all(Item.get("Schedule_Text") for Item in Item_List)
    Lanes = Lane_Split(Platforms, Scheduled)
    if not Args.serial and len(Lanes) > 1:
        return Lanes_Spawn(["post-batch", str(Batch_Path), "--profile", Args.profile], Lanes)
    Exit_Code = 0
    for Item in Item_List:
        Video_Path = Path(Item["Video_Path"])
        Caption_Text = Caption_Mod.Caption_Join(Item.get("Caption_Text", ""), Item.get("Hashtag_Text", ""))
        Caption_Text = Caption_Text or Caption_Mod.Caption_Sidecar_Read(Video_Path) or ""
        Log_Print("batch", f"{Video_Path.name} on {','.join(Platforms)}")
        Item_Code = Post_One(Video_Path, Caption_Text, Platforms, Item.get("Schedule_Text", ""), Args.profile, not Caption_Text)
        Exit_Code = Exit_Code or Item_Code
    return Exit_Code


def Post_One(
    Video_Path: Path, Caption_Text: str, Platforms: list[str], Schedule_Text: str, Profile_Name: str, Caption_Skip: bool
) -> int:
    Args = argparse.Namespace(schedule=Schedule_Text, profile=Profile_Name, no_caption=Caption_Skip)
    Meta_Want = [Name for Name in Platforms if Name in Meta_Names]
    Other_Names = [Name for Name in Platforms if Name not in Meta_Names]
    Results: dict[str, int] = {}
    if Args.schedule and Meta_Want:
        try:
            Meta_Code = Meta_Mod.Schedule_Run(
                Video_Path,
                Caption_Text,
                Args.schedule,
                Args.profile,
                set(Meta_Want),
            )
        except (SystemExit, ValueError) as Error_Caught:
            Message_Text = Error_Caught.code if isinstance(Error_Caught, SystemExit) else Error_Caught
            Log_Print("meta-planner", str(Message_Text))
            Meta_Code = 1
        for Platform_Name in Meta_Want:
            Results[Platform_Name] = Meta_Code
    else:
        Other_Names = Platforms
    for Platform_Name in Other_Names:
        try:
            Results[Platform_Name] = Platform_Post(
                Platform_Name,
                Video_Path,
                Caption_Text,
                Args.schedule,
                Args.profile,
                Args.no_caption,
            )
        except (SystemExit, ValueError) as Error_Caught:
            Message_Text = Error_Caught.code if isinstance(Error_Caught, SystemExit) else Error_Caught
            Log_Print(Platform_Name, str(Message_Text))
            Results[Platform_Name] = 1
    for Platform_Name, Code in Results.items():
        Log_Print(Platform_Name, f"exit {Code}")
    if any(Code != 0 for Code in Results.values()):
        return 1
    return 0


def Status_Run(Args: argparse.Namespace) -> int:
    Platforms = list(Args.platforms) or list(Accounts.Platform_List)
    Missed = [Name for Name in Platforms if not Session_Mod.Status_One(Name, Args.profile)]
    if Missed:
        return 2
    return 0


def Login_Run(Args: argparse.Namespace) -> int:
    Platforms = list(Args.platforms) or list(Accounts.Platform_List)
    Missed = [Name for Name in Platforms if Session_Mod.Login_One(Name, Args.profile, Args.force) != "in"]
    if Missed:
        Log_Print("login", "still signed out: " + ", ".join(Missed))
        return 2
    return 0


def Job_Publish(Job: dict) -> int:
    Video_Path = Path(Job["Video_Path"])
    Platform_Name = Job["Platform_Name"]
    if Platform_Name == "instagram":
        return Instagram_Mod.Upload_Run(Video_Path, Job.get("Caption_Text") or "", "", Job.get("Profile_Name") or "main")
    if Platform_Name == "facebook":
        return Facebook_Mod.Upload_Run(Video_Path, Job.get("Caption_Text") or "", "", Job.get("Profile_Name") or "main")
    Log_Print(Platform_Name, "queue only posts Instagram and Facebook")
    return 1


def Run_Due() -> int:
    Lock_Path = Queue_Mod.Queue_Path_Get().with_suffix(".lock")
    if not Queue_Mod.Lock_Take(Lock_Path):
        Log_Print("queue", "another run is active")
        return 0
    try:
        return Due_Publish()
    finally:
        Queue_Mod.Lock_Release(Lock_Path)


def Due_Publish() -> int:
    Payload = Queue_Mod.Queue_Load()
    Now_Value = dt.datetime.now()
    Changed = False
    Failed = False
    for Job in Payload["jobs"]:
        if Job.get("Job_Status") != "pending":
            continue
        When_Value = Schedule_Mod.Schedule_Parse(Job["Schedule_Text"])
        if When_Value > Now_Value:
            continue
        if not (Job.get("Caption_Text") or "").strip() and not Job.get("Caption_Skip"):
            Log_Print(Job["Platform_Name"], f"{Job['Job_ID']} needs a caption")
            continue
        Attempts = int(Job.get("Attempt_Count") or 0)
        if Attempts >= 3:
            Job["Job_Status"] = "failed"
            Changed = True
            Failed = True
            continue
        try:
            Code = Job_Publish(Job)
        except (SystemExit, ValueError) as Error_Caught:
            Message_Text = Error_Caught.code if isinstance(Error_Caught, SystemExit) else Error_Caught
            Log_Print(Job["Platform_Name"], str(Message_Text))
            Code = 1
        Job["Attempt_Count"] = Attempts + 1
        Changed = True
        if Code == 0:
            Job["Job_Status"] = "posted"
            Job["Last_Error"] = ""
            continue
        Job["Last_Error"] = f"exit {Code}"
        Failed = True
        if Job["Attempt_Count"] >= 3:
            Job["Job_Status"] = "failed"
    if Changed:
        Queue_Mod.Queue_Save(Payload)
    else:
        Log_Print("queue", "nothing due")
    if Failed:
        return 1
    return 0


def Task_Command() -> str:
    Script_Path = Path(__file__).resolve()
    return f'"{sys.executable}" "{Script_Path}" run-due'


def Task_Install() -> int:
    Result = subprocess.run(
        [
            "schtasks",
            "/Create",
            "/TN",
            Task_Name,
            "/SC",
            "MINUTE",
            "/MO",
            "15",
            "/F",
            "/RL",
            "LIMITED",
            "/TR",
            Task_Command(),
        ],
        capture_output=True,
        text=True,
    )
    print((Result.stdout or Result.stderr).strip(), flush=True)
    return Result.returncode


def Task_Remove() -> int:
    Result = subprocess.run(
        ["schtasks", "/Delete", "/TN", Task_Name, "/F"],
        capture_output=True,
        text=True,
    )
    print((Result.stdout or Result.stderr).strip(), flush=True)
    return Result.returncode


def Parser_Build() -> argparse.ArgumentParser:
    Parser_Obj = argparse.ArgumentParser(description="Post a video to every platform through the websites.")
    Sub_Obj = Parser_Obj.add_subparsers(dest="command", required=True)

    Status_Obj = Sub_Obj.add_parser("status", help="Check Chrome sign-in for each platform")
    Status_Obj.add_argument("platforms", nargs="*", choices=Accounts.Platform_List)
    Status_Obj.add_argument("--profile", default="main")

    Login_Obj = Sub_Obj.add_parser("login", help="Sign in with the saved email and password when Chrome is signed out")
    Login_Obj.add_argument("platforms", nargs="*", choices=Accounts.Platform_List)
    Login_Obj.add_argument("--profile", default="main")
    Login_Obj.add_argument("--force", action="store_true", help="Try the saved password again after a rejection")

    Post_Obj = Sub_Obj.add_parser("post", help="Upload now, or schedule on the sites that support it")
    Post_Obj.add_argument("video")
    Post_Obj.add_argument("--caption", default="")
    Post_Obj.add_argument("--hashtags", default="")
    Post_Obj.add_argument("--platforms", default="tiktok,youtube,instagram,facebook")
    Post_Obj.add_argument("--schedule", default="", help='Local time "YYYY-MM-DD HH:MM"')
    Post_Obj.add_argument("--profile", default="main")
    Post_Obj.add_argument("--no-caption", action="store_true", help="Post with an empty caption")
    Post_Obj.add_argument("--serial", action="store_true", help="One platform at a time in this process (default runs platforms in parallel)")

    Batch_Obj = Sub_Obj.add_parser("post-batch", help="Post several videos; each platform runs in parallel, videos go one by one per platform")
    Batch_Obj.add_argument("batch_file", help="JSON list of {Video_Path, Caption_Text, Hashtag_Text, Schedule_Text}")
    Batch_Obj.add_argument("--platforms", default="tiktok,youtube,instagram,facebook")
    Batch_Obj.add_argument("--profile", default="main")
    Batch_Obj.add_argument("--serial", action="store_true", help="One platform at a time in this process")

    Sub_Obj.add_parser("run-due", help="Publish queued Instagram/Facebook posts whose time has arrived")
    Sub_Obj.add_parser("install-task", help="Run run-due every 15 minutes")
    Sub_Obj.add_parser("uninstall-task", help="Remove the 15-minute task")
    return Parser_Obj


def main() -> int:
    Args = Parser_Build().parse_args()
    if Args.command == "status":
        return Status_Run(Args)
    if Args.command == "login":
        return Login_Run(Args)
    if Args.command == "post":
        return Post_Run(Args)
    if Args.command == "post-batch":
        return Batch_Run(Args)
    if Args.command == "run-due":
        return Run_Due()
    if Args.command == "install-task":
        return Task_Install()
    if Args.command == "uninstall-task":
        return Task_Remove()
    return 1


if __name__ == "__main__":
    sys.exit(main())
