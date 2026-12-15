## QA final assembly recovery (2026-12-15)

- Before the fix, `python -m pytest -q tests/test_workstream4_specialist_skills_workflow.py -k production_timeline --tb=short` failed as expected on the migrated SQLite schema. The immutable media trigger rejected `UPDATE versions SET provenance`.
- A network-disabled replay on SQLite backups of the production job and its LangGraph checkpoints reached `awaiting_review` with version 1. The stored MP4 matched SHA-256 `53601d1b195546f5024ae033e807e5e50573d22f6e97cf9e1a835d2b2a1e94fd`.
- Replayed the live local job with network connections blocked. The final hash matched the copied replay, and the provider operation and publication counts were unchanged. `ffmpeg -v error -xerror -i <checkpoint MP4> -f null -` completed successfully. FFprobe on the stored MP4 reported H.264 at 720×1280, AAC audio and 45.000000 seconds. The delivery outbox completed with one export-only variant.
- `python -m pytest -q tests/test_workstream4_specialist_skills_workflow.py tests/test_migrations.py tests/test_phase_a_reliability.py tests/test_production_recovery_matrix.py --tb=short -ra` passed 12 tests in 124.55 seconds. Two optional PostgreSQL tests were skipped because `STUDIO_TEST_POSTGRES_DSN` was unset. Ruff passed on the changed production graph and test.

## Offline speech and benchmark checkpoint (2026-12-15)

- Project References → Reference guidance → Transcribe locally generates a reviewable speech draft, estimated pace and segment gaps for normalized audio. The local English medium.en model recovered both sentences from a Windows SAPI test recording at 109 estimated words/minute. Only reviewed guidance is saved explicitly. Deployment requires Whisper, cached weights and FFmpeg on the API host. General sound classification and embedded MP4 speech are outside this WAV path.
- `npm --prefix web run build` passed. `uv run --frozen python -m pytest -q tests/test_references.py tests/test_paid_intelligence.py tests/test_phase_f_publishing.py tests/test_concurrency_and_finance.py --tb=short` passed 18, skipped four Docker and one PostgreSQL case. `pytest -q tests/test_references.py -k fixture` passed the additional tenant and MIME denial checks.
- `python quality/local_cases.py` produced eight authored local fixtures with distinct scenarios and SAPI speech. All eight decoded fully via FFmpeg. FFprobe records and hashes are in `.studio-data/local-cases/results.json`. Three samples per video were reviewed in `.studio-data/local-cases/review.png`. All narration stems fit their slots. The long examples have substantial pauses. These fixtures exercise technical output. Managed creative performance remains unmeasured.
- No paid calls or pilot actions. Docker was unavailable for a fresh status check. Manual and scheduled managed runs, billing comparison, blind review and approved OAuth publication still require external authorization or credentials.

## Creative Intelligence V2 — Follow-up evidence (2026-12-15)

| Check | Evidence |
|---|---|
| Catalog license integrity | `uv run --frozen python -m pytest -q tests/test_licensed_coding_assets.py --tb=short` passed 3 tests, including an attempted CC0 substitution for a CC-BY asset and rejection of previously imported records without upstream verification. |
| Docker media inspection and rollout settings | `uv run --frozen python -m pytest -q tests/test_references.py tests/test_workstream4_specialist_skills_workflow.py --tb=short` with `AVS_TEST_REFERENCE_CONTAINER=1` and the locally pinned sandbox image passed 10 tests with zero skips. |
| PostgreSQL migration, reliability, checkpointing and recovery | `uv run --frozen python -m pytest -q tests/test_migrations.py tests/test_phase_a_reliability.py tests/test_phase_g_langgraph_default.py tests/test_phase_h_i_j_ops.py -k postgres` with an isolated `STUDIO_TEST_POSTGRES_DSN` passed 4 tests and deselected 9. The disposable instance was stopped. |
| Frontend unit | `npm --prefix web run test:unit -- --maxWorkers=2 --testTimeout 20000` passed 22 tests across 10 files. |
| Frontend build | `npm --prefix web run build` passed TypeScript and Vite. Vite reported a bundle-size warning. |
| Browser | `npm --prefix web test -- --reporter=list` passed 14 Playwright tests, including catalog search, license display, strict import payload, and refresh of the project reference list. |
| Graph registry and intelligence operations | `uv run --frozen python -m pytest -q tests/test_paid_intelligence.py tests/test_graph_version_registry.py --tb=short` passed 11 tests with local test doubles for provider calls. |
| Static | Ruff passed on the changed backend and tests. |
| Pilot | `docker inspect` reported the pilot worker `exited` with `restart_count=0`. No paid calls made in this follow-up. |
| Benchmark scope | The eight-case report validates aggregation. The separate playback proof verifies a sample authored render. Case-by-case authored render and review evidence remains open. |

## Creative Intelligence V2 — Workstream 5: Local Release Evidence (2026-12-15)

| Check | Classification | Evidence |
|---|---|---|
| Static lint (`ruff`) & Alembic check | PASS (`LOCAL_VERIFIED`) | `.\.venv\Scripts\ruff.exe check backend tests migrations` -> `All checks passed!`; `.\.venv\Scripts\alembic.exe check` -> `No new upgrade operations detected.` (`0018_intelligence_finance`). |
| Backend migrations, reliability, release policy, source export, UX API, benchmarks & LangGraph recovery | PASS (`LOCAL_VERIFIED`, 2 skipped) | `.\.venv\Scripts\python.exe -m pytest -q --tb=short -ra tests/test_migrations.py tests/test_phase_a_reliability.py tests/test_release_policy.py tests/test_source_export.py tests/test_ux_redesign_api.py tests/test_phase_c_d_benchmarks.py tests/test_studio_completion.py tests/test_langgraph_multi_agent.py tests/test_langgraph_recovery_and_scenarios.py` -> **30 passed, 2 skipped in 910.05s** (PG cases skipped with `STUDIO_TEST_POSTGRES_DSN` unset). |
| Coding lifecycle, security, research gate, editor, timeline, media & specialist context | PASS (`LOCAL_VERIFIED`, 2 skipped) | `.\.venv\Scripts\python.exe -m pytest -q --tb=short -ra tests/test_phase_b_coding_lifecycle.py tests/test_phase_e_autopilot.py tests/test_phase_g_langgraph_default.py tests/test_phase_h_i_j_ops.py tests/test_research_evidence_gate.py tests/test_research_policy.py tests/test_specialist_context.py tests/test_graph_version_registry.py tests/test_ai_editor.py tests/test_creative_critic_sampling.py tests/test_hybrid_timeline.py tests/test_media.py tests/test_self_managed_coding.py` -> **40 passed, 2 skipped in 212.73s** (PG cases skipped without `STUDIO_TEST_POSTGRES_DSN`). |
| Frontend unit (`Vitest`), TypeScript/Vite build & Playwright E2E | PASS (`LOCAL_VERIFIED`) | `npm --prefix web run test:unit -- --maxWorkers=2` -> **10 files, 22 passed (`32.30s`)**; `npm --prefix web run build` -> clean (`1.75s`); `npm --prefix web test -- --reporter=list` -> **13 passed (`1.3m`)**. |
| Local benchmark render, FFprobe/FFmpeg decode & licensed source lineage | PASS (`LOCAL_VERIFIED`) | Executed `render_authored_project` (`web_canvas` + `synthesize_narration_stems`) + `ffprobe` (`h264 720x1280` + `aac`, `4.000000s`) + `ffmpeg -v error -xerror -f null -` full decode (`mp4_sha256=f362885f837269ff1450c8d558a1e108a89373b2135d1f4013d4f536132ff785`), verified `authorized_asset_inventory.json` (`BioLab CC-BY`, `CC-BY-4.0`, `https://commons.wikimedia.org/wiki/File:Glow.png`), and built `build_comparison_report` across 8 `BENCHMARK_CASES` (`cases_run=8`, `render_successes=8`, `qa_passes=8`, `live_savings_unmeasured=True`). |
| Pilot safety & worker state | PASS (`LOCAL_VERIFIED`) | Zero active Python worker processes; `.studio-data/studio.db` reports `leases=0`, `active_jobs=[]`; pilot job `4575628b-bed3-4640-afa5-32eb81572387` untouched. |
| Live managed runs, blind comparison, live spend reconciliation & OAuth publish | `DEFERRED / BLOCKED_EXTERNAL` | Explicitly deferred under user pilot-pause and zero-spend constraints (requires live funded keys & owner-authorized OAuth channels). |

## Creative Intelligence V2 — Workstream 4: Specialists, Skills & Workflow Completions (2026-12-15)

| Check | Classification | Evidence |
|---|---|---|
| Static lint (`ruff`) | PASS (`LOCAL_VERIFIED`) | `.\.venv\Scripts\ruff.exe check backend tests migrations` -> `All checks passed!`. |
| Rollout controls, genre routing, dialogue timing, timelines & role-scoped skills | PASS (`LOCAL_VERIFIED`) | `.\.venv\Scripts\python.exe -m pytest -v tests/test_workstream4_specialist_skills_workflow.py tests/test_screenwriter_dialogue.py tests/test_skills_platform.py tests/test_skill_source.py --tb=short` -> **13 passed in 34.60s**. Covers canary rollout fallback, blocked feature flags, `max_repair_cycles` cap, prompt heuristic rubric scoring, `documentary`/`fiction`/`tutorial`/`brand_mascot` genre routing, multi-turn `AudioPlan` offsets & duration reconciliation, validated `production_timeline` `CreativeArtifact` persistence without premature `TimelineRevision`, and approved `.yaml`/`.vtt`/`.srt`/safe `.svg` role-scoped skill delivery while withholding unsafe SVG scripts & `scripts/`. |

