# Autonomous Video Studio — Complete Build Specification

## Corrected source-of-truth (2026-12-11)
**Read `ROLE_GLOSSARY.md` first.** This is an orchestrator for video-specific **coding agents** (Codex/Claude cloud) that write executable scenes and audio code for every video job. The backend renderer executes that agent-authored project; it must not replace the project with fixed motifs. See `reference/SPEC_CORRECTION_REPORT.md` and `FILE_ACTIONS.md` for migration details.

**Baseline:** 2026-12-11  | **Status:** implementation-ready product blueprint | **Product scope:** entire system, not a staged MVP

> Read in order: `GOAL.md` → `AGENTS.md` → `START_HERE.md` → `product/PRD.md` → `architecture/SYSTEM_ARCHITECTURE.md` → `contracts/CONTRACTS.md` → `engineering/IMPLEMENTATION_PLAN.md`.

This repository specification describes a provider-agnostic, autonomous video creation, human review, and post-approval publishing platform. A user can submit a brief or enable unattended trend discovery. Each production stage exposes selectable providers and controls. Generated code and rendered artifacts are safely handled, auditable, and reproducible.

## Running the project

To share a workspace snapshot, run `python compress.py` from the checkout root or launch `compress.bat` on Windows. The archive includes matching working-tree files under the script’s existing exclusions, including unstaged source.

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
- `GOAL.md` enduring product vision, visual/UX target, user journeys, finish line.
- `AGENTS.md`, `START_HERE.md`, `agents/*` developer-agent operational rules, parallel ownership, handoffs, execution prompt.
- `product/PRD.md`, `product/UX_SPEC.md`, `product/ACCEPTANCE.md` full requirements, UX and definition of done.
- `architecture/SYSTEM_ARCHITECTURE.md`, `architecture/DATA_MODEL.md`, `architecture/SECURITY.md`, `architecture/DEPLOYMENT.md` system decisions.
- `contracts/CONTRACTS.md`, `contracts/OPENAPI_ENDPOINTS.md`, `contracts/VIDEO_SPEC.schema.json`, `contracts/PROVIDER_CAPABILITIES.schema.json` integration contracts.
- `engineering/TECH_STACK.md`, `engineering/IMPLEMENTATION_PLAN.md`, `engineering/PROVIDER_PLAYBOOK.md`, `engineering/RENDERING.md`, `engineering/AUTOPILOT.md`, `engineering/PUBLISHING.md` implementation blueprint.
- `quality/TEST_PLAN.md`, `operations/RUNBOOK.md`, `operations/OBSERVABILITY.md`, `reference/SOURCES.md` verification and reference links.

## Reality check
A complete product is the target; the requirement is not permission to fabricate a completed integration. Remote API access, account permissions, provider beta eligibility, OAuth review, rendering licenses, external quotas and elapsed development time may constrain demonstrated functionality. Maintain honest feature status and never bypass the human publication gate. Deliver all product capabilities in the backlog and work continuously to complete them; log any external blocker explicitly.

## Mandatory cloud integration and launch gates
Read [`CLOUD_INTEGRATION_AND_LAUNCH_GATE.md`](CLOUD_INTEGRATION_AND_LAUNCH_GATE.md) before coding. The cloud/API/MP4/approval/publishing concerns raised after the original specification are binding acceptance criteria. Do not announce successful completion without actual evidence listed in LG-01–LG-14.
