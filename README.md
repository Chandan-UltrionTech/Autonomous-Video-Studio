# Autonomous Video Studio

> **Current baseline (2026-12-21):** Local engineering verification is complete under `STUDIO_NO_SPEND=1` (Graph `3.0.0`, Alembic `0022_multi_account_and_schedules`, isolated Manim/Remotion/Three.js+GSAP renderers under gVisor/`runsc`). Next phase: **live pilot & hosted deployment**.
>
> **Note for AI agents:** Do **not** read files under `archive/` — they are historical/superseded docs kept only for reference. Start with `AGENTS.md` and `START_HERE.md`.

**Read `ROLE_GLOSSARY.md` first.** AVS is a provider-agnostic orchestrator for video-specific **coding agents** (OpenAI/Claude Managed Agents and self-hosted Codex/Claude) that write executable scenes and audio code for every video job. Isolated renderers (Remotion, Manim, Three.js/GSAP under gVisor/Docker) execute that agent-authored project; AVS does not replace projects with fixed motifs.

This platform supports both manual briefs and autonomous trend discovery (autopilot) with multi-account scheduling, human exact-hash review, real YouTube/Instagram OAuth publishing, and the registered 30-video blinded creative benchmark.

## Running the project

### Quickest way (one command — recommended)
Run from the repo root (with **Docker Desktop** running) to build, start, migrate, and health-check **all services together** (PostgreSQL DB, backend API, isolated renderer, worker, and frontend web):

- **Windows (PowerShell):**
  ```powershell
  .\avs.ps1
  ```
- **macOS / Linux:**
  ```bash
  chmod +x avs.sh   # first time only
  ./avs.sh
  ```

Open **`http://127.0.0.1:5173/`** once it prints ready. Optional flags:
- Windows: `-NoBuild`, `-Logs`, `-CheckOnly`, `-Status`, `-Stop`, `-WithPublisher`, `-WithMotion`
- macOS / Linux: `--logs`, `--check-only`, `--bootstrap`, `--stop`, `--with-publisher`, `--with-motion` *(Linux-only gVisor)*

To share a workspace snapshot, run `python compress.py` from the checkout root or launch `compress.bat` on Windows.

> **No-spend default:** `STUDIO_NO_SPEND=1` (or unset) blocks external paid API calls, queues, autopilot, publisher, S3, and realtime speech. Only set `STUDIO_NO_SPEND=0` when explicitly authorized for a live pilot.

### 1. Prerequisites
- Python `>=3.12,<3.15` (with virtual environment at `.venv`)
- Node.js + npm (for `web/` Vite React UI and `web_canvas` Playwright renderer)
- `ffmpeg` and `ffprobe` installed and available on `PATH`

### 2. Install dependencies & configure `.env`
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
npm --prefix web install
npx --prefix web playwright install chromium
Copy-Item .env.example .env
```
Edit `.env` before running:
- Keep `PUBLIC_BASE_URL=http://127.0.0.1:5173` and `STUDIO_LOCAL_HTTP=1` for local HTTP development (the API rejects login/mutations from any other `Origin`).
- Set `STUDIO_ENCRYPTION_KEY` to a valid Fernet key, e.g. generate one with:
  ```powershell
  .\.venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
  ```
- Optional: set `STUDIO_PROVIDER_WORKSPACE=studio` if you want `.env` provider keys (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, etc.) automatically bound to that workspace; otherwise add keys encrypted via the UI **Connections** page.

### 3. Migrate the database & bootstrap an admin workspace
Run once (with `.env` loaded into the shell, or `STUDIO_DATA_DIR=.studio-data` by default):
```powershell
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m studio bootstrap --name Studio --email admin@studio.local
```
`bootstrap` prints your workspace slug (e.g. `studio`) after prompting interactively for the admin password.

Use the workspace slug and credentials you set during bootstrap. Store the password in your password manager.

