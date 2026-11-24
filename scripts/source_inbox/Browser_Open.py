"""Persistent browser profile. Sign in once, then later runs reuse it."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse


class Session_Expired(RuntimeError):
    """The saved profile is signed out. Stop the batch instead of retrying links."""


@dataclass
class Browser_Session:
    Playwright_Manager: object
    Browser_Context: object
    Browser_Page: object
    Media_Found: list

    def Close(self) -> None:
        try:
            self.Browser_Context.close()
        finally:
            self.Playwright_Manager.stop()


def Context_Launch(Playwright_Manager, Profile_Dir: Path, Headless_Run: bool):
    Profile_Dir.mkdir(parents=True, exist_ok=True)
    Launch_Args = {
        "user_data_dir": str(Profile_Dir),
        "headless": Headless_Run,
        "accept_downloads": True,
    }
    try:
        return Playwright_Manager.chromium.launch_persistent_context(channel="chrome", **Launch_Args)
    except Exception:
        return Playwright_Manager.chromium.launch_persistent_context(**Launch_Args)


def Capture_Attach(Browser_Page) -> list:
    Media_Found: list = []

    def Response_Collect(Response_Obj) -> None:
        from source_inbox.Video_Save import Media_Response_Match

        if len(Media_Found) >= 12:
            return
        if Media_Response_Match(Response_Obj):
            Media_Found.append(Response_Obj)

    Browser_Page.on("response", Response_Collect)
    return Media_Found


def Browser_Open(Profile_Dir: Path, Headless_Run: bool) -> Browser_Session:
    from playwright.sync_api import sync_playwright

    Playwright_Manager = sync_playwright().start()
    try:
        Browser_Context = Context_Launch(Playwright_Manager, Profile_Dir, Headless_Run)
    except Exception:
        Playwright_Manager.stop()
        raise
    Browser_Page = Browser_Context.pages[0] if Browser_Context.pages else Browser_Context.new_page()
    Media_Found = Capture_Attach(Browser_Page)
    return Browser_Session(Playwright_Manager, Browser_Context, Browser_Page, Media_Found)


def Page_Open(Browser_Page, Link_Text: str) -> None:
    Browser_Page.goto(Link_Text, wait_until="domcontentloaded", timeout=45_000)
    try:
        Browser_Page.wait_for_selector("video", timeout=8_000)
    except Exception:
        return


def Session_Check(Browser_Page) -> None:
    Path_Text = urlparse(Browser_Page.url or "").path.lower()
    if any(Token_Text in Path_Text for Token_Text in ("/login", "/signin", "/sign-in", "/log-in")):
        raise Session_Expired("sign-in required")
    Password_Count = Browser_Page.locator("input[type='password']").count()
    Video_Count = Browser_Page.locator("video").count()
    if Password_Count and Video_Count == 0:
        raise Session_Expired("sign-in required")