## Creative Intelligence V2 — Workstream 3: Deeper Audiovisual Reference Analysis (2026-12-15)

| Check | Classification | Evidence |
|---|---|---|
| Static lint (`ruff`) | PASS (`LOCAL_VERIFIED`) | `.\.venv\Scripts\ruff.exe check backend tests migrations` -> `All checks passed!`. |
| Audiovisual probing, hash-keyed reuse, rights & Director pre-call guidance | PASS (`LOCAL_VERIFIED`, 4 skipped) | `.\.venv\Scripts\python.exe -m pytest -v tests/test_paid_intelligence.py tests/test_references.py --tb=short` -> **10 passed, 4 skipped in 13.95s** (`tests/test_references.py` Docker container cases skipped without `AVS_TEST_REFERENCE_CONTAINER`). Covers local FFmpeg MP4+WAV motion/cut-rhythm/audio-cadence extraction, consented visual+audio analysis, explicit `measured_observations`/`model_inferences`/`limitations`/`consent_and_rights` persistence, exact `asset_sha256` reuse & stale-hash exclusion, and pre-call Director guidance injection. |

## Creative Intelligence V2 — Workstream 2: Preview Coverage & Repair Routing (2026-12-15)

| Check | Classification | Evidence |
|---|---|---|
| Static lint (`ruff`) | PASS (`LOCAL_VERIFIED`) | `.\.venv\Scripts\ruff.exe check backend tests migrations` -> `All checks passed!`. |
| Preview profiles, execution paths & bounded repair routing | PASS (`LOCAL_VERIFIED`) | `.\.venv\Scripts\python.exe -m pytest -v tests/test_source_repair_plan.py tests/test_preview_and_repair_routing.py --tb=short` -> **4 passed in 134.06s**; `.\.venv\Scripts\python.exe -m pytest -v tests/test_production_recovery_matrix.py --tb=short` -> **3 passed in 95.74s**. Covers `fast`/`balanced`/`studio` preview profiles, `hybrid`/`auto`/`self_hosted`/`cloud`/`scene_parallel` routes, cache replay, actionable preview/scene failure -> bounded repair with `prior_sources` + unaffected scene/audio preservation, immutable v1->v2 approval revocation, restart/retry, budget exhaustion (`QUOTA_EXCEEDED`), and unsupported route/profile/engine/workflow rejection. |

## Creative Intelligence V2 — Workstream 1: Licensed Catalog Sourcing (2026-12-15)

| Check | Classification | Evidence |
|---|---|---|
| Static lint (`ruff`) | PASS (`LOCAL_VERIFIED`) | `.\.venv\Scripts\ruff.exe check backend tests migrations` -> `All checks passed!`. |
| Licensed catalog sourcing, exclusions, isolation & Stage 2 export | PASS (`LOCAL_VERIFIED`, 4 skipped) | `.\.venv\Scripts\pytest.exe -v tests/test_licensed_coding_assets.py tests/test_references.py` -> **6 passed, 4 skipped** (`tests/test_references.py` Docker container cases skipped without `AVS_TEST_REFERENCE_CONTAINER`). Covers Openverse/Wikimedia catalog search & acquire, NC/all-rights-reserved exclusion, SSRF IP block, SHA-256 mismatch `409`, `inspiration_only` exclusion, cross-workspace isolation (`404`/`REFERENCE_MEDIA_CHANGED`), asset tamper failure, and Chromium Stage 2 `authorized_asset_inventory.json` / `render_manifest.json` lineage. |

## Worker Checkpoint Diagnostics & Stale-Worker Hardening (2026-12-15)

| Check | Classification | Evidence |
|---|---|---|
| Static lint (`ruff`) & Alembic check | PASS (`LOCAL_VERIFIED`) | `.\.venv\Scripts\ruff.exe check backend tests migrations` -> `All checks passed!`; `.\.venv\Scripts\alembic.exe check` -> `No new upgrade operations detected.` (`0018_intelligence_finance`). |
| Targeted backend reliability, migrations, recovery & API tests | PASS (`LOCAL_VERIFIED`, 2 skipped) | `.\.venv\Scripts\python.exe -m pytest -q tests/test_phase_a_reliability.py tests/test_migrations.py tests/test_production_recovery_matrix.py tests/test_ux_redesign_api.py --tb=short` -> **14 passed, 2 skipped** (PostgreSQL tests skipped with `STUDIO_TEST_POSTGRES_DSN` unset; includes new `test_worker_checkpoint_diagnostics_db_lock_retry_and_schema_drift`). |
| Frontend unit tests (`Vitest` + RTL) | PASS (`LOCAL_VERIFIED`) | `npm --prefix web run test:unit -- --maxWorkers=2` -> **10 files passed, 22 tests passed in 31.33s** (includes new `INTERNAL_ERROR` & `TRANSIENT_DB_LOCK` mapping assertions in `error-messages.test.ts`). |
| TypeScript & Vite production build | PASS (`LOCAL_VERIFIED`) | `npm --prefix web run build` -> `tsc --noEmit` 0 errors; `vite build` clean in `2.38s`. |
| Live SQLite worker startup check | PASS (`LOCAL_VERIFIED`) | Terminated stale worker `PID 6376`/`12236`; ran `python -m studio.worker --once` with `.env` loaded against `.studio-data/studio.db` -> exit code `0`, 0 active/stale leases. |

## Creative Control Room UX Redesign Verification (2026-12-15)

| Check | Classification | Evidence |
|---|---|---|
| Static lint (`ruff`) & Alembic check | PASS (`LOCAL_VERIFIED`) | `.\.venv\Scripts\ruff.exe check backend tests migrations` -> `All checks passed!`; `.\.venv\Scripts\alembic.exe heads` -> `0016_ux_redesign_foundations (head)`; `alembic check` -> `No new upgrade operations detected.` |
| Frontend unit tests (`Vitest` + RTL) | PASS (`LOCAL_VERIFIED`) | `npm --prefix web run test:unit` -> **10 files passed, 21 tests passed in 9.92s** (`status-presentation`, `error-messages`, `time`, `HomePage`, `MyVideosPage`, `ProjectsPages`, `CreateVideoPage`, `VideoProductionPage`, `ProviderSetupSheet`, `UsagePage`). |
| TypeScript & Vite production build | PASS (`LOCAL_VERIFIED`) | `npm --prefix web run build` -> `tsc --noEmit` 0 errors; `vite build` clean in `1.10s`. |
| Playwright E2E, Axe WCAG 2.2 AA, responsive & screenshots | PASS (`LOCAL_VERIFIED`) | `npm --prefix web test -- --reporter=list` -> **7 passed in 55.6s** (`control-room.spec.ts` 5 specs + `ux-redesign-audit.spec.ts` 2 specs); verified 0 serious/critical Axe violations, 0 pill radii (`border-radius >= 99`), `<=2px` horizontal overflow across `320/390/640(200%)/768/1024/1280/1440/1920px`, zero N+1 `GET /videos/{id}` per thumbnail card across 105 videos, and 24 screenshots in `test-results/ux-screenshots/`. |
| Real FastAPI + built Vite + Chromium/FFmpeg MP4 E2E (PG 18.3) | PASS (`LOCAL_VERIFIED`) | `tests/test_phase_k_real_browser_e2e.py` against disposable PostgreSQL 18.3 (`port 55438`) -> **1 passed in 35.36s** (`videoDims: 1080x1920 6s`, safe-zone toggle, SHA-256 approval, `mobileScrollWidth: 390`). |
| Full backend suite on disposable PostgreSQL 18.3 | PASS (`LOCAL_VERIFIED`, 4 skipped) | `STUDIO_TEST_POSTGRES_DSN=postgresql+psycopg://postgres@127.0.0.1:55439/avs_test` `pytest -q --tb=short -ra` (paid keys unset) -> **160 passed, 4 skipped in 892.74s** (`tests/test_references.py` Docker container cases skipped because `AVS_TEST_REFERENCE_CONTAINER=1` was not set). |
| Paid cloud AI execution & OAuth social publishing | `BLOCKED_EXTERNAL` | Requires owner-funded provider credentials and authorized YouTube/Instagram OAuth test channels. Never fabricated in UI or tests. |

## LangGraph research evidence checkpoint

The regressions exercise publisher diversity, the topic gate, and the bounded follow-up through AVS's existing sources. The runtime Firecrawl path was removed after the scope correction. The previous full-suite result below predates that correction.

Post-correction `uv run --no-sync python -m pytest tests/test_research_evidence_gate.py tests/test_phase_e_autopilot.py tests/test_langgraph_multi_agent.py -q --tb=short` returned 12 passes in 85.06 seconds. Two additional checkpoint and fact-check recovery tests passed in 22.45 seconds. The backend, tests and migrations passed Ruff, and the backend source and deployment configuration contained no Firecrawl runtime references. No paid AVS run was started.

The targeted command `uv run --no-sync python -m pytest tests/test_research_evidence_gate.py tests/test_phase_e_autopilot.py tests/test_langgraph_multi_agent.py tests/test_langgraph_recovery_and_scenarios.py -q --tb=short` returned 17 passes in 134.54 seconds. The run exercised the local Stage 2 fixture and confirmed that insufficient evidence never started a coding session.

