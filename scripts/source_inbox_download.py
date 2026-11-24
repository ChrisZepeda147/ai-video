#!/usr/bin/env python3
"""Download the URL list in config/source_urls.txt into downloads/inbox.

The site address is Source_URL in scripts/.env. Later pipeline stages read
downloads/inbox/{Video_ID}.mp4 and the matching JSON sidecar.

  python scripts/source_inbox_download.py --sign-in
  python scripts/source_inbox_download.py
"""

from __future__ import annotations

import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from source_inbox.Run_Start import Run_Start  # noqa: E402


if __name__ == "__main__":
    raise SystemExit(Run_Start())
