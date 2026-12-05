# PROJECT_MAP

AI table of contents. Read first, trust it, open only what it points to. Folder-by-folder media layout lives in `FOLDER-MAP.md`.

## 1. What it is

Short-form video factory. Python pipelines mix stripped audio with the Dark Luxury B-roll library (`scripts/mix_montage.py`, default montage; YouTube is used only for speech/audio), build iMessage stories, stills and text clips, then register finished videos and publish them to YouTube / TikTok / Instagram / Facebook. A FastAPI backend wraps the Python `discovery` package over one SQLite DB. A Next.js dashboard in `web/` drives it. Plain-English commands from the site run through Cursor Agent CLI. Stephen and Chris share code and finished packages through two GitHub remotes.

- Run all: `npm run dev` (→ `scripts/start-dev.ps1`: API on :8000 + dashboard on :3000).
- API only: `python -m uvicorn api.main:app --reload --port 8000` from repo root.
- Dashboard only: `npm run dev:web` (or `cd web; npm run dev`).
- Tests: `python -m unittest discover -s scripts/discovery/tests`, `python -m unittest discover -s scripts/tests`, `python -m unittest api.tests.test_api` (unittest, run from repo root / `scripts/`).
- Python env: `scripts/.venv`, deps in `requirements-api.txt` + `scripts/requirements-*.txt`.

## 2. Layout

| Path | Role |
| --- | --- |
| `api/main.py` | FastAPI app, ~140 routes under `/api/*`, `/media` static mount of repo root |
| `api/schemas.py`, `api/converters.py` | Pydantic models, row → item converters |
| `api/deps.py` | Puts `scripts/` on `sys.path`, `load_env()`, `get_store()` |
| `web/app/<page>/page.tsx` | Dashboard pages (command, library, weekly, create, discover, review, workbench, combinations, analytics, accounts, pilot, videos, settings) |
| `web/components/<area>/*-workspace.tsx` | One client workspace per page |
| `web/lib/api.ts` | All fetches to the API (`DEFAULT_API_URL` :8000, 5s timeout) |
| `web/lib/types.ts`, `web/lib/nav.ts` | Shared TS types, sidebar items |
| `scripts/discovery/` | Core Python package: store, catalog, jobs, weekly, publishing, analytics |
| `scripts/*.py` (top level) | Pipeline programs (`mix_montage`, `speech_*`, `imessage_*`, `build_*`; `broll_*`, `montage_*`, `motivation_*` legacy) |
| `scripts/mix_montage.py` | **Default montage.** Any audio (`library/audio/`) + any Dark Luxury clips (`library/broll/`), optional LUT, saves `.plan.json` |
| `scripts/tiktok_browser_upload.py` | **TikTok posting.** Drives tiktok.com/tiktokstudio/upload in Chrome with the signed-in profile `data/publishing/tiktok_browser_profiles/main` (no API keys, no app review). `--schedule "YYYY-MM-DD HH:MM"` queues it in TikTok Studio (local time, 5-min steps, 20 min–10 days ahead); `--review` stops before Post; screenshots `data/publishing/upload_shots/` |
| `scripts/social_upload.py` | **All-platform posting** (TikTok, YouTube, Instagram, Facebook) via signed-in Chrome profiles `data/publishing/<platform>_browser_profiles/main`. `post <mp4> --schedule "YYYY-MM-DD HH:MM"`; `post-batch <json>` for several videos. `Lane_Split`/`Lanes_Spawn` run one process per platform lane in parallel (scheduled FB+IG share the Meta Planner lane); `--serial` disables |
| `scripts/social_check.py` | Verify scheduled posts: opens TikTok Studio, YouTube Studio, Meta Planner in parallel, prints FOUND/MISSING per caption; shots+text in `data/publishing/upload_shots/check/` |
| `scripts/tiktok_stats.py` | **TikTok analytics + learning.** `scrape` reads TikTok Studio JSON (content `item_list` + per-video `aweme/v2/data/insight`) with the TikTok Chrome profile -> `data/tiktok_stats/<date>.json`+`latest.json`; `report` joins posts to mix plans by length, ranks by `Score_Get`, compares top vs bottom third -> `data/tiktok_stats/report.md`. Keep `Tab_Count` low: Akamai blocks Studio after too many loads. Windows task `AiVideo-TikTok-Stats` runs it daily 10:00 (`install-task`), log `data/logs/tiktok-stats.log` |
| `library/` | Gitignored media: `broll/` (430 Dark Luxury 4K vertical clips), `luts/`, `audio/` (435 stripped mp3s), `rejected/` (clips never to use; move a clip here to drop it) |
| `scripts/source_inbox/` | URL-list downloader into `downloads/inbox/` |
| `scripts/*.ps1` | Start/stop dev, weekly scheduled task, brother sync, pause production |
| `discovery/schema.sql` | SQLite schema (source of truth) |
| `config/niches.json` | Niche list for discovery |
| `content/` | `driven-visuals-defaults.json`, `used.json` (reuse catalog), `hook_lines.json` (hook lines for music-only mixes) |
| `prompts/` | Dark-luxury still prompts + references |
| `data/` | Runtime: discovery DB, command/generation jobs, logs, publishing tokens |
| `downloads/`, `shared_library/` | Media output, shared packages (`<owner>/<slug>/`) |
| `caption-clean/` | Gitignored caption catalog + inpaint cleaner; `finished/` holds clean clips (see `FOLDER-MAP.md`) |
| `.cursor/rules`, `.cursor/skills` | Cursor agent rules/skills used by command jobs |

