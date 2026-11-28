"""Local post queue for platforms whose website cannot schedule."""

from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path

Project_Root = Path(__file__).resolve().parent.parent
Queue_Path_Default = Project_Root / "data" / "publishing" / "post_queue.json"


def Queue_Path_Get() -> Path:
    Override = os.environ.get("SOCIAL_QUEUE_PATH", "").strip()
    if Override:
        return Path(Override)
    return Queue_Path_Default


def Queue_Load(Path_Value: Path | None = None) -> dict:
    Queue_Path = Path_Value or Queue_Path_Get()
    if not Queue_Path.is_file():
        return {"jobs": []}
    Payload = json.loads(Queue_Path.read_text(encoding="utf-8"))
    if not isinstance(Payload, dict) or not isinstance(Payload.get("jobs"), list):
        return {"jobs": []}
    return Payload


def Queue_Save(Payload: dict, Path_Value: Path | None = None) -> None:
    Queue_Path = Path_Value or Queue_Path_Get()
    Queue_Path.parent.mkdir(parents=True, exist_ok=True)
    Queue_Path.write_text(json.dumps(Payload, indent=2), encoding="utf-8")


def Queue_Add(
    Video_Path: Path,
    Caption_Text: str,
    Platform_Name: str,
    Schedule_Text: str,
    Profile_Name: str,
    Caption_Skip: bool = False,
    Path_Value: Path | None = None,
) -> str:
    Payload = Queue_Load(Path_Value)
    Job_ID = uuid.uuid4().hex[:12]
    Payload["jobs"].append(
        {
            "Job_ID": Job_ID,
            "Video_Path": str(Video_Path),
            "Caption_Text": Caption_Text,
            "Caption_Skip": Caption_Skip,
            "Platform_Name": Platform_Name,
            "Schedule_Text": Schedule_Text,
            "Profile_Name": Profile_Name,
            "Job_Status": "pending",
            "Attempt_Count": 0,
            "Last_Error": "",
        }
    )
    Queue_Save(Payload, Path_Value)
    return Job_ID


def Lock_Take(Lock_Path: Path) -> bool:
    if Lock_Path.exists() and time.time() - Lock_Path.stat().st_mtime > 45 * 60:
        Lock_Release(Lock_Path)
    try:
        Descriptor = os.open(str(Lock_Path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return False
    os.write(Descriptor, str(os.getpid()).encode())
    os.close(Descriptor)
    return True


def Lock_Release(Lock_Path: Path) -> None:
    try:
        Lock_Path.unlink()
    except OSError:
        return