The full command `uv run --no-sync python -m pytest -q --tb=short -ra` returned **159 passed, zero failed or skipped in 820.34 seconds**. The test process used disposable PostgreSQL 18.3 on loopback port 55447 and enabled the Docker reference inspector with `AVS_TEST_REFERENCE_CONTAINER=1` and image `sha256:290949d026aef1532aeed08a6312ec9cdf8e10354b765f14593ce1abcaf50f6c`. Paid provider credentials were removed from the test process environment. `uv run --no-sync ruff check backend tests migrations` passed.

## December 14 Stage 1 reliability checkpoint

- **Saved-checkpoint recovery** `uv run --no-sync python -m pytest tests/test_production_recovery_matrix.py::test_fact_check_contract_upgrade_can_retry_only_a_known_invalid_result tests/test_production_recovery_matrix.py::test_fault_injection_ambiguous_dispatch_idempotent_billable_and_midjob_skill_pinning tests/test_langgraph_multi_agent.py::test_langgraph_production_pipeline_interrupt_resume_and_security -q --tb=short` returned 4 passes in 18.30 seconds. The migration regression preserved the original failed operation, rejected an ambiguous dispatch, and replayed a successful new result without a duplicate call.
- **Authorized live retry** Swiggy job `37842f0e-4623-4986-9add-3c678d38cb6c` entered attempt 3 at 10:15 a.m. IST and reached review at 10:21 a.m. GPT-5.4 mini completed fact-checking with four claims supported by supplied excerpts. The OpenAI Agents session used `gpt-6-sol` and produced an executable project with eight scene scripts. Studio QA recorded `passed=true` and `authored_source_verified=true`. The persisted MP4 matched SHA-256 `791ce83b931e04df22e2ef6698a9efa1e2272e42b961cd1193cf0c437e715ecf`. FFprobe reported 45.000 seconds at 720×1280 and 30 fps, with H.264 video and AAC audio. FFmpeg fully decoded both streams and the Studio preview advanced past eight seconds. Version 1 has zero publications.
- **Retry cost evidence** The ledger recorded $0.35 reported by managed coding and $0.017965 in Stage 1 estimates. The public tariff for the eight narration operations was unavailable, so the recorded $0.367965 is a partial amount.

- **Baseline** `uv run --no-sync python -m pytest tests/test_creative_plan.py tests/test_phase_e_autopilot.py tests/test_self_managed_coding.py -q --tb=short` reproduced four failures with seven passes. A tracing run identified the self-managed fixture's legacy prompt split as the source of its `IndexError`.
- **Regression before fix** `uv run --no-sync python -m pytest tests/test_providers.py::test_stage1_enforces_original_schema tests/test_providers.py::test_structured_output_error_hides_untrusted_map_keys_and_values tests/test_langgraph_multi_agent.py::test_langgraph_production_pipeline_interrupt_resume_and_security -q --tb=short` reproduced three failures, including `SPEC_INVALID` before the plan-review gate.
- **Focused verification** `uv run --no-sync python -m pytest tests/test_providers.py tests/test_langgraph_multi_agent.py::test_langgraph_production_pipeline_interrupt_resume_and_security tests/test_creative_plan.py tests/test_phase_e_autopilot.py tests/test_self_managed_coding.py -q --tb=short` returned 39 passes in 48.76 seconds. An isolated coding-session fixture received the staged spec and brief, then a real local renderer produced an MP4 for review. The invalid-response case saved the redacted validation error and started zero coding sessions.
- **MP4 inspection** `ffprobe -v error -show_entries stream=codec_name,width,height:format=duration -of json <fixture-video>` reported 6.000 seconds, 720×1280 H.264 video and AAC audio. `ffmpeg -v error -xerror -i <fixture-video> -map 0:v -map 0:a? -f null -` decoded both streams successfully.
- **Full backend suite** `uv run --no-sync python -m pytest -q --tb=short -ra` returned **155 passed, zero failed or skipped in 928.07 seconds**. The run used PostgreSQL 18.3 at `STUDIO_TEST_POSTGRES_DSN=postgresql+psycopg://postgres@127.0.0.1:55447/postgres`, `AVS_TEST_REFERENCE_CONTAINER=1`, and `STUDIO_PYTHON_SANDBOX_IMAGE=sha256:290949d026aef1532aeed08a6312ec9cdf8e10354b765f14593ce1abcaf50f6c`.
- **Lint** `uv run --no-sync ruff check backend tests migrations` passed. Including `compress.py` reports the existing unused variable `path_str` at line 45.

## Production remediation checkpoint

The independent baseline was 106 backend passed, 5 failed, and 6 skipped. The five failures exercised a historical ZIP API. Initial remediation verification with PostgreSQL returned 113 passed and 4 Docker skips. Subsequent Docker reference verification returned 7 passed including all 4 container cases. Latest browser suite passed all 22 tests and the production build completed. The final combined backend run with PostgreSQL 18 and the Linux sandbox returned **119 passed, zero skipped in 492.21 seconds**. Later focused checks covered the remaining finance, publishing, review and quote UX changes. PostgreSQL backup/restore matched three jobs, three holds, 3,000,000 micro-USD and three movements.

The authored-source media fixture produced and fully decoded portrait and landscape H.264 MP4s. The isolated Compose stack reported the API ready and restarted its worker and publisher, while its worker reported the render prerequisites missing. See [Production hardening report](PRODUCTION_HARDENING_REPORT.md) for commands and gate assessment.

# VERIFICATION LEDGER

## Production Readiness Checkpoints 7 & 8 — Final Suite (2026-12-13)

| Check | Classification | Evidence |
|---|---|---|
| Static lint (`ruff`) | PASS (`LOCAL_VERIFIED`) | `uv run --no-sync ruff check backend tests migrations compress.py` -> `All checks passed!` (0 errors). |
| Typecheck & Vite build | PASS (`LOCAL_VERIFIED`) | `npm --prefix web run build` -> `tsc --noEmit` clean; `vite build` `✓ built in 503ms`. |
| Playwright browser E2E & responsive | PASS (`LOCAL_VERIFIED`) | `npm --prefix web test` -> **22 passed in 32.3s** (desktop, tablet 768px, mobile 390px, keyboard navigation, multi-platform creation + quote, safe-zone deliveries board, usage scenario planner incl. null `cost_per_successful_video_usd` rendering `'Unavailable'`, skills library tabs, operations capacity). |
| Complete backend pytest suite + PostgreSQL 18 | PASS (`LOCAL_VERIFIED`, 4 skipped) | `STUDIO_TEST_POSTGRES_DSN=postgresql+psycopg://postgres@127.0.0.1:55433/avs_test uv run --no-sync python -m pytest -v --tb=short` -> **113 passed, 4 skipped in 432.65s**. Skipped 4 Docker container tests in `tests/test_references.py` (`test_image_upload_normalization_preview_and_tenant_checks[docker]`, `test_timed_reference_upload_with_real_container[video-mp4|audio-wav|audio-mp3]`) because Linux Docker daemon is not active locally. |
| Live paid Stage 1 / Stage 2 / TTS / OAuth publishing | `BLOCKED_EXTERNAL` | Requires explicit spend authorization, funded provider keys (`ANTHROPIC_API_KEY` empty), and OAuth test channels (`INSTAGRAM_APP_ID`/`SECRET` empty, Google OAuth test consent). Never mocked or fabricated. |

## Production Readiness Checkpoints 3–6 (2026-12-13)

| Check | Classification | Evidence |
|---|---|---|
| Multi-platform reflow, byte reuse & partial publish | PASS | `uv run --no-sync python -m pytest -v tests/test_multiplatform_delivery.py` -> **1 passed in ~18s** (real Chromium+FFmpeg 1080x1920 & 1920x1080 source reflow circle ratio `0.94..1.06` vs naive stretch `>2.5`; identical MP4 SHA-256 across IG Reels & YT Shorts; faststart; scoped metadata revocation; IG published + YT failed then retried without repeating IG). |
| User-owned Agent Skills security & lifecycle | PASS | `uv run --no-sync python -m pytest -v tests/test_skills_platform.py` -> **1 passed** (ZIP/MD import & byte-identical export, traversal/symlink/nested-zip rejection, `instruction_only` enforcement, injection flagging, dry-run test, tenant isolation, mid-job SHA-256 pinning). |
| LangGraph fault injection & budget-bounded critic | PASS | `uv run --no-sync python -m pytest -v tests/test_production_recovery_matrix.py` -> **2 passed in 37.46s** (ambiguous `dispatching` blocks blind retry; replay reuses 1 `BillableEvent`; mid-job skill archive keeps v1 SHA-256; full LangGraph E2E with critic stops within reservation ceiling & materializes delivery set). |

## Production Readiness Checkpoints 1 & 2 (2026-12-13)

| Check | Classification | Evidence |
|---|---|---|
| Alembic migration `0011_production_readiness` (SQLite + PG 18) | PASS | `STUDIO_TEST_POSTGRES_DSN=postgresql+psycopg://postgres@127.0.0.1:55433/avs_test uv run --no-sync python -m pytest -v tests/test_migrations.py` -> **2 passed in 8.34s** (`sqlite` + `postgresql` upgrade, `alembic check`, downgrade to `0004`, re-upgrade, `alembic check`). |
| Concurrency, PG row locks, quotes & reconciliation | PASS | `STUDIO_TEST_POSTGRES_DSN=postgresql+psycopg://postgres@127.0.0.1:55433/avs_test uv run --no-sync python -m pytest -v tests/test_concurrency_and_finance.py` -> **3 passed in 3.53s** (16 concurrent PostgreSQL enqueues capped at 2/$2.00; cross-workspace non-blocking writes; 8-worker claim with 0 duplicates; lease reclamation; non-double-counted reconciliation). |
| Lint (`ruff check`) | PASS | `uv run --no-sync ruff check backend tests/test_concurrency_and_finance.py` -> `All checks passed!`. |

