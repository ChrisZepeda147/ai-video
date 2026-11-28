"""Local schedule windows for each platform's web uploader."""

from __future__ import annotations

import datetime as dt

Schedule_Rules = {
    "tiktok": {"min_minutes": 20, "max_days": 10},
    "youtube": {"min_minutes": 15, "max_days": 60},
    "instagram": {"min_minutes": 15, "max_days": 29},
    "facebook": {"min_minutes": 10, "max_days": 29},
}


def Schedule_Parse(Schedule_Text: str) -> dt.datetime:
    try:
        When_Value = dt.datetime.strptime(Schedule_Text.strip(), "%Y-%m-%d %H:%M")
    except ValueError as Error_Caught:
        raise ValueError('Schedule must look like "2026-11-29 13:00" (local time)') from Error_Caught
    return When_Value.replace(second=0, microsecond=0)


def Schedule_Window_Error(Platform_Name: str, When_Value: dt.datetime, Now_Value: dt.datetime) -> str:
    Rule = Schedule_Rules[Platform_Name]
    Lead_Value = When_Value - Now_Value
    if Lead_Value < dt.timedelta(minutes=Rule["min_minutes"]):
        return f"{Platform_Name} needs at least {Rule['min_minutes']} minutes ahead"
    if Lead_Value > dt.timedelta(days=Rule["max_days"]):
        return f"{Platform_Name} only schedules up to {Rule['max_days']} days ahead"
    return ""


def Schedule_Tiktok_Fit(When_Value: dt.datetime, Now_Value: dt.datetime) -> dt.datetime:
    Minute_Up = ((When_Value.minute + 4) // 5) * 5
    Fitted = When_Value.replace(second=0, microsecond=0)
    if Minute_Up >= 60:
        Fitted = Fitted.replace(minute=0) + dt.timedelta(hours=1)
    else:
        Fitted = Fitted.replace(minute=Minute_Up)
    Window_Error = Schedule_Window_Error("tiktok", Fitted, Now_Value)
    if Window_Error:
        raise ValueError(Window_Error)
    return Fitted
