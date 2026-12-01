"""Schedule a video in Meta Business Suite for Facebook and Instagram.

Uses the Facebook Chrome profile. The planner is already signed in there and
posts to the No Unused Time page and the nounusedtime Instagram account.
"""

from __future__ import annotations

import datetime as dt
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import social_schedule as Schedule_Mod  # noqa: E402
import social_session as Session_Mod  # noqa: E402

Composer_Url = "https://business.facebook.com/latest/composer/"
Video_Ext_Allow = {".mp4", ".mov", ".webm"}
Shot_Root = Session_Mod.Accounts.Project_Root / "data" / "publishing" / "upload_shots"
Facebook_Target = "No Unused Time"
Instagram_Target = "nounusedtime"


class Upload_Failed(RuntimeError):
    pass


def Log_Print(Message_Text: str) -> None:
    print(f"[meta-planner] {Message_Text}", flush=True)


def Shot_Save(Browser_Page, Shot_Dir: Path, Shot_Name: str) -> None:
    try:
        Shot_Dir.mkdir(parents=True, exist_ok=True)
        Browser_Page.screenshot(path=str(Shot_Dir / f"{Shot_Name}.png"), full_page=False)
    except Exception as Error_Caught:
        Log_Print(f"screenshot {Shot_Name} skipped: {Error_Caught}")


def Popup_Close(Browser_Page) -> None:
    for Name_Text in ("Done", "Not now", "Not Now"):
        Button_Loc = Browser_Page.get_by_role("button", name=re.compile(rf"^{Name_Text}$", re.I))
        if not Button_Loc.count():
            continue
        try:
            Button_Loc.first.click(timeout=3000)
            Browser_Page.wait_for_timeout(400)
        except Exception:
            return


def Reel_Advance(Browser_Page) -> None:
    for _Step in range(3):
        if Browser_Page.get_by_role("switch", name="Set date and time").count():
            return
        if Browser_Page.get_by_role("checkbox", name="Set date and time").count():
            return
        Next_Loc = Browser_Page.get_by_role("button", name=re.compile(r"^Next$", re.I))
        if not Next_Loc.count():
            return
        Next_Loc.last.click()
        Browser_Page.wait_for_timeout(2000)
        Popup_Close(Browser_Page)


def Composer_Open(Browser_Page) -> None:
    Browser_Page.goto(Composer_Url, wait_until="domcontentloaded", timeout=60_000)
    Browser_Page.wait_for_timeout(3000)
    Popup_Close(Browser_Page)
    Browser_Page.get_by_role("button", name="Add photo/video").wait_for(state="visible", timeout=30_000)


def Option_Selected(Option_Loc) -> bool:
    Selected_Text = (Option_Loc.get_attribute("aria-selected") or "").lower()
    Checked_Text = (Option_Loc.get_attribute("aria-checked") or "").lower()
    return Selected_Text == "true" or Checked_Text == "true"


def Target_Match(Browser_Page, Want_Facebook: bool, Want_Instagram: bool) -> None:
    if Want_Facebook and Want_Instagram:
        Log_Print("Posting to No Unused Time and nounusedtime")
        return
    Browser_Page.get_by_role("combobox").filter(
        has_text=re.compile(r"No Unused Time|nounusedtime")
    ).first.click()
    Browser_Page.wait_for_timeout(800)
    Pairs = (
        (Facebook_Target, Want_Facebook),
        (Instagram_Target, Want_Instagram),
    )
    for Name_Text, Want_On in Pairs:
        Option_Loc = Browser_Page.get_by_role("option", name=re.compile(rf"^{Name_Text}$", re.I))
        if not Option_Loc.count():
            raise Upload_Failed(f"Planner is missing {Name_Text}")
        if Option_Selected(Option_Loc.first) == Want_On:
            continue
        Option_Loc.first.click()
        Browser_Page.wait_for_timeout(400)
    Browser_Page.keyboard.press("Escape")
    Log_Print("Destinations set")


def Video_Attach(Browser_Page, Video_Path: Path) -> None:
    Log_Print(f"Uploading {Video_Path.name}")
    with Browser_Page.expect_file_chooser(timeout=15_000) as Chooser_Info:
        Browser_Page.get_by_role("button", name="Add photo/video").click()
    Chooser_Info.value.set_files(str(Video_Path))
    Browser_Page.wait_for_timeout(3000)