## 3. Core components

| Component | File:Symbol | What it does | Talks to |
| --- | --- | --- | --- |
| API app | `api/main.py:app` | HTTP layer, thin wrappers over `discovery.*` | `DiscoveryStore`, all modules below |
| Internal auth | `api/internal_auth.py:require_internal_key` | Checks `X-Internal-Key` if `AI_VIDEO_INTERNAL_KEY` set | config |
| Store | `scripts/discovery/store.py:DiscoveryStore` | SQLite access + migrations | `schema.sql`, `data/discovery/` |
| Config | `scripts/discovery/config.py` | Paths, env, `resolve_worker_python`, `default_db_path` | `scripts/.env` |
| Discovery engine | `scripts/discovery/engine.py:run_multi_niche_discovery`, `ingest_youtube_search` | YouTube search → reference videos | `sources/youtube.py`, store |
| Analysis / concepts | `discovery/analyze.py:analyze_reference`, `concepts.py:generate_concepts_for_reference` | LLM analysis of references | `providers/openai_provider.py` |
| Command jobs | `scripts/discovery/command_jobs.py:submit_command`, `build_agent_prompt` | Site text → Cursor Agent job in background thread | `cursor_bridge.py:run_agent`, `data/cursor_command_jobs/` |
| Cursor bridge | `scripts/discovery/cursor_bridge.py:run_agent`, `agent_available` | Runs `agent -p` in repo | Cursor CLI |
| Motivation build | `scripts/discovery/motivation_build.py:start_motivation_build` | Subprocess runs `build_motivation_job.py` | `scripts/build_motivation_job.py` |
| Montage pipeline | `scripts/build_motivation_job.py`, `motivation_montage.py:run_motivation_job` | Speech + B-roll + render + cleanup | `speech_*`, `broll_*`, `montage_*`, ffmpeg |
| Weekly automation | `scripts/discovery/weekly.py` (`due_slots`, `build_slot_brief`, `run_weekly_fill_day`, `maybe_run_daily_fill`) | Weekly plan → daily 3-video runs per owner | command jobs, `run_weekly_due.py` |
| Production library | `scripts/discovery/production_library.py` | Finished videos, components, reuse check, posting status | store, `downloads/production_library/` |
| Combinations | `discovery/combinations.py`, `combination_render.py` | Visual pack catalog + render | production library |
| Shared library | `scripts/discovery/shared_library.py`, `shared_library_git.py` | Export/import packages via git | `shared_library/`, GitHub |
| Brother sync | `scripts/discovery/brother_code_sync.py:run_brother_sync_tick` | Periodic code pull + library import | started by `api/main.py:_start_brother_auto_sync` |
| Publishing | `scripts/discovery/publishing/` (`jobs.py`, `accounts.py`, per-platform files) | OAuth connect + upload jobs | platform APIs, `data/publishing/` |
| Analytics | `scripts/discovery/analytics/` (`refresh.py`, `patterns.py`, `profiles.py`) | Post metrics, patterns, performance profile | publishing jobs, store |
| Pilot | `scripts/discovery/pilot/` | Batch test runs + preflight | weekly, command jobs |
| Source inbox | `scripts/source_inbox_download.py`, `scripts/source_inbox/` | Playwright download of `config/source_urls.txt` | `downloads/inbox/` |

