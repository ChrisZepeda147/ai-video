#!/usr/bin/env python3
"""
Check that posts are scheduled: opens TikTok Studio, YouTube Studio and Meta Planner
at the same time (one process each, signed-in Chrome profiles) and looks for each text.

  python scripts/social_check.py "They can't focus" "The pain is required" "Get stressed"

Prints FOUND / MISSING per platform and text. Screenshots + page text go to
data/publishing/upload_shots/check/<platform>.png|.txt. Exit 1 if anything is missing.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

Project_Root = Path(__file__).resolve().parent.parent
Profile_Root = Project_Root / "data" / "publishing"
Shot_Root = Profile_Root / "upload_shots" / "check"
# Lane → (Chrome profile folder, page to read)
Lane_Map = {
    "tiktok": ("tiktok_browser_profiles", "https://www.tiktok.com/tiktokstudio/content"),
    "youtube": ("youtube_browser_profiles", "https://studio.youtube.com"),
    "meta": ("facebook_browser_profiles", "https://business.facebook.com/latest/posts/scheduled_posts"),
}


def Text_Norm(Text_Value: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", Text_Value.lower().replace("’", "'").replace("'", ""))


def Page_Read(Lane_Name: str, Profile_Name: str) -> str:
    from playwright.sync_api import sync_playwright

    Profile_Folder, Page_Url = Lane_Map[Lane_Name]
    with sync_playwright() as Playwright_Manager:
        Context_Obj = Playwright_Manager.chromium.launch_persistent_context(
            str(Profile_Root / Profile_Folder / Profile_Name), channel="chrome", headless=False, args=["--mute-audio"],
            viewport={"width": 1400, "height": 1000},
        )
        Page_Obj = Context_Obj.pages[0] if Context_Obj.pages else Context_Obj.new_page()
        Page_Obj.goto(Page_Url, wait_until="domcontentloaded", timeout=60_000)
        if Lane_Name == "youtube":
            Page_Obj.wait_for_url(re.compile(r"/channel/"), timeout=30_000)
            Channel_Url = re.sub(r"(/channel/[^/]+).*", r"\1", Page_Obj.url)
            Page_Obj.goto(Channel_Url + "/videos/short", wait_until="domcontentloaded", timeout=60_000)
        Page_Obj.wait_for_timeout(8_000)
        Shot_Root.mkdir(parents=True, exist_ok=True)
        Page_Obj.screenshot(path=str(Shot_Root / f"{Lane_Name}.png"), full_page=True)
        Page_Text = Page_Obj.inner_text("body")
        (Shot_Root / f"{Lane_Name}.txt").write_text(Page_Text, encoding="utf-8")
        Context_Obj.close()
    return Page_Text


def Lane_Check(Lane_Name: str, Want_List: list[str], Profile_Name: str) -> int:
    Page_Text = Text_Norm(Page_Read(Lane_Name, Profile_Name))
    Missing = 0
    for Want_Text in Want_List:
        Found = Text_Norm(Want_Text) in Page_Text
        Missing += not Found
        print(f"[{Lane_Name}] {'FOUND  ' if Found else 'MISSING'} {Want_Text}", flush=True)
    return 1 if Missing else 0


def main() -> int:
    Parser_Obj = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    Parser_Obj.add_argument("texts", nargs="+", help="Start of each caption/title to look for")
    Parser_Obj.add_argument("--lanes", default="tiktok,youtube,meta")
    Parser_Obj.add_argument("--profile", default="main")
    Parser_Obj.add_argument("--lane", help=argparse.SUPPRESS)
    Args = Parser_Obj.parse_args()
    if Args.lane:
        return Lane_Check(Args.lane, Args.texts, Args.profile)
    Process_List = [
        subprocess.Popen([sys.executable, __file__, *Args.texts, "--profile", Args.profile, "--lane", Lane_Name])
        for Lane_Name in Args.lanes.split(",")
    ]
    return max(Process_Obj.wait() for Process_Obj in Process_List)


if __name__ == "__main__":
    sys.exit(main())
