#!/usr/bin/env python3
"""
Post one video to TikTok, YouTube Shorts, Instagram Reels and Facebook Reels through each
site's own web upload page, in Chrome, with saved signed-in profiles. No API keys.

Profiles: data/publishing/<platform>_browser_profiles/<profile>/

Examples:
  python scripts/social_upload.py login youtube instagram facebook
  python scripts/social_upload.py post downloads/mixes/2026-11-28/thousand.mp4 --caption "..." --hashtags "#fyp #motivation"
  python scripts/social_upload.py post <mp4> --caption "..." --platforms youtube,instagram --schedule "2026-11-29 07:00"

--schedule: TikTok, YouTube and Facebook queue the post on the site. Instagram's web
uploader cannot schedule, so Instagram is skipped for scheduled posts unless --instagram-now.
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
import subprocess
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import tiktok_browser_upload as Tiktok_Mod  # noqa: E402

Project_Root = Path(__file__).resolve().parent.parent
Publishing_Root = Project_Root / "data" / "publishing"
Platform_List = ("tiktok", "youtube", "instagram", "facebook")
Login_Url = {
    "tiktok": "https://www.tiktok.com/tiktokstudio/upload",
    "youtube": "https://studio.youtube.com",
    "instagram": "https://www.instagram.com/accounts/login/",
    "facebook": "https://www.facebook.com/login",
}


def Log_Print(Platform_Name: str, Message_Text: str) -> None:
    print(f"[{Platform_Name}] {Message_Text}", flush=True)


def Profile_Dir_Get(Platform_Name: str, Profile_Name: str) -> Path:
    if Platform_Name not in Platform_List:
        raise SystemExit(f"Unknown platform: {Platform_Name}")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", Profile_Name):
        raise SystemExit(f"Bad profile name: {Profile_Name}")
    return Publishing_Root / f"{Platform_Name}_browser_profiles" / Profile_Name


def Login_One(Platform_Name: str, Profile_Name: str) -> None:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as Playwright_Manager:
        Browser_Context = Tiktok_Mod.Context_Launch(Playwright_Manager, Profile_Dir_Get(Platform_Name, Profile_Name))
        Browser_Page = Browser_Context.pages[0] if Browser_Context.pages else Browser_Context.new_page()
        Browser_Page.goto(Login_Url[Platform_Name], wait_until="domcontentloaded", timeout=60_000)
        Log_Print(Platform_Name, "Sign in in this window, then close it.")
        try:
            while not Browser_Page.is_closed():
                Browser_Page.wait_for_timeout(1000)
        except Exception:
            pass
        try:
            Browser_Context.close()
        except Exception:
            pass
        Log_Print(Platform_Name, "Window closed.")


def Login_Run(Args: argparse.Namespace) -> int:
    if len(Args.platforms) == 1:
        Login_One(Args.platforms[0], Args.profile)
        return 0
    # One process per window: Playwright's sync API is not shared across threads.
    Proc_List = [
        subprocess.Popen([sys.executable, __file__, "login", Platform_Name, "--profile", Args.profile])
        for Platform_Name in Args.platforms
    ]
    for Proc_Obj in Proc_List:
        Proc_Obj.wait()
    return 0


def Parser_Build() -> argparse.ArgumentParser:
    Parser_Obj = argparse.ArgumentParser(description="Post a video to every platform through the websites.")
    Sub_Obj = Parser_Obj.add_subparsers(dest="command", required=True)
    Login_Obj = Sub_Obj.add_parser("login", help="Open sign-in windows for saved profiles")
    Login_Obj.add_argument("platforms", nargs="+", choices=Platform_List)
    Login_Obj.add_argument("--profile", default="main")
    return Parser_Obj


def main() -> int:
    Args = Parser_Build().parse_args()
    if Args.command == "login":
        return Login_Run(Args)
    return 1


if __name__ == "__main__":
    sys.exit(main())