## 4. Data flow

Command from site (main path):
1. `/command` page → `web/lib/api.ts` → `POST /api/commands`.
2. `command_jobs.submit_command` writes `cursor_command_jobs` row + `data/cursor_command_jobs/cmd_N/CURSOR_COMMAND_PROMPT.md`.
3. Background thread calls `cursor_bridge.run_agent`; Cursor runs repo scripts (e.g. `build_motivation_job.py`).
4. Finished video registered via `scripts/register_production_video.py` → `production_library_videos`.
5. `/library` reads `GET /api/library/videos`; publish via `/api/publishing/jobs` → `publishing/<platform>.py`.

Weekly: `/weekly` saves `weekly_slots` → Windows task `weekly_7am.ps1` → `run_weekly_due.py` → due slots become command jobs (`WEEKLY_MONTAGE_INLINE=1`) → same steps 3–5.

Discovery: `/discover` → `POST /api/discovery/discover` → `engine.run_multi_niche_discovery` → `reference_videos` → analyze → concepts → workbench → generation/production projects.

## 5. Key functions

| Function | File | Purpose | Gotchas |
| --- | --- | --- | --- |
| `get_store` | `api/deps.py` | Per-request store | Import side effect: adds `scripts/` to path, loads env |
| `default_db_path` | `scripts/discovery/config.py` | DB location | `DISCOVERY_DB_PATH` overrides |
| `resolve_worker_python` | `scripts/discovery/config.py` | Picks Python for subprocesses | Rejects Windows Store alias; set `AI_VIDEO_PYTHON` |
| `reconcile_stale_command_jobs` | `scripts/discovery/command_jobs.py` | Marks dead jobs failed | Runs on status reads |
| `resume_weekly_queued_jobs` | `scripts/discovery/command_jobs.py` | Restarts queued weekly jobs | Respects running-job limits in `weekly.py` |
| `start_motivation_build` | `scripts/discovery/motivation_build.py` | Site short builder | Shells out to 4.5k-line `build_motivation_job.py` |
| `check_reuse` | `scripts/discovery/production_library.py` | Blocks reused speech/B-roll | Also `content_reuse.py`, `content/used.json` |
| `pull_and_import` | `scripts/discovery/shared_library.py` | Import brother packages | Owner from `SHARED_LIBRARY_EXPORT_OWNER` |
| `run_brother_sync_tick` | `scripts/discovery/brother_code_sync.py` | Auto pull code | Only if `BROTHER_AUTO_PULL` / auto sync on |
| `Clip_Select`, `Segment_Build`, `Video_Render` | `scripts/mix_montage.py` | Parse clip spec (`12,45,100-120`), plan cuts (least-used first), encode each cut to 1080x1920 then concat + audio | Usage `data/mix_used.json`; durations cached `data/mix_duration_cache.json`; `--plan` re-renders an edited plan; `--full-clips` plays clips whole, trims only the last |
| `Transcript_Get`, `Phrase_Build`, `Captions_Ass_Write` | `scripts/mix_montage.py` | faster-whisper word timings → one uppercase word at a time (Arial bold, 64px, no outline/shadow) → centered ASS used as a mask in the final encode (`Final_Filter_Args`): text shows the ungraded video mixed 60% toward white (`Caption_Lift_Filter`, readable on dark shots), everything else gets `Grade_Filter` plus `Caption_Dim_Filter` (x`Caption_Dim_Factor`=0.6) | On by default (`--no-captions`); transcripts cached `data/mix_transcripts/`; audio decoded via ffmpeg because faster-whisper's PyAV call breaks on the installed `av`; deps `scripts/requirements-mix.txt` |
| `Speech_Is_Present`, `Hook_Pick` | `scripts/mix_montage.py` | Music-only audio (<0.6 spoken words/sec) gets one hook line on screen all video instead of word captions (`Hook_Wrap`: stacked ≤12-char lines, left-aligned, style `Hook`; `Hook_Pos_Pick`: left side (`Hook_X_Range`), random height per video, saved in plan `Hook_Pos`) | `--hook "..."` sets it (wins); else least-used line from `content/hook_lines.json`; uses tracked in `data/mix_used.json:Hook_Uses`; saved in plan `Hook_Text` |
| `publish_job` | `scripts/discovery/publishing/jobs.py` | Upload one job | `DISCOVERY_PUBLISH_DRY_RUN` |

