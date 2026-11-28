"""Post or schedule a Facebook Reel through facebook.com with the saved Chrome profile."""

from __future__ import annotations

import datetime as dt
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import social_schedule as Schedule_Mod  # noqa: E402
import social_session as Session_Mod  # noqa: E402

Video_Ext_Allow = {".mp4", ".mov", ".webm"}
Create_Url = "https://www.facebook.com/reels/create"
Shot_Root = Session_Mod.Accounts.Project_Root / "data" / "publishing" / "upload_shots"


class Upload_Failed(RuntimeError):
    pass


def Log_Print(Message_Text: str) -> None:
    print(f"[facebook] {Message_Text}", flush=True)


def Shot_Save(Browser_Page, Shot_Dir: Path, Shot_Name: str) -> None:
    try:
        Shot_Dir.mkdir(parents=True, exist_ok=True)
        Browser_Page.screenshot(path=str(Shot_Dir / f"{Shot_Name}.png"), full_page=False)
    except Exception as Error_Caught:
        Log_Print(f"screenshot {Shot_Name} skipped: {Error_Caught}")


def Composer_Open(Browser_Page, Video_Path: Path) -> None:
    Browser_Page.goto(Create_Url, wait_until="domcontentloaded", timeout=60_000)
    Browser_Page.wait_for_timeout(2500)
    File_Loc = Browser_Page.locator('input[type="file"]')
    File_Loc.first.wait_for(state="attached", timeout=30_000)
    Log_Print(f"Uploading {Video_Path.name}")
    File_Loc.first.set_input_files(str(Video_Path))
    Browser_Page.wait_for_timeout(3000)


def Caption_Fill(Browser_Page, Caption_Text: str) -> None:
    Editor_Loc = Browser_Page.locator('div[role="textbox"][contenteditable="true"]')
    if not Editor_Loc.count():
        Editor_Loc = Browser_Page.locator('div[role="textbox"]')
    if not Editor_Loc.count():
        raise Upload_Failed("Facebook caption box not found")
    Editor_Loc.first.click()
    Browser_Page.keyboard.insert_text(Caption_Text)
    Browser_Page.keyboard.press("Escape")
    Log_Print("Caption set")


def Schedule_Apply(Browser_Page, When_Value: dt.datetime) -> bool:
    Schedule_Loc = Browser_Page.get_by_role("switch", name=re.compile(r"Schedule", re.I))
    if not Schedule_Loc.count():
        Schedule_Loc = Browser_Page.get_by_role("radio", name=re.compile(r"Schedule", re.I))
    if not Schedule_Loc.count():
        return False
    Schedule_Loc.first.click()
    Browser_Page.wait_for_timeout(800)
    Date_Text = When_Value.strftime("%m/%d/%Y")
    Time_Text = When_Value.strftime("%I:%M %p").lstrip("0")
    Date_Loc = Browser_Page.locator("input[placeholder*='date' i], input[aria-label*='date' i]")
    Time_Loc = Browser_Page.locator("input[placeholder*='time' i], input[aria-label*='time' i]")
    if not Date_Loc.count() or not Time_Loc.count():
        return False
    Date_Loc.first.fill(Date_Text)
    Time_Loc.first.fill(Time_Text)
    Browser_Page.keyboard.press("Enter")
    Log_Print(f"Scheduled for {When_Value.strftime('%Y-%m-%d %H:%M')}")
    return True


def Publish_Click(Browser_Page, Schedule_On: bool) -> None:
    Pattern_Text = r"^Schedule$" if Schedule_On else r"^(Publish|Post|Share)$"
    Button_Loc = Browser_Page.get_by_role("button", name=re.compile(Pattern_Text, re.I))
    if not Button_Loc.count():
        raise Upload_Failed("Facebook publish button not found")
    Button_Loc.last.click()
    Browser_Page.wait_for_timeout(4000)
    Log_Print("Facebook accepted the reel.")


def Upload_Run(
    Video_Path: Path,
    Caption_Text: str,
    Schedule_Text: str,
    Profile_Name: str,
    Keep_Open: bool = False,
) -> int:
    if not Video_Path.is_file() or Video_Path.suffix.lower() not in Video_Ext_Allow:
        raise SystemExit(f"Not a video file: {Video_Path}")
    When_Value = Schedule_Mod.Schedule_Parse(Schedule_Text) if Schedule_Text else None
    if When_Value:
        Window_Error = Schedule_Mod.Schedule_Window_Error("facebook", When_Value, dt.datetime.now())
        if Window_Error:
            raise SystemExit(Window_Error)
    Shot_Dir = Shot_Root / dt.date.today().isoformat() / f"facebook-{Video_Path.stem}"
    Playwright_Manager, Browser_Context, Browser_Page = Session_Mod.Context_Open("facebook", Profile_Name)
    try:
        Result_Text = Session_Mod.Ensure_On_Page(Browser_Page, Browser_Context, "facebook", Profile_Name)
        if Result_Text != "in":
            Log_Print(f"Login blocked: {Result_Text}")
            return 2
        Composer_Open(Browser_Page, Video_Path)
        Shot_Save(Browser_Page, Shot_Dir, "1_file")
        if Caption_Text:
            Caption_Fill(Browser_Page, Caption_Text)
        if When_Value and not Schedule_Apply(Browser_Page, When_Value):
            Log_Print("Facebook schedule control not found. Queue this post instead.")
            Shot_Save(Browser_Page, Shot_Dir, "schedule_missing")
            return 3
        Shot_Save(Browser_Page, Shot_Dir, "2_filled")
        Publish_Click(Browser_Page, bool(When_Value))
        Shot_Save(Browser_Page, Shot_Dir, "3_done")
        return 0
    except Exception as Error_Caught:
        Shot_Save(Browser_Page, Shot_Dir, "error")
        Log_Print(f"FAILED: {Error_Caught}")
        if Keep_Open:
            Session_Mod.Tiktok_Mod.Window_Hold(Browser_Page, "Window left open. Close it when done.")
        return 1
    finally:
        Session_Mod.Context_Close(Playwright_Manager, Browser_Context)
