#!/usr/bin/env python3
from __future__ import annotations

import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import social_accounts as Accounts  # noqa: E402
import social_caption as Caption_Mod  # noqa: E402
import social_queue as Queue_Mod  # noqa: E402
import social_schedule as Schedule_Mod  # noqa: E402


class SocialScheduleTests(unittest.TestCase):
    def test_parse_local_time(self) -> None:
        When_Value = Schedule_Mod.Schedule_Parse("2026-11-29 13:00")
        self.assertEqual(When_Value, dt.datetime(2026, 11, 29, 13, 0))

    def test_tiktok_rounds_up_to_five_minutes(self) -> None:
        Now_Value = dt.datetime(2026, 11, 28, 10, 0)
        Fitted = Schedule_Mod.Schedule_Tiktok_Fit(dt.datetime(2026, 11, 28, 13, 3), Now_Value)
        self.assertEqual(Fitted, dt.datetime(2026, 11, 28, 13, 5))

    def test_youtube_rejects_a_time_in_the_past(self) -> None:
        Error_Text = Schedule_Mod.Schedule_Window_Error(
            "youtube",
            dt.datetime(2026, 11, 28, 10, 0),
            dt.datetime(2026, 11, 28, 10, 5),
        )
        self.assertIn("15 minutes", Error_Text)


class SocialCaptionTests(unittest.TestCase):
    def test_sidecar_caption_file(self) -> None:
        with tempfile.TemporaryDirectory() as Temp_Dir:
            Video_Path = Path(Temp_Dir) / "clip.mp4"
            Video_Path.write_bytes(b"")
            Video_Path.with_suffix(".caption.txt").write_text("Stay locked in\n#fyp", encoding="utf-8")
            self.assertIn("#fyp", Caption_Mod.Caption_Sidecar_Read(Video_Path))

    def test_title_drops_hashtags(self) -> None:
        self.assertEqual(Caption_Mod.Title_From_Caption("#Porsche night drive", "clip"), "night drive")


class SocialAccountTests(unittest.TestCase):
    def test_profile_match_hides_password_from_mask(self) -> None:
        with tempfile.TemporaryDirectory() as Temp_Dir:
            Account_Path = Path(Temp_Dir) / "accounts.json"
            Account_Path.write_text(
                json.dumps(
                    {
                        "accounts": [
                            {
                                "id": "main",
                                "email": "person@gmail.com",
                                "password": "secret-value",
                                "tiktok": {"profile": "main"},
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            Account_Row = Accounts.Account_For_Profile("main", Account_Path)
            Email_Text, Password_Text = Accounts.Login_Pair_Get(Account_Row)
            self.assertEqual(Email_Text, "person@gmail.com")
            self.assertEqual(Password_Text, "secret-value")
            self.assertNotIn("secret-value", Accounts.Email_Mask(Email_Text))


class SocialQueueTests(unittest.TestCase):
    def test_add_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as Temp_Dir:
            Queue_Path = Path(Temp_Dir) / "queue.json"
            Video_Path = Path(Temp_Dir) / "clip.mp4"
            Job_ID = Queue_Mod.Queue_Add(
                Video_Path,
                "Stay locked in",
                "instagram",
                "2026-11-29 13:00",
                "main",
                Path_Value=Queue_Path,
            )
            Payload = Queue_Mod.Queue_Load(Queue_Path)
            self.assertEqual(Payload["jobs"][0]["Job_ID"], Job_ID)
            self.assertEqual(Payload["jobs"][0]["Job_Status"], "pending")


if __name__ == "__main__":
    unittest.main()
