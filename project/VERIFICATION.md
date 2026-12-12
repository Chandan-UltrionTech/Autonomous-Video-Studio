# VERIFICATION LEDGER

## 2026-12-12 product upgrade verification

| Check | Command | Result |
|---|---|---|
| Backend suite and migrations | `python -m pytest -q --tb=short` with `STUDIO_TEST_POSTGRES_DSN` targeting an isolated PostgreSQL 18.3 cluster | 56 passed in 63.11 s. Includes both SQLite and PostgreSQL migration checks. The temporary server was stopped after the run. |
| Frontend build | `npm --prefix web run build` | TypeScript and production build passed. |
| Browser checks | `npm --prefix web test` | 4 passed. Covers coding model and effort submission and approval tied to the exact asset digest. |
| Static checks | `ruff check backend tests migrations`, `node --check backend/studio/media/web_render_runner.mjs`, `git diff --check` | Passed. |
| Manual and Autopilot render fixtures | `ffprobe -show_entries format=duration:stream=codec_type,codec_name,width,height,r_frame_rate` | Each MP4 is 6 seconds, 720 × 1280 at 24 fps, H.264 video and AAC audio. An extracted frame from each file was visually inspected. |

The local workflow exercises provider HTTP fixtures, real Chromium and FFmpeg, budget pause and continuation of the same OpenAI session, render-only recovery, targeted revision, approval revocation, range playback, source previews, workspace isolation, and persistent notifications. The manual and Autopilot fixture media share a deliberately controlled visual project. Files and probes are in `.studio-data/upgrade-verification-2026-12-12/`.

Live paid managed generation and actual posting were not attempted during this upgrade. The last live attempt below remains the supporting evidence for the billing blocker. OAuth test credentials and authorization are still required for publication. The Python sandbox rejects generated execution without a configured runtime. The Docker Linux engine was unavailable, so a container run remains unverified.

## 2026-12-12 Stage 2 checkpoint

- Baseline `python -m pytest -q` returned 43 passed and one PostgreSQL check skipped.
- New provider regression tests exposed eight failures before the adapter change. Afterward `python -m pytest tests/test_providers.py -q` returned 22 passed, `ruff check backend tests` passed, and `npm --prefix web run build` passed.
- The targeted provider, tenant, and workflow run returned 25 passed, including real Chromium/FFmpeg rendering from a fixture project. The follow-up Claude provider and tenant run returned 24 passed. The Connections build passed after adding the missing PUT verb to the typed client.
- `python -m pytest tests/test_e2e_workflow.py tests/test_migrations.py -q --tb=short` returned 3 passed and the PostgreSQL check skipped. This verified audible WAV byte-range responses and persisted notification reads in the workflow fixture. The frontend build passed with the notification center and production timeline.
- The renderer and workflow checks returned 6 passed after enabling Chromium sandboxing and removing direct host execution for Python. `docker info --format '{{.OSType}}'` could not reach the Docker Desktop Linux engine, so the isolated Python container was not executed. The Stage 1 provider and tenancy tests returned 26 passed after adding the reasoning registry.

**Updated:** 2026-12-11

## Suite Verification (Post-Final Edit)
| Check | Command | Result | Scope / Notes |
|---|---|---|---|
| Backend lint | `.\.venv\Scripts\ruff.exe check backend tests` | PASS | 0 errors |
| Backend tests | `.\.venv\Scripts\python.exe -m pytest -q` | 43 passed, 1 skipped | PostgreSQL branch of `test_migration_immutability` skipped (`STUDIO_TEST_POSTGRES_DSN` unset). Includes `test_v2_dynamic.py` (real Chromium+FFmpeg render, egress blocking, archive security, rerender) and `test_e2e_workflow.py` (`MOCK_ONLY` HTTP providers + real Chromium+FFmpeg render + bounded repair + revision MP4 hash change + approval revocation). |
| Frontend build | `npm --prefix web run build` | PASS | `tsc --noEmit` + `vite build` clean |
| Frontend E2E | `npm --prefix web test` | 4 passed | Playwright against `http://127.0.0.1:4174` with mocked `/api/v1/**` routes |

