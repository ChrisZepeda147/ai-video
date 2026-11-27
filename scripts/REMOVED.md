# Removed scripts (2026-11-25)

Deleted as unused. Nothing imported or called them (checked scripts, api, web, .cursor, README, scheduled tasks). All are in git history; restore with `git checkout <commit>^ -- scripts/<name>`.

| Script | What it was |
| --- | --- |
| `_tmp_render_ferrari.py` | One-off Ferrari render. |
| `import_legacy_videos.py` | One-time import of old videos into the library. |
| `migrate_motivation_job_dates.py` | One-time rename of motivation job folders to dated names. |
| `run_e2e_weekly_retry.py` | Ad-hoc end-to-end test of the weekly retry flow. |
| `validate_weekly_slot_retry.py` | Ad-hoc check of weekly slot retry logic. |
| `retry_direct_montage.py` | Manual retry of a failed direct montage run. |
| `repair_windows_shell.ps1` | One-off Windows shell/taskbar fix. |

Kept on purpose: everything under `upscale/` (FlashVSR in use), `taskbar_crash_watch.py`, `prepare_cursor_montage_review.py`.
