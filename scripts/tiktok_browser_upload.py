#!/usr/bin/env python3
"""
Post a video to TikTok through tiktok.com/tiktokstudio/upload in a real Chrome window.

Uses the signed-in browser profile at data/publishing/tiktok_browser_profiles/<profile>.
No API keys and no app review. Posts go up with the privacy you pick (default: everyone).

If the profile is signed out, the window stays open on the login page. Sign in there
yourself; the script waits, then carries on.

Examples:
  python scripts/tiktok_browser_upload.py downloads/mixes/2026-11-27/nothing.mp4 --hashtags "#fyp #motivation" --review
  python scripts/tiktok_browser_upload.py downloads/mixes/2026-11-27/nothing.mp4 --caption "stay locked in" --hashtags "#fyp"
  python scripts/tiktok_browser_upload.py downloads/mixes/2026-11-28/thousand.mp4 --caption "..." --schedule "2026-11-28 07:00"
  python scripts/tiktok_browser_upload.py login --profile main

--review fills everything and stops before Post. The window stays open so you can check it.
Screenshots of each step land in data/publishing/upload_shots/<date>/.
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
import time
from pathlib import Path

Project_Root = Path(__file__).resolve().parent.parent
Profile_Root = Project_Root / "data" / "publishing" / "tiktok_browser_profiles"
Shot_Root = Project_Root / "data" / "publishing" / "upload_shots"
Upload_Url = "https://www.tiktok.com/tiktokstudio/upload?from=webapp"
Caption_Limit = 2200
Video_Ext_Allow = {".mp4", ".mov", ".webm"}
Login_Wait_Sec = 600
Upload_Wait_Sec = 600
Post_Wait_Sec = 180
Schedule_Lead_Min_Min = 20
Schedule_Lead_Max_Days = 10

Privacy_Labels = {
    "everyone": ("Everyone",),
    "friends": ("Friends",),
    "only_me": ("Only you", "Only me", "Private"),
}

File_Input_Selector = 'input[type="file"]'
Caption_Selector = 'div[contenteditable="true"]'
Post_Button_Selectors = (
    'button[data-e2e="post_video_button"]',
    'button:has-text("Schedule"):not(:has-text("Discard"))',
    'button:has-text("Post"):not(:has-text("Discard"))',
)


class Upload_Failed(RuntimeError):
    pass


def Log_Print(Message_Text: str) -> None:
    print(f"[tiktok-browser] {Message_Text}", flush=True)


def Profile_Dir_Get(Profile_Name: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", Profile_Name):
        raise SystemExit(f"Bad profile name: {Profile_Name}")
    return Profile_Root / Profile_Name


def Shot_Save(Browser_Page, Shot_Dir: Path, Shot_Name: str) -> None:
    try:
        Shot_Dir.mkdir(parents=True, exist_ok=True)
        Browser_Page.screenshot(path=str(Shot_Dir / f"{Shot_Name}.png"), full_page=False)
    except Exception as Error_Caught:
        Log_Print(f"screenshot {Shot_Name} skipped: {Error_Caught}")


def Context_Launch(Playwright_Manager, Profile_Dir: Path):
    Profile_Dir.mkdir(parents=True, exist_ok=True)
    Launch_Args = {
        "user_data_dir": str(Profile_Dir),
        "headless": False,
        "viewport": {"width": 1400, "height": 900},
        "args": ["--disable-blink-features=AutomationControlled", "--mute-audio"],  # posting Chrome stays silent
        "ignore_default_args": ["--enable-automation"],
    }
    try:
        return Playwright_Manager.chromium.launch_persistent_context(channel="chrome", **Launch_Args)
    except Exception as Error_Caught:
        Log_Print(f"Chrome launch failed ({Error_Caught}); trying bundled Chromium")
        return Playwright_Manager.chromium.launch_persistent_context(**Launch_Args)


def Login_Needed(Browser_Page) -> bool:
    Url_Text = (Browser_Page.url or "").lower()
    return "/login" in Url_Text or "/signup" in Url_Text


def Login_Wait(Browser_Page) -> None:
    if not Login_Needed(Browser_Page):
        return
    Log_Print("Profile is signed out. Sign in to TikTok in the Chrome window. Waiting up to 10 minutes...")
    Deadline_Sec = time.time() + Login_Wait_Sec
    while time.time() < Deadline_Sec:
        Browser_Page.wait_for_timeout(3000)
        if not Login_Needed(Browser_Page):
            Log_Print("Signed in.")
            Browser_Page.goto(Upload_Url, wait_until="domcontentloaded", timeout=60_000)
            return
    raise Upload_Failed("Timed out waiting for TikTok sign-in")


def Upload_Page_Open(Browser_Page) -> None:
    Browser_Page.goto(Upload_Url, wait_until="domcontentloaded", timeout=60_000)
    Browser_Page.wait_for_timeout(4000)
    Login_Wait(Browser_Page)
    Browser_Page.wait_for_selector(File_Input_Selector, state="attached", timeout=60_000)


def Video_Attach(Browser_Page, Video_Path: Path) -> None:
    Log_Print(f"Uploading {Video_Path.name}")
    Browser_Page.locator(File_Input_Selector).first.set_input_files(str(Video_Path))


def Post_Button_Find(Browser_Page):
    for Selector_Text in Post_Button_Selectors:
        Button_Loc = Browser_Page.locator(Selector_Text)
        if Button_Loc.count():
            return Button_Loc.last
    return None


def Post_Button_Ready(Button_Loc) -> bool:
    if Button_Loc is None:
        return False
    try:
        if not Button_Loc.is_enabled():
            return False
        Disabled_Text = (Button_Loc.get_attribute("aria-disabled") or "").lower()
        Loading_Text = (Button_Loc.get_attribute("data-loading") or "").lower()
        return Disabled_Text != "true" and Loading_Text != "true"
    except Exception:
        return False


def Upload_Wait(Browser_Page) -> None:
    Deadline_Sec = time.time() + Upload_Wait_Sec
    while time.time() < Deadline_Sec:
        Page_Text = Browser_Page.locator("body").inner_text(timeout=10_000)
        Upload_Done = "Uploaded" in Page_Text or "uploaded" in Page_Text.split("Upload")[-1]
        if Upload_Done and Post_Button_Ready(Post_Button_Find(Browser_Page)):
            Log_Print("Upload finished.")
            return
        Browser_Page.wait_for_timeout(2000)
    raise Upload_Failed("Upload did not finish in time")


def Caption_Build(Caption_Text: str, Hashtag_Text: str) -> str:
    Parts_List = [Part_Text.strip() for Part_Text in (Caption_Text, Hashtag_Text) if Part_Text.strip()]
    return " ".join(Parts_List)[:Caption_Limit]


def Caption_Fill(Browser_Page, Caption_Text: str) -> None:
    Editor_Loc = Browser_Page.locator(Caption_Selector).first
    Editor_Loc.wait_for(state="visible", timeout=30_000)
    Editor_Loc.click()
    Browser_Page.keyboard.press("Control+A")
    Browser_Page.keyboard.press("Backspace")
    for Word_Text in Caption_Text.split(" "):
        Browser_Page.keyboard.type(Word_Text, delay=25)
        if Word_Text.startswith("#"):
            Browser_Page.wait_for_timeout(1200)
            Browser_Page.keyboard.press("Escape")
        Browser_Page.keyboard.type(" ", delay=25)
    Log_Print(f"Caption set: {Caption_Text}")


def Privacy_Set(Browser_Page, Privacy_Name: str) -> None:
    if Privacy_Name == "everyone":
        return
    Label_List = Privacy_Labels[Privacy_Name]
    Dropdown_Loc = Browser_Page.locator('[data-e2e="video_visibility_container"] [role="combobox"], div:has-text("Who can watch this video") >> [role="combobox"]').first
    try:
        Dropdown_Loc.click(timeout=10_000)
        for Label_Text in Label_List:
            Option_Loc = Browser_Page.get_by_role("option", name=Label_Text)
            if Option_Loc.count():
                Option_Loc.first.click()
                Log_Print(f"Privacy set: {Label_Text}")
                return
    except Exception as Error_Caught:
        raise Upload_Failed(f"Could not set privacy to {Privacy_Name}: {Error_Caught}") from Error_Caught
    raise Upload_Failed(f"Privacy option not found: {Privacy_Name}")


def Schedule_Parse(Schedule_Text: str) -> dt.datetime:
    try:
        When_Value = dt.datetime.strptime(Schedule_Text.strip(), "%Y-%m-%d %H:%M")
    except ValueError as Error_Caught:
        raise SystemExit('--schedule must look like "2026-11-28 07:00" (local time)') from Error_Caught
    if When_Value.minute % 5:
        raise SystemExit("--schedule minutes must be a multiple of 5 (TikTok's picker)")
    Lead_Value = When_Value - dt.datetime.now()
    if Lead_Value < dt.timedelta(minutes=Schedule_Lead_Min_Min) or Lead_Value > dt.timedelta(days=Schedule_Lead_Max_Days):
        raise SystemExit(f"--schedule must be {Schedule_Lead_Min_Min} min to {Schedule_Lead_Max_Days} days ahead")
    return When_Value


def Schedule_Day_Click(Browser_Page, When_Value: dt.datetime) -> None:
    Month_Title = When_Value.strftime("%B")
    for _Step_Index in range(13):
        Header_Text = Browser_Page.locator(".month-title").first.inner_text(timeout=5_000)
        if Month_Title in Header_Text:
            break
        Browser_Page.locator(".arrow").last.click()
        Browser_Page.wait_for_timeout(400)
    Day_Loc = Browser_Page.locator(".day-span-container .day", has_text=re.compile(rf"^{When_Value.day}$"))
    Day_Count = Day_Loc.count()
    if not Day_Count:
        raise Upload_Failed(f"Calendar day {When_Value.day} not found")
    # Trailing next-month days repeat low numbers at the end; leading prior-month days repeat high ones.
    (Day_Loc.first if When_Value.day < 15 else Day_Loc.nth(Day_Count - 1)).click()


def Schedule_Time_Click(Browser_Page, Side_Name: str, Value_Text: str) -> None:
    Option_Loc = Browser_Page.locator(f".tiktok-timepicker-{Side_Name}", has_text=re.compile(rf"^{Value_Text}$")).first
    Option_Loc.scroll_into_view_if_needed()
    Option_Loc.click()
    Browser_Page.wait_for_timeout(300)


def Schedule_Set(Browser_Page, When_Value: dt.datetime) -> None:
    Container_Loc = Browser_Page.locator('[data-e2e="schedule_container"]')
    Container_Loc.locator('input[value="schedule"]').check(force=True)
    Browser_Page.wait_for_timeout(1500)
    Allow_Loc = Browser_Page.get_by_role("button", name=re.compile(r"^(Allow|Continue|Got it)$", re.I))
    if Allow_Loc.count():
        Allow_Loc.first.click()
        Browser_Page.wait_for_timeout(1000)
    Input_Loc = Container_Loc.locator("input[readonly]")
    if not Input_Loc.count():
        Path("data/publishing/upload_shots/schedule_dom.html").write_text(Container_Loc.first.inner_html(), encoding="utf-8")
    Input_Loc.nth(1).click()
    Browser_Page.wait_for_timeout(800)
    Schedule_Day_Click(Browser_Page, When_Value)
    Browser_Page.wait_for_timeout(800)
    Input_Loc.nth(0).click()
    Browser_Page.wait_for_timeout(800)
    Schedule_Time_Click(Browser_Page, "left", f"{When_Value.hour:02d}")
    Schedule_Time_Click(Browser_Page, "right", f"{When_Value.minute:02d}")
    Browser_Page.locator("body").click(position={"x": 5, "y": 5})
    Browser_Page.wait_for_timeout(800)
    Time_Text = Input_Loc.nth(0).input_value()
    Date_Text = Input_Loc.nth(1).input_value()
    Want_Time, Want_Date = When_Value.strftime("%H:%M"), When_Value.strftime("%Y-%m-%d")
    if Time_Text != Want_Time or Date_Text != Want_Date:
        raise Upload_Failed(f"Schedule shows {Date_Text} {Time_Text}, wanted {Want_Date} {Want_Time}")
    Log_Print(f"Scheduled for {Want_Date} {Want_Time}")


def Post_Click(Browser_Page) -> None:
    Button_Loc = Post_Button_Find(Browser_Page)
    if not Post_Button_Ready(Button_Loc):
        raise Upload_Failed("Post button is not ready")
    Button_Loc.scroll_into_view_if_needed()
    Button_Loc.click()
    Log_Print("Clicked Post.")
    Browser_Page.wait_for_timeout(3000)
    Post_Now_Loc = Browser_Page.get_by_role("button", name=re.compile(r"^Post now$", re.I))
    if Post_Now_Loc.count():
        Post_Now_Loc.first.click()
        Log_Print("Confirmed 'Post now'.")


def Post_Confirm_Wait(Browser_Page) -> None:
    Deadline_Sec = time.time() + Post_Wait_Sec
    while time.time() < Deadline_Sec:
        Url_Text = (Browser_Page.url or "").lower()
        if "/tiktokstudio/content" in Url_Text:
            Log_Print("Posted. TikTok moved to the content page.")
            return
        Page_Text = Browser_Page.locator("body").inner_text(timeout=10_000)
        if re.search(r"(video (has been|was) (posted|uploaded)|Manage your posts)", Page_Text, re.I):
            Log_Print("Posted.")
            return
        Browser_Page.wait_for_timeout(2000)
    raise Upload_Failed("No post confirmation seen. Check TikTok Studio before retrying.")


def Window_Hold(Browser_Page, Message_Text: str) -> None:
    Log_Print(Message_Text)
    try:
        while not Browser_Page.is_closed():
            Browser_Page.wait_for_timeout(1000)
    except Exception:
        return


def Upload_Run(Args: argparse.Namespace) -> int:
    from playwright.sync_api import sync_playwright

    Video_Path = Path(Args.video).resolve()
    if not Video_Path.is_file() or Video_Path.suffix.lower() not in Video_Ext_Allow:
        raise SystemExit(f"Not a video file: {Video_Path}")
    Caption_Text = Caption_Build(Args.caption, Args.hashtags)
    When_Value = Schedule_Parse(Args.schedule) if Args.schedule else None
    Shot_Dir = Shot_Root / dt.date.today().isoformat() / Video_Path.stem

    with sync_playwright() as Playwright_Manager:
        Browser_Context = Context_Launch(Playwright_Manager, Profile_Dir_Get(Args.profile))
        Browser_Page = Browser_Context.pages[0] if Browser_Context.pages else Browser_Context.new_page()
        try:
            Upload_Page_Open(Browser_Page)
            Video_Attach(Browser_Page, Video_Path)
            Upload_Wait(Browser_Page)
            Shot_Save(Browser_Page, Shot_Dir, "1_uploaded")
            if Caption_Text:
                Caption_Fill(Browser_Page, Caption_Text)
            Privacy_Set(Browser_Page, Args.privacy)
            if When_Value:
                Schedule_Set(Browser_Page, When_Value)
            Shot_Save(Browser_Page, Shot_Dir, "2_filled")
            if Args.review:
                Window_Hold(Browser_Page, "Review mode: everything is filled. Click Post yourself or close the window.")
                return 0
            Post_Click(Browser_Page)
            Post_Confirm_Wait(Browser_Page)
            Shot_Save(Browser_Page, Shot_Dir, "3_posted")
        except Exception as Error_Caught:
            Shot_Save(Browser_Page, Shot_Dir, "error")
            Log_Print(f"FAILED: {Error_Caught}")
            Log_Print(f"Screenshots: {Shot_Dir}")
            if Args.keep_open:
                Window_Hold(Browser_Page, "Window left open. Close it when done.")
            return 1
        finally:
            try:
                Browser_Context.close()
            except Exception:
                pass
    return 0


def Login_Run(Args: argparse.Namespace) -> int:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as Playwright_Manager:
        Browser_Context = Context_Launch(Playwright_Manager, Profile_Dir_Get(Args.profile))
        Browser_Page = Browser_Context.pages[0] if Browser_Context.pages else Browser_Context.new_page()
        Browser_Page.goto(Upload_Url, wait_until="domcontentloaded", timeout=60_000)
        Browser_Page.wait_for_timeout(4000)
        Signed_In = not Login_Needed(Browser_Page)
        Log_Print("Signed in." if Signed_In else "Signed out.")
        if Args.check:
            Browser_Context.close()
            return 0 if Signed_In else 2
        Window_Hold(Browser_Page, "Sign in if needed, then close the window.")
    return 0


def Parser_Build() -> argparse.ArgumentParser:
    Parser_Obj = argparse.ArgumentParser(description="Post a video to TikTok through the website.")
    Parser_Obj.add_argument("video", help="mp4 to post, or 'login' to open the profile for sign-in")
    Parser_Obj.add_argument("--profile", default="main", help="Browser profile folder name (default: main)")
    Parser_Obj.add_argument("--caption", default="", help="Caption text")
    Parser_Obj.add_argument("--hashtags", default="", help='Hashtags, e.g. "#fyp #motivation"')
    Parser_Obj.add_argument("--privacy", choices=sorted(Privacy_Labels), default="everyone")
    Parser_Obj.add_argument("--schedule", default="", help='Post later, local time "YYYY-MM-DD HH:MM" (5-min steps, 20 min to 10 days ahead)')
    Parser_Obj.add_argument("--review", action="store_true", help="Fill everything, stop before Post")
    Parser_Obj.add_argument("--keep-open", action="store_true", help="Leave the window open on failure")
    Parser_Obj.add_argument("--check", action="store_true", help="With 'login': only report signed in or out")
    return Parser_Obj


def main() -> int:
    Args = Parser_Build().parse_args()
    if Args.video == "login":
        return Login_Run(Args)
    return Upload_Run(Args)


if __name__ == "__main__":
    sys.exit(main())