## Production Readiness Baseline & Checkpoint 0 (2026-12-13)

| Check | Classification | Evidence |
|---|---|---|
| Static lint & Alembic head | PASS | `uv run --no-sync ruff check backend tests migrations` -> `All checks passed!`; `uv run --no-sync alembic heads` -> `0010_multi_agent_langgraph (head)`. |
| Frontend build & Playwright | PASS | `npm --prefix web run build` clean (`tsc --noEmit` + Vite); `npm --prefix web test` -> **19 passed** in 31.0s. |
| Baseline pytest (pre-fix) | PARTIAL | `uv run --no-sync python -m pytest -q --tb=short` -> 100 passed, 5 skipped, 5 failed (all 5 in `tests/test_source_export.py` due to overwritten `compress.py`). |
| Source export fix | PASS | Restored fail-closed `compress.py`; `uv run --no-sync python -m pytest -q tests/test_source_export.py` -> **5 passed** in 1.71s. |

## LangGraph narration-only revision

| Check | Classification | Evidence |
|---|---|---|
| Audio-only revision and legacy coverage | PASS | `uv run --no-sync python -m pytest -q --tb=short tests/test_langgraph_recovery_and_scenarios.py::test_langgraph_crash_recovery_resumes_without_reexecuting_completed_specialists tests/test_voice_integration.py tests/test_v2_dynamic.py` reported 7 passed in 30.54 s. The graph test used a fresh worker for each resumed checkpoint and verified matching encoded video, changed audio, revised caption text, preserved non-target stems, exact lineage, and no new agent runs. |
| Media evidence | PASS | The exported fixture proof under `.studio-data/closure-evidence-2026-12-13/evidence.json` contains five immutable MP4s and source bundles with job IDs, run IDs, usage classifications and SHA-256 hashes. Each passed FFprobe and complete FFmpeg audio and video decoding. |
| Visual spot check and exported source replay | PASS | Inspected FFmpeg contact sheets from the revised manual and two-scene fixture MP4s. The samples show the intended pulsing shape and the revised first-scene title. Re-executed the saved narration revision `project.zip` with `rerender_authored_project`, confirmed updated caption text and decoded the new MP4 end to end. |
| Full backend | PASS | `uv run --no-sync python -m pytest -q --tb=short` reported 110 passed in 327.95 s on the final code with temporary PostgreSQL 18.3 and Docker-backed reference tests. The preceding run also passed 110 tests in 328.08 s. |
| Browser | PASS | `npm --prefix web run build` and `npm --prefix web test` passed. Playwright reported 19 tests in 27.3 s. |
| Real API and browser | PASS | Served the built frontend and real FastAPI app together on loopback with a disposable copy of the SQLite fixture and its stored outputs. Edge signed in, opened specialist activity, played the revised MP4 and switched to the prior version. The real asset endpoint returned a 1,024-byte HTTP 206 range and the full download matched the exact recorded SHA-256. The final smoke run exited 0. |

## Recoverable edit execution

| Check | Classification | Evidence |
|---|---|---|
| Delayed generation and source recovery | PASS | `uv run --no-sync python -m pytest -q --tb=short tests/test_ai_editor.py tests/test_self_managed_coding.py tests/test_video_generation.py` reported 8 passed in 75.19 s. Fixture transport confirmed repeated 202 responses, one upstream submission, one resulting revision, verified MP4 decode and completed source reuse after a local interruption. |
| Stale base and cost settlement | PASS | `uv run --no-sync python -m pytest -q --tb=short tests/test_ai_editor.py tests/test_usage_analytics.py` reported 3 passed in 52.43 s. A late clip preserved the existing timeline and remained available in project media. |
| Ambiguous source dispatch | PASS | The isolated self-managed marker test passed in 1.85 s. A crash after intent produced a recoverable attempt and a repeat dispatch was rejected. |
| Browser edit processing | PASS | The focused Playwright editor fixture passed in 11.2 s, covering reopen while processing and display of the completed version. |

## Narration, edit planning and reference verification

| Check | Classification | Evidence |
|---|---|---|
| Baseline | PASS | Alembic still reports head `0010_multi_agent_langgraph`. The attached closure brief matched the previous copy by SHA-256. |
| Graph narration and recovery | PASS | The initial focused graph, speech and voice integration suite passed 15 tests. The new fault injection recovered completed bytes without a second synthesis, blocked replay after a lost response and rejected over-budget work before dispatch. |
| Narration backend regression | PASS | `uv run --no-sync python -m pytest -q --tb=short` reported 109 passed in 421.56 s with disposable PostgreSQL and Docker-backed reference inspection. |
| Edit planning and video references | PASS | The 16-test reference, editor and LangGraph suite passed in 208.17 s. It checked paid edit-plan replay, unknown edit submission blocking, separate MP4 consent, sampled frame pixels and the provider request payload using a fixture transport. |
| Editor budget alignment | PASS | After aligning the source-edit cap with the approved plan and sourcing generative estimates from the selected adapter, `uv run --no-sync python -m pytest -q --tb=short tests/test_ai_editor.py` passed in 79.87 s. |
| Frontend | PASS | Vite production build passed. Playwright passed 19 tests in 27.3 s, including submission of the explicit reference-video consent flag. |
| Live provider and publishing | BLOCKED_EXTERNAL | This run uses local rendering and isolated provider fixtures. No funded model work or external publication was authorized. |

## Operation domain and coding continuation

| Check | Classification | Evidence |
|---|---|---|
| Reported records | PASS | Read-only SQLite query identified all five `/video-generation/.../poll` IDs as `scene_coding`; the failed job had a budget-exceeded status, no full-project remote ID, and saved per-scene remote IDs. |
| Focused regression | PASS | `uv run --no-sync python -m pytest -q --tb=short tests/test_video_generation.py tests/test_langgraph_recovery_and_scenarios.py::test_scene_operation_domain_and_budget_continuation` reported 4 passed. Includes a dispatch-crash test and a scene continuation against a fixture remote session. |
| Existing job eligibility | PASS | Queried the real local job through a SQLite read-only connection. The updated code returned four saved scene candidates and 95 cents of remaining authorized budget. It rejected all five reported scene IDs on the direct-operation path. |
| Browser and build | PASS | `npm --prefix web run build` passed. `npm --prefix web test` passed 19 tests, including selection of a saved scene and submission of its operation ID and explicit increase. |
| Full backend | PASS | `uv run --no-sync python -m pytest -q --tb=short` reported 108 passed in 326.80 s with disposable PostgreSQL 18.3 and Docker reference inspection enabled. After the final cancellation change, the focused operation suite passed again. |
| Startup | PASS | A temporary migrated FastAPI server returned HTTP 200 on `/api/v1/health/ready`. The command runner blocked launching the persistent desktop API and Vite processes. |
| Live scene continuation | BLOCKED_EXTERNAL | The affected sessions were left unchanged. No additional paid spend was authorized. |

## Integration audit rerun

| Check | Classification | Evidence |
|---|---|---|
| Migration head | PASS | `uv run alembic heads` reported `0010_multi_agent_langgraph`. |
| Checkout baseline frontend | PASS | `npm --prefix web ci`, `npm --prefix web run build` and `npm --prefix web test` succeeded. Playwright reported 18 passed. |
| Static checks | PASS | `uv run --no-sync ruff check backend tests migrations` and `git -c core.safecrlf=false diff --check` passed. |
| Startup | PASS | Applied `alembic upgrade head` on a fresh SQLite installation, served HTTP 200 from `/api/v1/health/ready` over loopback, and ran both production and publishing workers with `--once`. |
| Docker and PostgreSQL | PASS | Started Docker Desktop, enabled `AVS_TEST_REFERENCE_CONTAINER=1` with inspector image `sha256:290949d026aef1532aeed08a6312ec9cdf8e10354b765f14593ce1abcaf50f6c`, and ran `uv run --no-sync python -m pytest -q --tb=short` with an isolated PostgreSQL 18.3 endpoint. 105 passed in 376.07 s. A synchronous `PostgresSaver` checkpoint survived reconnect. `alembic check` found no pending schema operations. |
| Focused recovery and release rerun | PASS | `uv run --no-sync python -m pytest -q --tb=short tests/test_langgraph_multi_agent.py tests/test_langgraph_recovery_and_scenarios.py tests/test_usage_analytics.py tests/test_creative_plan.py tests/test_providers.py tests/test_release_policy.py` reported 35 passed in 110.33 s. |
| Full rerun with scene revision source replay | PASS | Repeated the 105-test backend suite with Docker reference inspection and disposable PostgreSQL 18.3. 105 passed in 420.49 s. |
| Final graph and edit changes | PASS | `uv run --no-sync python -m pytest -q --tb=short tests/test_langgraph_multi_agent.py tests/test_langgraph_recovery_and_scenarios.py tests/test_ai_editor.py` reported 7 passed in 193.97 s, including scheduled Autopilot, previous-scene source delivery, and graph edit preview followed by immutable rendering. |
| Updated frontend | PASS | `npm --prefix web run build` passed. `npm --prefix web test` reported 18 passed in 39.5 s, including specialist overrides, version-bound scene revision, and edit graph preview with separate application. |
| Scene revision media | PASS | Both fixture MP4s passed `ffprobe` and complete `ffmpeg -v error -xerror` audio/video decode. Sampled frames of the first scene changed and the second scene retained its rendered and source artifact hashes. Whole-video hashes were `7eef0d78d6ee3ab412fb5d6f3ba7fe27ac030391844594e217668a0f71297396` and `1db300aa52e82b7be3c9e675ae019dcabff9305334ec923dc932dcd628c8ed83`. |
| Scheduled LangGraph Autopilot | PASS | `uv run --no-sync python -m pytest -q --tb=short tests/test_langgraph_recovery_and_scenarios.py::test_scheduled_langgraph_autopilot_renders_and_waits_for_review` passed. Two scheduler ticks queued one job. Fixture discovery led to real local rendering and awaited human review. |
| Funded production and real publication | BLOCKED_EXTERNAL | This session has no authorization to incur provider charges or publish externally. Historical quota and OAuth evidence remains below. |
| Creative quality and cost comparison | NOT_RUN | Live A/B requires funded test accounts and human review. The one-sample fixture timing comparison is in [CREATIVE_BENCHMARK.md](../quality/CREATIVE_BENCHMARK.md). |

