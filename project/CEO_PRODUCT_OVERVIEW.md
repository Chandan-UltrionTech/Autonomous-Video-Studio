# Autonomous Video Studio — Product, Architecture, Cost & Readiness Overview

## 1. Executive Summary

Autonomous Video Studio (AVS) is a full-stack, workspace-isolated AI video production and editing platform. It turns a short brief, autonomous trend signal, or project references into verified, review-gated short-form videos using **both** custom source-coded animation (`web_canvas` / `python_frame`) and **direct AI video generation** (`Gemini Omni`, `Veo`, `Runway`), unified by a **Canonical Hybrid Video Timeline** and a **natural-language AI Agent Video Editor**.

### Primary Users
- **Nontechnical Creators / Producers:** Create projects, upload references, pick styles/voices, generate clips, edit videos via plain English instructions, compare versions, and submit for approval.
- **Reviewers & Publishers:** Inspect rendered MP4s, technical/creative QA reports, source provenance, and bind exact SHA-256 approvals to destination accounts.
- **Workspace Administrators / Executives:** Manage provider credentials, enforce daily/project budgets, audit usage settlement, and track cost per completed video.

---

## 2. Final System Architecture

```mermaid
flowchart LR
  UI["React + Vite Control Room"] --> API["FastAPI Backend + RBAC + CSRF"]
  API --> DB["PostgreSQL / SQLite (Alembic 0009)"]
  API --> Store["Private Workspace Object Store"]
  API --> Worker["Durable Job & Operation Worker"]
  Worker --> Stage1["Stage 1: Research & Creative Plan (OpenAI / Anthropic / Gemini)"]
  Worker --> Speech["Speech Broker (Realtime / ElevenLabs / Gemini / Azure / Cartesia / Deepgram / Kokoro / Local)"]
  Worker --> Coding["CodingAgentDriver (Managed Agents + Self-Managed OpenAI)"]
  Worker --> VideoGen["VideoGenerationProvider (Gemini Omni / Veo / Runway)"]
  Coding --> Timeline["Canonical Hybrid Timeline Compiler (Playwright + FFmpeg/FFprobe)"]
  VideoGen --> Timeline
  Speech --> Timeline
  Editor["AI Agent Video Editor (Plan -> Validate -> Route -> Execute)"] --> Timeline
  Timeline --> QA["Technical + Creative QA"]
  QA --> Review["Immutable Version & Approval Gate"]
  Review --> Pub["Publisher Worker (YouTube / Instagram)"]
```

### Technology Stack
- **Frontend:** React 19, TypeScript, Vite, TanStack Query, React Router, Lucide Icons, Playwright E2E.
- **Backend:** Python 3.12, FastAPI, Pydantic v2, JSON Schema Draft 2020-12, SQLAlchemy 2.0, Alembic (`0009_studio_completion`).
- **Media & Sandboxing:** Playwright Chromium (strict network egress blocking), FFmpeg / FFprobe 8.1, Pillow, isolated Docker Python runtime (`STUDIO_PYTHON_SANDBOX_IMAGE`).
- **Storage & Security:** Argon2id password hashing, Fernet encrypted workspace credentials, private workspace-scoped object storage, SHA-256 immutable artifact bindings.

---

## 3. Feature Closure Matrix

