"""URL list download stage: resolve links, skip finished pairs, record failures."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1]
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from source_inbox.Browser_Open import Session_Expired  # noqa: E402
from source_inbox.Run_Start import Run_Start  # noqa: E402
from source_inbox.Url_Resolve import Url_Resolve, Video_ID_Parse  # noqa: E402


class UrlResolveTests(unittest.TestCase):
    def test_absolute_line_stays(self) -> None:
        Link_Text = Url_Resolve("https://example.com/root", "https://cdn.example/a.mp4")
        self.assertEqual(Link_Text, "https://cdn.example/a.mp4")

    def test_relative_line_joins_once(self) -> None:
        Link_Text = Url_Resolve("https://example.com/root/", "/watch/abc")
        self.assertEqual(Link_Text, "https://example.com/root/watch/abc")

    def test_blank_and_comment_are_skipped(self) -> None:
        self.assertIsNone(Url_Resolve("https://example.com", "  "))
        self.assertIsNone(Url_Resolve("https://example.com", "# note"))

    def test_video_id_uses_last_path_segment(self) -> None:
        self.assertEqual(Video_ID_Parse("https://example.com/root/watch/abc"), "abc")

    def test_generic_segment_falls_through_to_query(self) -> None:
        self.assertEqual(Video_ID_Parse("https://example.com/watch?v=xyz"), "xyz")


class BatchRunTests(unittest.TestCase):
    def setUp(self) -> None:
        self.Temp_Dir = tempfile.TemporaryDirectory()
        self.Root_Path = Path(self.Temp_Dir.name)

    def tearDown(self) -> None:
        self.Temp_Dir.cleanup()

    def _env(self, **Extra_Env: str) -> dict[str, str]:
        Env_Map = {
            "Source_URL": "https://example.com/root",
            "UrlList_Path": "links.txt",
            "Inbox_Dir": "inbox",
            "BrowserProfile_Dir": "profile",
            "Pause_Ms": "0",
            "Headless_Run": "true",
        }
        Env_Map.update(Extra_Env)
        return Env_Map

    def test_empty_source_url_exits_before_fetch(self) -> None:
        def Fetch_Link(_Link_Text: str) -> bytes:
            raise AssertionError("fetch should not run")

        with patch.dict(os.environ, {"Source_URL": ""}, clear=False):
            Code_Value = Run_Start(argv=[], Root_Path=self.Root_Path, Fetch_Link=Fetch_Link)
        self.assertEqual(Code_Value, 1)

    def test_saves_sidecar_and_skips_on_second_run(self) -> None:
        (self.Root_Path / "links.txt").write_text("clip-a\n", encoding="utf-8")

        def Fetch_Link(_Link_Text: str) -> bytes:
            return b"video-bytes"

        with patch.dict(os.environ, self._env(), clear=False):
            First_Code = Run_Start(argv=[], Root_Path=self.Root_Path, Fetch_Link=Fetch_Link)
            Second_Code = Run_Start(argv=[], Root_Path=self.Root_Path, Fetch_Link=Fetch_Link)
        self.assertEqual(First_Code, 0)
        self.assertEqual(Second_Code, 0)
        Side_Path = self.Root_Path / "inbox" / "clip-a.json"
        Payload = json.loads(Side_Path.read_text(encoding="utf-8"))
        self.assertEqual(Payload["Video_ID"], "clip-a")
        self.assertEqual(Payload["Source_URL"], "https://example.com/root/clip-a")
        self.assertTrue((self.Root_Path / "inbox" / "clip-a.mp4").is_file())

    def test_one_bad_link_continues(self) -> None:
        (self.Root_Path / "links.txt").write_text("good-clip\nbad-clip\n", encoding="utf-8")

        def Fetch_Link(Link_Text: str) -> bytes:
            if Link_Text.endswith("bad-clip"):
                raise RuntimeError("no video")
            return b"ok"

        with patch.dict(os.environ, self._env(), clear=False):
            Code_Value = Run_Start(argv=[], Root_Path=self.Root_Path, Fetch_Link=Fetch_Link)
        self.assertEqual(Code_Value, 1)
        self.assertTrue((self.Root_Path / "inbox" / "good-clip.mp4").is_file())
        self.assertFalse((self.Root_Path / "inbox" / "bad-clip.mp4").exists())
        Failure_Lines = (self.Root_Path / "inbox" / "failures.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(Failure_Lines), 1)
        self.assertIn("no video", Failure_Lines[0])

    def test_sign_in_error_stops_the_batch(self) -> None:
        (self.Root_Path / "links.txt").write_text("first-clip\nsecond-clip\n", encoding="utf-8")
        Seen_Links: list[str] = []

        def Fetch_Link(Link_Text: str) -> bytes:
            Seen_Links.append(Link_Text)
            raise Session_Expired("sign-in required")

        with patch.dict(os.environ, self._env(), clear=False):
            Code_Value = Run_Start(argv=[], Root_Path=self.Root_Path, Fetch_Link=Fetch_Link)
        self.assertEqual(Code_Value, 1)
        self.assertEqual(len(Seen_Links), 1)
        self.assertFalse((self.Root_Path / "inbox" / "failures.jsonl").exists())


if __name__ == "__main__":
    unittest.main()
