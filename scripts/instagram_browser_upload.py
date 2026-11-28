"""Post an Instagram Reel through instagram.com with the saved Chrome profile.

The website uploader has no reliable schedule control. Callers queue those posts
and this module publishes when the time arrives.
"""

from __future__ import annotations

import datetime as dt
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import social_session as Session_Mod  # noqa: E402

Video_Ext_Allow = {".mp4", ".mov", ".webm"}
Shot_Root = Session_Mod.Accounts.Project_Root / "data" / "publishing" / "upload_shots"


class Upload_Failed(RuntimeError):
    pass


def Log_Print(Message_Text: str) -> None:
    print(f"[instagram] {Message_Text}", flush=True)


def Shot_Save(Browser_Page, Shot_Dir: Path, Shot_Name: str) -> None:
    try:
        Shot_Dir.mkdir(parents=True, exist_ok=True)
        Browser_Page.screenshot(path=str(Shot_Dir / f"{Shot_Name}.png"), full_page=False)
    except Exception as Error_Caught:
        Log_Print(f"screenshot {Shot_Name} skipped: {Error_Caught}")


def Create_Open(Browser_Page) -> None:
    Browser_Page.goto("https://www.instagram.com/", wait_until="domcontentloaded", timeout=60_000)
    Browser_Page.wait_for_timeout(2000)
    for Label_Text in ("New post", "Create"):
        Icon_Loc = Browser_Page.locator(f'svg[aria-label="{Label_Text}"]')
        if Icon_Loc.count():
            Icon_Loc.first.click()
            break
    else:
        Link_Loc = Browser_Page.get_by_role("link", name=re.compile(r"Create|New post", re.I))
        if not Link_Loc.count():
            raise Upload_Failed("Instagram create button not found")
        Link_Loc.first.click()
    Browser_Page.locator('input[type="file"]').first.wait_for(state="attached", timeout=20_000)


def File_Set(Browser_Page, Video_Path: Path) -> None:
    Log_Print(f"Uploading {Video_Path.name}")
    Browser_Page.locator('input[type="file"]').first.set_input_files(str(Video_Path))
    Browser_Page.wait_for_timeout(2500)


def Next_Click(Browser_Page) -> bool:
    Button_Loc = Browser_Page.get_by_role("button", name=re.compile(r"^Next$", re.I))
    if not Button_Loc.count():
        return False
    Button_Loc.first.click()
    Browser_Page.wait_for_timeout(1500)
    return True


def Caption_Box(Browser_Page):
    for Selector_Text in (
        'div[aria-label="Write a caption..."]',
        'div[aria-label*="caption" i]',
        'textarea[aria-label*="caption" i]',
    ):
        Locator_Obj = Browser_Page.locator(Selector_Text)
        if Locator_Obj.count():
            return Locator_Obj.first
    return None


def Caption_Fill(Browser_Page, Caption_Text: str) -> None:
    for _Step in range(4):
        Editor_Loc = Caption_Box(Browser_Page)
        if Editor_Loc is not None:
            Editor_Loc.click()
            Browser_Page.keyboard.insert_text(Caption_Text)
            Browser_Page.keyboard.press("Escape")
            Log_Print("Caption set")
            return
        if not Next_Click(Browser_Page):
            break
    raise Upload_Failed("Instagram caption box not found")


def Share_Click(Browser_Page) -> None:
    Share_Loc = Browser_Page.get_by_role("button", name=re.compile(r"^Share$", re.I))
    if not Share_Loc.count():
        raise Upload_Failed("Instagram Share button not found")
    Share_Loc.first.click()
    Deadline = dt.datetime.now() + dt.timedelta(seconds=180)
    while dt.datetime.now() < Deadline:
        Body_Text = Browser_Page.locator("body").inner_text(timeout=10_000)
        if re.search(r"shared|your reel has been", Body_Text, re.I):
            Log_Print("Posted.")
            return
        Browser_Page.wait_for_timeout(2000)
    Log_Print("Share clicked. Confirm the reel in the profile if the toast was missed.")


def Upload_Run(
    Video_Path: Path,
    Caption_Text: str,
    Schedule_Text: str,
    Profile_Name: str,
    Keep_Open: bool = False,
) -> int:
    if Schedule_Text:
        Log_Print("Instagram web uploader cannot schedule. Queue this post instead.")
        return 3
    if not Video_Path.is_file() or Video_Path.suffix.lower() not in Video_Ext_Allow:
        raise SystemExit(f"Not a video file: {Video_Path}")
    Shot_Dir = Shot_Root / dt.date.today().isoformat() / f"instagram-{Video_Path.stem}"
    Playwright_Manager, Browser_Context, Browser_Page = Session_Mod.Context_Open("instagram", Profile_Name)
    try:
        Result_Text = Session_Mod.Ensure_On_Page(Browser_Page, Browser_Context, "instagram", Profile_Name)
        if Result_Text != "in":
            Log_Print(f"Login blocked: {Result_Text}")
            return 2
        Create_Open(Browser_Page)
        File_Set(Browser_Page, Video_Path)
        Shot_Save(Browser_Page, Shot_Dir, "1_file")
        if Caption_Text:
            Caption_Fill(Browser_Page, Caption_Text)
        else:
            for _Step in range(4):
                if Caption_Box(Browser_Page) is not None:
                    break
                if not Next_Click(Browser_Page):
                    break
        Shot_Save(Browser_Page, Shot_Dir, "2_caption")
        Share_Click(Browser_Page)
        Shot_Save(Browser_Page, Shot_Dir, "3_shared")
        return 0
    except Exception as Error_Caught:
        Shot_Save(Browser_Page, Shot_Dir, "error")
        Log_Print(f"FAILED: {Error_Caught}")
        if Keep_Open:
            Session_Mod.Tiktok_Mod.Window_Hold(Browser_Page, "Window left open. Close it when done.")
        return 1
    finally:
        Session_Mod.Context_Close(Playwright_Manager, Browser_Context)