def Caption_Fill(Browser_Page, Caption_Text: str) -> None:
    Editor_Loc = Browser_Page.locator('div[role="textbox"], textarea')
    if not Editor_Loc.count():
        raise Upload_Failed("Planner caption box not found")
    Editor_Loc.first.click()
    Browser_Page.keyboard.insert_text(Caption_Text)
    Log_Print("Caption set")


def Schedule_Switch(Browser_Page) -> None:
    Tab_Loc = Browser_Page.get_by_role("button", name=re.compile(r"^Schedule$", re.I))
    if Tab_Loc.count():
        Tab_Loc.first.click()
        Browser_Page.wait_for_timeout(800)
        return
    Switch_Loc = Browser_Page.get_by_role("switch", name="Set date and time")
    if not Switch_Loc.count():
        Switch_Loc = Browser_Page.get_by_role("checkbox", name="Set date and time")
    if not Switch_Loc.count():
        raise Upload_Failed("Planner schedule switch not found")
    Checked_Text = (Switch_Loc.first.get_attribute("aria-checked") or "").lower()
    if Checked_Text != "true":
        Switch_Loc.first.click()
        Browser_Page.wait_for_timeout(800)


def Field_At(Browser_Page, Label_Text: str, Index: int):
    Locator_Obj = Browser_Page.locator(
        f'input[aria-label="{Label_Text}"], input[placeholder="{Label_Text}"]'
    )
    if Locator_Obj.count() <= Index:
        raise Upload_Failed(f"Planner is missing {Label_Text}")
    return Locator_Obj.nth(Index)


def Box_Type(Browser_Page, Locator_Obj, Text_Value: str) -> None:
    Locator_Obj.click()
    Browser_Page.keyboard.press("Control+A")
    Browser_Page.keyboard.type(Text_Value, delay=25)
    Browser_Page.keyboard.press("Enter")
    Browser_Page.wait_for_timeout(400)


def Date_Set(Browser_Page, Index: int, When_Value: dt.datetime) -> None:
    Date_Text = When_Value.strftime("%b %d, %Y").replace(" 0", " ")
    Date_Loc = Browser_Page.locator('input[placeholder="mm/dd/yyyy"]').nth(Index)
    Date_Loc.click()
    Browser_Page.wait_for_timeout(500)
    Grid_Loc = Browser_Page.locator('[role="grid"]')
    if Grid_Loc.count():
        Grid_Loc.last.get_by_text(str(When_Value.day), exact=True).click()
    else:
        Browser_Page.keyboard.press("Control+A")
        Browser_Page.keyboard.type(Date_Text, delay=30)
        Browser_Page.keyboard.press("Enter")
    Browser_Page.keyboard.press("Escape")
    Browser_Page.wait_for_timeout(400)
    Shown_Date = Date_Loc.input_value()
    Numeric_Date = When_Value.strftime("%m/%d/%Y")
    Short_Date = f"{When_Value.month}/{When_Value.day}/{When_Value.year}"  # Planner drops zero padding (12/1/2026)
    Day_Hit = re.search(rf"\b{When_Value.day}\b", Shown_Date) is not None
    if Numeric_Date not in Shown_Date and Short_Date not in Shown_Date and not (When_Value.strftime("%b") in Shown_Date and Day_Hit):
        raise Upload_Failed(f"Planner date shows {Shown_Date}, wanted {Date_Text}")


def Clock_Fill(Browser_Page, Index: int, When_Value: dt.datetime) -> None:
    Hour_Text = When_Value.strftime("%I").lstrip("0")
    Minute_Text = f"{When_Value.minute:02d}"
    Meridiem_Text = When_Value.strftime("%p")
    Hour_Loc = Field_At(Browser_Page, "hours", Index)
    Hour_Loc.click()
    Browser_Page.keyboard.press("Control+A")
    Browser_Page.keyboard.type(Hour_Text, delay=25)
    Browser_Page.keyboard.press("Tab")
    Browser_Page.keyboard.type(Minute_Text, delay=25)
    Browser_Page.keyboard.press("Tab")
    Browser_Page.keyboard.type(Meridiem_Text, delay=25)
    Browser_Page.keyboard.press("Enter")
    Browser_Page.wait_for_timeout(300)
    Date_Set(Browser_Page, Index, When_Value)


