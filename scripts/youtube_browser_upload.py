"""Post or schedule a video in YouTube Studio with the saved Chrome profile."""

from __future__ import annotations

import datetime as dt
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import social_caption as Caption_Mod  # noqa: E402
import social_schedule as Schedule_Mod  # noqa: E402
import social_session as Session_Mod  # noqa: E402

Video_Ext_Allow = {".mp4", ".mov", ".webm"}
Shot_Root = Session_Mod.Accounts.Project_Root / "data" / "publishing" / "upload_shots"


class Upload_Failed(RuntimeError):
    pass


def Log_Print(Message_Text: str) -> None:
    print(f"[youtube] {Message_Text}", flush=True)


def Shot_Save(Browser_Page, Shot_Dir: Path, Shot_Name: str) -> None:
    try:
        Shot_Dir.mkdir(parents=True, exist_ok=True)
        Browser_Page.screenshot(path=str(Shot_Dir / f"{Shot_Name}.png"), full_page=False)
    except Exception as Error_Caught:
        Log_Print(f"screenshot {Shot_Name} skipped: {Error_Caught}")


def Box_Replace(Browser_Page, Locator_Obj, Text_Value: str) -> None:
    Locator_Obj.click()
    Browser_Page.keyboard.press("Control+A")
    Browser_Page.keyboard.press("Backspace")
    Browser_Page.keyboard.insert_text(Text_Value)


def File_Set(Browser_Page, Video_Path: Path) -> None:
    Browser_Page.goto("https://studio.youtube.com", wait_until="domcontentloaded", timeout=60_000)
    Browser_Page.wait_for_timeout(2500)
    File_Loc = Browser_Page.locator('input[type="file"]')
    if not File_Loc.count():
        Browser_Page.get_by_role("button", name="Create", exact=True).click()
        Browser_Page.wait_for_timeout(600)
        Upload_Loc = Browser_Page.get_by_role("menuitem", name=re.compile(r"Upload videos", re.I))
        if Upload_Loc.count():
            Upload_Loc.first.click()
        else:
            Browser_Page.get_by_text(re.compile(r"Upload videos", re.I)).first.click()
        Browser_Page.wait_for_timeout(1000)
    File_Loc = Browser_Page.locator('input[type="file"]')
    File_Loc.first.wait_for(state="attached", timeout=30_000)
    Log_Print(f"Uploading {Video_Path.name}")
    File_Loc.first.set_input_files(str(Video_Path))
    Browser_Page.locator("#title-textarea #textbox").first.wait_for(state="visible", timeout=120_000)
    Browser_Page.wait_for_timeout(2500)
    Limit_Check(Browser_Page)


def Limit_Check(Browser_Page) -> None:
    """YouTube locks the details form (title click times out) once the channel hits its daily upload cap."""
    if Browser_Page.get_by_text(re.compile(r"Daily upload limit reached", re.I)).count():
        raise Upload_Failed(
            "YouTube daily upload limit reached: verify the channel in YouTube Studio or wait 24h. "
            "The upload is left as a draft; delete it before retrying."
        )


def Details_Fill(Browser_Page, Title_Text: str, Caption_Text: str) -> None:
    Title_Loc = Browser_Page.locator("#title-textarea #textbox").first
    Box_Replace(Browser_Page, Title_Loc, Title_Text[:100])
    Description_Loc = Browser_Page.locator("#description-textarea #textbox")
    if Description_Loc.count() and Caption_Text:
        Box_Replace(Browser_Page, Description_Loc.first, Caption_Text)
    Title_Now = Title_Loc.inner_text(timeout=5_000)
    if len(Title_Now) > 100:
        Box_Replace(Browser_Page, Title_Loc, Title_Text[:100])
    Kids_Loc = Browser_Page.locator('tp-yt-paper-radio-button[name="VIDEO_MADE_FOR_KIDS_NOT_MFK"]')
    if Kids_Loc.count():
        Kids_Loc.first.click()
    Log_Print(f"Title set: {Title_Text[:100]}")


def Next_Until_Visibility(Browser_Page) -> None:
    for _Step in range(4):
        if Browser_Page.locator('tp-yt-paper-radio-button[name="SCHEDULE"]').count():
            return
        if Browser_Page.locator('tp-yt-paper-radio-button[name="PUBLIC"]').count():
            return
        Next_Loc = Browser_Page.locator("#next-button")
        if not Next_Loc.count():
            raise Upload_Failed("YouTube Next button missing")
        Deadline = dt.datetime.now() + dt.timedelta(seconds=180)
        while dt.datetime.now() < Deadline:
            Disabled_Text = (Next_Loc.get_attribute("aria-disabled") or "").lower()
            if Disabled_Text != "true":
                break
            Browser_Page.wait_for_timeout(2000)
        Next_Loc.click()
        Browser_Page.wait_for_timeout(1200)
    raise Upload_Failed("YouTube visibility step did not open")


def Schedule_Apply(Browser_Page, When_Value: dt.datetime) -> None:
    Header_Loc = Browser_Page.get_by_text("Select a date to make your video public")
    if Header_Loc.count():
        Header_Loc.first.click()
    else:
        Radio_Loc = Browser_Page.locator('tp-yt-paper-radio-button[name="SCHEDULE"]')
        if not Radio_Loc.count():
            raise Upload_Failed("YouTube schedule control not found")
        Radio_Loc.first.click()
    Browser_Page.wait_for_timeout(800)
    Schedule_Fields_Set(Browser_Page, When_Value)