## 2026-12-13 LangGraph Multi-Agent Production Architecture Verification

| Check | Command or setup | Classification | Observed Output / Notes |
|---|---|---|---|
| Static lint | `uv run --no-sync ruff check backend tests migrations` | `PASS` | `All checks passed!` (0 errors). |
| Full backend regression | `uv run --no-sync python -m pytest -q --tb=short` | `PASS` | **100 passed, 5 skipped** in 290.79s. Skipped: `postgresql` migration variant (tested separately below) + 4 `AVS_TEST_REFERENCE_CONTAINER=1` Docker pipe tests. Includes `tests/test_langgraph_multi_agent.py` (3 passed) and `tests/test_langgraph_recovery_and_scenarios.py` (2 passed). |
| PostgreSQL 18 migrations & `PostgresSaver` | Disposable PostgreSQL 18 (`127.0.0.1:55432`) + `tests/test_migrations.py` + `open_checkpointer` + `alembic downgrade 0009_studio_completion` -> `upgrade head` -> `alembic check` | `PASS` | `tests/test_migrations.py` **2 passed** (`sqlite`, `postgresql`) in 5.33s; `PostgresSaver` state roundtrip `{'n': 42}` succeeded; `alembic check` reported `No new upgrade operations detected.` both before and after downgrade/re-upgrade. |
| Frontend TypeScript & Vite build | `npm --prefix web run build` | `PASS` | `tsc --noEmit` + Vite build clean in 1.01s (`dist/assets/index-CjbeWSUU.js` 489.03 kB). |
| Frontend Playwright E2E | `npm --prefix web test` | `PASS` | **18 passed** in 27.0s (all 17 existing tests + LangGraph create/inspect/scene-regenerate test). |
| Live paid cloud providers & OAuth publishing | OpenAI / Anthropic / Gemini / YouTube / Instagram OAuth | `BLOCKED_EXTERNAL` | OpenAI billing quota exhausted (`429 credit_balance_exhausted`); Anthropic/Gemini/YouTube/Instagram OAuth credentials absent locally. |
| Linux Docker reference inspector tests | `AVS_TEST_REFERENCE_CONTAINER=1` | `BLOCKED_EXTERNAL` | Docker Desktop Linux engine pipe unavailable on this host. |

## V3 checkpoint F

V3 final commands and screenshots are in [V3_VERIFICATION.md](V3_VERIFICATION.md). The frontend test suite passed 17 cases. The full backend run passed 99 and skipped one PostgreSQL case, which passed in a separate migration run. Build, Ruff, diff checks and the Hallmark sweep passed. The isolated browser verified both the new creator flow and different immutable MP4 revisions.

## 2026-12-12 final product completion & CEO delivery verification

| Check | Command or setup | Result |
|---|---|---|
| Full backend regression + PostgreSQL 18 | `STUDIO_TEST_POSTGRES_DSN="postgresql+psycopg://postgres@127.0.0.1:55432/postgres"` against disposable PostgreSQL 18.0.3 (`initdb`/`pg_ctl`) + `.\.venv\Scripts\python.exe -m pytest -q --tb=short` | **95 passed, 4 skipped** in 222.80s (with 1 existing Starlette `TestClient` deprecation warning). The 4 skipped tests are `AVS_TEST_REFERENCE_CONTAINER=1` Docker reference container tests (Docker Desktop Linux engine pipe unavailable on this host). Both SQLite and PostgreSQL 18.0.3 migrations through `0009_studio_completion` passed including `alembic check`, downgrade to `0004`, and re-upgrade. |
| Dedicated migration suite | `.\.venv\Scripts\python.exe -m pytest tests/test_migrations.py -v --tb=short` with disposable PostgreSQL 18.0.3 | **2 passed** (`sqlite` and `postgresql`) in 2.94s. |
| Self-managed coding driver | `.\.venv\Scripts\python.exe -m pytest tests/test_self_managed_coding.py -q --tb=short` | **3 passed** (path/executable jail, full E2E OpenAI Responses tool loop + Playwright Chromium + FFmpeg MP4 render + restart recovery, budget cap `REMOTE_SESSION_BUDGET_EXCEEDED`). |
| Direct AI video generation | `.\.venv\Scripts\python.exe -m pytest tests/test_video_generation.py -q --tb=short` | **2 passed** (Veo/Runway model capability validation, Gemini Omni + Runway expiring-URL ingest + Veo timeout reconciliation + FFprobe/FFmpeg decode + `Usage` & `MediaAsset` persistence). |
| Canonical hybrid timeline | `.\.venv\Scripts\python.exe -m pytest tests/test_hybrid_timeline.py -q --tb=short` | **1 passed** (real playable hybrid MP4 combining `source_coded` Playwright animation, `video_clip` MP4, `crossfade`, `text_graphic` overlay, burned captions, and 48 kHz `StageArtifact` narration; verified with FFprobe and full FFmpeg `-xerror` decode). |
| AI agent video editor | `.\.venv\Scripts\python.exe -m pytest tests/test_ai_editor.py -q --tb=short` | **1 passed** (deterministic trim/caption/transition edit, 409 `TIMELINE_STALE` optimistic concurrency rejection, `source_code` scene revision edit, `generative` replacement clip edit, full FFmpeg decode of v4 while preserving v1). |
| Completion, settlement, QA & CEO demo seeder | `.\.venv\Scripts\python.exe -m pytest tests/test_studio_completion.py -q --tb=short` | **3 passed** (Draft 2020-12 schema checks, semantic auto-interpretation, project settlement with pending/failed/unpriced items, Creative QA repair suggestions, 8-case benchmark harness, and idempotent `seed_ceo_demo` rendering hybrid + edited MP4s). |
| Frontend TypeScript & build | `npm --prefix web run build` | `tsc --noEmit` + Vite production build passed cleanly in 474ms. |
| Frontend Playwright E2E | `npm --prefix web test` | **15 passed** in 15.4s (including multi-event toast queue + sound/quiet-mode preferences, and Project Direct Video Generation + AI Editor workflow). |
| Static lint | `.\.venv\Scripts\ruff.exe check backend tests migrations compress.py quality/render_style_previews.py` | **Passed** with 0 errors. |
| Source export preflight | `.\.venv\Scripts\python.exe compress.py --check` | Reported 122 eligible tracked files and listed all eligible untracked working-tree files for review/staging before export. |

External gates still required for live production release: rotating the historical local SQLite admin password under owner authorization, running Docker container smoke tests against the target Linux daemon, supplying live billed API credentials for live inference/video generation/speech synthesis, and configuring YouTube/Instagram OAuth test channels.

## 2026-12-12 remaining-gaps implementation checkpoint

| Check | Command or setup | Result |
|---|---|---|
| Full regression | `python -m pytest -q --tb=short` with disposable PostgreSQL 18.3 and the approved local Docker image | **88 passed**, no skips, with an existing Starlette TestClient deprecation warning. Included current migration head `0008_usage_reporting`, manual and Autopilot render fixtures, and real isolated reference tests. The disposable PostgreSQL server was stopped. |
| Expanded reference regression | `AVS_TEST_REFERENCE_CONTAINER=1` with `STUDIO_PYTHON_SANDBOX_IMAGE` set and `python -m pytest tests/test_references.py -q --tb=short` | **7 passed** after expanding the real media fixtures. Included real image, H.264 MP4, WAV and MP3 normalization, exact sampled color change at one second, private range reads, interpretation history, and scene-scoped prompt evidence. |
| Browser | `npm --prefix web test` | **13 passed**, including project accounting filters, scoped reference assignment, and the separate audio upgrade's browser tests. |
| Frontend | `npm --prefix web run build` | TypeScript and production build passed. |
| Static | `ruff check backend tests migrations compress.py quality/render_style_previews.py` and `git diff --check` | Passed. New analytics, reference, migration, and test modules were formatted. |
| Export preflight | `python compress.py --check` | Returned nonzero and listed working-tree source omissions. No archive was written or Git index mutated by the check. |
| Usage load smoke | Disposable SQLite, authenticated API, 10,000 records, six sequential requests of 40 rows | Full aggregate returned USD 200 on every request. The last five requests had a median of **26.8 ms** on this host. This is a local sample, with no latency claim for production. |
| Provider metadata | `python -m studio verify-provider-metadata --workspace example --provider openai_agents --model gpt-6-sol` | Dry run emitted a zero-generation read-only plan. No credential access or provider request was made. |
| Historical credential scan | Read-only Git object scan | 286 eligible historical blobs checked. Recognizable matches were the historical README credential and a speech test placeholder. Retained earlier export metadata showed no matching README credential in the available source-only smoke archive. |

