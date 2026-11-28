"""Post caption: use a saved one, otherwise the caller asks the user once."""

from __future__ import annotations

from pathlib import Path


def Caption_Join(Caption_Text: str, Hashtag_Text: str) -> str:
    Parts = [Part.strip() for Part in (Caption_Text, Hashtag_Text) if Part and Part.strip()]
    return "\n".join(Parts).strip()


def Caption_Sidecar_Read(Video_Path: Path) -> str:
    for Sidecar_Path in (
        Video_Path.with_suffix(".caption.txt"),
        Video_Path.with_suffix(".post.txt"),
    ):
        if Sidecar_Path.is_file():
            return Sidecar_Path.read_text(encoding="utf-8").strip()
    return ""


def Title_From_Caption(Caption_Text: str, Fallback_Text: str) -> str:
    Line_Text = Caption_Text.strip().splitlines()[0] if Caption_Text.strip() else Fallback_Text
    Words = [Word for Word in Line_Text.split() if not Word.startswith("#")]
    Title_Text = " ".join(Words).strip() or Fallback_Text
    return Title_Text[:100]
