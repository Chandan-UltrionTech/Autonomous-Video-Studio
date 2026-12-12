# CURRENT_HANDOFF

## 2026-12-12 product upgrade

OpenAI Stage 2 now uses Sol by default, accepts a model-specific per-job effort, and retains sanitized failure categories and observed session usage on failed jobs. The v1 request stays compatible when the effort field is absent. Resume from the remaining work in `CURRENT_WORK.md`. A live run still requires approved spend and usable cloud billing.

Workspace defaults are stored in the existing settings JSON and applied per job by `workflow.enqueue`. Inspect `config` for the original request and `applied.model_selection` for the resolved selection. Claude Sonnet 5.5 accepts effort through its managed model override.

Run `alembic upgrade head` to apply `0003_stage_outputs` and `0004_notification_settings` before deploying the notification and narration APIs. Narration objects are immutable files under the existing workspace object store. Notification receipts and preferences are user-specific, and milestones come from persisted job events.

The optional `python_frame` worker needs a running Linux Docker runtime with a locally available trusted image pinned in `STUDIO_PYTHON_SANDBOX_IMAGE`. The image needs Python 3.12+ and the dependencies allowed by the project, such as Pillow and FFmpeg. Web projects continue to render through native Chromium sandboxing with bundled WAV stems. Docker Desktop's Linux engine was unavailable in this environment.

The [production guide](../operations/PRODUCT_GUIDE.md) covers model routing, saved presets, setup checks, job recovery, approvals, migrations, and platform setup. OpenAI lists January 6, 2027 as the existing Speech model's shutdown date. Realtime voice migration and broader per-stage artifact regeneration remain pending.

The latest run passed 56 backend tests with a dedicated local PostgreSQL 18.3 cluster and 4 browser tests. Both local workflow fixtures reached review with valid MP4 files. The MP4s and FFprobe reports are retained in `.studio-data/upgrade-verification-2026-12-12/`. Keep the separate live launch gates blocked until a billed managed agent supplies the executable project and an authorized channel confirms a real post.

**Date:** 2026-12-11
**Baseline:** All local unit/integration/security/Playwright checks pass (`43 passed, 1 skipped` in pytest; `4 passed` in Playwright; `ruff` clean; `tsc --noEmit && vite build` clean).

## How to resume immediately once OpenAI billing or Anthropic credentials are restored
1. Provision active billing credits on `OPENAI_API_KEY` (or configure `ANTHROPIC_API_KEY`, `STUDIO_CLAUDE_AGENT_ID`, `STUDIO_CLAUDE_ENVIRONMENT_ID` in workspace Connections / env).
2. Run the live dynamic video E2E proof:
   ```powershell
   .\.venv\Scripts\python.exe tests/prove_dynamic_e2e.py
   ```
   This queues Creative Test #1 (45s Firefly mascot), Creative Test #2 (30s Rainy Railway Station comic mystery), Genre-only discovery (`science`), Blank Autopilot (`IN`), targeted revision (DG-05), and saved-project re-render (DG-10), outputting `.studio-data/dynamic-e2e-proof-2026-12-11/<run_id>/summary.json` and MP4/ZIP artifacts.
3. Inspect the generated `agent_project.zip` source trees, `ffprobe.json` reports, and playback in the web UI (`uvicorn studio.api:app` + `npm --prefix web run dev`), then update `project/VERIFICATION.md` with the new `PASS` evidence.
4. For PostgreSQL migration check, set `STUDIO_TEST_POSTGRES_DSN` and run `.\.venv\Scripts\python.exe -m pytest tests/test_migrations.py`.
5. For live publishing (LG-09 / DG-09), set `GOOGLE_OAUTH_CLIENT_ID` / `GOOGLE_OAUTH_CLIENT_SECRET` (or `INSTAGRAM_APP_ID` / `INSTAGRAM_APP_SECRET`), connect an authorized test channel, approve an exact MP4 hash in Review, and verify the published post ID/URL.
