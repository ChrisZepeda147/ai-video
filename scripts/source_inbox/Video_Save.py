"""Save the video file the loaded page exposes. No other module reads the page."""

from __future__ import annotations

from urllib.parse import urlparse

MIN_VIDEO_BYTES = 100_000
DIRECT_TYPES = frozenset(
    {"video/mp4", "video/webm", "video/quicktime", "video/x-matroska", "video/x-m4v"}
)
DIRECT_SUFFIXES = (".mp4", ".webm", ".mov", ".m4v", ".mkv")
MEDIA_SELECTORS = (
    ("video", "src"),
    ("video source", "src"),
    ("meta[property='og:video']", "content"),
    ("meta[property='og:video:url']", "content"),
)


def Media_Response_Match(Response_Obj) -> bool:
    if Response_Obj.status != 200:
        return False
    Type_Text = (Response_Obj.headers.get("content-type") or "").split(";")[0].strip().lower()
    if Type_Text in DIRECT_TYPES:
        return True
    Path_Text = urlparse(Response_Obj.url).path.lower()
    return Path_Text.endswith(DIRECT_SUFFIXES)


def Response_Body(Response_Obj) -> bytes | None:
    try:
        Body_Bytes = Response_Obj.body()
    except Exception:
        return None
    if len(Body_Bytes) < MIN_VIDEO_BYTES:
        return None
    return Body_Bytes


def Request_Body(Browser_Context, Url_Text: str) -> bytes | None:
    try:
        Response_Obj = Browser_Context.request.get(Url_Text, timeout=60_000)
    except Exception:
        return None
    if not Response_Obj.ok:
        return None
    Body_Bytes = Response_Obj.body()
    if len(Body_Bytes) < MIN_VIDEO_BYTES:
        return None
    return Body_Bytes


def Bodies_Largest(Body_List: list[bytes]) -> bytes | None:
    Best_Body: bytes | None = None
    for Body_Bytes in Body_List:
        if Best_Body is None or len(Body_Bytes) > len(Best_Body):
            Best_Body = Body_Bytes
    return Best_Body


def Page_Media_URLs(Browser_Page) -> list[str]:
    Url_List: list[str] = []
    for Selector_Text, Attr_Name in MEDIA_SELECTORS:
        Locator_Obj = Browser_Page.locator(Selector_Text)
        Match_Count = min(Locator_Obj.count(), 8)
        for Index_Value in range(Match_Count):
            Value_Text = Locator_Obj.nth(Index_Value).get_attribute(Attr_Name) or ""
            if Value_Text.startswith("http://") or Value_Text.startswith("https://"):
                Url_List.append(Value_Text)
    return Url_List


def Video_Bytes(Browser_Page, Browser_Context, Media_Found: list) -> bytes:
    Response_Bodies: list[bytes] = []
    for Response_Obj in Media_Found:
        Body_Bytes = Response_Body(Response_Obj)
        if Body_Bytes is not None:
            Response_Bodies.append(Body_Bytes)
    Best_Body = Bodies_Largest(Response_Bodies)
    if Best_Body is not None:
        return Best_Body
    Url_Bodies: list[bytes] = []
    for Url_Text in Page_Media_URLs(Browser_Page):
        Body_Bytes = Request_Body(Browser_Context, Url_Text)
        if Body_Bytes is not None:
            Url_Bodies.append(Body_Bytes)
    Best_Body = Bodies_Largest(Url_Bodies)
    if Best_Body is None:
        raise RuntimeError("page did not expose a video file")
    return Best_Body
