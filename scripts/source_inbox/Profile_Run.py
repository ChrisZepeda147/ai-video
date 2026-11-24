"""Download every video linked from one page into the pipeline inbox."""

from __future__ import annotations

import os
from pathlib import Path

from source_inbox.Inbox_Write import Inbox_Failure_Append, Sidecar_Ensure

MIN_VIDEO_BYTES = 100_000
VIDEO_SUFFIXES = {".mp4", ".webm", ".mkv", ".mov", ".m4v"}


def File_Ready(File_Path: Path) -> bool:
    if File_Path.suffix.lower() not in VIDEO_SUFFIXES:
        return False
    try:
        return File_Path.is_file() and File_Path.stat().st_size >= MIN_VIDEO_BYTES
    except OSError:
        return False


def Hook_Make(Root_Path: Path, Inbox_Dir: Path):
    def Hook_Finished(Event_Row: dict) -> None:
        if Event_Row.get("status") != "finished":
            return
        File_Path = Path(Event_Row.get("filename") or "")
        if not File_Ready(File_Path):
            return
        Info_Row = Event_Row.get("info_dict") or {}
        Video_ID = str(Info_Row.get("id") or File_Path.stem)
        Source_URL = str(Info_Row.get("webpage_url") or Info_Row.get("original_url") or "")
        if not Source_URL:
            return
        Sidecar_Ensure(Root_Path, Inbox_Dir, Video_ID, Source_URL, File_Path)

    return Hook_Finished


def Entry_Record(Root_Path: Path, Inbox_Dir: Path, Page_URL: str, Entry_Row: dict | None) -> str:
    if not Entry_Row:
        Inbox_Failure_Append(Inbox_Dir, Page_URL, "unknown", "missing entry")
        return "failed"
    Video_ID = str(Entry_Row.get("id") or "")
    Source_URL = str(Entry_Row.get("webpage_url") or Entry_Row.get("original_url") or Page_URL)
    if not Video_ID:
        Inbox_Failure_Append(Inbox_Dir, Source_URL, "unknown", "missing video id")
        return "failed"
    Requested = Entry_Row.get("requested_downloads") or []
    File_Path = None
    for Request_Row in Requested:
        Candidate = Path(str(Request_Row.get("filepath") or ""))
        if File_Ready(Candidate):
            File_Path = Candidate
            break
    if File_Path is None:
        for Suffix in VIDEO_SUFFIXES:
            Candidate = Inbox_Dir / f"{Video_ID}{Suffix}"
            if File_Ready(Candidate):
                File_Path = Candidate
                break
    if File_Path is None:
        Inbox_Failure_Append(Inbox_Dir, Source_URL, Video_ID, "file missing after download")
        return "failed"
    Sidecar_Ensure(Root_Path, Inbox_Dir, Video_ID, Source_URL, File_Path)
    return "saved"


def Profile_Run(Page_URL: str, Root_Path: Path, Inbox_Dir: Path, *, Item_Limit: int = 0) -> int:
    from yt_dlp import YoutubeDL
    from yt_dlp.networking.impersonate import ImpersonateTarget

    Inbox_Dir.mkdir(parents=True, exist_ok=True)
    Impersonate_Name = os.environ.get("Browser_Impersonate", "").strip().lower() or "chrome-152:windows-10"
    Options = {
        "impersonate": ImpersonateTarget.from_str(Impersonate_Name),
        "outtmpl": {"default": str(Inbox_Dir / "%(id)s.%(ext)s")},
        "ignoreerrors": True,
        "nooverwrites": True,
        "retries": 5,
        "merge_output_format": "mp4",
        "windowsfilenames": True,
        "sleep_interval": 1,
        "max_sleep_interval": 2,
        "progress_hooks": [Hook_Make(Root_Path, Inbox_Dir)],
    }
    if Item_Limit > 0:
        Options["playlistend"] = Item_Limit
    with YoutubeDL(Options) as Downloader:
        Info_Row = Downloader.extract_info(Page_URL, download=True)
    if not Info_Row:
        Inbox_Failure_Append(Inbox_Dir, Page_URL, "unknown", "page returned nothing")
        return 1
    Entry_List = Info_Row.get("entries")
    if Entry_List is None:
        Entry_List = [Info_Row]
    Saved_Count = 0
    Failed_Count = 0
    for Entry_Row in Entry_List:
        Status_Text = Entry_Record(Root_Path, Inbox_Dir, Page_URL, Entry_Row)
        if Status_Text == "saved":
            Saved_Count += 1
        else:
            Failed_Count += 1
    print(f"saved {Saved_Count} failed {Failed_Count}")
    if Failed_Count and Saved_Count == 0:
        return 1
    return 0
