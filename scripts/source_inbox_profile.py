#!/usr/bin/env python3
"""Download the videos linked from one page into downloads/inbox.

  python scripts/source_inbox_profile.py https://example.com/@creator
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from source_inbox.Profile_Run import Profile_Run  # noqa: E402
from source_inbox.Run_Start import Env_Load, Project_Root  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    Env_Load()
    Arg_Parser = argparse.ArgumentParser(description="Download videos from one page into the pipeline inbox.")
    Arg_Parser.add_argument("page_url", help="Page whose videos should be saved.")
    Arg_Parser.add_argument("--limit", type=int, default=0, help="Stop after this many videos. 0 means all.")
    Arg_Values = Arg_Parser.parse_args(argv)
    Root_Path = Project_Root()
    Inbox_Dir = Root_Path / "downloads" / "inbox"
    return Profile_Run(Arg_Values.page_url, Root_Path, Inbox_Dir, Item_Limit=Arg_Values.limit)


if __name__ == "__main__":
    raise SystemExit(main())
