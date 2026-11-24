"""Turn each line of the URL list into one absolute link and a file id."""

from __future__ import annotations

import hashlib
import re
from urllib.parse import parse_qsl, unquote, urlparse

GENERIC_SEGMENTS = frozenset(
    {"video", "watch", "share", "embed", "v", "p", "post", "status", "reel", "shorts"}
)


def Url_Resolve(Source_URL: str, Line_Text: str) -> str | None:
    Text_Trimmed = Line_Text.strip()
    if not Text_Trimmed or Text_Trimmed.startswith("#"):
        return None
    Text_Lower = Text_Trimmed.lower()
    if Text_Lower.startswith("http://") or Text_Lower.startswith("https://"):
        return Text_Trimmed
    Base_Trimmed = Source_URL.rstrip("/")
    Path_Text = Text_Trimmed if Text_Trimmed.startswith("/") else f"/{Text_Trimmed}"
    return f"{Base_Trimmed}{Path_Text}"


def UrlList_Read(List_Path, Source_URL: str) -> list[str]:
    Link_List: list[str] = []
    for Line_Text in List_Path.read_text(encoding="utf-8").splitlines():
        Link_Text = Url_Resolve(Source_URL, Line_Text)
        if Link_Text:
            Link_List.append(Link_Text)
    return Link_List


def Path_Candidate(Path_Parts: list[str]) -> str:
    for Part_Text in reversed(Path_Parts):
        if Part_Text.lower() not in GENERIC_SEGMENTS:
            return Part_Text
    return ""


def Video_ID_Parse(Link_Text: str) -> str:
    Parsed_URL = urlparse(Link_Text)
    Path_Parts = [unquote(Part_Text) for Part_Text in Parsed_URL.path.split("/") if Part_Text]
    Raw_Text = Path_Candidate(Path_Parts)
    if not Raw_Text:
        Query_Pairs = parse_qsl(Parsed_URL.query)
        if Query_Pairs:
            Raw_Text = Query_Pairs[-1][1]
    Raw_Text = re.sub(r"[^A-Za-z0-9._-]+", "-", Raw_Text).strip("-._")
    if not Raw_Text:
        Raw_Text = hashlib.sha256(Link_Text.encode("utf-8")).hexdigest()[:16]
    return Raw_Text[:120]