def Schedule_Fill(Browser_Page, When_Value: dt.datetime, Want_Facebook: bool, Want_Instagram: bool) -> None:
    Schedule_Switch(Browser_Page)
    if Want_Instagram:
        Clock_Fill(Browser_Page, 1 if Want_Facebook else 0, When_Value)
        Log_Print(f"Instagram scheduled for {When_Value.strftime('%Y-%m-%d %H:%M')}")
    if Want_Facebook:
        Clock_Fill(Browser_Page, 0, When_Value)
        Log_Print(f"Facebook scheduled for {When_Value.strftime('%Y-%m-%d %H:%M')}")
    Want_Text = When_Value.strftime("%b %d, %Y").replace(" 0", " ")
    Date_Values = Browser_Page.locator('input[placeholder="mm/dd/yyyy"]')
    for Index in range(int(Want_Facebook) + int(Want_Instagram)):
        Shown_Date = Date_Values.nth(Index).input_value()
        Numeric_Date = When_Value.strftime("%m/%d/%Y")
        Short_Date = f"{When_Value.month}/{When_Value.day}/{When_Value.year}"
        Month_Hit = Want_Text.split(",")[0] in Shown_Date or Numeric_Date in Shown_Date or Short_Date in Shown_Date
        if not Month_Hit:
            raise Upload_Failed(f"Planner date did not stick. Shows {Shown_Date}, wanted {Want_Text}")


def Schedule_Click(Browser_Page) -> None:
    Button_Loc = Browser_Page.get_by_role("button", name=re.compile(r"^Schedule$", re.I)).last
    for _Wait in range(20):
        Disabled_Text = (Button_Loc.get_attribute("aria-disabled") or "").lower()
        if Disabled_Text != "true":
            Button_Loc.click()
            Browser_Page.wait_for_timeout(4000)
            Log_Print("Planner accepted the schedule.")
            return
        Browser_Page.wait_for_timeout(500)
    raise Upload_Failed("Planner Schedule button stayed disabled")


def Schedule_Run(
    Video_Path: Path,
    Caption_Text: str,
    Schedule_Text: str,
    Profile_Name: str,
    Platform_Names: set[str],
    Keep_Open: bool = False,
) -> int:
    if not Video_Path.is_file() or Video_Path.suffix.lower() not in Video_Ext_Allow:
        raise SystemExit(f"Not a video file: {Video_Path}")
    When_Value = Schedule_Mod.Schedule_Parse(Schedule_Text)
    Want_Facebook = "facebook" in Platform_Names
    Want_Instagram = "instagram" in Platform_Names
    for Platform_Name in Platform_Names:
        Window_Error = Schedule_Mod.Schedule_Window_Error(Platform_Name, When_Value, dt.datetime.now())
        if Window_Error:
            raise SystemExit(Window_Error)
    Shot_Dir = Shot_Root / dt.date.today().isoformat() / f"meta-{Video_Path.stem}"
    Playwright_Manager, Browser_Context, Browser_Page = Session_Mod.Context_Open("facebook", Profile_Name)
    try:
        Result_Text = Session_Mod.Ensure_On_Page(Browser_Page, Browser_Context, "facebook", Profile_Name)
        if Result_Text != "in":
            Log_Print(f"Login blocked: {Result_Text}")
            return 2
        Composer_Open(Browser_Page)
        Target_Match(Browser_Page, Want_Facebook, Want_Instagram)
        Video_Attach(Browser_Page, Video_Path)
        Browser_Page.wait_for_timeout(2000)
        Popup_Close(Browser_Page)
        Shot_Save(Browser_Page, Shot_Dir, "1_file")
        if Caption_Text:
            Caption_Fill(Browser_Page, Caption_Text)
        Reel_Advance(Browser_Page)
        Schedule_Fill(Browser_Page, When_Value, Want_Facebook, Want_Instagram)
        Shot_Save(Browser_Page, Shot_Dir, "2_filled")
        Schedule_Click(Browser_Page)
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
