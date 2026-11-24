"""Inbox files: one video, one sidecar, and a failure log."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path


def File_Path_Rel(Root_Path: Path, File_Path: Path) -> str:
    try:
        Rel_Path = File_Path.resolve().relative_to(Root_Path.resolve())
    except ValueError:
        Rel_Path = File_Path
    return str(Rel_Path).replace("\\", "/")


def Inbox_Has_Pair(Inbox_Dir: Path, Video_ID: str) -> bool:
    Video_Path = Inbox_Dir / f"{Video_ID}.mp4"
    Side_Path = Inbox_Dir / f"{Video_ID}.json"
    return Video_Path.is_file() and Side_Path.is_file()


def Clock_Stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def Inbox_Store(Root_Path: Path, Inbox_Dir: Path, Video_ID: str, Source_URL: str, Body_Bytes: bytes) -> Path:
    if not Body_Bytes:
        raise RuntimeError("page did not expose a video file")
    Inbox_Dir.mkdir(parents=True, exist_ok=True)
    Final_Path = Inbox_Dir / f"{Video_ID}.mp4"
    Partial_Path = Inbox_Dir / f"{Video_ID}.mp4.part"
    Partial_Path.write_bytes(Body_Bytes)
    Partial_Path.replace(Final_Path)
    Sidecar_Row = {
        "Source_URL": Source_URL,
        "Video_ID": Video_ID,
        "File_Path": File_Path_Rel(Root_Path, Final_Path),
        "Downloaded_At": Clock_Stamp(),
    }
    Side_Path = Inbox_Dir / f"{Video_ID}.json"
    Side_Partial = Inbox_Dir / f"{Video_ID}.json.part"
    Side_Partial.write_text(json.dumps(Sidecar_Row, indent=2) + "\n", encoding="utf-8")
    try:
        Side_Partial.replace(Side_Path)
    except Exception:
        Final_Path.unlink(missing_ok=True)
        Side_Partial.unlink(missing_ok=True)
        raise
    return Final_Path


def Sidecar_Ensure(Root_Path: Path, Inbox_Dir: Path, Video_ID: str, Source_URL: str, File_Path: Path) -> Path:
    Inbox_Dir.mkdir(parents=True, exist_ok=True)
    Side_Path = Inbox_Dir / f"{Video_ID}.json"
    if Side_Path.is_file():
        return Side_Path
    Sidecar_Row = {
        "Source_URL": Source_URL,
        "Video_ID": Video_ID,
        "File_Path": File_Path_Rel(Root_Path, File_Path),
        "Downloaded_At": Clock_Stamp(),
    }
    Side_Partial = Inbox_Dir / f"{Video_ID}.json.part"
    Side_Partial.write_text(json.dumps(Sidecar_Row, indent=2) + "\n", encoding="utf-8")
    Side_Partial.replace(Side_Path)
    return Side_Path


def Inbox_Failure_Append(Inbox_Dir: Path, Source_URL: str, Video_ID: str, Error_Message: str) -> None:
    Inbox_Dir.mkdir(parents=True, exist_ok=True)
    Failure_Row = {
        "Source_URL": Source_URL,
        "Video_ID": Video_ID,
        "Error_Message": Error_Message,
        "Failed_At": Clock_Stamp(),
    }
    Failure_Path = Inbox_Dir / "failures.jsonl"
    with Failure_Path.open("a", encoding="utf-8") as Failure_Handle:
        Failure_Handle.write(json.dumps(Failure_Row) + "\n")