Paid generation, real publication, live voice and coding-provider acceptance, self-managed benchmarks, hybrid output and editing remain open.

## 2026-12-12 remaining-gaps baseline

Before source edits, `python -m pytest -q --tb=short` passed 79 tests with the PostgreSQL case skipped. `npm --prefix web test` passed 11 checks and `npm --prefix web run build` passed. The dedicated `test_migrations.py` run against a disposable PostgreSQL 18.3 cluster passed both SQLite and PostgreSQL cases through `0007_voice_audio_platform`. The temporary server was stopped.

A read-only audit found one README history revision with an embedded administrator password and one matching administrator hash in the local SQLite database. It printed counts and paths only. The available source-export smoke ZIP contained 122 allowed files and no matching stale README password. Its earlier scope predates the untracked audio and platform files. One scanner finding was a deliberately token-shaped speech test fixture. It was replaced by an unmistakable fixture value. The local password still needs owner-authorized rotation.

The first Milestone A fixture run of `test_admin_rotation.py`, `test_source_export.py` and `test_references.py` returned 8 passed and one Docker case skipped. The real run built the repository's Linux runtime image `avs-continuation-runtime@sha256:290949d026aef1532aeed08a6312ec9cdf8e10354b765f14593ce1abcaf50f6c`. It initially failed because Windows executable discovery chose Docker's extensionless script. After resolving `docker.exe` on Windows, the authenticated upload and normalization Docker case passed with the production launcher. The fixture exercised a PNG with private metadata, verified normalized bytes and palette, ranged the stored PNG, and confirmed cross-workspace denial.

## 2026-12-12 multi-provider voice AI & audio production upgrade

| Check | Command | Result |
|---|---|---|
| Backend suite | `.\.venv\Scripts\python.exe -m pytest -q --tb=short` | 79 passed, 1 skipped (PostgreSQL branch of `test_migrations.py` skipped with `STUDIO_TEST_POSTGRES_DSN` unset), 1 Starlette TestClient deprecation warning. Includes `test_voice_platform.py` (8 tests: capabilities, compatibility, ElevenLabs/Gemini/Azure/Cartesia/Deepgram/Kokoro adapters, SSRF guards, audio QA, pricing, multi-speaker concatenation, targeted scene preservation) and `test_voice_integration.py` (2 tests: end-to-end ElevenLabs connection/probe/discovery/audition/synthesis/Chromium+FFmpeg render/usage/targeted regeneration, plus custom voice consent, workspace isolation, and revocation safety), plus SQLite `0007_voice_audio_platform` migration & immutability check. |
| Static checks | `.\.venv\Scripts\ruff.exe check backend tests migrations compress.py && git diff --check` | Passed with 0 lint errors and clean diff check. |
| Frontend build | `npm --prefix web run build` | `tsc --noEmit` and Vite production build passed. |
| Browser suite | `npm --prefix web test` | 11 passed in Playwright (includes speech provider connection & probe without credential leak, voice browser/audition/multi-speaker cast submission, and scene narration regeneration + Usage inspection; mocked `/api/v1/**`). |

Live cloud speech synthesis and live self-hosted Kokoro server inference remain unverified against external endpoints because authorized provider API keys/billing and a live Kokoro daemon were not provisioned in this environment.

## 2026-12-12 projects, creative plans, and catalog previews

| Check | Command | Result |
|---|---|---|
| Backend suite | `python -m pytest -q --tb=short` | 69 passed, 1 PostgreSQL check skipped, and one Starlette TestClient deprecation warning. Ran with permission for the native browser. Includes real fixture MP4 render and revision, Autopilot, source archive checks, narration protocol fixtures, references and private range previews, and plan approval. |
| Database | `python -m pytest tests/test_migrations.py -q --tb=short` with `STUDIO_TEST_POSTGRES_DSN` on a disposable PostgreSQL 18.3 server | 2 passed. Verified SQLite and PostgreSQL schema alignment, backfill, downgrade/upgrade, and retained version and artifact immutability at head `0006_reference_media`. Stopped the server afterward. |
| Browser | `npm --prefix web test` | 8 passed. Tests include project defaults and reference selection, approval of an exact creative draft, actual local catalog video playback, reduced-motion behavior, and the voice audition control. Browser audio response is a fixture. |
| Frontend | `npm --prefix web run build` | TypeScript and production build passed. |
| Static checks | `ruff check backend tests migrations compress.py quality/render_style_previews.py`, targeted `ruff format --check`, and `git diff --check` | Passed. Fifteen new or replacement Python files passed the format check. The initial broad format check found existing differences. |
| Catalog media | `python quality/render_style_previews.py`, FFprobe, and full FFmpeg decode | Six silent 4-second H.264 clips, 480 × 320 at 24 fps. All decoded successfully. Inspected all six posters. Twelve public assets total 362,239 bytes. |
| Windows local voice | `voice_audition("system", "en")` and `voice_audition("system-female", "en")` | Both produced 3.679-second 22,050 Hz WAVs. The installed engine reported the male English voice unavailable and the preview catalog excluded it. |

Production image decoding inside Docker, live OpenAI Realtime, live cloud coding-agent output, and actual publication remain unverified. The local image pipeline ran with a trusted decoder fixture behind the container boundary. The six style previews are authored catalog demos. The managed-agent proof remains open separately.

## 2026-12-12 production platform baseline

| Check | Command | Observed result |
|---|---|---|
| Initial backend suite | `python -m pytest -q` | 53 passed, 2 renderer tests failed, 1 PostgreSQL test skipped. A named renderer test passed when rerun with permission to launch the browser. |
| Initial web build | `npm --prefix web run build` | TypeScript and Vite build passed. |
| Initial browser suite | `npm --prefix web test` | Four launch failures in the command sandbox. |
| Database revision | `alembic current` | Local SQLite at `0004_notification_settings` (head at baseline). |
| Docker renderer | `docker info --format '{{.OSType}}'` | Docker Desktop Linux engine named pipe unavailable. |
| Source export smoke test | `compress_project(output=Path(".studio-data/source-export-check.zip"))` | Built a ZIP with 122 eligible tracked text files. |
| Existing fixture MP4s | `ffprobe -show_entries format=duration,size:stream=codec_type,codec_name,width,height,r_frame_rate,sample_rate` and `ffmpeg -v error -nostdin -i INPUT -f null NUL` | Both fully decoded with exit 0. See the [creative benchmark](../quality/CREATIVE_BENCHMARK.md) for measurements. |

The initial repository-wide format check reported pre-existing formatting differences. The baseline ZIP lint failure was an unused variable in the old exporter. Paid narration and managed generation, live publication, and Docker container rendering were outside this verification run.

With permission to launch the native browser, `python -m pytest -q --tb=short` at the export and speech checkpoint passed 63 tests with one PostgreSQL skip, and `npm --prefix web test` passed all four existing browser tests. After adding Projects, `python -m pytest tests/test_migrations.py tests/test_studio.py -q --tb=short` passed three tests with one PostgreSQL skip. With an isolated PostgreSQL 18.3 server configured, `python -m pytest tests/test_migrations.py -q --tb=short` passed both SQLite and PostgreSQL tests. The server was stopped afterward. `npm --prefix web run build` passed and `npm --prefix web test` passed five tests, including project creation and carrying the project ID and creative defaults into a video request.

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

## V3 checkpoint A

- `npm run typecheck` and `npm run build` in `web` passed.
- `npm --prefix web test` passed 15 browser fixture tests.
- `uv run --no-sync ruff check backend tests` passed. The direct `pytest` entry point reported seven import errors during collection. Retesting via `python -m pytest`.

## V3 checkpoint B

- Build passed after the first creator changes. A disposable SQLite workspace migrated to head and seeded two real local timeline versions.
- Baseline `uv run --no-sync python -m pytest -q` reported 89 passed, 5 skipped and 5 pre-existing failures in `tests/test_source_export.py` against the current export function signature.
- `docker info --format '{{.OSType}}'` failed because the Linux Docker Desktop daemon pipe was absent. Local reference ingestion depends on the isolated inspector.

## V3 checkpoints C–E

- Started the installed Docker Desktop engine and validated the pinned sandbox image. All seven real/fixture reference tests passed before the provenance contract update.
- Edge against the local FastAPI API verified a real project, PNG inspection/preview, persistent guidance, reload-safe reference and skill selection, blocked preflight, and durable job admission. No remote worker used.
- Edge played the actual seeded MP4, selected a clip, scrubbed by keyboard, executed an edit and fetched different immutable MP4 bytes. The prior version opened in Compare.
- Restored the fail-closed tracked-source exporter from the existing local source archive and reinstated completeness checking and allowlisted preview media. Its five regression tests now pass.
- Browser fixtures passed 16/16 before the final contrast and thumbnail pass.

## Production completion baseline

- `npm.cmd run build` from web passed. Vite reported a 528.22 kB main bundle.
- `npm.cmd test` from web returned 22 passed in 37.5 seconds.
- `uv run --locked pytest -q` failed collection with nine import errors. The baseline retry uses `uv run --locked python -m pytest -q -ra --tb=short`.
- `docker compose -p avs-production-proof config --quiet` passed. Docker Desktop was started locally after the initial engine connection failed.

### Renderer startup isolation evidence

