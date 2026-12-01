#!/usr/bin/env python3
"""
TikTok stats: pull every post's numbers from TikTok Studio, then learn what winners do differently.

  python scripts/tiktok_stats.py scrape     # Studio -> data/tiktok_stats/<date>.json + latest.json (~2 min, gentle on purpose)
  python scripts/tiktok_stats.py report     # latest.json -> data/tiktok_stats/report.md (winners vs losers)
  python scripts/tiktok_stats.py            # both
  python scripts/tiktok_stats.py install-task   # run both daily at 10:00 (log: data/logs/tiktok-stats.log)

Scrape uses the signed-in Chrome profile data/publishing/tiktok_browser_profiles/main and reads the
same JSON TikTok Studio loads (content list + each video's analytics page, several tabs at once).
Per post: views, likes, comments, shares, saves, new followers, avg watch, finish rate, retention curve,
traffic sources, search terms. Report joins posts to their mix plan (downloads/mixes/*/*.plan.json)
by length, ranks by Score, and compares the top third vs bottom third on every feature.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import statistics
import sys
import time
import urllib.parse
from pathlib import Path

Project_Root = Path(__file__).resolve().parent.parent
Profile_Path = Project_Root / "data" / "publishing" / "tiktok_browser_profiles" / "main"
Stats_Root = Project_Root / "data" / "tiktok_stats"
Latest_Path = Stats_Root / "latest.json"
Report_Path = Stats_Root / "report.md"
Mix_Root = Project_Root / "downloads" / "mixes"
Content_Url = "https://www.tiktok.com/tiktokstudio/content"
Analytics_Url = "https://www.tiktok.com/tiktokstudio/analytics/{}"
# Keep this low: too many Studio loads in a short time gets an Akamai "Access Denied" block for a while.
Tab_Count = 2
Tab_Stagger_Ms = 2500
Batch_Pause_Ms = 3000
Block_Text = "Access Denied"
Page_Timeout_Sec = 30
# Posts younger than this are listed but kept out of winners/losers (numbers still moving).
Mature_Hours = 48
Hashtag_Re = re.compile(r"#(\w+)")
Task_Name = "AiVideo-TikTok-Stats"
Task_Time = "10:00"
Log_Path = Project_Root / "data" / "logs" / "tiktok-stats.log"


def Page_Blocked(Page_Obj) -> bool:
    try:
        return Block_Text in (Page_Obj.title() or "") or Block_Text in Page_Obj.inner_text("body", timeout=3000)[:300]
    except Exception:
        return False


def Log_Print(Message_Text: str) -> None:
    print(f"[tiktok-stats] {Message_Text}", flush=True)


def Num_Get(Value) -> float:
    try:
        return float(Value)
    except (TypeError, ValueError):
        return 0.0


def Insight_Value(Body: dict, Key_Name: str):
    """Insight fields come as {value: {value: X}} or {value: X}; return X."""
    Field = Body.get(Key_Name) or {}
    Value = Field.get("value") if isinstance(Field, dict) else Field
    if isinstance(Value, dict) and "value" in Value:
        Value = Value["value"]
    return Value


# ---------- scrape ----------


def Request_Kinds(Url_Text: str) -> tuple[str, set[str]]:
    Query = urllib.parse.parse_qs(urllib.parse.urlparse(Url_Text).query)
    try:
        Request_List = json.loads(Query.get("type_requests", ["[]"])[0])
    except json.JSONDecodeError:
        return "", set()
    Aweme_ID = next((str(r["aweme_id"]) for r in Request_List if r.get("aweme_id")), "")
    return Aweme_ID, {str(r.get("insigh_type")) for r in Request_List}


def Post_Detail_Parse(Body: dict) -> dict:
    Retention_List = (Insight_Value(Body, "video_retention_rate_realtime") or {}).get("list") or []
    Traffic_List = Insight_Value(Body, "video_traffic_source_percent_realtime") or []
    Search_List = (Body.get("item_search_terms") or {}).get("value") or []
    return {
        "Avg_Watch_Sec": Num_Get(Insight_Value(Body, "video_per_duration_realtime")),
        "Finish_Rate": Num_Get(Insight_Value(Body, "video_finish_rate_realtime")),
        "Total_Play_Sec": Num_Get(Insight_Value(Body, "video_total_duration_realtime")),
        "New_Followers": int(Num_Get(Insight_Value(Body, "video_new_followers"))),
        "Retention": [[int(Num_Get(r["timestamp"])) / 1000, Num_Get(r["value"])] for r in Retention_List],
        "Traffic": {t["key"]: Num_Get(t["value"]) for t in Traffic_List if isinstance(t, dict)},
        "Search_Terms": [s["key"] for s in Search_List if isinstance(s, dict)],
    }


def Post_Base_Parse(Item: dict) -> dict:
    Desc_Text = Item.get("desc") or ""
    Post_Time = int(Num_Get(Item.get("post_time") or Item.get("create_time")))
    return {
        "Post_ID": str(Item["item_id"]),
        "Desc_Text": Desc_Text,
        "Post_Time": Post_Time,
        "Post_Local": dt.datetime.fromtimestamp(Post_Time).strftime("%Y-%m-%d %H:%M"),
        "Duration_Sec": Num_Get(Item.get("duration")) / 1000,
        "Views": int(Num_Get(Item.get("play_count"))),
        "Likes": int(Num_Get(Item.get("like_count"))),
        "Comments": int(Num_Get(Item.get("comment_count"))),
        "Shares": int(Num_Get(Item.get("share_count"))),
        "Saves": int(Num_Get(Item.get("favorite_count"))),
        "Visibility": Item.get("visibility"),
        "Url": f"https://www.tiktok.com/@nounusedtime/video/{Item['item_id']}",
    }


def Stats_Scrape(Tab_Total: int) -> dict:
    from playwright.sync_api import sync_playwright

    Item_Map: dict[str, dict] = {}
    Detail_Map: dict[str, dict] = {}

    def On_Response(Response_Obj) -> None:
        # An exception inside a sync Playwright handler kills the browser, so nothing may escape.
        try:
            Response_Handle(Response_Obj)
        except Exception as Error_Caught:
            Log_Print(f"skipped a response: {type(Error_Caught).__name__}: {Error_Caught}")

    def Response_Handle(Response_Obj) -> None:
        Url_Text = Response_Obj.url
        if "/creator/manage/item_list/" not in Url_Text and "/aweme/v2/data/insight/" not in Url_Text:
            return
        try:
            Body = Response_Obj.json()
        except Exception:
            return
        if "/item_list/" in Url_Text:
            for Item in Body.get("item_list") or []:
                Item_Map[str(Item["item_id"])] = Item
            return
        Aweme_ID, Kinds = Request_Kinds(Url_Text)
        if Aweme_ID and "video_retention_rate_realtime" in Kinds:
            Detail_Map[Aweme_ID] = Post_Detail_Parse(Body)

    with sync_playwright() as Playwright_Manager:
        Context_Obj = Playwright_Manager.chromium.launch_persistent_context(
            str(Profile_Path), channel="chrome", headless=False, args=["--mute-audio"], viewport={"width": 1300, "height": 900}
        )
        Context_Obj.on("response", On_Response)
        Page_List = list(Context_Obj.pages) or [Context_Obj.new_page()]
        Page_List[0].goto(Content_Url, wait_until="domcontentloaded", timeout=60_000)
        Page_List[0].wait_for_timeout(2500)
        if Page_Blocked(Page_List[0]):
            Context_Obj.close()
            raise SystemExit("TikTok returned Access Denied (rate limit). Wait 30-60 min, then run scrape again.")
        if "/login" in Page_List[0].url:
            raise SystemExit("TikTok profile is signed out. Run: python scripts/social_upload.py login tiktok")
        Last_Count, Stable_Rounds = -1, 0
        for _ in range(40):  # scroll until the list stops growing
            Page_List[0].mouse.wheel(0, 5000)
            Page_List[0].wait_for_timeout(1200)
            Stable_Rounds = Stable_Rounds + 1 if len(Item_Map) == Last_Count else 0
            Last_Count = len(Item_Map)
            if Stable_Rounds >= 3 and Last_Count:
                break
        Now_Sec = time.time()
        Live_IDs = [i for i, Item in Item_Map.items() if Num_Get(Item.get("post_time") or Item.get("create_time")) < Now_Sec]
        Log_Print(f"{len(Item_Map)} posts, {len(Live_IDs)} live; reading analytics in {Tab_Total} tabs")
        # A blank tab that never navigates pumps events while worker tabs load (TikTok may close a worker tab).
        Waiter_Page = Context_Obj.new_page()
        for Start_Index in range(0, len(Live_IDs), Tab_Total):
            Batch_IDs = Live_IDs[Start_Index : Start_Index + Tab_Total]
            Page_List = [p for p in Page_List if not p.is_closed()]
            while len(Page_List) < len(Batch_IDs):
                Page_List.append(Context_Obj.new_page())
            for Page_Obj, Post_ID in zip(Page_List, Batch_IDs):
                try:
                    Page_Obj.goto(Analytics_Url.format(Post_ID), wait_until="commit", timeout=60_000)
                    Waiter_Page.wait_for_timeout(Tab_Stagger_Ms)
                except Exception as Error_Caught:
                    Log_Print(f"{Post_ID} tab failed: {str(Error_Caught).splitlines()[0]}")
            Deadline = time.time() + Page_Timeout_Sec
            while time.time() < Deadline and not all(i in Detail_Map for i in Batch_IDs):
                Waiter_Page.wait_for_timeout(400)
            Missed = [i for i in Batch_IDs if i not in Detail_Map]
            if Missed and any(Page_Blocked(p) for p in Page_List if not p.is_closed()):
                Log_Print("TikTok returned Access Denied; stopping early and saving what was read")
                break
            Waiter_Page.wait_for_timeout(Batch_Pause_Ms)
            if Missed:
                Log_Print(f"no analytics yet for {', '.join(Missed)}")
        Context_Obj.close()

    Post_List = []
    for Post_ID, Item in Item_Map.items():
        Post_Value = Post_Base_Parse(Item)
        Post_Value.update(Detail_Map.get(Post_ID, {}))
        Post_List.append(Post_Value)
    Post_List.sort(key=lambda p: p["Post_Time"], reverse=True)
    return {"Scraped_At": dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "Posts": Post_List}


def Command_Scrape(Args: argparse.Namespace) -> int:
    Snapshot = Stats_Scrape(Args.tabs)
    if not Snapshot["Posts"]:
        raise SystemExit("Read 0 posts; latest.json left unchanged.")
    Stats_Root.mkdir(parents=True, exist_ok=True)
    Text_Value = json.dumps(Snapshot, indent=2, ensure_ascii=False)
    (Stats_Root / f"{dt.date.today().isoformat()}.json").write_text(Text_Value, encoding="utf-8")
    Latest_Path.write_text(Text_Value, encoding="utf-8")
    Log_Print(f"saved {len(Snapshot['Posts'])} posts -> {Latest_Path.relative_to(Project_Root)}")
    return 0


# ---------- features ----------


def Plan_All() -> list[dict]:
    Plan_List = []
    for Plan_Path in Mix_Root.glob("*/*.plan.json"):
        try:
            Plan_Data = json.loads(Plan_Path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        Plan_Data["Plan_Name"] = f"{Plan_Path.parent.name}/{Plan_Path.stem.replace('.plan', '')}"
        Plan_List.append(Plan_Data)
    return Plan_List


def Plan_Match(Post_Value: dict, Plan_List: list[dict]) -> dict | None:
    """Mix length = audio length, so match by duration (±0.15s); ties go to the plan rendered closest before posting."""
    Post_Day = Post_Value["Post_Local"][:10]
    Close_List = [p for p in Plan_List if abs(p.get("Audio_Sec", 0) - Post_Value["Duration_Sec"]) <= 0.15]
    Close_List = [p for p in Close_List if p["Plan_Name"][:10] <= Post_Day] or Close_List
    return max(Close_List, key=lambda p: p["Plan_Name"], default=None)


def Retention_At(Retention: list, Second_Value: float) -> float | None:
    if not Retention:
        return None
    return min(Retention, key=lambda r: abs(r[0] - Second_Value))[1]


def Feature_Build(Post_Value: dict, Plan_List: list[dict]) -> dict:
    Views = max(Post_Value["Views"], 1)
    Retention = Post_Value.get("Retention") or []
    # Some items report duration 0; the retention curve's last point is the length then.
    Duration_Sec = Post_Value["Duration_Sec"] or (Retention[-1][0] if Retention else 0)
    if Duration_Sec < 1:
        Duration_Sec = None
    Traffic = Post_Value.get("Traffic") or {}
    Desc_Text = Post_Value["Desc_Text"]
    Caption_Text = Hashtag_Re.sub("", Desc_Text).strip()
    Post_Local = dt.datetime.strptime(Post_Value["Post_Local"], "%Y-%m-%d %H:%M")
    Plan_Value = Plan_Match(Post_Value, Plan_List)
    Feature_Map = {
        "Views": Post_Value["Views"],
        "Like_Rate": Post_Value["Likes"] / Views,
        "Share_Rate": Post_Value["Shares"] / Views,
        "Save_Rate": Post_Value["Saves"] / Views,
        "Comment_Rate": Post_Value["Comments"] / Views,
        "Follow_Rate": Post_Value.get("New_Followers", 0) / Views,
        "Avg_Watch_Sec": Post_Value.get("Avg_Watch_Sec"),
        "Watch_Pct": (Post_Value["Avg_Watch_Sec"] / Duration_Sec) if Post_Value.get("Avg_Watch_Sec") and Duration_Sec else None,
        "Finish_Rate": Post_Value.get("Finish_Rate"),
        "Hold_1s": Retention_At(Retention, 1),
        "Hold_3s": Retention_At(Retention, 3),
        "Hold_Half": Retention_At(Retention, Duration_Sec / 2) if Duration_Sec else None,
        "For_You_Pct": Traffic.get("For You"),
        "Search_Pct": Traffic.get("Search"),
        "Duration_Sec": Duration_Sec,
        "Post_Hour": Post_Local.hour,
        "Post_Weekday": Post_Local.strftime("%a"),
        "Caption_Words": len(Caption_Text.split()),
        "Caption_Question": "?" in Caption_Text,
        "Caption_Number": bool(re.search(r"\d", Caption_Text)),
        "Caption_Caps": Caption_Text[:20].isupper() if Caption_Text else False,
        "Hashtag_Count": len(Hashtag_Re.findall(Desc_Text)),
        "Hashtags": [h.lower() for h in Hashtag_Re.findall(Desc_Text)],
        "Plan_Name": Plan_Value["Plan_Name"] if Plan_Value else None,
        "Audio_Name": Path(Plan_Value["Audio_Path"]).stem if Plan_Value else None,
        "Hook_Only": bool(Plan_Value.get("Hook_Text")) if Plan_Value else None,
        "Clip_Count": len(Plan_Value.get("Segments") or []) if Plan_Value else None,
        "Cut_Sec": (Duration_Sec / len(Plan_Value["Segments"])) if Duration_Sec and Plan_Value and Plan_Value.get("Segments") else None,
    }
    return Feature_Map


def Score_Get(Feature_Map: dict) -> float:
    """Reach first, then quality. Quality = how well it holds + how hard people react."""
    Quality = (
        (Feature_Map["Hold_3s"] or 0) * 1.0
        + (Feature_Map["Watch_Pct"] or 0) * 1.0
        + Feature_Map["Like_Rate"] * 4
        + (Feature_Map["Share_Rate"] + Feature_Map["Save_Rate"]) * 10
        + Feature_Map["Follow_Rate"] * 30
    )
    import math

    return round(math.log10(Feature_Map["Views"] + 10) * (1 + Quality), 3)


# ---------- report ----------


Number_Features = [
    ("Views", "views", "{:.0f}"),
    ("Hold_1s", "still watching at 1s", "{:.0%}"),
    ("Hold_3s", "still watching at 3s", "{:.0%}"),
    ("Hold_Half", "still watching at half", "{:.0%}"),
    ("Watch_Pct", "avg % watched", "{:.0%}"),
    ("Finish_Rate", "finish rate", "{:.1%}"),
    ("Like_Rate", "likes / view", "{:.1%}"),
    ("Share_Rate", "shares / view", "{:.2%}"),
    ("Save_Rate", "saves / view", "{:.2%}"),
    ("Follow_Rate", "follows / view", "{:.2%}"),
    ("For_You_Pct", "traffic from For You", "{:.0%}"),
    ("Search_Pct", "traffic from Search", "{:.0%}"),
    ("Duration_Sec", "length (s)", "{:.1f}"),
    ("Cut_Sec", "seconds per cut", "{:.2f}"),
    ("Caption_Words", "caption words", "{:.1f}"),
    ("Hashtag_Count", "hashtags", "{:.1f}"),
    ("Post_Hour", "post hour", "{:.1f}"),
]
Flag_Features = [
    ("Caption_Question", "caption asks a question"),
    ("Caption_Number", "caption has a number"),
    ("Caption_Caps", "caption in ALL CAPS"),
    ("Hook_Only", "music + hook line (no speech)"),
]


def Mean_Get(Value_List: list) -> float | None:
    Clean = [float(v) for v in Value_List if v is not None]
    return statistics.mean(Clean) if Clean else None


def Fmt(Format_Text: str, Value) -> str:
    return "–" if Value is None else Format_Text.format(Value)


def Lesson_List(Top_Rows: list[dict], Bottom_Rows: list[dict]) -> list[str]:
    Lessons = []
    Lesson_Rules = [
        ("Hold_3s", "Winners keep {top} of viewers at 3s vs {bottom}. The first 3 seconds decide it: open on the strongest line and the strongest shot.", "{:.0%}", 0.05),
        ("Watch_Pct", "Winners get {top} of the video watched vs {bottom}.", "{:.0%}", 0.05),
        ("Duration_Sec", "Winners average {top}s long vs {bottom}s.", "{:.0f}", 4),
        ("Cut_Sec", "Winners cut every {top}s vs {bottom}s.", "{:.1f}", 0.3),
        ("Caption_Words", "Winner captions run {top} words vs {bottom}.", "{:.0f}", 3),
        ("Hashtag_Count", "Winners use {top} hashtags vs {bottom}.", "{:.0f}", 1.5),
        ("Search_Pct", "{top} of winner traffic comes from Search vs {bottom}. Searchable names and topics in captions pay off.", "{:.0%}", 0.1),
        ("Follow_Rate", "Winners convert {top} of viewers to followers vs {bottom}.", "{:.2%}", 0.002),
    ]
    for Key_Name, Text_Value, Format_Text, Min_Gap in Lesson_Rules:
        Top_Mean = Mean_Get([r[Key_Name] for r in Top_Rows])
        Bottom_Mean = Mean_Get([r[Key_Name] for r in Bottom_Rows])
        if Top_Mean is None or Bottom_Mean is None or abs(Top_Mean - Bottom_Mean) < Min_Gap:
            continue
        Lessons.append(Text_Value.format(top=Format_Text.format(Top_Mean), bottom=Format_Text.format(Bottom_Mean)))
    for Key_Name, Label_Text in Flag_Features:
        Top_Share = Mean_Get([r[Key_Name] for r in Top_Rows])
        Bottom_Share = Mean_Get([r[Key_Name] for r in Bottom_Rows])
        if Top_Share is not None and Bottom_Share is not None and abs(Top_Share - Bottom_Share) >= 0.25:
            Lessons.append(f"{Top_Share:.0%} of winners vs {Bottom_Share:.0%} of losers: {Label_Text}.")
    return Lessons


def Group_Count(Rows: list[dict], Key_Name: str) -> dict:
    Count_Map: dict = {}
    for Row in Rows:
        Values = Row[Key_Name] if isinstance(Row[Key_Name], list) else [Row[Key_Name]]
        for Value in Values:
            Count_Map.setdefault(Value, []).append(Row)
    return Count_Map


def Report_Build(Snapshot: dict) -> str:
    Plan_List = Plan_All()
    Now_Sec = time.time()
    Rows = []
    for Post_Value in Snapshot["Posts"]:
        if Post_Value["Post_Time"] > Now_Sec:
            continue
        Row = Feature_Build(Post_Value, Plan_List)
        Row.update(Post=Post_Value, Score=Score_Get(Row), Mature=(Now_Sec - Post_Value["Post_Time"]) / 3600 >= Mature_Hours)
        Rows.append(Row)
    Rows.sort(key=lambda r: r["Score"], reverse=True)
    Mature_Rows = [r for r in Rows if r["Mature"]]
    Third = max(1, len(Mature_Rows) // 3)
    Top_Rows, Bottom_Rows = Mature_Rows[:Third], Mature_Rows[-Third:]
    Median_Views = statistics.median([r["Views"] for r in Mature_Rows]) if Mature_Rows else 0

    Lines = [
        f"# TikTok report: {Snapshot['Scraped_At']}",
        "",
        f"{len(Rows)} live posts, {len(Mature_Rows)} older than {Mature_Hours}h used for winners/losers. "
        f"Median views {Median_Views:.0f}. Score = log(views) × (1 + hold@3s + watch% + 4×like rate + 10×(share+save rate) + 30×follow rate).",
        "",
        "## What winners do differently",
        "",
    ]
    Lines += [f"- {l}" for l in Lesson_List(Top_Rows, Bottom_Rows)] or ["- Not enough mature posts yet."]
    Lines += ["", f"## Top {Third} vs bottom {Third}", "", "| Metric | Winners | Losers | All |", "| --- | --- | --- | --- |"]
    for Key_Name, Label_Text, Format_Text in Number_Features:
        Lines.append(
            f"| {Label_Text} | {Fmt(Format_Text, Mean_Get([r[Key_Name] for r in Top_Rows]))} | "
            f"{Fmt(Format_Text, Mean_Get([r[Key_Name] for r in Bottom_Rows]))} | {Fmt(Format_Text, Mean_Get([r[Key_Name] for r in Mature_Rows]))} |"
        )
    for Key_Name, Label_Text in Flag_Features:
        Lines.append(
            f"| {Label_Text} | {Fmt('{:.0%}', Mean_Get([r[Key_Name] for r in Top_Rows]))} | "
            f"{Fmt('{:.0%}', Mean_Get([r[Key_Name] for r in Bottom_Rows]))} | {Fmt('{:.0%}', Mean_Get([r[Key_Name] for r in Mature_Rows]))} |"
        )

    Lines += ["", "## Hashtags (used on 2+ mature posts)", "", "| Hashtag | Posts | Avg views | Avg score |", "| --- | --- | --- | --- |"]
    Tag_Map = Group_Count(Mature_Rows, "Hashtags")
    Tag_Rows = [(t, rs) for t, rs in Tag_Map.items() if len(rs) >= 2]
    for Tag_Name, Tag_Rows_List in sorted(Tag_Rows, key=lambda x: -Mean_Get([r["Score"] for r in x[1]]))[:20]:
        Lines.append(f"| #{Tag_Name} | {len(Tag_Rows_List)} | {Mean_Get([r['Views'] for r in Tag_Rows_List]):.0f} | {Mean_Get([r['Score'] for r in Tag_Rows_List]):.2f} |")

    Lines += ["", "## Post time", "", "| Hour | Posts | Avg views | Avg score |", "| --- | --- | --- | --- |"]
    for Hour_Value, Hour_Rows in sorted(Group_Count(Mature_Rows, "Post_Hour").items()):
        Lines.append(f"| {Hour_Value:02d}:00 | {len(Hour_Rows)} | {Mean_Get([r['Views'] for r in Hour_Rows]):.0f} | {Mean_Get([r['Score'] for r in Hour_Rows]):.2f} |")

    Lines += [
        "",
        "## All posts by score",
        "",
        "| # | Score | Views | Hold 3s | Watch % | Likes | Shares | Saves | Follows | Len | Posted | Mix | Caption |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for Rank_Index, Row in enumerate(Rows, 1):
        Post_Value = Row["Post"]
        Caption_Short = Hashtag_Re.sub("", Post_Value["Desc_Text"]).strip().replace("|", "/")[:60]
        Lines.append(
            f"| {Rank_Index}{'' if Row['Mature'] else '*'} | {Row['Score']:.2f} | {Post_Value['Views']} | {Fmt('{:.0%}', Row['Hold_3s'])} | "
            f"{Fmt('{:.0%}', Row['Watch_Pct'])} | {Post_Value['Likes']} | {Post_Value['Shares']} | {Post_Value['Saves']} | "
            f"{Post_Value.get('New_Followers', '–')} | {Fmt('{:.0f}s', Row['Duration_Sec'])} | {Post_Value['Post_Local']} | "
            f"{Row['Plan_Name'] or '–'} | [{Caption_Short}]({Post_Value['Url']}) |"
        )
    Lines += ["", f"\\* younger than {Mature_Hours}h, not used for winners/losers.", ""]
    Search_Rows = [r for r in Mature_Rows if r["Post"].get("Search_Terms")][:5]
    if Search_Rows:
        Lines += ["## What people searched to find winners", ""]
        for Row in Search_Rows:
            Lines.append(f"- {Hashtag_Re.sub('', Row['Post']['Desc_Text']).strip()[:50]}: {', '.join(Row['Post']['Search_Terms'][:5])}")
        Lines.append("")
    return "\n".join(Lines)


def Command_Report(Args: argparse.Namespace) -> int:
    if not Latest_Path.is_file():
        raise SystemExit("No stats yet. Run: python scripts/tiktok_stats.py scrape")
    Snapshot = json.loads(Latest_Path.read_text(encoding="utf-8"))
    Report_Text = Report_Build(Snapshot)
    Report_Path.write_text(Report_Text, encoding="utf-8")
    print(Report_Text.split("## Top")[0].strip(), flush=True)
    Log_Print(f"full report -> {Report_Path.relative_to(Project_Root)}")
    return 0


def Task_Install() -> int:
    """Windows task: scrape + report every day at Task_Time, output appended to Log_Path."""
    import subprocess

    Log_Path.parent.mkdir(parents=True, exist_ok=True)
    Task_Command = f'cmd /c ""{sys.executable}" "{Path(__file__).resolve()}" >> "{Log_Path}" 2>&1"'
    Result = subprocess.run(
        ["schtasks", "/Create", "/TN", Task_Name, "/SC", "DAILY", "/ST", Task_Time, "/F", "/RL", "LIMITED", "/TR", Task_Command],
        capture_output=True, text=True,
    )
    print((Result.stdout or Result.stderr).strip(), flush=True)
    return Result.returncode


def Task_Remove() -> int:
    import subprocess

    Result = subprocess.run(["schtasks", "/Delete", "/TN", Task_Name, "/F"], capture_output=True, text=True)
    print((Result.stdout or Result.stderr).strip(), flush=True)
    return Result.returncode


def main(Argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    Parser_Obj = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    Parser_Obj.add_argument("command", nargs="?", default="all", choices=["scrape", "report", "all", "install-task", "uninstall-task"])
    Parser_Obj.add_argument("--tabs", type=int, default=Tab_Count, help="Analytics pages open at once")
    Args = Parser_Obj.parse_args(Argv)
    if Args.command == "install-task":
        return Task_Install()
    if Args.command == "uninstall-task":
        return Task_Remove()
    if Args.command in ("scrape", "all"):
        Command_Scrape(Args)
    if Args.command in ("report", "all"):
        Command_Report(Args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
