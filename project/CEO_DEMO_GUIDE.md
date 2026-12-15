## Remediation proof and demo boundary

The current local evidence covers quote recalculation, independent destination approvals, skill quarantine, delivery recovery, and real portrait and landscape playback from the responsive source fixture. The browser suite uses fixture API responses. The authored MP4 fixture and probe report establish rendition behavior. Show those with the [production hardening report](PRODUCTION_HARDENING_REPORT.md).

For a Compose demonstration, start with `docker compose up --build -d --wait`
and show `/api/v1/health/render` through the web origin. Play the portrait and
landscape versions from the source-authored local proof and inspect their
matching source archive, captions and audio tracks. Use the live demo only
with approved spending and the designated publishing test accounts. See the
[production completion report](FINAL_PRODUCTION_REPORT.md).

# Autonomous Video Studio — CEO Demo Guide & Walkthrough

## 1. Quick Start (Local CEO Demonstration)

This demonstration runs completely locally using deterministic, playable media artifacts rendered via Playwright Chromium and FFmpeg. No live provider credits or social media accounts are required.

> **Disclosure:** Any demonstration clips seeded in offline mode are clearly labeled as offline deterministic fixtures (`demo_fixture`). They are never represented as live output from Gemini, Veo, Runway, OpenAI, or Anthropic.

### Step 1: Migrate Database & Seed the CEO Showcase
From `E:\Autonomous-Video-Studio`:

```powershell
.\.venv\Scripts\alembic.exe upgrade head
# If no workspace exists yet:
.\.venv\Scripts\python.exe -m studio bootstrap --name Studio --email admin@studio.local
# Seed the playable CEO Showcase project:
.\.venv\Scripts\python.exe -m studio seed-ceo-demo --workspace studio
```

### Step 2: Start Local Services (4 PowerShell Terminals)
Load `.env` in each terminal and start:
1. API: `.\.venv\Scripts\uvicorn.exe studio.api:app --host 127.0.0.1 --port 8000`
2. Production Worker: `.\.venv\Scripts\python.exe -m studio.worker`
3. Publisher Worker: `.\.venv\Scripts\python.exe -m studio.worker --publisher`
4. Web UI: `npm --prefix web run dev -- --host 127.0.0.1 --port 5173 --strictPort`

Open **`http://127.0.0.1:5173/`** and sign in with your workspace slug (`studio`) and administrator credentials.

---

## 2. Executive Demo Script (5-Minute Walkthrough)

### Part A — Project & Creative Direction (`Projects`)
1. Open **Projects** → select **`CEO Showcase: Hybrid AI Video Studio`**.
2. Point out the creative brief, audience, budget reservation cap (`$25.00`), and **Project references** (supporting still images, H.264 MP4 video clips, WAV/MP3 audio, measured facts vs. semantic analysis, and usage-rights enforcement).
3. Show the **6 animated visual style previews** on **New video** (`/create`): Mascot, Doodle, Motion Graphics, Motion Comics, Animated Documentary, and Custom.

### Part B — Dual Video Engines (`Direct AI Video Generation` & `Create Video`)
1. On **New video**, show how creators pick:
   - **Research & Story:** OpenAI, Anthropic, Gemini, or Auto.
   - **Video Coding:** OpenAI Managed Agents, Claude Managed Agents, or the new **Self-Managed OpenAI** (`self_managed_openai`) bounded tool-loop driver.
   - **Speech & Voice:** Multi-provider voice browser (OpenAI Realtime, ElevenLabs, Gemini TTS, Azure Speech, Cartesia, Deepgram, self-hosted Kokoro, and local system fallback) with auditions and character casting.
2. Back on the Project page, show **Direct AI video generation** (`Google Gemini Omni 1.2 Flash`, `Google Veo 3.1`, `Runway Gen-4.5 / Gen-4 Turbo / Aleph 2.0`):
   - Model capabilities (exact supported durations, aspect ratios, resolutions) are strictly enforced.
   - Expensive generation requests pass through an explicit budget authorization gate and persist a durable operation ID for crash/restart reconciliation.

### Part C — Canonical Hybrid Timeline & AI Agent Video Editor
1. Scroll to **AI agent video editor & hybrid timeline** on the CEO Showcase project.
2. Play **Timeline v2** directly in the browser — this is a real 24 fps H.264/AAC MP4 combining:
   - Source-coded Canvas firefly animation (`scene-1`)
   - An encoded B-roll video clip (`video_clip`)
   - A `fade_black` transition
   - 48 kHz narration stems with audio ducking and loudness normalization
   - Enlarged captions
3. Expand **Compare v2 against v1** to compare the original video and the AI-edited version side by side (duration, SHA-256 checksums, playback).
4. Issue a live natural-language edit right in the UI (for example: `"Add title graphic 'Bioluminescence 101' and shorten intro to 2s"`):
   - Click **Plan AI edit** → Studio produces a structured plan showing the cheapest suitable route (`Deterministic route`, `$0.00` estimated cost, affected clips, and required tools).
   - Click **Execute edit & render version** → Studio compiles **Timeline v3**, runs FFprobe/FFmpeg QA, and renders a new playable MP4 while keeping v1 and v2 intact and restorable.

### Part D — Cost Transparency, Notifications & Release Gate
1. **Pre-Create Quote & Multi-Platform Setup (`/create`):** Select **Instagram Reels (9:16)**, **YouTube Shorts (9:16)**, and **YouTube Standard (16:9)** under **Where would you like to publish this video?**, then click **Calculate cost quote** to show Low/Expected/Conservative USD forecasts, shared creative vs. incremental reflow costs, and budget cap enforcement before queuing.
2. **Output Deliverables & Safe Zones (`/jobs/<id>`):** Inspect the **Output deliverables & platform readiness** panel showing physical MP4 byte reuse across matching portrait targets, genuine Chromium+FFmpeg 16:9 widescreen reflow (undistorted geometry), the interactive **Safe-zone overlay** toggle, and independent per-platform approve / publish / retry controls.
3. **Usage & Scenario Planning (`/usage`):** Review calendar/rolling spend KPIs, daily chart, reuse savings, and run **Interactive cost scenario planner** projections.
4. **Skills & Operations (`/skills`, `/settings`):** Demonstrate importing/creating an instruction-only skill with $0 dry-run testing, plus **Maximum videos processed at once** and **Live capacity & production queue**.
1. Open **Usage** (`/usage`) to inspect itemized costs separated by basis (**Provider-reported**, **Observed**, **Estimated**, **Unpriced**), **Project reservations**, and **Cost settlement & reconciliation** (pending operations, failed chargeable attempts, and conservative cost per completed video).
2. Open **Notifications** (`/notifications`) to see milestone updates, category filters, toast queue settings, and opt-in sound/quiet-mode preferences.
3. Open the seeded job under **Review queue** (`/review`) to demonstrate that **publication remains locked until a human reviewer approves the exact video checksum and release metadata**.