A networkless Linux container with no capabilities, a read-only root filesystem, the committed seccomp profile and UID 10001 printed `Both isolated startup probes passed`. The invocation loaded the current service module through a read-only test bind mount. This demonstrates sandbox and package compatibility. It is separate from the regular Compose worker proof.

### Compose service readiness and manifest failure

`docker compose --env-file <disposable-env> -p avs-production-proof up -d --wait --wait-timeout 150` passed. The renderer and worker became healthy. `GET /api/v1/health/render` returned 200 and both execution profile flags were true. The first regular-worker media fixture failed with FileNotFoundError for VIDEO_PROJECT_MANIFEST.schema.json. The package was corrected and the fixture is pending replay in the rebuilt worker.

### Deployed source and audio evidence

- `docker compose build api renderer` followed by `docker compose up -d --wait` passed on the proof project after the schema packaging fix. Migration reached 0013_publication_snapshot.
- `docker compose exec -T worker env HOME=/tmp python - /var/lib/studio/deployment-proof-final` ran quality/prove_compose_renderer.py. Chromium portrait and landscape passed. The Python fixture initially shadowed the standard-library signal module and was corrected. The repaired Python fixture passed when replayed through the same deployed service.
- Each output contained three seconds of H.264 yuv420p at 12 fps and 48 kHz AAC narration. Audio and video durations matched. QA found zero black intervals and fully decoded each file. The approximately 1.01-second silent interval is the tail after the spoken line.
- Independent host file hashes matched the renderer manifest. Chromium 1080×1920 was b54c19719ce3de38a8707bbe4ea61d15c5df5bef27b9c9f9bf8b55a7638e7583. Chromium 1920×1080 was 752f707d5ecdd552d3d2529fc61d27a7b492e1bff99051d7a4caf21c9399a528. Python 1920×1080 was 53cb1d4c14c1add6597dfb0cd0b15fdbb9c30537d72ade866a17ec9f41a0781a.
- Reviewed representative PNG/JPEG frames. The heading and pulse stayed within frame in both Chromium layouts. WebVTT contained the expected text. Subtitle rendering by the preview player is separate from this frame inspection.
- Full original backend suite with the approved Docker reference image enabled returned 117 passed, 2 skipped, 0 failures. The PostgreSQL cases passed in separate disposable databases after a combined invocation exposed overlapping schema setup. The finance/concurrency suite passed 6 tests and the migration suite passed 2.
- New renderer and selected source validation tests returned 10 passed, 1 deselected. The deselected browser case was included in the original full suite.

### Recovery and deployed workflow evidence

- Restarted renderer and worker, then reran Compose wait and checked both profiles through the web proxy. The renderer inspection showed network none, UID 10001:10001, read-only root, all capabilities dropped, 256 processes and a 2 GiB memory limit.
- Ran `python operations/compose_backup.py --project avs-production-proof --env-file <disposable-env> backup <snapshot>`, verified the snapshot and restored into the separate avs-production-restore project. Backup took 2.9 seconds and restore took 4.4 seconds for these small fixtures. Restored migration revision 0013_publication_snapshot. The attached video, source package, production manifest and captions matched the database-recorded SHA-256 and byte sizes. The restore left API and dispatch services stopped.
- Deployed first-pass fixture suite returned 8 passed and 2 failed. Reference and delivery cases passed. The LangGraph manual and autopilot runs failed during priced provider admission because Compose passed an empty rates override to the strict parser. Added a regression and corrected empty override handling.
- Short isolated Python renderer bursts passed one, two and four simultaneous submissions in 8.04, 2.83 and 13.33 seconds respectively while the deployment fixture suite was active. These are shared-host test measurements. Direct cgroup peak counters were unavailable at the checked paths. This does not characterize sustained end-to-end throughput.

### Final packaged deployment verification

- The deployed fixture command ran the manual LangGraph workflow, scheduled autopilot, checkpoint recovery, multi-target delivery and isolated references through the regular worker executable. With an explicit empty-object rate override and strict pricing enabled, it returned 11 passed in 92.07 seconds. Cloud behavior used test fixtures. Media and sandbox execution were real.
- `uv run --locked python -m pytest -q tests/test_render_service.py` returned 8 passed after adding the strict-price default regression.
- Rebuilt images and `docker compose up -d --no-build --wait` passed. Inside the final worker, the default blank rate override under strict pricing resolved the known fixture model tariff and the packaged manifest schema loaded.
- Stopping only the renderer produced HTTP 503 on `/api/v1/health/render` and HTTP 200 on `/api/v1/health/ready`. Starting Compose restored renderer readiness. Rechecked all three persisted video hashes inside the worker.
- `git diff --check`, `uv lock --check --offline`, and targeted Ruff checks passed. Final SHA-256 values for compress.py and compress.bat match the initial values in project state.


## Final Core Completion — Checkpoint 1 (2026-12-14)
| Check | Classification | Evidence |
|---|---|---|
| Ruff static check | PASS (`LOCAL_VERIFIED`) | `uv run --no-sync ruff check backend tests migrations` -> `All checks passed!` |
| Phase A + PG 18 suite | PASS (`LOCAL_VERIFIED`) | `STUDIO_TEST_POSTGRES_DSN=postgresql+psycopg://postgres@127.0.0.1:55441/postgres uv run --no-sync python -m pytest tests/test_phase_a_reliability.py tests/test_migrations.py tests/test_concurrency_and_finance.py tests/test_e2e_workflow.py tests/test_production_recovery_matrix.py tests/test_multiplatform_delivery.py -q --tb=short` -> **18 passed in 110.35s** (TX open count=0 during TTS, cumulative budget overage blocked, restart stem reuse, `PRICING_UNVERIFIED`, `all_gemini` guard, orphan GC dry-run/quarantine/delete, PG 18 LangGraph E2E + delivery QA, 12-pt crash matrix, isolated PG migration immutability). |


## Final Core Completion — Checkpoint 2 (2026-12-14)
| Check | Classification | Evidence |
|---|---|---|
| Phase B capability & coding lifecycle | PASS (`LOCAL_VERIFIED`) | `uv run --no-sync python -m pytest tests/test_phase_b_coding_lifecycle.py tests/test_providers.py tests/test_self_managed_coding.py tests/test_studio.py -q --tb=short` -> **36 passed in 23.26s** (`CAPABILITY_REGISTRY_VERSION`, fail-closed model/effort validation even with `effort=None`, `Worker.generate` `ProviderOperation(domain='coding_session')` ambiguity/recovery/settlement, v2.0.0 manifest & unsafe archive rejection). Live managed cloud execution `BLOCKED_EXTERNAL`. |


## Final Core Completion — Checkpoint 3 (2026-12-14)
| Check | Classification | Evidence |
|---|---|---|
| Full-length Phase C/D benchmarks | PASS (`LOCAL_VERIFIED`) | `uv run --no-sync python -m pytest tests/test_phase_c_d_benchmarks.py -s -q` -> **3 passed in 280.77s**: Mascot 45s 1080×1920@30fps (`2ed6be2b209d14720eff3024d0646303d510fe3e17759a70f9599b1b0f24e1c7`), Doodle 45s 1080×1920@30fps (`5985deddaae3b5ee549ff0385a0d63e8ec9f8ad0bb935fdc43f6718ed26fd6b5`), Documentary 60s 1920×1080@30fps (`b18dd48a9b7258093475c3adb75bd7dde9991148349bcf7af3b43f0f10bd6b18`); 12fps Reels rejected; 14-dimension `CreativeScorecard` + `build_scene_provenance` verified. |
| Migration `0014_review_scorecard` | PASS (`LOCAL_VERIFIED`) | SQLite & PostgreSQL 18 `test_migrations.py` passed (`0014_review_scorecard`). |


## Final Core Completion — Checkpoint 4 (2026-12-14)
| Check | Classification | Evidence |
|---|---|---|
| Phase E research & Autopilot | PASS (`LOCAL_VERIFIED`) | `uv run --no-sync python -m pytest tests/test_phase_e_autopilot.py tests/test_research_policy.py -q` -> **7 passed in 10.68s** (optional Firecrawl + SSRF filter + tool cost, 10-factor rejection of weak/stale/sensitive trend bait, duplicate vs >6h follow-up topic detection, zero-topic safety, duplicate schedule idempotency, quote-backed LangGraph Autopilot -> `awaiting_review`). |


## Final Core Completion — Checkpoint 5 (2026-12-14)
| Check | Classification | Evidence |
|---|---|---|
| Phase F publishing & bidirectional partial retry | PASS (`LOCAL_VERIFIED`) | `uv run --no-sync python -m pytest tests/test_phase_f_publishing.py tests/test_youtube.py tests/test_instagram.py tests/test_release_policy.py tests/test_multiplatform_delivery.py -q` -> **18 passed in 64.67s** (IG->YT failure isolated retry, YT->IG failure isolated retry, `publication_media.retrieved` audit record & token expiry, resumable offset recovery, ambiguous reconciliation fencing). Live OAuth test channels `BLOCKED_EXTERNAL`. |


## Final Core Completion — Checkpoint 6 (2026-12-14)
| Check | Classification | Evidence |
|---|---|---|
| Phase G LangGraph default & PG compare | PASS (`LOCAL_VERIFIED`) | `STUDIO_TEST_POSTGRES_DSN=postgresql+psycopg://postgres@127.0.0.1:55441/postgres uv run --no-sync python -m pytest tests/test_phase_g_langgraph_default.py -s -q` -> **2 passed in 31.28s** (`legacy` 13.547s vs `langgraph_v1` 10.468s, both `qa_passed=True`; historical `legacy` jobs preserved; new jobs default to `langgraph_v1`). |