## Live Cloud Run Evidence (`.studio-data/dynamic-e2e-proof-2026-12-11/afbe299f`)
- **Stage 1 CREATIVE AGENT (`openai` / `gpt-5.4-mini-2026-03-17`):** Observed PASS on `railway` (`8d8b9fe5-9013-440f-bbdf-665781f53d66`), `genre_only` (`373c6893-834e-4090-8dcf-9668152a50f0`, discovered `"April–June 2020 in science"`), and `autopilot` (`0808dc25-70d9-4278-a43d-2094a61da3ab`, discovered `"cm kamal yojana up"` via Google Trends RSS). `firefly` (`176da905`) failed `SPEC_INVALID` before the `max_output_tokens` preset bump (`6500` -> `12000`/`16000`).
- **OpenAI TTS Broker (`gpt-4o-mini-tts`):** Observed PASS synthesizing normalized 48kHz narration WAV stems (`narration_01_scene-1.wav`..`narration_05_scene-5.wav`) for `railway`, `genre_only`, and `autopilot`.
- **Stage 2 VIDEO CODING AGENT (`openai_agents` / `gpt-6-astra`):** Created and ran real sessions `sess_0b2a4ba8aa7338ce806b1baecabca8819492901537560cae71` (`railway`, 139,564 input / 12,572 output tokens, `$0.96`), `sess_063ccef3b4c00dd4806b1baf0c4ec481978b346b5af062ce66` (`genre_only`, 174,453 input / 8,532 output tokens, `$0.93`), and `sess_027bb009002529f6806b1baf1ac3d08196b3d4e3500590000e` (`autopilot`). All 3 turns ended with OpenAI `usage_limit_exceeded`; subsequent `OPENAI_API_KEY` probe returned `HTTP 429 type="insufficient_quota", code="credit_balance_exhausted"`.

## Dynamic Video E2E Proof Matrix (DG-01..DG-10)
| Gate | Status | Evidence |
|---|---|---|
| DG-01 | BLOCKED_EXTERNAL | OpenAI `credit_balance_exhausted` prevented Stage 2 completion. Local `MOCK_ONLY` pipeline + real `web_canvas` Chromium/FFmpeg render verified in `tests/test_e2e_workflow.py`. |
| DG-02 | BLOCKED_EXTERNAL | OpenAI `credit_balance_exhausted` terminated `railway` session `sess_0b2a4ba8aa7338ce806b1baecabca8819492901537560cae71` mid-turn. Stage 1 `director_brief.md` + 5-scene `video_spec.json` + 5 TTS WAV stems persisted in `afbe299f/railway/`. |
| DG-03 | PASS (Isolated Engine) / BLOCKED_EXTERNAL (Cloud Output) | `test_sandbox_executes_web_canvas_project_blocks_egress_and_rerenders` & `test_full_v2_pipeline_with_repair_and_revision` executed `web_canvas` source archives via Playwright Chromium + FFmpeg + `ffprobe` decode QA. Cloud-sourced `project.zip` blocked on OpenAI billing. |
| DG-04 | PASS (TTS Broker + Mixer) / BLOCKED_EXTERNAL (Cloud Audio Code) | Live `gpt-4o-mini-tts` WAV synthesis verified in `afbe299f`; `src/audio_gen.py` + stem ducking + `loudnorm` verified in `test_e2e_workflow.py`. |
| DG-05 | MOCK_ONLY PASS / BLOCKED_EXTERNAL (Live Cloud) | Revision edits code, changes MP4 SHA-256, and revokes prior approval verified in `tests/test_e2e_workflow.py` (`v1 != v2`, publish returns 403). Live cloud revision blocked on OpenAI billing. |
| DG-06 | PARTIAL PASS / BLOCKED_EXTERNAL (Stage 2) | Live genre-only (`science`) and blank Autopilot (`IN`) topic discovery + Stage 1 + TTS succeeded in `afbe299f`; Stage 2 blocked on OpenAI billing. |
| DG-07 | BLOCKED_EXTERNAL | OpenAI Agents API reached `sess_*` before `credit_balance_exhausted`; `ANTHROPIC_API_KEY` / Claude Managed IDs absent. |
| DG-08 | PASS (Config/Render/Stage1) | `CreateVideo` presets & overrides (`reasoning_effort`, `source_budget`, `width`, `fps`, `crf`, `concurrency`) verified in `test_v2_dynamic.py` and `control-room.spec.ts`. |
| DG-09 | BLOCKED_EXTERNAL | Approval-binding, stale-hash rejection, YouTube & Instagram OAuth/upload/permalink flows verified in `test_release_policy.py`, `test_youtube.py`, `test_instagram.py` (`MOCK_ONLY`); live OAuth credentials/test channels absent. |
| DG-10 | PASS (Local Sandbox & Rerender) | Path traversal, zip-bomb, forbidden executable rejection, Playwright `page.route` egress blocking (`evil.example` aborted), and `rerender_authored_project` verified in `test_v2_dynamic.py`. |

