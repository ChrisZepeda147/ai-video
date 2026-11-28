"""Check saved Chrome profiles and sign in with the saved email and password."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import social_accounts as Accounts  # noqa: E402
import tiktok_browser_upload as Tiktok_Mod  # noqa: E402

Home_Url = {
    "tiktok": "https://www.tiktok.com/tiktokstudio/upload?from=webapp",
    "youtube": "https://studio.youtube.com",
    "instagram": "https://www.instagram.com/",
    "facebook": "https://www.facebook.com/",
}
Session_Cookie = {
    "tiktok": "sessionid",
    "youtube": "LOGIN_INFO",
    "instagram": "sessionid",
    "facebook": "c_user",
}
Shot_Root = Path(__file__).resolve().parent.parent / "data" / "publishing" / "upload_shots" / "login"
Block_Path = Path(__file__).resolve().parent.parent / "data" / "publishing" / "login_blocks.json"


def Log_Print(Platform_Name: str, Message_Text: str) -> None:
    print(f"[{Platform_Name}] {Message_Text}", flush=True)


def Profile_Dir_Get(Platform_Name: str, Profile_Name: str) -> Path:
    if Platform_Name not in Accounts.Platform_List:
        raise SystemExit(f"Unknown platform: {Platform_Name}")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", Profile_Name):
        raise SystemExit(f"Bad profile name: {Profile_Name}")
    return Accounts.Project_Root / "data" / "publishing" / f"{Platform_Name}_browser_profiles" / Profile_Name


def Cookie_Names(Browser_Context) -> set[str]:
    return {Item.get("name", "") for Item in Browser_Context.cookies()}


def Signed_In(Platform_Name: str, Browser_Page, Browser_Context) -> bool:
    Url_Text = (Browser_Page.url or "").lower()
    if Session_Cookie[Platform_Name] not in Cookie_Names(Browser_Context):
        return False
    if Platform_Name == "tiktok" and ("/login" in Url_Text or "/signup" in Url_Text):
        return False
    if Platform_Name == "youtube" and "accounts.google.com" in Url_Text:
        return False
    if Platform_Name == "instagram" and "/accounts/login" in Url_Text:
        return False
    if Platform_Name == "facebook" and "/login" in Url_Text:
        return False
    return True


def Shot_Save(Browser_Page, Platform_Name: str) -> None:
    try:
        Shot_Root.mkdir(parents=True, exist_ok=True)
        Browser_Page.screenshot(path=str(Shot_Root / f"{Platform_Name}.png"), full_page=False)
    except Exception as Error_Caught:
        Log_Print(Platform_Name, f"screenshot skipped: {Error_Caught}")


def Banner_Dismiss(Browser_Page) -> None:
    for Pattern_Text in (
        r"Allow all cookies",
        r"Accept all",
        r"Allow all",
        r"Only allow essential",
        r"Decline optional cookies",
    ):
        Button_Loc = Browser_Page.get_by_role("button", name=re.compile(Pattern_Text, re.I))
        if not Button_Loc.count():
            continue
        try:
            Button_Loc.first.click(timeout=3000)
            Browser_Page.wait_for_timeout(600)
        except Exception:
            return
        return


def Not_Now_Click(Browser_Page) -> None:
    for _Step in range(3):
        Button_Loc = Browser_Page.get_by_role("button", name=re.compile(r"^(Not now|Not Now|Skip)$", re.I))
        if not Button_Loc.count():
            return
        try:
            Button_Loc.first.click(timeout=3000)
            Browser_Page.wait_for_timeout(800)
        except Exception:
            return


def Visible_Locator(Locator_Obj):
    Count_Value = Locator_Obj.count()
    for Index in range(Count_Value):
        Item = Locator_Obj.nth(Index)
        try:
            if Item.is_visible():
                return Item
        except Exception:
            continue
    return Locator_Obj.first


def Field_Fill(Browser_Page, Locator_Obj, Value_Text: str, Label_Text: str) -> None:
    Target = Visible_Locator(Locator_Obj)
    try:
        Target.fill(Value_Text, timeout=8_000)
        return
    except Exception:
        pass
    try:
        Target.click(timeout=8_000)
        Browser_Page.keyboard.press("Control+A")
        Browser_Page.keyboard.insert_text(Value_Text)
    except Exception as Error_Caught:
        raise RuntimeError(f"Could not fill {Label_Text}") from Error_Caught


def Recovery_Dismiss(Browser_Page) -> bool:
    Heading_Loc = Browser_Page.get_by_text(re.compile(r"Make sure you can always sign in", re.I))
    if not Heading_Loc.count():
        return False
    Cancel_Loc = Browser_Page.get_by_role("button", name=re.compile(r"^Cancel$", re.I))
    if not Cancel_Loc.count():
        return False
    Cancel_Loc.first.click()
    Browser_Page.wait_for_timeout(2000)
    return True


def Challenge_Kind(Browser_Page) -> str:
    Captcha_Loc = Browser_Page.locator(
        'iframe[src*="recaptcha"], iframe[title*="captcha" i], iframe[src*="hcaptcha"], iframe[src*="captcha"]'
    )
    if Captcha_Loc.count():
        return "captcha"
    Url_Text = (Browser_Page.url or "").lower()
    if any(Token in Url_Text for Token in ("/challenge", "/checkpoint", "two_factor", "two_step")):
        return "verify"
    Body_Text = ""
    try:
        Body_Text = Browser_Page.locator("body").inner_text(timeout=5_000)
    except Exception:
        Body_Text = ""
    if re.search(r"incorrect password|wrong password|couldn't find your account|couldn't log you in", Body_Text, re.I):
        return "failed"
    return ""


def Page_Open(Browser_Page, Platform_Name: str) -> None:
    Browser_Page.goto(Home_Url[Platform_Name], wait_until="domcontentloaded", timeout=60_000)
    Browser_Page.wait_for_timeout(2500)
    Banner_Dismiss(Browser_Page)


def Tiktok_Login_Submit(Browser_Page, Email_Text: str, Password_Text: str) -> None:
    Chooser_Loc = Browser_Page.get_by_text(re.compile(r"Use phone|email|username", re.I))
    if Chooser_Loc.count():
        Chooser_Loc.first.click()
        Browser_Page.wait_for_timeout(800)
    Email_Choice = Browser_Page.get_by_text(re.compile(r"email or username", re.I))
    if Email_Choice.count():
        Email_Choice.first.click()
        Browser_Page.wait_for_timeout(800)
    Field_Fill(Browser_Page, Browser_Page.locator('input[name="username"]'), Email_Text, "username")
    Field_Fill(Browser_Page, Browser_Page.locator('input[type="password"]'), Password_Text, "password")
    Browser_Page.locator('button[type="submit"]').first.click()


def Youtube_Chooser_Click(Browser_Page, Email_Text: str) -> None:
    Chooser_Loc = Browser_Page.get_by_text(re.compile(r"Choose an account|Use another account", re.I))
    if not Chooser_Loc.count():
        return
    Match_Loc = Browser_Page.get_by_text(re.compile(re.escape(Email_Text), re.I))
    if Match_Loc.count():
        Match_Loc.first.click()
        Browser_Page.wait_for_timeout(2000)
        return
    Browser_Page.get_by_text(re.compile(r"Use another account", re.I)).first.click()
    Browser_Page.wait_for_timeout(2000)


def Youtube_Login_Submit(Browser_Page, Email_Text: str, Password_Text: str) -> None:
    if Recovery_Dismiss(Browser_Page):
        return
    if "accounts.google.com" not in (Browser_Page.url or ""):
        Browser_Page.goto("https://accounts.google.com/ServiceLogin", wait_until="domcontentloaded", timeout=60_000)
        Browser_Page.wait_for_timeout(1500)
    Youtube_Chooser_Click(Browser_Page, Email_Text)
    if Recovery_Dismiss(Browser_Page):
        return
    Email_Loc = Browser_Page.locator("#identifierId")
    if Email_Loc.count() and Email_Loc.first.is_visible():
        Field_Fill(Browser_Page, Email_Loc, Email_Text, "email")
        Browser_Page.locator("#identifierNext").first.click()
        Browser_Page.wait_for_timeout(2000)
    if Recovery_Dismiss(Browser_Page):
        return
    Pass_Loc = Browser_Page.locator('input[name="Passwd"]')
    if not Pass_Loc.count():
        return
    Pass_Loc.first.wait_for(state="visible", timeout=20_000)
    Field_Fill(Browser_Page, Pass_Loc, Password_Text, "password")
    Browser_Page.locator("#passwordNext").first.click()


def Instagram_Login_Submit(Browser_Page, Email_Text: str, Password_Text: str) -> None:
    User_Loc = Browser_Page.locator('input[name="email"], input[name="username"]')
    Pass_Loc = Browser_Page.locator('input[name="pass"], input[name="password"]')
    if not User_Loc.count():
        Browser_Page.goto("https://www.instagram.com/accounts/login/", wait_until="domcontentloaded", timeout=60_000)
        Browser_Page.wait_for_timeout(1500)
        Banner_Dismiss(Browser_Page)
        User_Loc = Browser_Page.locator('input[name="email"], input[name="username"]')
        Pass_Loc = Browser_Page.locator('input[name="pass"], input[name="password"]')
    Field_Fill(Browser_Page, User_Loc, Email_Text, "username")
    Field_Fill(Browser_Page, Pass_Loc, Password_Text, "password")
    Login_Button = Browser_Page.get_by_role("button", name=re.compile(r"^Log in$", re.I))
    if Login_Button.count():
        Login_Button.first.click()
        return
    Browser_Page.locator('button[type="submit"]').first.click()


def Facebook_Login_Submit(Browser_Page, Email_Text: str, Password_Text: str) -> None:
    if "/login" not in (Browser_Page.url or "") and not Browser_Page.locator('input[name="email"], #email').count():
        Browser_Page.goto("https://www.facebook.com/login", wait_until="domcontentloaded", timeout=60_000)
        Browser_Page.wait_for_timeout(1500)
        Banner_Dismiss(Browser_Page)
    Email_Loc = Browser_Page.locator("#email")
    if not Email_Loc.count():
        Email_Loc = Browser_Page.locator('input[name="email"]')
    Pass_Loc = Browser_Page.locator("#pass")
    if not Pass_Loc.count():
        Pass_Loc = Browser_Page.locator('input[name="pass"], input[type="password"]')
    Field_Fill(Browser_Page, Email_Loc, Email_Text, "email")
    Field_Fill(Browser_Page, Pass_Loc, Password_Text, "password")
    Login_Button = Browser_Page.get_by_role("button", name=re.compile(r"^Log in$", re.I))
    if not Login_Button.count():
        Login_Button = Browser_Page.locator('div[role="button"]:has-text("Log in"), button[name="login"]')
    Login_Button.first.click()


Login_Submit = {
    "tiktok": Tiktok_Login_Submit,
    "youtube": Youtube_Login_Submit,
    "instagram": Instagram_Login_Submit,
    "facebook": Facebook_Login_Submit,
}


def Result_Wait(Browser_Page, Browser_Context, Platform_Name: str) -> str:
    Deadline_Kind = ""
    for _Step in range(12):
        Browser_Page.wait_for_timeout(2500)
        Recovery_Dismiss(Browser_Page)
        Not_Now_Click(Browser_Page)
        if Signed_In(Platform_Name, Browser_Page, Browser_Context):
            return "in"
        Kind_Text = Challenge_Kind(Browser_Page)
        if Kind_Text == "captcha":
            return "captcha"
        if Kind_Text == "failed":
            return "failed"
        if Kind_Text == "verify":
            Deadline_Kind = "verify"
            break
    if Deadline_Kind != "verify":
        return "failed" if not Signed_In(Platform_Name, Browser_Page, Browser_Context) else "in"
    for _Step in range(36):
        Browser_Page.wait_for_timeout(5000)
        Recovery_Dismiss(Browser_Page)
        if Signed_In(Platform_Name, Browser_Page, Browser_Context):
            Not_Now_Click(Browser_Page)
            return "in"
        if Challenge_Kind(Browser_Page) == "captcha":
            return "captcha"
    return "verify"


def Login_Fill(Browser_Page, Browser_Context, Platform_Name: str, Email_Text: str, Password_Text: str) -> str:
    Log_Print(Platform_Name, f"Signed out. Signing in as {Accounts.Email_Mask(Email_Text)}")
    try:
        Login_Submit[Platform_Name](Browser_Page, Email_Text, Password_Text)
    except Exception as Error_Caught:
        Log_Print(Platform_Name, f"Login form failed: {Error_Caught}")
        Shot_Save(Browser_Page, Platform_Name)
        return "failed"
    Result_Text = Result_Wait(Browser_Page, Browser_Context, Platform_Name)
    if Result_Text != "in":
        Shot_Save(Browser_Page, Platform_Name)
        if Password_Rejected(Browser_Page):
            Block_Set(Platform_Name)
    return Result_Text


def Context_Open(Platform_Name: str, Profile_Name: str):
    from playwright.sync_api import sync_playwright

    Playwright_Manager = sync_playwright().start()
    try:
        Browser_Context = Tiktok_Mod.Context_Launch(
            Playwright_Manager, Profile_Dir_Get(Platform_Name, Profile_Name)
        )
    except Exception:
        Playwright_Manager.stop()
        raise
    Browser_Page = Browser_Context.pages[0] if Browser_Context.pages else Browser_Context.new_page()
    return Playwright_Manager, Browser_Context, Browser_Page


def Context_Close(Playwright_Manager, Browser_Context) -> None:
    try:
        Browser_Context.close()
    except Exception:
        pass
    try:
        Playwright_Manager.stop()
    except Exception:
        pass


def Status_One(Platform_Name: str, Profile_Name: str) -> bool:
    Playwright_Manager, Browser_Context, Browser_Page = Context_Open(Platform_Name, Profile_Name)
    try:
        Page_Open(Browser_Page, Platform_Name)
        Signed = Signed_In(Platform_Name, Browser_Page, Browser_Context)
        Log_Print(Platform_Name, "signed in" if Signed else "signed out")
        if not Signed:
            Shot_Save(Browser_Page, Platform_Name)
        return Signed
    finally:
        Context_Close(Playwright_Manager, Browser_Context)


def Block_Load() -> dict:
    if not Block_Path.is_file():
        return {}
    try:
        Payload = json.loads(Block_Path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    if isinstance(Payload, dict):
        return Payload
    return {}


def Block_Has(Platform_Name: str) -> bool:
    return bool(Block_Load().get(Platform_Name))


def Block_Set(Platform_Name: str) -> None:
    Payload = Block_Load()
    Payload[Platform_Name] = "password_rejected"
    Block_Path.parent.mkdir(parents=True, exist_ok=True)
    Block_Path.write_text(json.dumps(Payload, indent=2), encoding="utf-8")


def Block_Clear(Platform_Name: str) -> None:
    Payload = Block_Load()
    Payload.pop(Platform_Name, None)
    Block_Path.write_text(json.dumps(Payload, indent=2), encoding="utf-8")


Facebook_Profile_Name = "No Unused Time"


def Popup_Dismiss(Browser_Page) -> None:
    Button_Loc = Browser_Page.get_by_role("button", name=re.compile(r"^Not Now$", re.I))
    if not Button_Loc.count():
        return
    try:
        Button_Loc.first.click(timeout=3000)
        Browser_Page.wait_for_timeout(400)
    except Exception:
        return


def Facebook_Profile_On(Browser_Page) -> bool:
    try:
        Body_Text = Browser_Page.locator("body").inner_text(timeout=8_000)
    except Exception:
        return False
    return f"what's on your mind, {Facebook_Profile_Name.lower()}" in Body_Text.lower()


def Facebook_Profile_Switch(Browser_Page) -> None:
    Popup_Dismiss(Browser_Page)
    if Facebook_Profile_On(Browser_Page):
        Log_Print("facebook", f"profile is {Facebook_Profile_Name}")
        return
    Browser_Page.locator('[aria-label="Your profile"]').first.click(timeout=8_000)
    Browser_Page.wait_for_timeout(800)
    Dialog_Loc = Browser_Page.get_by_role("dialog", name="Your profile")
    Choice_Loc = Dialog_Loc.get_by_text(Facebook_Profile_Name, exact=False)
    if not Choice_Loc.count():
        Log_Print("facebook", f"{Facebook_Profile_Name} was not in the profile menu")
        return
    Choice_Loc.first.click()
    Browser_Page.wait_for_timeout(2500)
    Popup_Dismiss(Browser_Page)
    if Facebook_Profile_On(Browser_Page):
        Log_Print("facebook", f"switched to {Facebook_Profile_Name}")
        return
    Log_Print("facebook", "profile switch did not stick")


def Facebook_Profile_Apply(Browser_Page, Platform_Name: str) -> None:
    if Platform_Name != "facebook":
        return
    Facebook_Profile_Switch(Browser_Page)


def Password_Rejected(Browser_Page) -> bool:
    try:
        Body_Text = Browser_Page.locator("body").inner_text(timeout=5_000)
    except Exception:
        return False
    return bool(re.search(r"password you entered is incorrect|incorrect password|wrong password", Body_Text, re.I))


def Login_One(Platform_Name: str, Profile_Name: str, Force_Login: bool = False) -> str:
    if Force_Login:
        Block_Clear(Platform_Name)
    Account_Row = Accounts.Account_For_Profile(Profile_Name)
    Email_Text, Password_Text = Accounts.Login_Pair_Get(Account_Row, Platform_Name)
    Playwright_Manager, Browser_Context, Browser_Page = Context_Open(Platform_Name, Profile_Name)
    try:
        Page_Open(Browser_Page, Platform_Name)
        if Signed_In(Platform_Name, Browser_Page, Browser_Context):
            Facebook_Profile_Apply(Browser_Page, Platform_Name)
            Log_Print(Platform_Name, "signed in")
            return "in"
        if Block_Has(Platform_Name) and not Force_Login:
            Log_Print(Platform_Name, "saved password was rejected. Not trying again.")
            return "failed"
        Result_Text = Login_Fill(Browser_Page, Browser_Context, Platform_Name, Email_Text, Password_Text)
        if Result_Text == "in":
            Block_Clear(Platform_Name)
            Facebook_Profile_Apply(Browser_Page, Platform_Name)
            Log_Print(Platform_Name, "signed in")
            return "in"
        if Password_Rejected(Browser_Page):
            Block_Set(Platform_Name)
            Log_Print(Platform_Name, "saved password was rejected. Not trying again.")
            return "failed"
        Log_Print(Platform_Name, f"still signed out ({Result_Text})")
        return Result_Text
    finally:
        Context_Close(Playwright_Manager, Browser_Context)


def Ensure_On_Page(Browser_Page, Browser_Context, Platform_Name: str, Profile_Name: str) -> str:
    Page_Open(Browser_Page, Platform_Name)
    if Signed_In(Platform_Name, Browser_Page, Browser_Context):
        Facebook_Profile_Apply(Browser_Page, Platform_Name)
        Log_Print(Platform_Name, "signed in")
        return "in"
    if Block_Has(Platform_Name):
        Log_Print(Platform_Name, "saved password was rejected. Not trying again.")
        return "failed"
    Account_Row = Accounts.Account_For_Profile(Profile_Name)
    Email_Text, Password_Text = Accounts.Login_Pair_Get(Account_Row, Platform_Name)
    Result_Text = Login_Fill(Browser_Page, Browser_Context, Platform_Name, Email_Text, Password_Text)
    if Result_Text == "in":
        Facebook_Profile_Apply(Browser_Page, Platform_Name)
    return Result_Text