## Final Core Completion — Checkpoint 7 (2026-12-14)
| Check | Classification | Evidence |
|---|---|---|
| Phases H, I, J ops & finance | PASS (`LOCAL_VERIFIED`) | `STUDIO_TEST_POSTGRES_DSN=postgresql+psycopg://postgres@127.0.0.1:55441/postgres uv run --no-sync python -m pytest tests/test_phase_h_i_j_ops.py tests/test_usage_analytics.py -s -q` -> **5 passed in 24.51s** (idempotent `POST /operations/billable-events/{id}/reconcile`, `pg_dump`/`psql` + media restore with ambiguous ops, 2c=5.297s & 4c=8.032s concurrent renders, seccomp & network-abort security checks). |

## Official product branding

- `node web/scripts/generate-brand-assets.mjs msedge` completed successfully. Pillow decoded the 16, 32, and 48 px ICO frames, the 180 px Apple touch icon, and the 256 px PNG. It confirmed transparent corners and the approved background colour. The SVG files are byte-for-byte identical.
- `npm --prefix web run build` passed TypeScript and Vite. Vite reported a chunk-size warning for the main bundle. The repository has no frontend lint script. `node --check web/scripts/generate-brand-assets.mjs` and `git diff --check -- web project` passed.
- `npm --prefix web run test:unit` passed 21 tests in 11.56 seconds. `npm --prefix web test` passed 10 tests in 39.7 seconds against the production preview, including keyboard focus and navigation, responsive branding at 1440, 768, and 390 px, and favicon metadata and responses on direct routes.
- A separate Edge smoke run exercised real authentication against a disposable local FastAPI and SQLite installation, checked the startup logo, triggered the existing interface error boundary by aborting a route-chunk request, and recovered to Home. Actual desktop sidebar, sign-in, compact header, tablet, and mobile drawer screenshots are in `test-results/branding/`, alongside native Chrome light and Edge dark tab captures.

## Creative Intelligence V2 checkpoint

| Verification | Command or method | Result |
|---|---|---|
| Local graph, staged renders, targeted repair, discovery, skills and provider contracts | `uv run --frozen python -m pytest -q tests/test_langgraph_multi_agent.py tests/test_phase_e_autopilot.py tests/test_idea_discovery.py tests/test_skills_platform.py tests/test_creative_critic_sampling.py tests/test_providers.py --tb=short` | 42 passed in 152.54 s. Includes explicit fictional premise, source-backed factual flow, flexible beat timing, multiple shots, exact approval, fixture coding submissions and actual media rendering. |
| Recovery and scheduled fixture production | `uv run --frozen python -m pytest -q tests/test_langgraph_multi_agent.py tests/test_langgraph_recovery_and_scenarios.py tests/test_phase_e_autopilot.py --tb=short` | 14 passed in 242.72 s. A separate recovery-matrix run found a request-identity regression. The focused discovery and prior-contract recovery rerun passed 2 tests after fixing it. |
| Migration | `uv run --frozen python -m pytest -q tests/test_migrations.py` with a disposable PostgreSQL 18 test DSN | SQLite and PostgreSQL cases both passed, including Alembic schema drift checks. The disposable container was stopped. |
| Sandboxed references and deterministic creative review | `AVS_TEST_REFERENCE_CONTAINER=1`, `STUDIO_PYTHON_SANDBOX_IMAGE` set to the installed pinned sha256, and `uv run --frozen python -m pytest -q tests/test_references.py tests/test_studio_completion.py --tb=short` | 10 passed in 139.56 s. The first attempt used an image tag, which the pinned-image gate rejected. The passing run decoded and delivered four timestamped frames for the controlled clip, and exercised real isolated image, WAV and MP3 normalization. |
| Web build and unit suite | `npm run build`, then `npm run test:unit -- --testTimeout 20000` from `web` | TypeScript and Vite passed with chunk size warnings. The first default-timeout unit run exceeded 5 s on the existing guided flow. The expanded-timeout run passed all 21 tests. |
| Browser journeys | `npm test -- control-room.spec.ts --output <temp-dir>` from `web` | 6 passed in 21.6 s. Includes the durable operation from both pages, selected idea transfer, guided creation, and exact-digest confirmation. Browser responses are fixtures. |
| Skill input transport and discovery handoff | `uv run --frozen python -m pytest -q tests/test_providers.py tests/test_skills_platform.py tests/test_self_managed_coding.py tests/test_idea_discovery.py --tb=short` | 35 passed in 49.35 s. Covers approved read-only resource delivery, withheld executable files, and source handoff to the selected production topic. Managed-provider HTTP is exercised with fixtures. |
| Live public discovery | Disposable authenticated FastAPI application and SQLite, POST, worker execution, and GET by operation ID for region IN | Completed with four NASA-backed candidates corroborated by Crossref. During a separate source adapter smoke, Google Trends RSS parsed successfully. |
| Historical media baseline | FFprobe and full FFmpeg decode of `.studio-data/closure-evidence-2026-12-13/scheduled-autopilot/v1/video.mp4` and `scene-revision/v2/video.mp4` | 6 s and 12 s, both 720×1280 H.264 at 24 fps with AAC. Sampled Autopilot frame visibly showed a simple text-and-circle fixture composition. These files verify media mechanics only. |

No Creative Intelligence V2 live managed VIDEO CODING AGENT, blind creative improvement, spend or publishing gate was marked PASS.

### Continuation checkpoint

- Standalone billing and existing finance/discovery regression returned 9 passed, 1 skipped in 33.86 s. Covered atomic authorization, replay, tenant checks, cancellation, ambiguous holds, invoice idempotency and workspace exposure.
- Paid operations and skill-source tests returned 11 passed in 26.63 s. The isolated reference normalization suite with the approved image digest returned 7 passed in 32.52 s.
- Public GitHub import adapter read vercel-react-best-practices at commit 18e8440f8e9eebe072fe1617bf19af957e942a97, with 76 files and pending review. No installer or package code executed.
- Studio preview graph fixture returned 1 passed in 43.61 s. The fixture ran real preview and final MP4 rendering and authenticated byte-range playback, with isolated fixture coding-provider transport.
- SQLite migration tests returned 1 passed, 1 skipped before a disposable PostgreSQL rerun. TypeScript/Vite passed. OpenAI read-only research and managed sessions probes passed. No paid live evidence was recorded.

### Single-video live check

- Started a dedicated Compose stack with the current V2 backend, isolated Linux renderer, and PostgreSQL 18. Alembic ran through 0018_intelligence_finance. The trial stack did not use the pre-existing deployment's database.
- Live manual quote expected USD 0.305436 and conservative USD 0.618265 against the authorized AVS ceiling USD 0.95. The owner authorized exactly one managed attempt after reviewing the provider spending limitation. No Auto or standalone evaluation was dispatched.
- Job 4575628b-bed3-4640-afa5-32eb81572387 reached blocked_external with PAYMENT_REQUIRED on the first director response. The single structured specialist provider operation is rejected; there are no billable events, no managed session, and no video version. Database hold: 950000 USD micros reserved, 0 settled, 950000 released. The pilot worker was stopped.
- Evidence: .studio-data/creative-v2-pilot-2026-12-15/quote.json, job.json and production-run.json. Playback, source authorship, blind creative review and launch gates remain unverified by this paid pilot.
- Cast-dialogue contract and broker tests returned 3 passed. The frontend production build passed after the idea-development UI was wired.
- Final focused backend run returned 18 passed and one PostgreSQL parametrization skipped in 28.20 s. The dedicated PostgreSQL Compose pilot independently applied migration 0018. The control-room browser suite returned 7 passed in 33.6 s, including the GitHub import and explicit paid-evaluation ceiling flows. Ruff and Git whitespace checks passed.

### Local-only continuation

- Specialist context and fact-check request recovery — 2 passed, 2 deselected.
- Pinned Linux renderer reference tests, specialist context and discovery API — 9 passed. The two-color timed fixture verified detected cuts and interval durations.
- Control-room Playwright suite — 8 passed, including cancellation of the durable discovery operation. Browser provider responses were fixtures.
- The final discovery-focused Playwright rerun passed both targeted cases. The fictional Studio production fixture passed in 61.48 seconds, including real local preview/final rendering and the context manifest returned by the production-run endpoint.
- The initial frontend unit run exposed a technical-panel crash for a production summary with no agent list. The panel now handles that payload. TypeScript/Vite built successfully and all 21 unit tests passed on the rerun with the 20-second per-test timeout.
- Ruff and Git whitespace checks passed. Verified the dedicated pilot worker was stopped. No paid provider calls.

Graph registry: python -m pytest -q tests/test_graph_version_registry.py returned 4 passed.

Licensed coding assets and adapter fixtures: python -m pytest -q tests/test_licensed_coding_assets.py tests/test_providers.py returned 27 passed after correcting the test fixture workspace ID.

Combined focused graph, licensed asset, provider, critic and repair suite: 36 passed in 4.51 s. Includes deterministic archive content, remapped licensed-asset entries, and scoped grounded repair.

Scene-parallel Studio integration: `python -m pytest -q tests/test_langgraph_multi_agent.py -k scene_parallel --tb=short` returned 1 passed with 4 deselected in 244.57 s. The fixture authored through mocked provider transport, rendered real local previews and final MP4s, and verified that selective revision produced a new preview while reusing the unaffected scene's source artifact and render digest.