## Launch Gate Matrix (LG-01..LG-14)
| Gate | Status | Evidence |
|---|---|---|
| LG-01 | BLOCKED_EXTERNAL | `readiness("openai_agents", probe=True)` and 3 session creations succeeded (`sess_0b2a4ba8aa7338ce806b1baecabca8819492901537560cae71`, etc.) before `429 credit_balance_exhausted`. |
| LG-02 | BLOCKED_EXTERNAL | `ANTHROPIC_API_KEY`, `STUDIO_CLAUDE_AGENT_ID`, `STUDIO_CLAUDE_ENVIRONMENT_ID` not configured. |
| LG-03 | BLOCKED_EXTERNAL | Awaiting OpenAI billing credits or Anthropic credentials to collect live v2 `project.zip`. |
| LG-04 | PASS (`MOCK_ONLY`) / BLOCKED_EXTERNAL (Live) | Full Stage 1 -> Stage 2 -> `web_canvas` MP4 -> QA -> API range playback verified in `test_e2e_workflow.py`; live cloud blocked on OpenAI billing. |
| LG-05 | PASS | `rerender_authored_project` re-renders saved v2 `project.zip` without Stage 1/2 calls (`test_v2_dynamic.py`). |
| LG-06 | PASS | Preset & advanced overrides applied to Stage 1 & render manifest (`test_v2_dynamic.py`, `control-room.spec.ts`). |
| LG-07 | PARTIAL PASS / BLOCKED_EXTERNAL | Live Autopilot trend discovery + Stage 1 + TTS succeeded (`afbe299f`); Stage 2 blocked on OpenAI billing. |
| LG-08 | PASS | Immutable approval tuple, dual-reviewer, RBAC, metadata/hash/revision invalidation verified in `test_release_policy.py` & `test_e2e_workflow.py`. |
| LG-09 | BLOCKED_EXTERNAL | `youtube.py` & `instagram.py` verified via `MOCK_ONLY` HTTP tests (`test_youtube.py`, `test_instagram.py`); live OAuth secrets/test channels absent. |
| LG-10 | PASS | Lease reclamation & session reconciliation verified in `test_release_policy.py` & `test_providers.py`. |
| LG-11 | PASS | Archive scan + Playwright network egress abort (`test_v2_dynamic.py`) + secret isolation (`test_providers.py`). |
| LG-12 | PASS | `connections.py` & `providers/__init__.py` report truthful readiness/blockers; UI renders status badges. |
| LG-13 | PASS | `agent_project.zip`, `production-manifest.json`, `director_brief.md`, logs, `video.mp4`, usage exposed via API & UI. |
| LG-14 | PASS | Outbox idempotency, late approval check, duplicate-release prevention verified in `test_release_policy.py`, `test_youtube.py`, `test_instagram.py`. |