## 6. Config / state / storage

- Env: `scripts/.env` (template `scripts/.env.example`), read by `discovery.config.load_env`. Keys: `YOUTUBE_API_KEY`, `OPENAI_API_KEY`, `AI_VIDEO_PYTHON`, `FFMPEG_DIR`, `AI_VIDEO_INTERNAL_KEY`, `CURSOR_API_KEY`, `PUBLISHING_OWNER`, `PUBLISHING_OAUTH_REDIRECT_BASE`, `DISCOVERY_PUBLISH_PROVIDER`, `DISCOVERY_PUBLISH_DRY_RUN`, YouTube/TikTok/Meta client ids+secrets, `ANALYTICS_AUTO_REFRESH*`, `SHARED_LIBRARY_*`, `BROTHER_AUTO_PULL`, `BROTHER_SYNC_MINUTES`, `Source_URL`.
- API env: `DISCOVERY_API_CORS_ORIGINS` (default localhost:3000). Web env: `web/.env.local` (copy of `web/.env.example`).
- DB: SQLite `data/discovery/catalog.sqlite`, schema `discovery/schema.sql`. Main tables: `reference_videos`, `reference_analyses`, `concepts`, `source_media`, `generation_jobs`, `production_projects`, `visual_assets`, `production_library_videos`, `production_video_components`, `production_visual_packs`, `cursor_command_jobs`, `weekly_plans`, `weekly_slots`, `publishing_accounts`, `publishing_jobs`, `analytics_post_*`, `pilot_batches`.
- Files: `data/cursor_command_jobs/cmd_N/`, `data/generation_jobs/job_N/`, `data/logs/` (`weekly-7am.log`, `weekly-fill.log`, `api-dev.log`), `data/publishing/` (tokens), `data/source_browser_profile/`.
- Media: `library/` (B-roll, LUTs, audio), `downloads/mixes/<date>/` (mix renders + plans), `downloads/motivational/<date>/<job>/` (legacy job), `downloads/production_library/`, `downloads/inbox/`.

## 7. Conventions & gotchas

- Run Python from repo root; `scripts/` is the import root (`python -m discovery ...` from `scripts/`).
- Names in `downloads/motivational/` reserved, not jobs: `broll-pool`, `speech-pool`, `_speech-source`.
- Never move `caption-clean/` files while cleaner runs; paths are hardcoded (see `FOLDER-MAP.md`).
- Two remotes for one repo (`origin`/`stephen` = StephenZepeda, `chris` = ChrisZepeda147). `scripts/push_both_remotes.ps1`, `github_brother_sync.ps1` sync `scripts/ web/ api/ .cursor/`.
- No content reuse: check `content_reuse.py list` / `check_reuse` before new stories or B-roll.
- New identifiers use `Subject_Action` naming (`.cursor/rules/subject-action-naming.mdc`); older code is snake_case.
- `web/AGENTS.md`: Next.js version has breaking changes; read its docs before editing web code.
- House look: every render gets the dark blue grade (`mix_montage.py:Grade_Filter`, on by default, `--no-grade` to skip). Use the same filter in any other render. In `mix_montage.py` parts are encoded ungraded; the grade is applied once in the final pass, except inside caption text.
- TikTok: post with `tiktok_browser_upload.py` (Playwright + installed Chrome). `tiktok_upload.py` (official API) has no token, and the dashboard's saved TikTok credentials are mock values. `data/publishing/` is gitignored (profiles, passwords).
- B-roll default: `library/broll/Dark Luxury (N).mp4`, picked by N. Audio: `library/audio/<name>.mp3`. Build with `mix_montage.py`.
- YouTube B-roll scraping is retired. `broll_*`, `build_motivation_job.py --broll-query` are legacy (still imported by weekly/direct montage). Speech download (`speech_*`) stays.
- `caption-clean/finished/` and `old videos/` are empty; old B-roll was deleted 2026-11-27.
- YouTube daily upload cap: Studio locks the details form ("Daily upload limit reached"). `youtube_browser_upload.py:Limit_Check` fails fast; the upload stays a draft. Verify the channel or wait 24h.
- Pause all production: `npm run pause-production`.
