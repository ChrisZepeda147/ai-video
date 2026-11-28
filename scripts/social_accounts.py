"""Saved Chrome logins for TikTok, YouTube, Instagram, and Facebook.

Reads data/publishing/browser-accounts.json. Never print the password.
"""

from __future__ import annotations

import json
from pathlib import Path

Project_Root = Path(__file__).resolve().parent.parent
Account_Path_Default = Project_Root / "data" / "publishing" / "browser-accounts.json"
Platform_List = ("tiktok", "youtube", "instagram", "facebook")


def Email_Mask(Email_Text: str) -> str:
    Local_Text, Sep_Text, Domain_Text = Email_Text.partition("@")
    if not Local_Text or not Sep_Text:
        return "saved-login"
    return f"{Local_Text[0]}***@{Domain_Text}"


def Account_Rows_Load(Path_Value: Path | None = None) -> list[dict]:
    Account_Path = Path_Value or Account_Path_Default
    if not Account_Path.is_file():
        raise SystemExit(f"Missing saved logins: {Account_Path}")
    Payload = json.loads(Account_Path.read_text(encoding="utf-8"))
    Rows = Payload.get("accounts") if isinstance(Payload, dict) else Payload
    if not isinstance(Rows, list) or not Rows:
        raise SystemExit(f"No accounts in {Account_Path}")
    return Rows


def Account_For_Profile(Profile_Name: str, Path_Value: Path | None = None) -> dict:
    for Account_Row in Account_Rows_Load(Path_Value):
        if Account_Row.get("id") == Profile_Name:
            return Account_Row
        for Platform_Name in Platform_List:
            Block = Account_Row.get(Platform_Name) or {}
            if isinstance(Block, dict) and Block.get("profile") == Profile_Name:
                return Account_Row
    raise SystemExit(f"No saved login for profile {Profile_Name}")


def Login_Pair_Get(Account_Row: dict, Platform_Name: str = "") -> tuple[str, str]:
    Email_Text = str(Account_Row.get("email") or "").strip()
    Block = Account_Row.get(Platform_Name) if Platform_Name else None
    Password_Text = ""
    if isinstance(Block, dict):
        Password_Text = str(Block.get("password") or "")
    if not Password_Text:
        Password_Text = str(Account_Row.get("password") or "")
    if not Email_Text or Email_Text == "REPLACE_ME" or not Password_Text:
        raise SystemExit("Saved login is missing an email or password")
    return Email_Text, Password_Text
