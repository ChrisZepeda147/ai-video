"""Load env, download the URL list, and set the process exit code."""

from __future__ import annotations

import argparse
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from source_inbox.Browser_Open import Browser_Open, Page_Open, Session_Check, Session_Expired
from source_inbox.Inbox_Write import Inbox_Failure_Append, Inbox_Has_Pair, Inbox_Store
from source_inbox.Url_Resolve import UrlList_Read, Video_ID_Parse
from source_inbox.Video_Save import Video_Bytes


class Config_Error(RuntimeError):
    pass


@dataclass(frozen=True)
class Download_Config:
    Source_URL: str
    UrlList_Path: Path
    BrowserProfile_Dir: Path
    Inbox_Dir: Path
    Headless_Run: bool
    Pause_Ms: int


def Project_Root() -> Path:
    return Path(__file__).resolve().parents[2]


def Env_Load() -> None:
    Scripts_Dir = Path(__file__).resolve().parents[1]
    if str(Scripts_Dir) not in sys.path:
        sys.path.insert(0, str(Scripts_Dir))
    from discovery.config import load_env

    load_env()


def Path_Resolve(Root_Path: Path, Raw_Text: str) -> Path:
    Path_Value = Path(Raw_Text)
    if Path_Value.is_absolute():
        return Path_Value
    return Root_Path / Path_Value


def Flag_Parse(Raw_Text: str, Default_Flag: bool) -> bool:
    Text_Trimmed = Raw_Text.strip().lower()
    if not Text_Trimmed:
        return Default_Flag
    if Text_Trimmed in {"1", "true", "yes", "on"}:
        return True
    if Text_Trimmed in {"0", "false", "no", "off"}:
        return False
    return Default_Flag


def Pause_Parse(Raw_Text: str) -> int:
    Text_Trimmed = Raw_Text.strip()
    if not Text_Trimmed:
        return 4000
    try:
        return max(0, int(Text_Trimmed))
    except ValueError:
        return 4000


def Config_Load(Root_Path: Path) -> Download_Config:
    Source_URL = os.environ.get("Source_URL", "").strip()
    if not Source_URL:
        raise Config_Error("Source_URL is empty")
    UrlList_Raw = os.environ.get("UrlList_Path", "").strip() or "config/source_urls.txt"
    Profile_Raw = os.environ.get("BrowserProfile_Dir", "").strip() or "data/source_browser_profile"
    Inbox_Raw = os.environ.get("Inbox_Dir", "").strip() or "downloads/inbox"
    return Download_Config(
        Source_URL=Source_URL,
        UrlList_Path=Path_Resolve(Root_Path, UrlList_Raw),
        BrowserProfile_Dir=Path_Resolve(Root_Path, Profile_Raw),
        Inbox_Dir=Path_Resolve(Root_Path, Inbox_Raw),
        Headless_Run=Flag_Parse(os.environ.get("Headless_Run", ""), True),
        Pause_Ms=Pause_Parse(os.environ.get("Pause_Ms", "")),
    )


def Pause_Wait(Pause_Ms: int) -> None:
    if Pause_Ms > 0:
        time.sleep(Pause_Ms / 1000)


def Link_Fetch(Browser_Page, Browser_Context, Media_Found: list, Link_Text: str) -> bytes:
    Media_Found.clear()
    Page_Open(Browser_Page, Link_Text)
    Session_Check(Browser_Page)
    return Video_Bytes(Browser_Page, Browser_Context, Media_Found)


def Batch_Run(Config_Value: Download_Config, Root_Path: Path, Link_List: list[str], Fetch_Link) -> int:
    Failure_Count = 0
    Saved_Count = 0
    Skipped_Count = 0
    Last_Index = len(Link_List) - 1
    for Index_Value, Link_Text in enumerate(Link_List):
        Video_ID = Video_ID_Parse(Link_Text)
        if Inbox_Has_Pair(Config_Value.Inbox_Dir, Video_ID):
            Skipped_Count += 1
            print(f"skip {Video_ID}")
            continue
        try:
            Body_Bytes = Fetch_Link(Link_Text)
            Inbox_Store(Root_Path, Config_Value.Inbox_Dir, Video_ID, Link_Text, Body_Bytes)
        except Session_Expired:
            print("sign-in required", file=sys.stderr)
            return 1
        except Exception as Exc_Value:
            Inbox_Failure_Append(Config_Value.Inbox_Dir, Link_Text, Video_ID, str(Exc_Value))
            Failure_Count += 1
            print(f"fail {Video_ID}: {Exc_Value}", file=sys.stderr)
        else:
            Saved_Count += 1
            print(f"saved {Video_ID}")
        if Index_Value < Last_Index:
            Pause_Wait(Config_Value.Pause_Ms)
    print(f"saved {Saved_Count} skipped {Skipped_Count} failed {Failure_Count}")
    if Failure_Count:
        return 1
    return 0


def SignIn_Run(Config_Value: Download_Config) -> int:
    try:
        Session_Value = Browser_Open(Config_Value.BrowserProfile_Dir, False)
    except ImportError:
        print("Missing dependency: pip install -r scripts/requirements-source-inbox.txt", file=sys.stderr)
        return 1
    except Exception as Exc_Value:
        print(f"browser failed to open: {Exc_Value}", file=sys.stderr)
        return 1
    try:
        Page_Open(Session_Value.Browser_Page, Config_Value.Source_URL)
        print("Sign in in the browser window, then press Enter here.")
        input()
    finally:
        Session_Value.Close()
    return 0


def Browser_Batch(Config_Value: Download_Config, Root_Path: Path, Link_List: list[str]) -> int:
    try:
        Session_Value = Browser_Open(Config_Value.BrowserProfile_Dir, Config_Value.Headless_Run)
    except ImportError:
        print("Missing dependency: pip install -r scripts/requirements-source-inbox.txt", file=sys.stderr)
        return 1
    except Exception as Exc_Value:
        print(f"browser failed to open: {Exc_Value}", file=sys.stderr)
        return 1

    def Fetch_Link(Link_Text: str) -> bytes:
        return Link_Fetch(
            Session_Value.Browser_Page,
            Session_Value.Browser_Context,
            Session_Value.Media_Found,
            Link_Text,
        )

    try:
        return Batch_Run(Config_Value, Root_Path, Link_List, Fetch_Link)
    finally:
        Session_Value.Close()


def Run_Start(argv: list[str] | None = None, *, Fetch_Link=None, Root_Path: Path | None = None) -> int:
    Env_Load()
    Arg_Parser = argparse.ArgumentParser(description="Download a URL list into the pipeline inbox.")
    Arg_Parser.add_argument(
        "--sign-in",
        action="store_true",
        help="Open a visible browser on Source_URL so you can sign in once.",
    )
    Arg_Values = Arg_Parser.parse_args(argv)
    Root_Value = Root_Path or Project_Root()
    try:
        Config_Value = Config_Load(Root_Value)
    except Config_Error as Exc_Value:
        print(str(Exc_Value), file=sys.stderr)
        return 1
    if Arg_Values.sign_in:
        return SignIn_Run(Config_Value)
    if not Config_Value.UrlList_Path.is_file():
        print(f"missing url list: {Config_Value.UrlList_Path}", file=sys.stderr)
        return 1
    Link_List = UrlList_Read(Config_Value.UrlList_Path, Config_Value.Source_URL)
    if Fetch_Link is not None:
        return Batch_Run(Config_Value, Root_Value, Link_List, Fetch_Link)
    return Browser_Batch(Config_Value, Root_Value, Link_List)