def Schedule_Fields_Set(Browser_Page, When_Value: dt.datetime) -> None:
    """Fill the open schedule panel's date + time, then read both back. Raises if either did not stick."""
    Date_Text = When_Value.strftime("%b %d, %Y").replace(" 0", " ")
    Time_Text = When_Value.strftime("%I:%M %p").lstrip("0")
    Trigger_Loc = Browser_Page.locator("#datepicker-trigger:visible").first
    Trigger_Loc.click()
    Browser_Page.wait_for_timeout(1200)
    # The date box sits in a dropdown dialog behind an overlay, so focus it directly instead of clicking.
    Focus_Hit = Browser_Page.evaluate(
        """() => { const Box = [...document.querySelectorAll('tp-yt-paper-dialog input')]
            .find(x => /\\d{4}/.test(x.value) && x.offsetParent);
            if (!Box) return false; Box.focus(); Box.select(); return true; }"""
    )
    if not Focus_Hit:
        raise Upload_Failed("YouTube date box not found")
    Browser_Page.keyboard.press("Control+A")
    Browser_Page.keyboard.type(Date_Text, delay=30)
    Browser_Page.keyboard.press("Enter")
    Browser_Page.wait_for_timeout(1000)
    Time_Loc = Browser_Page.locator("#time-of-day-container input:visible").first
    Time_Loc.click()
    Browser_Page.keyboard.press("Control+A")
    Browser_Page.keyboard.type(Time_Text, delay=30)
    Browser_Page.keyboard.press("Enter")
    Browser_Page.wait_for_timeout(1000)
    Shown_Date = Trigger_Loc.inner_text().strip()
    Shown_Time = Time_Loc.input_value().replace(" ", " ").strip()
    if Shown_Date != Date_Text or Shown_Time.upper() != Time_Text.upper():
        raise Upload_Failed(f"Schedule did not stick: shows {Shown_Date} {Shown_Time}, wanted {Date_Text} {Time_Text}")
    Log_Print(f"Scheduled for {Date_Text} {Time_Text}")


def Upload_Wait(Browser_Page, Limit_Sec: int = 900) -> None:
    """Keep the window open until YouTube finishes uploading; closing early leaves 'Upload interrupted'."""
    for _Tick in range(Limit_Sec // 3):
        Body_Text = Browser_Page.inner_text("body")
        if re.search(r"Upload interrupted", Body_Text, re.I):
            raise Upload_Failed("YouTube says upload interrupted")
        Upload_Busy = re.search(r"Uploading\s+\d+%|\b(\d{1,2})%\s*uploaded", Body_Text, re.I)  # "100% uploaded" stays on screen when done
        if not Upload_Busy:
            Log_Print("Upload finished.")
            return
        Browser_Page.wait_for_timeout(3000)
    raise Upload_Failed(f"Upload still running after {Limit_Sec}s")


def Public_Apply(Browser_Page) -> None:
    Public_Loc = Browser_Page.locator('tp-yt-paper-radio-button[name="PUBLIC"]')
    if Public_Loc.count():
        Public_Loc.first.click()


def Done_Click(Browser_Page, Schedule_On: bool) -> None:
    Button_Loc = Browser_Page.locator("#done-button")
    if Button_Loc.count():
        Button_Loc.wait_for(state="visible", timeout=30_000)
        Label_Text = Button_Loc.inner_text(timeout=10_000)
        Want_Text = "schedule" if Schedule_On else "publish"
        if Want_Text not in Label_Text.lower() and "save" not in Label_Text.lower():
            raise Upload_Failed(f"Done button says {Label_Text!r}, wanted {Want_Text}")
        Button_Loc.click()
    else:
        Save_Loc = Browser_Page.get_by_role("button", name=re.compile(r"^(Save|Schedule)$", re.I))
        if not Save_Loc.count():
            raise Upload_Failed("YouTube save button not found")
        Save_Loc.last.click()
    Browser_Page.wait_for_timeout(4000)
    Log_Print("YouTube accepted the video.")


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
        Window_Error = Schedule_Mod.Schedule_Window_Error("youtube", When_Value, dt.datetime.now())
        if Window_Error:
            raise SystemExit(Window_Error)
    Title_Text = Caption_Mod.Title_From_Caption(Caption_Text, Video_Path.stem.replace("-", " "))
    Shot_Dir = Shot_Root / dt.date.today().isoformat() / f"youtube-{Video_Path.stem}"
    Playwright_Manager, Browser_Context, Browser_Page = Session_Mod.Context_Open("youtube", Profile_Name)
    try:
        Result_Text = Session_Mod.Ensure_On_Page(Browser_Page, Browser_Context, "youtube", Profile_Name)
        if Result_Text != "in":
            Log_Print(f"Login blocked: {Result_Text}")
            return 2
        File_Set(Browser_Page, Video_Path)
        Details_Fill(Browser_Page, Title_Text, Caption_Text)
        Shot_Save(Browser_Page, Shot_Dir, "1_details")
        Next_Until_Visibility(Browser_Page)
        if When_Value:
            Schedule_Apply(Browser_Page, When_Value)
        else:
            Public_Apply(Browser_Page)
        Shot_Save(Browser_Page, Shot_Dir, "2_visibility")
        Done_Click(Browser_Page, bool(When_Value))
        Upload_Wait(Browser_Page)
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