### 4. Start all 4 local services (PowerShell — one terminal each)
Load non-empty `.env` variables in each terminal, then start each process:

1. **Backend API (`http://127.0.0.1:8000`)**
   ```powershell
   Get-Content .env | ForEach-Object { $l = $_.Trim(); if ($l -and -not $l.StartsWith('#') -and $l.Contains('=')) { $p = $l.Split('=', 2); $v = $p[1].Trim(); if ($v) { [Environment]::SetEnvironmentVariable($p[0].Trim(), $v, 'Process') } } }
   .\.venv\Scripts\uvicorn.exe studio.api:app --host 127.0.0.1 --port 8000
   ```
2. **Production Worker** (research, Stage 1 creative brief, TTS broker, Stage 2 coding agent, hybrid render, QA)
   ```powershell
   Get-Content .env | ForEach-Object { $l = $_.Trim(); if ($l -and -not $l.StartsWith('#') -and $l.Contains('=')) { $p = $l.Split('=', 2); $v = $p[1].Trim(); if ($v) { [Environment]::SetEnvironmentVariable($p[0].Trim(), $v, 'Process') } } }
   .\.venv\Scripts\python.exe -m studio.worker
   ```
3. **Publisher Worker** (approved YouTube / Instagram uploads and status polling)
   ```powershell
   Get-Content .env | ForEach-Object { $l = $_.Trim(); if ($l -and -not $l.StartsWith('#') -and $l.Contains('=')) { $p = $l.Split('=', 2); $v = $p[1].Trim(); if ($v) { [Environment]::SetEnvironmentVariable($p[0].Trim(), $v, 'Process') } } }
   .\.venv\Scripts\python.exe -m studio.worker --publisher
   ```
4. **Frontend Dev Server (`http://127.0.0.1:5173/`)**
   ```powershell
   cd E:\Autonomous-Video-Studio
   Get-Content .env | ForEach-Object { $l = $_.Trim(); if ($l -and -not $l.StartsWith('#') -and $l.Contains('=')) { $p = $l.Split('=', 2); $v = $p[1].Trim(); if ($v) { [Environment]::SetEnvironmentVariable($p[0].Trim(), $v, 'Process') } } }
   $port = if ($env:STUDIO_WEB_PORT) { $env:STUDIO_WEB_PORT } else { '5173' }
   npm --prefix web run dev -- --host 127.0.0.1 --port $port --strictPort
   ```

Open **`http://127.0.0.1:5173/`** in your browser (note: `http://localhost:5173` will fail the CSRF origin check unless `PUBLIC_BASE_URL` is changed to match).

<details>
<summary>Bash / Linux / macOS equivalent</summary>

```bash
set -a && source .env && set +a
./.venv/bin/uvicorn studio.api:app --host 127.0.0.1 --port 8000
./.venv/bin/python -m studio.worker
./.venv/bin/python -m studio.worker --publisher
npm --prefix web run dev -- --host 127.0.0.1 --port "${STUDIO_WEB_PORT:-5173}" --strictPort
```

</details>

### 5. Docker Compose deployment
```powershell
docker compose up --build -d --wait
Invoke-RestMethod http://127.0.0.1:5173/api/v1/health/render
docker compose exec api python -m studio bootstrap --name Studio --email admin@studio.local
```
Set `STUDIO_DB_PASSWORD` (32+ hex chars) and `STUDIO_ENCRYPTION_KEY` in `.env`.
Compose builds separate production and renderer images. Use a Linux Docker
engine supporting unprivileged user namespaces and check render readiness
before accepting creative jobs. See [the operator runbook](operations/RUNBOOK.md).

### 6. Verification & tests
```powershell
.\.venv\Scripts\ruff.exe check backend tests
.\.venv\Scripts\python.exe -m pytest -q
npm --prefix web run build
npm --prefix web test
```

