#!/usr/bin/env python3
"""Run due weekly slots for a calendar day (7am worker).

Default morning install: submit all 3 due slots at 7am (--morning-batch).
Use --parallel or --serial for other behavior.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from discovery.config import default_db_path, load_env
from discovery.store import DiscoveryStore
from discovery.weekly import (
    OWNERS,
    VIDEOS_PER_DAY,
    normalize_owner,
    run_weekly_due_batch,
    run_weekly_fill_all_owners,
    run_weekly_fill_backlog,
    run_weekly_fill_day,
    weekly_agent_model,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Submit due weekly slots to Cursor.")
    parser.add_argument("--date", default=None, help="YYYY-MM-DD (default: today)")
    parser.add_argument("--owner", default=None, help="chris | stephen (default: both)")
    parser.add_argument(
        "--limit",
        type=int,
        default=VIDEOS_PER_DAY,
        help="Max slots to submit this run (default: 3 per owner day)",
    )
    parser.add_argument("--dry-run", action="store_true", help="List due slots only")
    parser.add_argument(
        "--morning-batch",
        action="store_true",
        help="7am mode: submit up to --limit due slots at once (default if neither serial nor parallel set)",
    )
    parser.add_argument(
        "--parallel",
        action="store_true",
        help="Submit up to --limit slots in one run without waiting between agents",
    )
    parser.add_argument(
        "--serial",
        action="store_true",
        help="Submit at most one slot per run",
    )
    parser.add_argument(
        "--wait-complete",
        action="store_true",
        help="Block until up to --limit slots finish (long run)",
    )
    parser.add_argument("--wait-timeout-minutes", type=int, default=240, help="With --wait-complete")
    parser.add_argument("--retry-failed", action="store_true", help="Re-queue failed slots for today first")
    parser.add_argument(
        "--fill-day",
        action="store_true",
        help="Retry until all 3 slots for the day are done (re-queue failures between rounds)",
    )
    parser.add_argument(
        "--all-owners",
        action="store_true",
        help="Run morning batch for each owner (chris + stephen), 3 slots each",
    )
    parser.add_argument(
        "--until-week-complete",
        action="store_true",
        help="Serial montage: oldest incomplete plan day through Sun until week done (no localhost)",
    )
    args = parser.parse_args()

    if args.serial and args.parallel:
        print("Use only one of --serial or --parallel / --morning-batch")
        return 2

    morning = args.morning_batch or (args.parallel and not args.serial)
    if not args.serial and not args.parallel and not args.wait_complete:
        morning = True

    serial = args.serial or (not morning and not args.wait_complete)

    day = args.date or date.today().isoformat()
    owner = normalize_owner(args.owner) if args.owner else None

    load_env()
    wait_sec = max(60, args.wait_timeout_minutes * 60)
    if args.until_week_complete:
        owner_for_backlog = normalize_owner(args.owner) if args.owner else None
        if args.all_owners:
            owner_for_backlog = None
        store = DiscoveryStore(default_db_path())
        try:
            result = run_weekly_fill_backlog(
                store,
                owner=owner_for_backlog,
                limit=args.limit,
                dry_run=args.dry_run,
                wait_timeout_sec=wait_sec,
            )
        finally:
            store.close()
        if result.get("error"):
            print(f"Preflight failed: {result['error']}")
            return 2
        if result.get("dry_run"):
            print(f"Week backlog through {result.get('through')}:")
            for own, days in (result.get("backlog_by_owner") or {}).items():
                print(f"  {own}: {days}")
            return 0
        if result.get("deferred"):
            print(
                f"Deferred ({result.get('reason')}): "
                f"last={result.get('owner')} day={result.get('last_day')}"
            )
            return 1
        print(
            f"Week fill through {result.get('through')}: complete={result.get('complete')} "
            f"renders={result.get('count', 0)} days={result.get('days_processed')}"
        )
        for item in result.get("submitted") or []:
            print(f"  submitted {item['slot_id']} -> {item['job_key']}")
        return 0 if result.get("complete") else 1

    store = DiscoveryStore(default_db_path())
    owners = list(OWNERS) if args.all_owners and not args.owner else ([owner] if owner else [None])
    exit_code = 0
    try:
        for owner_key in owners:
            if args.fill_day:
                if owner_key is None:
                    result = run_weekly_fill_all_owners(
                        store,
                        day=day,
                        dry_run=args.dry_run,
                    )
                else:
                    one = run_weekly_fill_day(
                        store,
                        day=day,
                        owner=owner_key,
                        dry_run=args.dry_run,
                    )
                    result = one
            else:
                result = run_weekly_due_batch(
                    store,
                    day=day,
                    owner=owner_key,
                    limit=args.limit,
                    dry_run=args.dry_run,
                    serial=serial,
                    wait_complete=args.wait_complete,
                    wait_timeout_sec=wait_sec,
                    retry_failed=args.retry_failed or args.fill_day,
                    allow_manual=True,
                )
            label = owner_key or "all"
            if result.get("error"):
                print(f"[{label}] Preflight failed: {result['error']}")
                exit_code = 2
                continue

            if result.get("dry_run"):
                print(f"[{label}] Due weekly slots for {day}: {result.get('due_count', 0)}")
                for slot in result.get("due") or []:
                    print(
                        f"  - {slot['owner']} {slot['day']}#{slot['slot']}: "
                        f"{slot['speaker']} / {slot['visual_direction']}"
                    )
                continue

            rec = result.get("reconcile") or {}
            if rec.get("reconciled_done") or rec.get("reconciled_failed"):
                print(f"[{label}] Reconciled: {rec}")

            if result.get("deferred"):
                print(f"[{label}] Deferred ({result.get('reason', 'busy')}): job already running for {day}")
                continue

            if args.fill_day:
                stats = result.get("today_stats") or {}
                complete = result.get("complete") or result.get("all_complete")
                print(
                    f"[{label}] Fill day {day}: complete={complete} "
                    f"rounds={result.get('rounds', '—')} stats={stats}"
                )
                if result.get("owners"):
                    for item in result["owners"]:
                        print(
                            f"  {item.get('owner')}: complete={item.get('complete')} "
                            f"stats={item.get('today_stats')}"
                        )
                continue

            if result.get("count", 0) == 0:
                print(f"[{label}] No due weekly slots for {day}")
                continue

            mode = "morning batch" if morning else ("serial" if serial else "parallel")
            print(
                f"[{label}] Agent model: {result.get('agent_model') or weekly_agent_model()} "
                f"({mode}, n={result.get('count')})"
            )
            for item in result.get("submitted") or []:
                print(f"  submitted {item['slot_id']} -> {item['job_key']}")
    finally:
        store.close()

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
