# AVS Engineering Evidence Ledger

> See [the submission report](SUBMISSION_REPORT.md) for current verification and remaining gates. The findings below predate the rendered cuts, logo, selector and runtime changes.

## 24 December 2026 | ENGINEERING OPEN

This verification supersedes earlier unavailability statements for MinIO, Manim and Remotion. All three passed offline. See [chapter boundaries and audio measurements](evidence/p8_1224_media.json) for the 11,700-frame fixture. Schema 0027 is unchanged. P4 table reflow remains draft-only. External LG and AC checks remain open.

The full selection exited 1 with 462 passed, 3 skipped and 2 guest setup errors. After fixing the temporary WSL bridge and MinIO fixture cleanup, all 22 affected tests passed. Both Linux-only cases passed separately. All 467 unique cases have passing evidence across runs.

[Commands and evidence](evidence/p8_1224_verification.md) | [Exit codes, hashes and skip reconciliation](evidence/p8_1224_results.json) | [Worker and cut evidence](evidence/p8_1223_local.md)

## Earlier checkpoint

Plan: [docs/superpowers/plans/2026-12-22-avs-engineering.md](file:///e:/Autonomous-Video-Studio/docs/superpowers/plans/2026-12-22-avs-engineering.md)
Baseline reconciled: **2026-12-22** · `main` at `f9b8476d0fb1f228496640ddddc9a95d393a2bf1` · Alembic head `0022_multi_account_and_schedules` · Graph `3.0.0` · `STUDIO_NO_SPEND=1`.

> **Separation rule:** Offline/fixture evidence and real-world/live-provider evidence are tracked separately. A local fixture pass never converts an external/live gate to PASS.

## Current verification · 22 December 2026

**P8 remains open.** The worktree builds on f9b8476 with schema 0027_campaign_commands and graph 3.0.0. The 0022 snapshot below documents the start of the project. Changes remained uncommitted. No live account, provider call, external upload, production dataset, deployment or pilot was used. STUDIO_NO_SPEND=1 was set in the command environment. Existing simulated connector fixtures use mock transports inside the loopback-only test harness. Long-form execution stayed disabled.

The checked source fingerprint is `70d130f288a24568457ff1cc71b06efd8580d7f430d2760ff3edbb547a2758d7` across 452 files. To reproduce, list cached and nonignored untracked files with git ls-files -z --cached --others --exclude-standard for backend, tests, quality, web/src, web/tests, web/package.json, web/package-lock.json, web/playwright.config.ts, pyproject.toml, uv.lock, product/campaigns, alembic and migrations. For each existing file in sorted unique path order hash its UTF-8 relative path, a NUL byte and its raw SHA-256 digest into one SHA-256 stream. Documentation and generated browser screenshots are outside this fingerprint.

### Changes since the 431-pass baseline

- P3 persists a program revision before scene dispatch and links newly saved scene sources to the plan. A locked job and run guard retries. Changed plans preserve their parent. The SQLite test checks same-content retries, changed payloads, incorrect job scope and cancellation. The assembly regression rejects an absent SHA-256 before output. These changes do not enable the managed long graph.
- P7 history uses independent cursors per list, tenant and campaign scoped, sorted by creation time and ID. One test loads 201 tied incidents with a newer insertion between pages. At 390 px, the browser loaded the final incident by keyboard and removed the exhausted control. The real API harness passed twice in 18.96 s and 20.89 s after using a thread-local selector loop for teardown following a Windows socket reset. See [the API contract](../contracts/OPENAPI_ENDPOINTS.md). Member and account selectors are still capped.
- P8 reran the Linux broker lifecycle in Ubuntu and the Unix lease test in a read-only, network-disabled runsc container. Both passed. The four claim interleavings passed. The supplemental browser boundaries and campaign browser selection passed together in 28.06 s. The mobile approval fixture now waits for the refresh to return 200 before teardown. The repeat Playwright run passed 28 in 58.3 s without a proxy error.
- Rollback keeps managed long programs off and demo production blocked. Reverting the pagination UI first leaves first-page consumers compatible. Retain stored program revisions and source dependencies for audit. No new schema migration or service credential is required for these changes.

### Manim regression and rerun

The first 452-case run ended with 448 passed, 3 skipped and one failure in 2,423.49 s. The standalone Manim test reproduced six decoded frames instead of the expected minimum of twenty. The shell selected the first MP4 discovered, including partial animations. The adapter now requires a single nonempty, non-symlink final file for the specific scene. No frame or motion assertion changed. The exact failing case passed in 5.09 s, then all 11 runtime module tests passed in 42.51 s. The full rerun below supersedes that initial result.

The full rerun used the three pinned image IDs below with STUDIO_DEV_IMAGE and STUDIO_PYTHON_SANDBOX_IMAGE set to the same development image, STUDIO_MANIM_IMAGE and STUDIO_REMOTION_IMAGE set to their respective images, and AVS_TEST_REFERENCE_CONTAINER, STUDIO_DEV_PREVIEWS and AVS_TEST_MOTION_GUARD set to 1. The private engine used runsc by default. The harness removed STUDIO_ENABLE_LONG_PROGRAMS.

### Regression runs

**P8 decision — ENGINEERING OPEN.** The [full rerun](evidence/p8_results.json) finished with **449 passed, 3 skipped, 0 failed** in 2,491.12 s. The Unix lease and broker tests passed separately on Linux. MinIO multipart immutability and restart is the only unverified test. All four Remotion cases passed with the confirmed free-tier determination. Build, 27 Vitest tests, 28 Playwright tests, four PostgreSQL interleavings, Ruff and whitespace checks passed. Supplemental selections overlap. Live testing remains unauthorised.

- Run `.venv/Scripts/python.exe project/evidence/p8_full_suite.py` with STUDIO_NO_SPEND=1 and the built web client. Pytest collected 452 tests and exited 0. The disposable cluster stopped and its directory was removed. Verified a clean result for both migration engines, the PostgreSQL reservation race, restore, the real-backend creator browser and all four campaign journey and outcome checks. The [result file](evidence/p8_results.json) enumerates each native skip with its supplemental disposition. Each run uses a new temporary PostgreSQL 18 cluster with random credentials, a loopback-only port, and temporary SQLite and media directories. No existing cluster was used.
- Focused campaign run during development returned 49 passed and one PostgreSQL skip in 116.29 s without a DSN. This preceded the exact cut frame assertion. The full run includes the PostgreSQL reservation race.
- The latest npm --prefix web run build passed tsc and Vite. npm --prefix web run test:unit passed 27 tests in 12 files. With CI=true, npm --prefix web test -- --workers=2 passed 28 tests. Added explicit account responses to campaign fixtures after a loopback proxy miss. The repeat emitted no proxy errors. Generated audit screenshots were restored to their previous state.
- The unmocked local browser, journey, outcome and evidence selection returned 5 passed in 28.76 s. The browser shows 48 additions before apply, prepares five drafts, verifies an empty recording list for S25, checks the recording gate, saves a holiday calendar and owner, checks the next working day, records a reply and incident, and opens L1. It asserts zero production jobs.
- The connector tests in tests/test_youtube.py passed 10 cases. The campaign fixture reserves a real database slot, approves a variant, creates an outbox publication and simulates a lost thumbnail response. The next worker invocation reuses the existing video ID, sends identical cover bytes, persists an encrypted receipt and counts one creative. Before confirmation it counts zero. The transport recorded one video transfer. See [YouTube thumbnails.set](https://developers.google.com/youtube/v3/docs/thumbnails/set) for the request contract. The 2,000,000-byte cap is the application limit. Provider permissions remain untested.

### Repeatable supplemental checks

Run with STUDIO_NO_SPEND=1 from the repository root after building web/dist. The scripts in [the evidence directory](evidence/) use only local fixture state and are outside pytest's default tests directory.

| Command or file | Observation |
|---|---|
| `.venv/Scripts/python.exe project/evidence/p8_claim_race.py` | Four real two-connection PostgreSQL interleavings passed. The YouTube claim query uses SKIP LOCKED. If the operator holds the publication lock first the worker returns no item. If the worker wins first its lease survives and the operator gets RESERVATION_ALREADY_CLAIMED or RESERVATION_CANNOT_CANCEL. There is no processing call. |
| `.venv/Scripts/python.exe -m pytest -q project/evidence/p8_browser_boundaries.py tests/test_campaign_browser.py` | 2 passed in 49.45 s against built files, isolated FastAPI and temporary SQLite. Usage preserved 180, 300, 390 and 420 seconds and rejected 181, 299, 421 and mixed long outputs. Autopilot blocked long execution, rejected the gap, and enforced native upper limit. No rule write attempted. The browser played a 9:16 preview at 390 px width, showed the opening cue, rejected a 20 s cut and saved 210–255 s by keyboard. After adding a saved project image, repeating the supplemental test passed in 23.50 s. It decoded both proposed and selected 1280 px previews, matched the persisted thumbnail digest and verified that no Publication row was created. The saved row matched the measured parent hash, cue and crop. |
| `.venv/Scripts/python.exe -m pytest -q tests/test_campaign_offline_journey.py tests/test_youtube.py tests/test_multiplatform_delivery.py` | 12 passed in 53.59 s. A wrong asset ID, stale previous hash and stale review hash are rejected. The PNG preview retained the correct content type. The user-selected asset reference is protected from arbitrary metadata edits. |
| FFmpeg and ffprobe | Initial 45 s clips had 1,349 video frames and 45 s of audio. Resetting video timestamps before sampling now yields 1,350 decoded frames and 45.000 s per stream. A failed validation cannot replace a previous output. Current digests are in the [sign-off](PRE_LIVE_ENGINEERING_SIGNOFF.md). |

The earlier full run finished with 429 passes, 19 skips and a failure at the new Preview seed button while the prior bundle was installed. Rebuilding fixed the journey. A subsequent execution was interrupted and produced no verdict. Its private PostgreSQL server was confirmed stopped. Automatic policy blocked recursive cleanup of the old scratch directory. The latest [suite runner](evidence/p8_full_suite.py) removes the temporary password file immediately after initdb, opens an independent loopback-only cluster and writes incremental redacted test output in the system temporary directory.

### Supplemental platform verification

A private WSL Docker 29.1.3 engine used the existing verification cache, a private Unix socket and no bridge, image pulls or registry logins. The pinned development image was `sha256:88b20423686d5b4a5638288d483023dd25cc86c7fe98f632e64e2c3a25d285fc`. Manim was `sha256:47849f21239969e11c963a5a0a66b2e9785719595755f90b5a9329b086860b2b`. Isolation was runsc release-20261214.0. No trusted-runc opt-in was used. The temporary Windows CLI forwarded the argument vector and binary streams to that socket only. Initial WSL handle and multiline argument transport failures were fixed in that temporary bridge. The rerun passed without changing container resource controls or test deadlines.

| Selected check | Evidence |
|---|---|
| pytest -q -ra --tb=short tests/test_development.py tests/test_cp2_guest_skills.py tests/test_cp2_runtimes.py tests/test_cp2_graph.py tests/test_motion_guard.py -k "not remotion and (real or guest or malicious or manim)" | 17 passed, 31 deselected in 174.30 s. STUDIO_DEV_IMAGE and STUDIO_MANIM_IMAGE pinned as above, STUDIO_DEV_PREVIEWS=1 and AVS_TEST_MOTION_GUARD=1. Includes guest isolation, restore, malicious skill containment, actual Manim graph, hard exit and concurrent restart. |
| tests/test_motion_guard.py::test_recovery_requires_private_directory | 1 passed in 0.13 s inside the pinned Linux development image. The test, necessary media modules and pure Python pytest files were streamed into a non-root, read-only, network-disabled runsc container. Host Windows Pillow binaries cannot load under Linux. |
| PYTHONPATH=backend python3 tests/test_socket_owner.py | WSL Ubuntu, 1 passed in 0.121 s. Crash recovery, active ownership, regular file and symlink protection. |
| pytest -q -ra --tb=short tests/test_references.py | 8 passed in 29.15 s with AVS_TEST_REFERENCE_CONTAINER=1 and STUDIO_PYTHON_SANDBOX_IMAGE pinned to the development image. Confirmed default runtime runsc before launch. |

The temporary engine was stopped after checking zero containers and zero volumes. The temporary CLI was removed. No MinIO image was available in the verification engine. MinIO parity remains unverified. The private cache contained only the development, Manim and Remotion images. Resume with an approved local MinIO image and a disposable engine supporting loopback port mapping. Set AVS_TEST_MINIO_IMAGE to its immutable ID and run tests/test_cp2_assets.py::test_s3_parity_multipart_immutability_and_restart before repeating the full suite. Do not substitute a mock or enable image pulls. The operator confirmed free-tier eligibility for Remotion. The test process used STUDIO_REMOTION_LICENSE_DETERMINATION=free_tier_eligible and pinned sha256:b6fc49f595aa9fca72282ac854e83162e23a67736764710e39ee9649e94c4717. The real offline runtime, graph, hard-exit deadline and concurrent restart tests passed together in 332.84 s. No production configuration was changed.

## P0 Environment & Baseline Snapshot

- **Branch / HEAD:** `main...origin/main` · `f9b8476d0fb1f228496640ddddc9a95d393a2bf1`
- **Pre-existing untracked paths (preserved):** `Ultrion Tech content pillars and tool test plan.pdf`, `docs/`, `product/PRESENT_VS_ACTUAL_GOAL.md`
- **Database head:** `0022_multi_account_and_schedules (head)` (migrations `0001` through `0022` present)
- **Runtime versions:** Python `3.12.0` (`.venv`), Node `v24.11.1`, npm `11.12.0`, FFmpeg/ffprobe `8.1.2-essentials_build-www.gyan.dev`
- **Local infrastructure tools detected (not started as live services):** `wsl.exe`, `docker.exe`, PostgreSQL 18 (`initdb.exe`, `pg_ctl.exe`, `psql.exe`)
- **Archive policy:** `archive/` was not read, searched, or indexed.
- **No-spend enforcement points:**
  - `backend/studio/spending.py`: `no_spend()` defaults `True` unless `STUDIO_NO_SPEND=0` (or audited single-workspace loopback `local-ui` 15-min window); `require_remote()`, `http_client()`, `async_http_client()` fail closed with `NO_SPEND_MODE` (409).
  - Request / API boundaries: `api.py` (`GET /me`, `GET /health/live`, `POST /settings/no-spend`), `projections.py`, `autopilot.py:277`, `editor_service.py:1026`, `intelligence.py:91`, `paid_intelligence.py:280`, `skill_source.py:306`.
  - Outbox / Worker / Connector boundaries: `worker.py:161,253,1657`, `youtube.py:859`, `instagram.py:601`, `upload_cleanup.py:152`.
  - Test isolation: `tests/conftest.py` intercepts `socket.socket.connect` to reject non-loopback addresses and keeps `no_spend() == True` for all tests not in `LEGACY_FIXTURES` or marked `fixture_providers`. New test modules are NOT added to `LEGACY_FIXTURES`.
- **Route map (Create, Autopilot, Usage, Review, Publishing):**
  - Frontend (`web/src/app/AppRoutes.tsx`): `/create` (`CreateVideoPage`), `/autopilot` (`AutopilotPage`), `/usage` (`UsagePage`), `/review` (`NeedsReviewPage`), `/publishing` (`PublishingPage`), `/videos/:id` (`VideoProductionPage`), `/connections/ai`, `/connections/social`, `/settings`, `/skills`, `/notifications`.
  - Backend Create/Jobs: `POST /api/v1/videos`, `POST /api/v1/videos/preflight`, `PATCH /api/v1/videos/{id}/title`, `GET /api/v1/videos/{id}`, `GET /api/v1/videos/{id}/progress`, `POST /api/v1/videos/{id}/reviews`, `POST /api/v1/videos/{id}/cancel`, `POST /api/v1/videos/{id}/retry`, `POST /api/v1/videos/{id}/continue`.
  - Backend Autopilot: `POST/GET /api/v1/autopilot/discover`, `GET/POST/PATCH /api/v1/autopilot/rules`, `.../pause`, `.../trigger`, `.../dry-run`.
  - Backend Usage/Quotes: `POST /api/v1/production-quotes`, `POST /api/v1/production-quotes/{id}/authorize`, `GET /api/v1/usage`, `GET /api/v1/usage/forecast`, `POST /api/v1/usage/scenarios`, `POST /api/v1/operations/billable-events/{id}/reconcile`.
  - Backend Review & Delivery Variants: `GET /api/v1/jobs/{id}/deliveries`, `GET /api/v1/deliveries/{id}/media|cover|captions`, `PATCH /api/v1/deliveries/{id}/metadata`, `POST /api/v1/deliveries/{id}/approve`, `POST /api/v1/delivery-sets/{id}/approve`, `POST /api/v1/deliveries/{id}/publish`, `POST /api/v1/deliveries/{id}/retry-publish`, `GET/PUT /api/v1/schedules/global`.
  - Backend Legacy Publishing: `GET/POST /api/v1/publications`, `POST /api/v1/publications/{id}/retry`, `GET /api/v1/publications/{id}/media`.
  - Core release functions: `workflow.py:decide`, `workflow.py:authorize_release`, `delivery.py:approve_delivery_variant`, `delivery.py:enqueue_variant_publish`, `scheduling.py:next_open_slot`.
- **180-second assumptions inventory (editorial limits vs timeouts vs surface limits):**
  - *Editorial / Request limits to profile (P1):*
    - `backend/studio/contracts.py:349` — `CreateVideo.target_duration_seconds: int = Field(default=30, ge=3, le=180)`
    - `backend/studio/platform_routes.py:92` — `UsageScenarioRequest.duration_seconds: int = Field(default=45, ge=3, le=180)`
    - `web/src/features/create-video/CreateVideoPage.tsx:547,550`, `CreateVideoContext.tsx:126,711`, `types.ts:607`
    - `web/src/features/autopilot/AutopilotPage.tsx:697,703,706`
    - `web/src/features/usage/UsagePage.tsx:1343`, `web/src/usage.tsx:123`
    - `web/src/production.tsx:262` (also contains conflicting hint `IG Reels up to 180s via API`)
  - *Surface / Platform capability:*
    - `backend/studio/platform_profiles.py:119` — YouTube Shorts `duration_max_seconds: 180.0` (legitimate Shorts limit; IG Reels has 900.0)
  - *Per-scene / Per-render / Runtime timeouts (keep at 180s):*
    - `backend/studio/media/motion_service.py:25` (per-motion duration guard `<= 180`)
    - `backend/studio/media/render_service.py:98` (per-render duration guard `<= 180`)
    - `backend/studio/agents/contracts.py:40`, `model_policy.py:51`, `registry.py:115`, `config.py:15`, `youtube.py:460`, `instagram.py:326` (task/lease/HTTP timeouts)
  - *Unrelated 180 constants:* `db.py:401-402` (string len), `scheduling.py:24` / `contracts.py:654` (spacing minutes), `speech_base.py:22` (audition chars), `audio_timeline.py:125` (BPM), `inspect_reference_av.py:367` (thumbnail height), `sandbox_runner.py:71,299` (180 ms ducking release), `research.py:408,413` (text truncation).

## Earlier phase snapshot (superseded by the integration record)

| Phase | Title | Status | Revision | Command / Evidence | Notes |
|---|---|---|---|---|---|
| P0 | Reproducible offline baseline | **Prior evidence** | `f9b8476` | `pytest -q tests/test_no_spend.py tests/test_graph_version_registry.py tests/test_migrations.py` → 17 passed, 1 skipped (PG DSN unset) | Baseline, routes, no-spend locks, 180s inventory, and AC/LG ledger created. |
| P1 | Shared format, eligibility and quote contracts | **Prior evidence** | `f9b8476` + working tree | `pytest -q tests/test_production_profiles.py tests/test_usage_analytics.py tests/test_concurrency_and_finance.py tests/test_phase_e_autopilot.py` → 19 passed, 1 skipped; `npm --prefix web run test:unit -- production-profiles` → 2 passed | Versioned `ProductionProfileSpec`, `GET /api/v1/production-profiles`, 390s quote & scenario parity, `program_assembly` line item, UI clamps removed, long execution gated (`LONG_PROGRAM_GATED` 409). |
| P2 | Campaign bank and immutable briefs | **Prior evidence** | `f9b8476` + working tree | `pytest -q tests/test_campaign_bank.py tests/test_migrations.py tests/test_creative_plan.py` → 4 passed, 1 skipped (PG DSN tested in P8); `npm --prefix web test -- campaign-bank.spec.ts` → 1 passed | Seed `product/campaigns/ultrion-tech.v1.json` (48 rows, 5 scripts, 1 outline, 42 briefs, PDF pp. 9–11 visually verified), schema `0023_campaign_bank`, idempotent preview/apply import, conflict preservation, draft-only prepare & 5-item batch, `/campaigns` UI. |
| P3 | Recoverable long-form assembly | **DONE (fixture)** | `f9b8476` + working tree | `pytest -q tests/test_long_program.py tests/test_program_recovery.py` → 4 passed in 8.45s; adjacent `test_graph_version_registry.py test_hybrid_timeline.py test_source_export.py` → 8 passed | Real 390s 16:9 6-chapter fixture MP4 (`.studio-data/p3-fixture/l1-390s-fixture.mp4`), exact 11,700 decoded frames, A/V sync verified, stale-worker lease fencing & chapter reuse proved. Isolated cloud-authored long render remains an external/live gate. |
| P4 | Authentic demos, cuts and media review | **DONE (fixture)** | `f9b8476` + working tree | `pytest -q tests/test_demo_evidence.py tests/test_campaign_cuts.py tests/test_references.py tests/test_multiplatform_delivery.py` → 7 passed, 4 skipped (docker ref media); Playwright `campaign-media.spec.ts` added | `0024_evidence_and_cuts`, `demo_evidence.py`, `cuts.py`, `CutEditor.tsx`. Two real 9:16 MP4 cuts extracted from P3 390s L1 master (`.studio-data/p4-cuts/`). Actual S25 product claim remains unverified until real cleared recording supplied. |
| P5 | Reviewer policy and frozen release time | **DONE (offline)** | `f9b8476` + working tree | `pytest -q tests/test_campaign_approval.py tests/test_release_reservations.py tests/test_release_policy.py tests/test_multi_account_schedules_research.py tests/test_phase_f_publishing.py` → 11 passed in 6.11s | `0025_release_reservations`, `release_reservations.py`. Yug approver ID + role enforced, policy invalidation, thumbnail hash binding, remote ID change block, IST 18:30→13:00Z & 00:15 local-day tests, single claim winner. |
| P6 | Independent, recoverable delivery | **DONE (fixture)** | `f9b8476` + working tree | `pytest -q tests/test_campaign_distribution.py tests/test_youtube.py tests/test_instagram.py tests/test_multiplatform_delivery.py tests/test_release_policy.py` → 17 passed in 21.52s | `distribution.py`. All 5 injected recovery cases, idempotency conflict, independent thumbnail retry, visibility mismatch hold, and long IG disabled verified via isolated transport fixtures. Live OAuth/receipts remain BLOCKED_EXTERNAL. |
| P7 | Enquiry register and Friday decisions | **DONE (offline)** | `f9b8476` + working tree | `pytest -q tests/test_campaign_outcomes.py tests/test_migrations.py tests/test_usage_analytics.py` → 5 passed, 1 skipped | `0026_campaign_outcomes`, `campaign_outcomes.py`, `OutcomesPage.tsx`. Verified 14+crosspost=14, +1 cut=15 unlocking panel, 2 enquiries (1 unknown keyword-only), 1 unique rescheduled call, IST weekend/holiday/midnight SLAs, and clean `alembic check` across `0023`–`0026`. |
| P8 | Integrated engineering sign-off | **OPEN** | `f9b8476` + working tree | 39/39 P0–P8 tests pass (1 PG skip covered by PG18 `2/2 pass`), Ruff 0, `git diff --check` 0, web build pass, Vitest 26/26, Playwright campaign 2/2 | Sign-off written to [PRE_LIVE_ENGINEERING_SIGNOFF.md](file:///e:/Autonomous-Video-Studio/project/PRE_LIVE_ENGINEERING_SIGNOFF.md). Remaining local wiring & full-suite items keep decision at **ENGINEERING OPEN**. |

## Acceptance Criteria Ledger (AC-01..AC-18)

The AC and LG crosswalks report whole-module results from the full-suite transcript. The same module can cover several requirements. Do not sum these counts. A passing module establishes only the local behaviour exercised in that module. The platform results above cover specific native skips separately. The revision column uses the source fingerprint prefix for this uncommitted tree.

| ID | Requirement | Owner | Revision | Command | Env | Offline Result | Live Result | Artefact / Hash | Blocker | Next Action |
|---|---|---|---|---|---|---|---|---|---|---|
| AC-01 | Manual generation real | Engineering | `70d130f288a2` | full pytest | Offline | 3 passed | BLOCKED_EXTERNAL | `test_e2e_workflow.py`, `test_phase_k_real_browser_e2e.py` | Live provider credentials & spend lock | Fixture and real local playback only |
| AC-02 | Autonomous no prompt | Engineering | `70d130f288a2` | full pytest | Offline | 6 passed | BLOCKED_EXTERNAL | `test_idea_discovery.py`, `test_phase_e_autopilot.py` | Live discovery & provider credentials | Offline discovery only |
| AC-03 | Stage 1 switch | Engineering | `70d130f288a2` | full pytest | Offline | 27 passed | BLOCKED_EXTERNAL | `test_providers.py` | Two authorized LLM API keys | Fixture provider selection |
| AC-04 | Stage 2 switch | Engineering | `70d130f288a2` | full pytest | Offline | 12 passed | BLOCKED_EXTERNAL | `test_phase_b_coding_lifecycle.py`, `test_cp2_workspace_managed.py` | OpenAI Agents & Claude Managed API access | Managed fixtures only |
| AC-05 | End-to-end continuity | Engineering | `70d130f288a2` | full pytest | Offline | 9 passed | BLOCKED_EXTERNAL | `test_langgraph_multi_agent.py`, `test_long_program.py` | Live coding & rendering | Managed long integration open |
| AC-06 | Speed/quality controls | Engineering | `70d130f288a2` | full pytest | Offline | 8 passed | BLOCKED_EXTERNAL | `test_production_profiles.py`, `test_usage_analytics.py` | Live provider receipts | Boundary probe in project/evidence |
| AC-07 | Job observability | Engineering | `70d130f288a2` | full pytest | Offline | 9 passed | BLOCKED_EXTERNAL | `test_phase_a_reliability.py`, `test_phase_h_i_j_ops.py` | Live trace & charge reconciliation | Reconcile live operation receipts separately |
| AC-08 | Review revisions | Engineering | `70d130f288a2` | full pytest | Offline | 3 passed | BLOCKED_EXTERNAL | `test_ai_editor.py`, `test_release_policy.py` | Real human revision cycle | Human revision quality unverified |
| AC-09 | Approval integrity | Engineering | `70d130f288a2` | full pytest | Offline | 5 passed | BLOCKED_EXTERNAL | `test_campaign_approval.py`, `test_release_policy.py`, `test_campaign_offline_journey.py` | Hosted enforcement & Yug ID | See P5 claim race and cover proof |
| AC-10 | Platform publishing | Engineering | `70d130f288a2` | full pytest | Offline | 17 passed | BLOCKED_EXTERNAL | `test_youtube.py`, `test_instagram.py`, `test_phase_f_publishing.py` | Authorized YT/IG OAuth test accounts | Mock transports only |
| AC-11 | Auto schedule safety | Engineering | `70d130f288a2` | full pytest | Offline | 7 passed | BLOCKED_EXTERNAL | `test_multi_account_schedules_research.py`, `test_release_reservations.py` | Hosted DST/schedule boundaries | See P5 two-connection probe |
| AC-12 | Security | Engineering | `70d130f288a2` | full pytest | Offline | 25 passed | BLOCKED_EXTERNAL | `test_cp2_guest_skills.py`, `test_references.py`, `test_no_spend.py` | Hosted isolation & tenant boundaries | See supplemental Linux results |
| AC-13 | Recovery | Engineering | `70d130f288a2` | full pytest | Offline | 7 passed | BLOCKED_EXTERNAL | `test_production_recovery_matrix.py`, `test_program_recovery.py`, `test_workspace_process_recovery.py` | Live stage interruption & billing | Managed long replay open |
| AC-14 | QA | Engineering | `70d130f288a2` | full pytest | Offline | 7 passed | BLOCKED_EXTERNAL | `test_phase_c_d_benchmarks.py`, `test_long_program.py`, `test_campaign_cuts.py` | Independent human A/V review | See fixture measurements, human QA open |
| AC-15 | Library and audit | Engineering | `70d130f288a2` | full pytest | Offline | 3 passed | BLOCKED_EXTERNAL | `test_source_export.py`, `test_usage_analytics.py` | Live invoice receipts | Managed long export open |
| AC-16 | Cost control | Engineering | `70d130f288a2` | full pytest | Offline | 19 passed | BLOCKED_EXTERNAL | `test_concurrency_and_finance.py`, `test_no_spend.py` | Live billing & invoice reconciliation | Billing proof unverified |
| AC-17 | Licensing/policy | Engineering | `70d130f288a2` | full pytest | Offline | 19 passed | BLOCKED_EXTERNAL | `test_cp2_runtimes.py`, `test_references.py` | Commercial license & platform audit | Operator confirmed free-tier eligibility. All four isolated Remotion cases passed. |
| AC-18 | Usability | Engineering | `70d130f288a2` | full pytest | Offline | 2 passed | BLOCKED_EXTERNAL | `test_campaign_browser.py`, `test_phase_k_real_browser_e2e.py` | Native phone playback & human audit | See 390 px browser probe, native phone review open |

## Launch Gates Ledger (LG-01..LG-14)

| ID | Requirement | Owner | Revision | Command | Env | Offline Result | Live Result | Artefact / Hash | Blocker | Next Action |
|---|---|---|---|---|---|---|---|---|---|---|
| LG-01 | OpenAI Agents API session | Engineering | `70d130f288a2` | full pytest | Offline | 35 passed | BLOCKED_EXTERNAL | `test_providers.py`, `test_cp2_workspace_managed.py` | API key / billing / Agents entitlement | OpenAI simulated sessions only |
| LG-02 | Claude Managed Agents session | Engineering | `70d130f288a2` | full pytest | Offline | 35 passed | BLOCKED_EXTERNAL | `test_providers.py`, `test_cp2_workspace_managed.py` | Anthropic API / Managed Agents entitlement | Claude simulated sessions only |
| LG-03 | Cloud agent real project output | Engineering | `70d130f288a2` | full pytest | Offline | 5 passed | BLOCKED_EXTERNAL | `test_phase_b_coding_lifecycle.py`, `test_source_export.py` | Live coding session | Cloud output unverified |
| LG-04 | End-to-end Stage 1→2→MP4→preview | Engineering | `70d130f288a2` | full pytest | Offline | 3 passed | BLOCKED_EXTERNAL | `test_e2e_workflow.py`, `test_phase_k_real_browser_e2e.py` | Live services | Long managed pipeline open |
| LG-05 | Hybrid render fallback | Engineering | `70d130f288a2` | full pytest | Offline | 1 passed | BLOCKED_EXTERNAL | `test_hybrid_timeline.py` | Cloud-authored replay | Fixture source only |
| LG-06 | Presets/overrides observable | Engineering | `70d130f288a2` | full pytest | Offline | 8 passed | BLOCKED_EXTERNAL | `test_production_profiles.py`, `test_usage_analytics.py` | Live provider payloads | See boundary probe |
| LG-07 | Blank Autopilot end-to-end | Engineering | `70d130f288a2` | full pytest | Offline | 5 passed | BLOCKED_EXTERNAL | `test_phase_e_autopilot.py` | Live discovery & coding | No live topic sourcing |
| LG-08 | Exact-version approval & tamper block | Engineering | `70d130f288a2` | full pytest | Offline | 4 passed | BLOCKED_EXTERNAL | `test_release_policy.py`, `test_campaign_approval.py` | Yug ID & hosted test | Identity proof remains external |
| LG-09 | Authorized test-channel publish | Engineering | `70d130f288a2` | full pytest | Offline | 14 passed | BLOCKED_EXTERNAL | `test_youtube.py`, `test_instagram.py` | Authorized YT/IG OAuth accounts | Transport fixtures only |
| LG-10 | Worker restart reconciliation | Engineering | `70d130f288a2` | full pytest | Offline | 8 passed | BLOCKED_EXTERNAL | `test_phase_a_reliability.py`, `test_program_recovery.py` | Remote session recovery & metering | Managed long restart open |
| LG-11 | Sandbox isolation & no secrets | Engineering | `70d130f288a2` | full pytest | Offline | 15 passed, 2 skipped | BLOCKED_EXTERNAL | `test_cp2_guest_skills.py`, `test_motion_guard.py`, `test_socket_owner.py` | Hosted Linux/runsc verification | Both platform skips passed separately on Linux. Remotion restart and deadline passed. |
| LG-12 | Truthful readiness & unsupported UI | Engineering | `70d130f288a2` | full pytest | Offline | 13 passed | BLOCKED_EXTERNAL | `test_no_spend.py`, `test_campaign_browser.py` | Live connection audit | No live runtime assertions |
| LG-13 | Complete library download | Engineering | `70d130f288a2` | full pytest | Offline | 4 passed | BLOCKED_EXTERNAL | `test_source_export.py`, `test_phase_h_i_j_ops.py` | Live invoices | Long export and MinIO proof open |
| LG-14 | Publish idempotency & approval gate | Engineering | `70d130f288a2` | full pytest | Offline | 15 passed | BLOCKED_EXTERNAL | `test_campaign_distribution.py`, `test_youtube.py`, `test_phase_f_publishing.py` | Authorized account publish | Multi-account campaign replay open |

## P0 Test Log

- `git status --short --branch` → exit 0 (`main...origin/main`, 3 untracked planning files preserved)
- `git rev-parse HEAD` → exit 0 (`f9b8476d0fb1f228496640ddddc9a95d393a2bf1`)
- `.\.venv\Scripts\python.exe -m alembic heads` → exit 0 (`0022_multi_account_and_schedules (head)`)
- `.\.venv\Scripts\python.exe -m pytest -q tests/test_no_spend.py tests/test_graph_version_registry.py tests/test_migrations.py` → exit 0 (`17 passed, 1 skipped in 8.78s`; skipped: `tests/test_migrations.py:36` PG DSN not set in P0 baseline check)

## Earlier integration record · 22 December 2026

**Decision — ENGINEERING OPEN.** Base f9b8476 with uncommitted changes, Windows, STUDIO_NO_SPEND=1. No external provider, deployment, production data, account connection, upload, release or pilot. Only temporary databases and loopback fixtures were used. Previous completion labels refer to isolated modules. See [the current sign-off](PRE_LIVE_ENGINEERING_SIGNOFF.md) for unresolved integration risks.

### Changes and negative controls

| Area | Failure demonstrated or gap found | Current evidence |
|---|---|---|
| Campaign continuity | Form state lost the profile and job creation omitted the revision link | Production draft navigation, revision in quote and create payloads, persisted JobIdeaLink and current-revision check. The browser opens L1 from the bank. |
| Program | Final render could return to one oversized visual request | Bounded scene path joins verified visual tracks before preview and audio mux. Hash mismatch fails. A second producer cannot replace a different immutable output. Fixture duration 390.000 s video and 390.0213 s audio, 11,700 frames. |
| Evidence and cuts | The API accepted a cut ending at 410 s on a 390 s parent and accepted clearance without footage | Source hash, measured ranges, review permission, recording ID and required S25 events checked. Attempts to omit evidence, submit a stale parent or exceed the duration are rejected. |
| Guard | A client could reserve an unknown variant or edit into a full day | Require persisted job lineage and account binding. Expired holds free capacity. Revalidate slot and payload through dispatch. A changed cover or caption invalidates the guard. |
| Reporting | Replay recorded two enquiries. A 15-view example returned 1,415 with another month and the account total mixed in. | 0027 stores transactional command receipts. Identical retry returns the original response and a changed request conflicts. The same example returns 15 attributed views and 500 account views separately. |
| Browser | Three stale selectors in the web suite and one in the local rehearsal runner | Updated visible label expectations, retained behavioural assertions. Unmocked browser test visits local FastAPI with a temporary database, imports 48 items, prepares five briefs, reads the 390 s estimate, submits a fictional enquiry and opens the L1 editor. No production job created. |

### Commands actually executed

Counts overlap. Do not add suites together. No full regression result on the final frozen tree is claimed.

| Check | Outcome |
|---|---|
| Initial full Python regression, python -m pytest -q -ra | **418 passed, 24 skipped, 1 failed**, 1,523.65 s. The run began before the integration changes. The failure in test_local_rehearsal_browser.py waited for the old workspace label. The corrected rehearsal passed both its media rerun and the integrated suite. |
| Integrated selection below | **74 passed, 4 skipped** in 320.60 s. Two PostgreSQL cases passed in the disposable database run. Both motion cases still require pinned images. |
| pytest -q tests/test_preview_and_repair_routing.py tests/test_graph_version_registry.py tests/test_source_export.py tests/test_cp2_graph.py --tb=short -ra | **18 passed, 2 skipped** in 312.01 s after the preview integration. Both skips require the same pinned motion images. |
| Final reservation and browser rerun, pytest -q tests/test_campaign_offline_journey.py tests/test_campaign_browser.py tests/test_campaign_approval.py tests/test_release_reservations.py --tb=short | **7 passed, 1 skipped** in 12.78 s. Separate PostgreSQL execution covered the two-connection case. |
| Disposable PostgreSQL 18.3 cluster on a temporary loopback port with random credentials, removed after run | **10 passed** in 84.65 s. Both migration dialects, schema checks, downgrade and upgrade, two concurrent slot reservations with distinct backend PIDs, resource leases, recovery and backup restoration. The test selection is below. |
| npm --prefix web run build | TypeScript and Vite passed. Main minified bundle exceeds the 500 kB warning threshold. |
| npm --prefix web run test:unit | **27 passed** across 12 files. |
| npm --prefix web test -- --workers=2 | First run 25 passed and 3 failed. Latest **28 passed** in 1.2 min. Restored only the generated screenshot changes from this test run. |
| .venv/Scripts/ruff.exe check backend tests quality and git diff --check | Both passed. |

The integrated Windows selection used these arguments from the repository root after building the web client.

~~~powershell
$env:STUDIO_NO_SPEND = '1'
$t = (Get-ChildItem tests/test_campaign*.py,tests/test_release*.py).FullName
.\.venv\Scripts\python.exe -m pytest -q $t tests/test_multiplatform_delivery.py tests/test_youtube.py tests/test_instagram.py tests/test_production_profiles.py tests/test_no_spend.py tests/test_demo_evidence.py tests/test_long_program.py tests/test_program_recovery.py tests/test_local_rehearsal_browser.py tests/test_graph_version_registry.py tests/test_migrations.py tests/test_usage_analytics.py tests/test_multi_account_schedules_research.py tests/test_cp2_graph.py --tb=short -ra
~~~

PostgreSQL selection, only with STUDIO_TEST_POSTGRES_DSN pointing to the disposable fixture cluster.

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_migrations.py tests/test_release_reservations.py tests/test_phase_h_i_j_ops.py::test_phase_i_restore_with_inflight_and_uncertain_operations_on_postgresql tests/test_concurrency_and_finance.py::test_postgres_concurrent_reservations_leases_and_nonblocking_workspaces tests/test_phase_a_reliability.py::test_postgres_langgraph_e2e_and_failure_injection_matrix tests/test_phase_g_langgraph_default.py::test_head_to_head_legacy_vs_langgraph_on_postgresql --tb=short
~~~

The initial 24 skips included five PostgreSQL-dependent cases subsequently exercised separately. Nineteen other environment-dependent cases remain unproven on this tree. They cover MinIO, pinned development and motion images, the licensed Remotion runtime, reference-media sandbox and Linux lease and broker checks. WSL reported no running distributions. No live services were started to manufacture readiness. Keep the external LG and AC evidence independent of the local test results.