| Area | Capabilities | Implementation & Verification Status | External Gate / Dependency |
|---|---|---|---|
| Workspace Auth, RBAC, Projects | Login, sessions, roles, workspace budgets, project defaults & caps | **Complete & Locally Verified** | Rotate historical local SQLite admin password under owner authorization |
| Stage 1 Research & Creative Plan | Structured `VideoSpec` + `director_brief.md`, draft review & regeneration | **Complete (Fixture Verified)** | Live API billing/keys per provider |
| Stage 2 Managed Coding Agents | `openai_agents` & `claude_managed` via `CodingAgentDriver` | **Complete (Fixture Verified)** | Billed OpenAI / Anthropic managed account |
| Stage 2 Self-Managed Coding | `self_managed_openai` Responses tool loop, path jail, syntax checks, budget cap | **Complete & Locally Verified** | Live OpenAI key for live generation & benchmark comparison |
| Direct AI Video Generation | `gemini_omni`, `veo`, `runway` adapters, `ProviderOperation` lifecycle, immediate ephemeral ingest | **Complete (HTTP/FFmpeg Fixture Verified)** | Authorized Gemini Omni, Veo, and Runway keys & spend |
| Canonical Hybrid Timeline | Frame-exact schema `1.0.0`, mixed `source_coded` + `video_clip` + `image` + `overlay` + `narration` + `xfade` + `loudnorm` | **Complete & Locally Verified (Real MP4 Decoded)** | None for local compilation |
| AI Agent Video Editor | NL planning, deterministic/audio/source/generative routing, optimistic concurrency, version comparison & restore | **Complete & Locally Verified (Real MP4 Decoded)** | Live provider keys only for live LLM/generative routes |
| Speech & Multi-Provider Audio | 7 adapters + local fallback, voice browser, auditions, casting, consent-gated custom voices, scene regen | **Complete (Fixture Verified)** | Live provider keys or allowlisted Kokoro host |
| References & Semantic Analysis | Bounded PNG/MP4/WAV/MP3 ingest, versioned interpretations, auto semantic draft, scene assignments, authorized clip reuse | **Complete (API/Unit Verified; Docker image tested previously)** | Running Linux Docker daemon for container smoke tests |
| Cost Accounting & Settlement | Workspace/project filters, CSV, managed reconciliation, `settlement` summary, null for unknown costs | **Complete & Locally Verified** | Live provider billing verification |
| Notifications & Sound | Multi-event deduplicated toast queue, category filters, opt-in Web Audio chimes, quiet mode | **Complete & Browser Verified** | None |
| Creative & Technical QA | FFprobe/FFmpeg full decode, black/silence/clipping checks, caption/transition creative QA + repair suggestions | **Complete & Locally Verified** | Subjective quality requires human review |
| Publishing (YouTube / Instagram) | OAuth PKCE/state, exact-hash approval lock, idempotent outbox | **Complete (HTTP Fixture Verified)** | Real OAuth apps & authorized test channels |
| CEO Demo & Handoff | `seed-ceo-demo` command, playable hybrid + edited MP4s, walkthrough guide | **Complete & Locally Verified** | Offline fixture disclosure preserved |

---

## 4. Cost Model & Reconciliation Rules

1. **Separated Cost Concepts:**
   - **Authorized Reservations:** Cumulative `Job.reserved` ceilings checked at admission against workspace daily limits and project caps.
   - **Provider-Reported Charges:** Authoritative spend returned by a provider (`basis="provider_reported"`).
   - **Observed / Estimated Spend:** Token-rate or duration-rate calculations (`basis="observed"` or `"estimated"`).
   - **Unavailable (`null`):** Never treated as `$0.00`. Missing pricing keeps `cost_per_completed_video_usd = null` with `cost_per_video_status = "incomplete_pricing"`.
2. **Idempotent Ledger Updates:** Managed coding sessions and direct video operations reconcile into a single `Usage` record keyed by `managed_usage_id` / `operation_id`, retaining `charge_observations` history without double-counting.
3. **Cheapest-Route Editing:** Deterministic timeline edits (trim, transition, caption styling, volume, overlay) execute locally via FFmpeg at **$0.00** provider cost instead of invoking generative models.

---

## 5. Production Release Readiness & External Gates

**Current Release Status: Locally Validated and CEO-Demo Ready**

To promote from **Locally Validated & CEO-Demo Ready** to **Production Release Validated**, complete these explicit external operator gates:
1. **Credential Rotation:** Run `python -m studio rotate-admin-password --workspace <slug> --email <admin-email>` on any installation that retains the historical local account.
2. **Target Runtime & Docker Image:** Run `docker build --target runtime --tag avs-continuation-runtime:local .` and verify `AVS_TEST_REFERENCE_CONTAINER=1 pytest tests/test_references.py` on the target Linux host.
3. **Authorized Live Provider Runs:** Configure billed API keys (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `RUNWAYML_API_SECRET`, speech keys) and execute capped live runs for research, managed/self-managed coding comparison, and direct video generation.
4. **Authorized Channel Publishing:** Configure `GOOGLE_OAUTH_CLIENT_ID/SECRET` and `INSTAGRAM_APP_ID/SECRET` and verify one human-approved upload per platform.
5. **PostgreSQL Deployment:** Run `alembic upgrade head` (head: `0009_studio_completion`) against the production PostgreSQL database after taking a paired database + object-store backup.