## Non-negotiable product contract
1. Both manual and autonomous inputs converge into **one** production pipeline.
2. Stage 1 provider selection: OpenAI, Anthropic, Gemini (supported/connected), or Auto.
3. Stage 2 provider selection: OpenAI managed Agents, Claude Managed Agents, self-hosted Codex/Claude agent, or Auto. Treat consumer cloud UI subscriptions separately from programmable API entitlements.
4. Render execution: in managed agent sandbox **or** isolated hybrid render worker, with fallback when capabilities permit.
5. Stage 3: automated QA plus **mandatory human approval of exact artifact version**, then selected publishing connector.
6. Expose speed, quality, concurrent jobs, budgets, deadlines, job events, costs, and true provider capability/connection states.
7. Real integrations only: explicit unavailable statuses instead of deceptive mock success; test with genuine MP4 and upload where credentials allow.
8. Failure recovery, safety controls, provenance, no duplicate posting, content rights, source verification, and provider policy compliance are first-class.

## File index
- `GOAL.md`, `ROLE_GLOSSARY.md` — enduring product vision and role separation.
- `AGENTS.md`, `START_HERE.md` — AI agent rules, `archive/` exclusion, and current entry point.
- `project/CURRENT_WORK.md`, `project/CURRENT_HANDOFF.md`, `project/VERIFICATION.md`, `project/PROJECT_STATE.yaml` — concise live checkpoints.
- `project/SANDBOX_AND_PRODUCTION_READINESS.md`, `project/FINAL_OFFLINE_AUDIT.md`, `project/CREATIVE_TRACEABILITY.md` — readiness and offline audit.
- `product/PRD.md`, `product/UX_SPEC.md`, `product/USER_JOURNEYS_AND_BOUNDARIES.md`, `product/ACCEPTANCE.md` — requirements, UX, and AC/LG acceptance matrix.
- `architecture/*` — `SYSTEM_ARCHITECTURE.md`, `LANGGRAPH_MULTI_AGENT.md`, `DATA_MODEL.md`, `SECURITY.md`, `DEPLOYMENT.md`, `PRODUCTION_READINESS_ADR.md`.
- `contracts/*` — `CONTRACTS.md`, `OPENAPI_ENDPOINTS.md`, `RENDER_SANDBOX.md`, `RUNTIME_CONTRACT.md`, `VIDEO_PROJECT_ARTIFACT_CONTRACT.md`, and JSON schemas.
- `engineering/*` — `IMPLEMENTATION_PLAN.md`, `TECH_STACK.md`, `VIDEO_CODING_AGENT_EXECUTION.md`, `RENDERING.md`, `AUDIO_OWNERSHIP.md`, `PROVIDER_PLAYBOOK.md`, `AUTOPILOT.md`, `PUBLISHING.md`.
- `quality/*` — `CREATIVE_BENCHMARK.md`, `DYNAMIC_VIDEO_E2E_PROOF.md`, `TEST_PLAN.md`.
- `operations/*` — `PRODUCT_GUIDE.md`, `RUNBOOK.md`, `OBSERVABILITY.md`.
- `design/DESIGN.md`, `reference/SOURCES.md` — UI design tokens and external references.
- `archive/` — historical/superseded prompts, blueprints, old reports, and rotated logs (**do not read** in agent sessions).

## Reality check
A complete product is the target; the requirement is not permission to fabricate a completed integration. Remote API access, account permissions, provider beta eligibility, OAuth review, rendering licenses, external quotas and elapsed development time may constrain demonstrated functionality. Maintain honest feature status and never bypass the human publication gate. Deliver all product capabilities in the backlog and work continuously to complete them; log any external blocker explicitly.

## Mandatory cloud integration and launch gates
Read [`CLOUD_INTEGRATION_AND_LAUNCH_GATE.md`](CLOUD_INTEGRATION_AND_LAUNCH_GATE.md) before coding. The cloud/API/MP4/approval/publishing concerns raised after the original specification are binding acceptance criteria. Do not announce successful completion without actual evidence listed in LG-01–LG-14.
