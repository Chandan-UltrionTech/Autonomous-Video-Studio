## QA final assembly recovery (2026-12-15)

- Traced job `f3c8148c-bec5-49c3-ac49-b4b8b6f415a3` to the final assembly database transaction. The rendered and QA-checked MP4 was already on disk. Migration `0002_immutable_media` correctly rejected an update to the inserted video version.
- Final assembly now assigns the production timeline ID before inserting the version and saves the timeline within the same transaction. The existing production timeline regression now uses the Alembic-migrated schema and checks that timeline clips reference the source archive for the new version.
- Recovered the local job to review with its original 45-second video. The restarted generation worker completed export delivery preparation. The targeted test suite passed 12 tests and skipped two optional PostgreSQL cases.

## Offline speech and benchmark checkpoint (2026-12-15)

- Project References → Reference guidance → Transcribe locally generates a reviewable speech draft, estimated pace and segment gaps for normalized audio. The local English medium.en model recovered both sentences from a Windows SAPI test recording at 109 estimated words/minute. Only reviewed guidance is saved explicitly. Deployment requires Whisper, cached weights and FFmpeg on the API host. General sound classification and embedded MP4 speech are outside this WAV path.
- `npm --prefix web run build` passed. `uv run --frozen python -m pytest -q tests/test_references.py tests/test_paid_intelligence.py tests/test_phase_f_publishing.py tests/test_concurrency_and_finance.py --tb=short` passed 18, skipped four Docker and one PostgreSQL case. `pytest -q tests/test_references.py -k fixture` passed the additional tenant and MIME denial checks.
- `python quality/local_cases.py` produced eight authored local fixtures with distinct scenarios and SAPI speech. All eight decoded fully via FFmpeg. FFprobe records and hashes are in `.studio-data/local-cases/results.json`. Three samples per video were reviewed in `.studio-data/local-cases/review.png`. All narration stems fit their slots. The long examples have substantial pauses. These fixtures exercise technical output. Managed creative performance remains unmeasured.
- No paid calls or pilot actions. Docker was unavailable for a fresh status check. Manual and scheduled managed runs, billing comparison, blind review and approved OAuth publication still require external authorization or credentials.

## Creative Intelligence V2 — Follow-up verification (2026-12-15)

- Licensed image import re-fetches the exact upstream record before downloading and compares license, source URL, download URL, and attribution. Project References now supports searching Wikimedia Commons and Openverse and importing eligible results. Earlier catalog assets must be reimported for use in new coding runs.
- Project References exposes audio-only analysis with explicit consent for measured acoustic observations. See the subsequent local speech checkpoint above.
- Admins can edit rollout settings in Production Settings. A PATCH that omits `rollout_controls` preserves the saved values.
- Catalog security regression, Docker reference tests, rollout regression, and disposable PostgreSQL acceptance cases passed. See `project/VERIFICATION.md` for commands and results.
- Benchmark report aggregation and a sample authored render have evidence. See the subsequent fixture review above. Live manual/Autopilot, live cost reconciliation, blind live comparison, and OAuth publication are deferred under the pause and zero-spend instructions or require credentials.
- Pilot `4575628b-bed3-4640-afa5-32eb81572387` stayed paused. The pilot worker was observed exited with zero restarts. This follow-up made zero paid calls.

## Creative Intelligence V2 — Workstream 5: Local Release Evidence & Closure Checkpoint (2026-12-15)

- **Backend Regression, Migrations, Security, Benchmarks & Recovery (`LOCAL_VERIFIED`):**
  - `.\.venv\Scripts\ruff.exe check backend tests migrations` -> `All checks passed!`; `.\.venv\Scripts\alembic.exe check` -> `No new upgrade operations detected.` (`0018_intelligence_finance`).
  - Targeted workstream verification (all run cleanly against final code):
    - Workstream 1 (`tests/test_licensed_coding_assets.py tests/test_references.py`): **6 passed, 4 skipped** (Docker reference cases skipped without `AVS_TEST_REFERENCE_CONTAINER`).
    - Workstream 2 (`tests/test_source_repair_plan.py tests/test_preview_and_repair_routing.py`, plus `tests/test_production_recovery_matrix.py`): **4 passed** (`134.06s`) + **3 passed** (`95.74s`).
    - Workstream 3 (`tests/test_paid_intelligence.py tests/test_references.py`): **10 passed, 4 skipped**.
    - Workstream 4 (`tests/test_workstream4_specialist_skills_workflow.py tests/test_screenwriter_dialogue.py tests/test_skills_platform.py tests/test_skill_source.py`): **13 passed**.
  - Cross-cutting backend migration, reliability, release policy, source export, UX API, benchmark harness, and LangGraph recovery (`tests/test_migrations.py`, `test_phase_a_reliability.py`, `test_release_policy.py`, `test_source_export.py`, `test_ux_redesign_api.py`, `test_phase_c_d_benchmarks.py`, `test_studio_completion.py`, `test_langgraph_multi_agent.py`, `test_langgraph_recovery_and_scenarios.py`): **30 passed, 2 skipped** (PostgreSQL-optional cases skipped when `STUDIO_TEST_POSTGRES_DSN` unset).
  - Coding lifecycle, security, research gate, editor, timeline, media, and specialist context (`tests/test_phase_b_coding_lifecycle.py`, `test_phase_e_autopilot.py`, `test_phase_g_langgraph_default.py`, `test_phase_h_i_j_ops.py`, `test_research_evidence_gate.py`, `test_research_policy.py`, `test_specialist_context.py`, `test_graph_version_registry.py`, `test_ai_editor.py`, `test_creative_critic_sampling.py`, `test_hybrid_timeline.py`, `test_media.py`, `test_self_managed_coding.py`): **40 passed, 2 skipped** (PostgreSQL-optional cases skipped without `STUDIO_TEST_POSTGRES_DSN` / `pg_dump`).
- **Frontend Unit, Build & Playwright E2E (`LOCAL_VERIFIED`):**
  - `npm --prefix web run test:unit -- --maxWorkers=2`: **10 files, 22 passed (`32.30s`)**.
  - `npm --prefix web run build`: `tsc --noEmit` clean; `vite build` clean (`1.75s`).
  - `npm --prefix web test -- --reporter=list`: **13 Playwright E2E/a11y/branding specs passed (`1.3m`)**.
- **Playback, Benchmark, Source Lineage & Selective Repair Inspection:** Verified `render_authored_project` (`web_canvas` + local stem synthesis -> `ffprobe` `h264 720x1280` + `aac` `4.000000s`, `ffmpeg -v error -xerror -f null -` full decode OK, `mp4_sha256=f362885f837269ff1450c8d558a1e108a89373b2135d1f4013d4f536132ff785`), `authorized_asset_inventory.json` licensed provenance (`BioLab CC-BY`, `CC-BY-4.0`, `https://commons.wikimedia.org/wiki/File:Glow.png`), selective scene repair & preview failure routing (`test_preview_and_repair_routing.py`), and `studio.benchmark.build_comparison_report(..., live_authorized=False)` (`cases_run=8`, `render_successes=8`, `qa_passes=8`, `live_savings_unmeasured=True`).
- **Explicitly Deferred Under Pause & Zero-Spend Constraints (`BLOCKED_EXTERNAL`):** Live pilot job `4575628b-bed3-4640-afa5-32eb81572387` untouched and worker stopped (zero active Python workers; `.studio-data/studio.db` `leases=0`, `active_jobs=[]`). Live managed manual & Autopilot paid runs, blind creative comparison against live paid models, live spend reconciliation, and approved OAuth social publication remain deferred pending owner spend authorization and OAuth test channels.

## Creative Intelligence V2 — Workstream 4: Specialists, Skills & Workflow Completions (2026-12-15)

- **Prompt Evaluation & Rollout Controls (`contracts.py`, `workflow.py`, `paid_intelligence.py`):** Added `RolloutControls` (`workflow_canary_percent`, `default_storyboard_wire_version`, `enable_creative_critic_rollout`, `enable_scene_parallel_rollout`, `enable_agent_editor_rollout`, `max_repair_cycles_cap`, `blocked_feature_flags`) on workspace `Settings` enforced deterministically in `resolve_production_plan`/`enqueue`; added deterministic prompt/skill rubric scoring (`evaluate_prompt_heuristics`) on `prompt_evaluation`/`skill_evaluation` outputs without breaking schema compatibility.
- **Genre Routing & Dialogue/Audio Timing (`director.py`, `screenwriter.py`, `audio_director.py`, `agents/contracts.py`):** Added `GENRE_ROUTING_PROFILES` and `resolve_genre_routing` (`documentary`, `fiction`, `tutorial`, `brand_mascot`) integrated across `workflow.py`, `director.py`, and `screenwriter.py` (widening `CreativeBible.production_strategy` and adding `genre_routing`); added per-turn dialogue timing offsets (`start_offset_seconds`, `end_offset_seconds`, `estimated_seconds`, `fits_window`) and post-synthesis duration reconciliation into `AudioPlan.timing_summary` and `asset_inventory.json`.
- **Production Timelines & Role-Scoped Approved Skill Resources (`timeline.py`, `production.py`, `skills_service.py`, `agents/registry.py`, `agents/runtime.py`, `agents/context.py`):** Linked caption cues to `scene_id`, added frame-clamped `music`/`sfx` tracks in `build_timeline_from_job`, and persisted validated `production_timeline` `CreativeArtifact` rows + `production_timeline_artifact_id` provenance in `final_assembly_node` without inserting premature `TimelineRevision` rows; extended `APPROVED_SKILL_RESOURCE_SUFFIXES` (`.md`, `.txt`, `.json`, `.csv`, `.yaml`, `.yml`, `.vtt`, `.srt`, script-sanitized `.svg`), fixed `supported_roles` propagation on pinned skills, and delivered role-scoped non-executable resources via `role_skill_resources` + `AgentRuntime` + `compile_context` while keeping `scripts/` withheld & preserving approval checks.
- **Verification & Remaining Gaps:** `ruff check backend tests migrations` clean; `python -m pytest -v tests/test_workstream4_specialist_skills_workflow.py tests/test_screenwriter_dialogue.py tests/test_skills_platform.py tests/test_skill_source.py --tb=short` -> **13 passed**. Workstream 5 (full local release evidence) remains.

## Creative Intelligence V2 — Workstream 3: Deeper Audiovisual Reference Analysis (2026-12-15)

- **Measured Audiovisual Probing (`backend/studio/media/inspect_reference_av.py`, `reference_media.py`):** Added measured temporal motion metrics (`motion_observations`: `mean_motion`, `peak_motion`, `motion_cadence`, `primary_motion_zone`, `high_motion_seconds`), editing rhythm metrics (`edit_observations`: `cuts_per_minute`, `median_shot_seconds`, `rhythm_profile`), and audio/dialogue cadence metrics (`audio_observations`: `dynamic_range_db`, `active_fraction`, `zero_crossing_rate`, `pause_count`, `cadence_profile`) validated by `Strict` Pydantic contracts (`MotionObservations`, `ReferenceEditObservations`, `AudioObservations`, `VideoFacts`, `AudioFacts`).
- **Consented Multimodal/Audio Intelligence & Hash-Keyed Reuse (`reference_intelligence.py`, `paid_intelligence.py`, `projects.py`, `director.py`):** Extended `reference_intelligence` instructions & schema for motion, editing rhythm, narrative structure, and dialogue/sound analysis where inputs support them, separating `measured_observations`, `model_inferences`, `limitations`, and `consent_and_rights`; supported consented audio-only references without fabricating images; enforced exact `asset.sha256` reuse (`reusable_reference_analysis` & `reference_snapshot`) while rejecting stale-hash matches; and fed accepted audiovisual guidance + rights policies (`transferable_techniques_only` vs `authorized_source_reuse`) into Creative Direction before `run_director_intake` invokes the Director LLM.
- **Verification & Remaining Gaps:** `ruff check backend tests migrations` clean; `python -m pytest -v tests/test_paid_intelligence.py tests/test_references.py --tb=short` -> **10 passed, 4 skipped** (Docker container cases skipped without `AVS_TEST_REFERENCE_CONTAINER`). Workstreams 4–5 remain open.

## Creative Intelligence V2 — Workstream 2: Preview Coverage & Repair Routing (2026-12-15)

- **Preview Profiles & Execution Routes (`backend/studio/agents/services/preview_render.py`, `video_coder.py`, `media/qa.py`):** Extended `preview_settings` & `render_studio_preview` to support all generation profiles (`fast`, `balanced`, `studio`) with valid H.264 dimensions (`>=320px`) and all Stage 2 execution paths (`hybrid`, `auto`, `self_hosted`, `cloud` MP4/fallback, and `scene_parallel`), caching immutable `production_preview` artifacts by input SHA-256 and rejecting unsupported routes/profiles/engines (`PREVIEW_ROUTE_UNSUPPORTED`, `PREVIEW_PROFILE_UNSUPPORTED`, `UNSUPPORTED_CAPABILITY`).
- **Actionable Preview Failures -> Bounded Repair (`preview_render.py`, `scene_scheduler.py`, `critic.py`, `video_coder.py`, `production.py`, `projections.py`):** Recorded `black_segments` in `validate_video`, routed actionable preview & scene-QA defects into `critic_qa_node` -> `targeted_repair_node` -> `video_coder` when workflow (`langgraph_v1`), `max_repair_cycles`, and remaining budget permit, reusing `prior_sources` from the original authored project, preserving unaffected scenes (`CreativeArtifact` cache) & audio stems (`restore_narration`), and producing new immutable `Version` records requiring fresh exact-hash human approval; blocked on budget exhaustion (`QUOTA_EXCEEDED`) and unsupported workflows (`PREVIEW_REPAIR_UNSUPPORTED`).
- **Verification & Remaining Gaps:** `ruff check backend tests migrations` clean; `python -m pytest -v tests/test_source_repair_plan.py tests/test_preview_and_repair_routing.py --tb=short` -> **4 passed** (`134.06s`); verifying `test_production_recovery_matrix.py`. Workstreams 3–5 remain open.

## Creative Intelligence V2 — Workstream 1: Licensed Catalog Sourcing (2026-12-15)

- **Verifiable Catalog Discovery & Acquisition (`backend/studio/licensed_catalog.py`, `reference_routes.py`):** Added Wikimedia Commons and Openverse discovery (`POST /api/v1/projects/{project_id}/media/catalog/search`) and bounded acquisition (`POST /api/v1/projects/{project_id}/media/catalog/acquire`) enforcing HTTPS non-IP URL allowlisting, `expected_sha256` checksum matching, and strict exclusion of NC/ND/all-rights-reserved/unknown licenses. Retained `source_url`, `download_url`, `source_sha256`, `normalized_sha256`, `license`, `attribution`, and `allowed_uses` in `MediaAsset.details["catalog_provenance"]` (`source_type="licensed_catalog"`, `rights="authorized_reuse"`).
- **Stage 2 & Source Export Lineage (`licensed_assets.py`, `VIDEO_PROJECT_MANIFEST.schema.json`, `video_coder.py`, `sandbox_runner.py`, `creative_qa.py`, `production.py`, `worker.py`):** Enforced workspace isolation and license re-validation on coding handoff, excluded `inspiration_only` uploads, carried `licensed_assets` provenance through `authorized_asset_inventory.json`, `production-manifest.json`, `render_manifest.json`, and `Version.provenance`.
- **Verification & Remaining Gaps:** `ruff check backend tests migrations` clean; `pytest -v tests/test_licensed_coding_assets.py tests/test_references.py` -> **6 passed, 4 skipped** (`test_references.py` Docker container cases skipped without `AVS_TEST_REFERENCE_CONTAINER`). Workstreams 2–5 remain open.

## Worker Checkpoint Diagnostics & Stale-Worker Hardening (2026-12-15)

- **Root Cause Cleared:** Terminated the stale `studio.worker` process (`PID 6376` / `12236`, running since `2026-12-14 10:14:15`) that had been competing with newer code/schema (`0018_intelligence_finance`) and failing queued jobs (`2d330973-c675-491a-b939-19222f9fefb8`) in ~3.5s without creating a `ProductionRun`.
- **Backend & DB Hardening (`worker.py`, `db.py`, `checkpoint_manager.py`, `run_manager.py`, `production.py`, `projections.py`):**
  - Added Alembic schema-drift detection (`Worker.schema_drifted()`), daemon source-change exit in `worker.main()`, and loop exception resilience.
  - Changed `Worker.process_one()` fallback from `LOGGER.error` to `LOGGER.exception`, attached redacted `diagnostics` (`exception_type`, `stage`, `worker_pid`, `schema_revision`) to `job.error` and `job_events`, handled transient SQLite/SQLAlchemy lock errors as retriable `TRANSIENT_DB_LOCK`, and guarded `current()`/`heartbeat()`/`fail()`/`finally` against `None` or expired leases.
  - Enabled SQLite `PRAGMA busy_timeout=15000` and `PRAGMA journal_mode=WAL` in `db.py` and `checkpoint_manager.py`, wrapped `open_checkpointer` + `production_graph_for_run` inside `execute_production_graph()` error recording, and added `INTERNAL_ERROR`, `STAGE_OUTPUT_INVALID`, and `TRANSIENT_DB_LOCK` to `ERROR_TAXONOMY`.
- **Frontend (`error-messages.ts`, `VideoProductionPage.tsx`):** Added matching taxonomy entries and exposed `error` and `resume_status` in `Technical details` (`DiagnosticsPanel`).

## Creative Control Room UX Redesign Complete (2026-12-15)

- **Design System & Modular SPA (`web/src/`):**
  - Replaced internal operator console layout with Creative Control Room tokens (`#F7F8F5` canvas, `#FFFFFF` surface, `#1B2926` ink, `#185C54` teal accent, Geist Variable), strict architectural corner scale (`4px/6px/8px/12px/16px`, zero pill/`rounded-full` shapes), WCAG 2.2 AA contrast, Tailwind CSS v4 (`@tailwindcss/vite` `4.3.5`), Radix UI primitives (`dialog`, `dropdown-menu`, `select`, `switch`, `tabs`, `tooltip`), React Hook Form + Zod, TanStack Table v8 (`@tanstack/react-table` `8.21.3`), Recharts `3.11.3`, and Sonner `2.0.8`.
  - Built `web/src/app/` (`AppShell.tsx`, `AppRoutes.tsx`, `providers.tsx`), `web/src/design-system/` (`tokens.css`, `icons.ts`, `components/*`, `patterns/*`), `web/src/lib/` (`api-client.ts`, `query-keys.ts`, `status-presentation.ts`, `error-messages.ts`, `time.ts`, `permissions.ts`, `event-stream.ts`, `validation.ts`, `cn.ts`), and complete feature modules for Home (`/`), My videos (`/videos`, `/library`, `/jobs`), Projects & Detail (`/projects`, `/projects/:id`), Guided 4-step Create (`/create`), Live Production (`/videos/:id`, `/jobs/:id` preserving `HybridEditorPanel`), Needs Review (`/review`), Publishing (`/publishing`), Connections (`/connections`), Usage & costs (`/usage`), Settings (`/settings`), Autopilot (`/autopilot`), Skills (`/skills`), Notifications (`/notifications`), and Sign in (`/login`).
- **Backend UX Adaptations & Migrations (`0015`–`0016`):**
  - Implemented `0015_ux_redesign_display_title.py` and `0016_ux_redesign_foundations.py` with non-destructive historical backfill eliminating repeated `"Untitled video"` fallbacks while preserving manual overrides and immutable artifact/approval hashes.
  - Added `PATCH /api/v1/projects/{id}/name`, `PATCH /api/v1/videos/{id}/title`, `GET /api/v1/home/summary`, `GET /api/v1/providers/readiness`, `GET /api/v1/videos/{id}/progress`, draft reference endpoints (`/api/v1/drafts*`), `GET /api/v1/settings/members`, and N+1-free enriched list/project projections.
- **Verification Status (`UX_REDESIGN_COMPLETE_LOCAL_VERIFIED`):**
  - `ruff check backend tests migrations`: `All checks passed!`; `alembic check`: `No new upgrade operations detected.` (`0016_ux_redesign_foundations`).
  - `npm --prefix web run test:unit`: **10 files, 21 passed** (`9.92s`).
  - `npm --prefix web run build`: `tsc --noEmit` 0 errors; `vite build` `1.10s`.
  - `npm --prefix web test -- --reporter=list`: **7 Playwright specs passed** (`55.6s`) incl. `@axe-core/playwright` WCAG 2.2 AA audit, zero-pill DOM assertion, overflow `<=2px` across `320..1920px` + 200% zoom, and 24 captured screenshots under `test-results/ux-screenshots/`.
  - `tests/test_phase_k_real_browser_e2e.py` on disposable PostgreSQL 18.3: **1 passed** (`35.36s`, live FastAPI + Vite preview, real `1080x1920` 6s MP4 playback, safe zones, SHA-256 approval, mobile `390px` check).
  - Full `pytest -q --tb=short -ra` on disposable PostgreSQL 18.3: **160 passed, 4 skipped** (`test_references.py` Docker container cases) in `892.74s`.
  - Live external gates (paid cloud AI coding / live YouTube & Instagram OAuth publishing) remain `BLOCKED_EXTERNAL` without owner-supplied funded keys/OAuth channels.

## LangGraph research evidence checkpoint

Source ranking and the pre-screenwriting evidence gate use AVS's existing retrieval sources. The gate uses verified topic coverage and can request one bounded follow-up. Firecrawl was used for development research only. The corrected runtime passed 14 focused tests.

## December 14 Stage 1 reliability checkpoint

The authorized Swiggy retry exposed a cached legacy `SPEC_INVALID` at `fact_check`. OpenAI fact-check requests now have a versioned wire-contract identity. Recovery preserves completed and ambiguous prior operations and permits a fresh dispatch for a known invalid old result. Four focused regression cases passed. One live retry reused the saved research, completed fact-checking and managed coding, and produced a 45-second portrait MP4. Studio QA passed and the review-page preview played.

The failed LangGraph production reached `fact_check` after research. An isolated response reproduced the failure by exceeding the fact-check rationale length omitted from the OpenAI request schema. The adapter now includes string length constraints in OpenAI strict output and reports the safe failing path and constraint. Fixtures for legacy approval and self-managed coding select their intended engine explicitly. The LangGraph Autopilot test now isolates the discovery function it calls. All 39 targeted cases and all 155 cases in the full PostgreSQL 18.3 run passed.

## Production remediation checkpoint

Quote and reservation binding, skill review and ownership, publication recovery, the delivery operation, UTC exposure, and forecast evaluation are implemented. Direct clip polling, download and probe now run outside write transactions. PostgreSQL migrations and isolated Linux references passed. The Compose stack reached API readiness and restarted both workers. Its worker has no isolated renderer configured.

The combined local backend suite passed 119 tests and the browser suite passed 22. The next release task is to qualify a deployed isolated renderer, then run authorized manual and scheduled provider and publication journeys. See [Production hardening report](PRODUCTION_HARDENING_REPORT.md).

# CURRENT_WORK

## Production Readiness Upgrade — Checkpoints 7 & 8 Complete (2026-12-13)

- **Creator-First Frontend (`web/src/`):**
  - Updated `/create` (`production.tsx`) with multi-platform destination cards (`Instagram Reels`, `YouTube Shorts`, `YouTube Standard 16:9`, `TikTok`, `LinkedIn`) + account readiness/export-only mode + duration limit `3..180s`, and immutable `Calculate cost quote` card (`low`/`expected`/`conservative`, shared vs. incremental, lower-cost alternative, and tariff disclosures).
  - Updated `/jobs/:id` (`review.tsx`) with `Output deliverables & platform readiness` panel, native per-target MP4 player with **Safe-zone overlay** guide toggle, editable target metadata (`PATCH /deliveries/{id}/metadata`), independent approve/publish/retry buttons, and batch set approval.
  - Updated `/usage` (`usage.tsx`) with KPI strip, daily burn SVG bar chart, stage/provider breakdowns, timezone selector, and interactive **Cost scenario planner** (`POST /usage/scenarios`).
  - Updated `/skills` (`skills.tsx`) with `My Skills`, `Team Library`, `Built-in Skills`, and `Import / Create` tabs, `.zip` / `SKILL.md` raw import, Markdown creation, $0 dry-run preview, rollback, and byte-identical download.
  - Updated `/settings` (`operations.tsx`) with **"Maximum videos processed at once"** label and **Live capacity & production queue** (`GET /operations/capacity`).
- **Full Validation (`Checkpoint 8` + `UsagePage` null-CPV fix):**
  - `uv run --no-sync ruff check backend tests migrations compress.py` -> `All checks passed!`.
  - `npm --prefix web run build` -> clean (`tsc --noEmit` + Vite `503ms`).
  - `npm --prefix web test` -> **22 passed in 32.3s** (desktop 1280, tablet 768, mobile 390, keyboard navigation, all legacy & new flows incl. null `cost_per_successful_video_usd` rendering `'Unavailable'`).
  - `STUDIO_TEST_POSTGRES_DSN=postgresql+psycopg://postgres@127.0.0.1:55433/avs_test uv run --no-sync python -m pytest -v --tb=short` -> **113 passed, 4 skipped** (`test_references.py` Docker container tests skipped because Linux Docker daemon was not started).
- **Updated Docs:** `contracts/OPENAPI_ENDPOINTS.md`, `operations/RUNBOOK.md`, and `project/CEO_DEMO_GUIDE.md`.

## Production Readiness Upgrade — Checkpoints 3–6 Complete (2026-12-13)

- **Multi-Platform Adaptation & Publishing (`platform_routes.py`, `delivery.py`, `worker.py`, `production.py`, `timeline.py`):** Wired `materialize_delivery_set` and approval revocation into legacy `worker.qa()`, LangGraph `final_assembly_node()`, and `compile_and_render_timeline()`. Added `/api/v1/platform-profiles`, `/production-quotes`, `/production-quotes/{id}/authorize`, `/jobs/{id}/deliveries`, `/deliveries/{id}/media|cover|captions`, `/deliveries/{id}/metadata`, `/deliveries/{id}/approve`, `/delivery-sets/{id}/approve`, `/deliveries/{id}/publish`, `/deliveries/{id}/retry-publish`, `/usage/forecast`, `/usage/scenarios`, and `/operations/capacity`. Verified real Chromium+FFmpeg 9:16 + 16:9 `source_reflow` preserving circle aspect ratio (`0.94..1.06` vs naive stretch `>2.5`), exact byte reuse across IG Reels & YT Shorts, isolated IG metadata revocation, and partial IG success + YT failure recovery without re-posting Instagram (`tests/test_multiplatform_delivery.py`).
- **User-Owned Agent Skills (`skills_service.py`, `skills_routes.py`, `skills_registry.py`, `agents/registry.py`):** Added ZIP & `SKILL.md` import/create/export (`GET /skills/{id}/download` byte-identical), security scanner (ZIP slip, symlinks, nested archives, zip bombs, injection/secret warnings, instruction-only execution policy), dry-run compatibility preview (`/skills/{id}/test`), role assignments (`/projects/{id}/skill-assignments`), rollback & archive preserving job-pinned SHA-256 hashes (`tests/test_skills_platform.py`).
- **LangGraph Hardening (`runtime.py`, `video_coder.py`, `production.py`, `run_manager.py`):** Added `BillableEvent` settlement & idempotent reconciliation on specialist and coding turns, pinned skill SHA-256 forwarding into `AgentRun.skill_versions` & `ProductionRun`, and budget-bounded critic repairs (`tests/test_production_recovery_matrix.py`).
- **Next:** Checkpoint 7 — Complete Frontend UX (`web/src/api.ts`, `production.tsx`, `review.tsx`, `usage.tsx`, `skills.tsx`, `operations.tsx`, `styles.css`) + Playwright responsive verification.

## Production Readiness Upgrade — Checkpoints 1 & 2 Complete (2026-12-13)

- **Schema & Migrations (`0011_production_readiness`):** Added 17 additive tables (`platform_profiles`, `production_targets`, `output_plans`, `delivery_sets`, `delivery_variants`, `delivery_approvals`, `price_cards`, `production_quotes`, `workspace_budgets`, `budget_reservations`, `budget_movements`, `billable_events`, `skill_packages`, `skill_versions`, `skill_role_assignments`, `outbox_messages`, `resource_leases`) and nullable `publications.delivery_variant_id` / `outbox_message_id`. Verified `upgrade -> alembic check -> downgrade 0004 -> upgrade -> alembic check` on both SQLite and live PostgreSQL 18.3 (`tests/test_migrations.py` 2/2 passed).
- **Scoped PostgreSQL Concurrency:** Replaced the application-wide `pg_advisory_xact_lock(738132700)` in `db()` with scoped `lock_workspace`, `lock_row`, and `with_skip_locked`, plus `ResourceLease` slot enforcement and startup orphan lease reclamation (`backend/studio/capacity.py`). Verified on PostgreSQL 18: 16 concurrent threads racing on a `$2.50` cap never overspent (2 accepted, 14 `QUOTA_EXCEEDED`), cross-workspace writes ran without global blocking, and 8 worker threads claimed 3 jobs with 0 duplicates (`tests/test_concurrency_and_finance.py`).
- **Financial Intelligence & Workflow Wiring:** Implemented integer `micro_usd` effective-dated `PriceCard` catalog, immutable `ProductionQuote` (low/expected/conservative, shared vs incremental, unknown tariff disclosure), `BudgetReservation` & `BillableEvent` non-double-counting reconciliation, and automatic unused hold release in `workflow.transition()`. Wired into `workflow.enqueue()`.
- **Next:** Checkpoints 3 & 4 — Wire `materialize_delivery_set` into `worker.py`, `agents/graphs/production.py`, and `timeline.py`, add outbox dispatch + `/api/v1` multi-platform/quote/usage/capacity routes in `platform_routes.py`, and run golden 9:16 + 16:9 Chromium/FFmpeg media proof (`tests/test_multiplatform_delivery.py`).

## Production Readiness Upgrade — Checkpoint 0 (2026-12-13)

- **Baseline Audit:** Inspected `AVS_Production_Readiness_Blueprint_2026-12-13.md`, `AVS_FINAL_ARCHITECTURE_AND_BUILDER_HANDOFF_2026-12-13/`, core contracts, LangGraph graphs, media runner, publishers, usage analytics, and frontend views.
- **Verified Official Specs:** Scraped/verified Meta IG User Media (Sep 28, 2026), YouTube Shorts 3-min eligibility & recommended encoding settings, TikTok Content Posting API, LinkedIn Page video specs, and OpenAI/Anthropic/Gemini 2026 pricing.
- **Baseline Blocker Fixed:** Restored fail-closed tracked-source exporter in `compress.py` (`tests/test_source_export.py` 5/5 passing).
- **ADR & Gap Matrix:** Recorded in `architecture/PRODUCTION_READINESS_ADR.md`.
- **Next:** Checkpoint 1 — Implement versioned `PlatformProfile`, `ProductionTarget`, `OutputPlan`, `DeliverySet`, `DeliveryVariant`, `DeliveryApproval`, `PriceCard`, `ProductionQuote`, `BudgetReservation`, `BudgetMovement`, `BillableEvent`, `SkillPackage`/`SkillVersion`/`SkillRoleAssignment`, `OutboxMessage`, `ResourceLease` models, additive migration `0011_production_readiness`, and scoped PostgreSQL row locking replacing the global advisory lock.

## LangGraph narration-only revision

Targeted narration regeneration starts from the current immutable version. It restores the approved source assets and prior stems by checksum, journals paid synthesis, and sends the new mix to the worker. The worker copies the encoded video stream while remuxing audio and exports revised captions. The new version points back to its predecessor and requires review. The regression verified an identical video stream, different audio, a changed target stem and preserved non-target stems with no new production run.

The built control room opened the fixture-produced version against the real FastAPI application. Edge loaded the LangGraph activity, played the revised stream, verified the ranged asset and opened the prior version.

## Recoverable edit execution

Generative timeline replacements now return a persisted processing state when the provider is still running. The worker resumes the original direct-generation operation and commits one immutable revision if the base still matches. A late result from a stale base remains in project media for reuse. The editor shows processing and offers the completed revision when it is ready.

Self-managed source edits now derive a stable attempt reference, validate the base archive and returned source manifest, and reuse completed source after a local interruption. An attempt with a dispatch marker and no terminal output requires reconciliation before another submission.

## Narration, edit planning and reference verification

Graph narration now commits a provider intent and a spend reservation before cloud synthesis. A worker replay copies hash-checked bytes from immutable storage and reuses recorded synthesis metadata. Unknown outcomes fail closed. Visual repair reuses the existing narration inventory when the critic requests no audio repair.

Model edit planning checkpoints the provider response before creating the edit session. Equivalent requests against the same timeline reuse that response. Ambiguous paid planner requests remain in the operation ledger. The existing execution confirmation and optimistic lock still apply.

Opted-in LangGraph MP4 references can reach supported creative vision models as timestamped contact sheets. Frames are decoded only inside the isolated media runtime, and the reference artifact records the actual sample times and analysis basis. Stage 2 receives the established text and assignment context.

The source-edit worker uses the cap quoted in its plan. Generative edits use the adapter's own estimate and keep a stable submission key for the edit session.

## Operation recovery closure

Read-only inspection matched five reported poll IDs to `scene_coding` operations. The direct clip list included other operation domains, and the poll path tried to dispatch them through the direct clip adapter. The affected job had durable scene sessions and no whole-project remote ID. Its budget pause was therefore ineligible for the old continuation handler.

Direct clip endpoints now enforce their operation domain and producer permissions for polling. Job details expose eligible whole-project or scene continuations and the remaining budget. Scene continuation is explicit, applies to a saved operation, and verifies the provider pause before raising its limit. Direct video submission now commits its intent before external dispatch.

## Integration audit and recovery checkpoint

Baseline is `main` at `26d08f81ee96904d539b36ae3f798129a528c17d` with 125 pre-existing worktree changes and Alembic head `0010_multi_agent_langgraph`.

| Area | Present in checkout | Open acceptance work |
|---|---|---|
| Lifecycle and planning | FastAPI, SQLAlchemy, LangGraph, specialist artifacts and two checkpointers | Verify restart and regeneration across saved interrupts |
| Source authorship | Managed and self-managed drivers, source validation, isolated render and MP4 QA | Reconcile paid submissions and verify live managed output |
| References | Scoped assets, image vision and video metadata | Authorized live adherence and video interpretation |
| Scenes and editing | Scene tasks, canvas source, editing graph and immutable versions | Cross-run source reuse and scoped revision recovery |
| Model and cost | Provider overrides, job spend and usage records | Coding selection enforcement and attempt settlement |
| Creator controls and release | Activity, notifications, review and independent publisher | Durable reconnect evidence and authorized publication |
| Benchmarks | Fixture production, local rendering and offline metrics | Funded manual and Autopilot scenarios and creative A/B |

The worker now resumes review decisions tied to the plan ID and hash. The review state follows the synchronous graph checkpoint. Final version creation and run completion share a transaction. Zero creative repair cycles is honored. Plan regeneration forwards creator feedback and reference assignments.

Graph 1.1.0 adds paid request reconciliation and excerpt-backed fact checking. Whole-project coding reuses managed-session accounting. Scene operations checkpoint verified independent source bundles and settle attempt commitments. The scene endpoint checks the current version, retains baseline narration and creative artifacts, revokes approval and uses the worker to regenerate the requested source. The browser exposes per-specialist provider, model, effort and cost settings where supported.

The timeline editor can now preview a LangGraph revision plan before applying it through the existing budget and expected-base checks. A scheduled Autopilot fixture exercised blank-topic discovery through an immutable local render and updated the rule result to `awaiting_review`.

## LangGraph Multi-Agent Production Architecture (2026-12-13)

- **LangGraph Runtime & Migration (`0010_multi_agent_langgraph`):** Installed `langgraph==1.3.3`, `langgraph-checkpoint==4.3.2`, `langgraph-checkpoint-sqlite==3.2.0`, `langgraph-checkpoint-postgres==3.3.0`. Added additive tables `production_runs`, `agent_runs`, `creative_artifacts`, `scene_tasks`, and `artifact_dependencies` in `backend/studio/db.py` and `migrations/versions/0010_multi_agent_langgraph.py`, and updated `migrations/env.py` to ignore `PostgresSaver` internal tables during `alembic check`.
- **Orchestration, Specialists & Editing Graph (`backend/studio/agents/`):**
  - Implemented `AgentModelPolicy`, capability checking (`capabilities.py`), progressive 14-skill disclosure & role tool permission enforcement (`registry.py`), budget/redaction ledger (`runtime.py`), deterministic `thread_id` checkpointing (`checkpoint_manager.py`), and semantic `JobEvent` projection (`events.py`).
  - Implemented `director`, `researcher`, `fact_checker`, `reference_continuity`, `screenwriter`, `storyboard`, `audio_director`, `video_coder`, `critic`, and `EditingGraph` (`revision_coordinator`), preserving `CodingAgentDriver`, `SelfManagedCodingDriver`, `TimelineRevision`, exact-hash `Review` approvals, and legacy `workflow_engine="legacy"` backward compatibility.
  - Added `/api/v1/agents/capabilities`, `/api/v1/videos/{id}/production-run`, `/api/v1/videos/{id}/creative-artifacts/{art_id}`, `/api/v1/videos/{id}/production-run/resume`, `/api/v1/videos/{id}/scenes/{scene_id}/regenerate` (`backend/studio/agent_routes.py`), and `/api/v1/timelines/{id}/edit/graph` (`backend/studio/editor_routes.py`).
- **Frontend Multi-Agent Controls:** Extended `web/src/api.ts`, `web/src/production.tsx`, `web/src/review.tsx`, `web/src/skills.tsx`, and `web/tests/control-room.spec.ts` for opt-in LangGraph execution, per-agent model overrides, specialist activity timeline, creative artifacts inspector, scene regeneration, and plan resume.
- **Verification:** `ruff check` passed (0 errors), `pytest -q --tb=short` passed **100 passed, 5 skipped** (PostgreSQL 18 migration + `PostgresSaver` verified separately in **2 passed** + `alembic check`), `npm --prefix web run build` passed, and Playwright passed **18 passed**. Live provider runs remain `BLOCKED_EXTERNAL` pending funded API credentials & OAuth accounts.

## V3 checkpoint F

The V3 creator, reference and timeline flow is implemented and verified locally. The curated skill and vision provider paths have transport fixture evidence. The remaining priorities are owner-authorized credential rotation, funded live source-generation proof and OAuth publishing verification.

## Final Product Completion & CEO Delivery (2026-12-12)

- **Schema & Contracts (`0009_studio_completion`):** Added `provider_operations`, `timeline_revisions`, and `edit_sessions` tables plus `project_id`/`operation_id` and nullable `job_id` on `usage`. Added Draft 2020-12 contracts `contracts/TIMELINE.schema.json` and `contracts/EDIT_PLAN.schema.json`. Verified upgrade/downgrade/upgrade and `alembic check` on both SQLite and disposable PostgreSQL 18.0.3.
- **Self-Managed Coding Driver:** Implemented `CodingAgentDriver` (`backend/studio/providers/coding_driver.py`) unifying managed sessions (`openai_agents`, `claude_managed`) and `self_managed_openai` (`backend/studio/providers/self_managed.py`, bounded OpenAI Responses API tool loop with path-jailed file tools, AST/JS syntax validation, token/cost budget caps, restart recovery, and real Playwright+FFmpeg MP4 render). Added 8-case creative benchmark comparison harness (`backend/studio/benchmark.py`).
- **Direct AI Video Generation:** Implemented capability-gated adapters for `gemini_omni` (`gemini-omni-1.2-flash` Interactions API), `veo` (`veo-3.1-*`), and `runway` (`gen4_5`, `gen4_turbo`, `aleph_2`) in `backend/studio/providers/video_gen.py`, plus durable `ProviderOperation` lifecycle, budget confirmation gates, ambiguous-timeout reconciliation, immediate expiring-URL download, FFprobe/FFmpeg decode validation, and `MediaAsset` registration in `backend/studio/video_gen_service.py` and `backend/studio/video_gen_routes.py`.
- **Canonical Hybrid Timeline & AI Agent Video Editor:** Implemented frame-exact hybrid timeline validation & compilation (`backend/studio/timeline.py`, `backend/studio/timeline_routes.py`) combining `source_coded` scenes, `video_clip`s, `image`s, `text_graphic` overlays, `xfade` transitions, 48 kHz narration/music/SFX ducking + `loudnorm`, and VTT/burned captions. Implemented NL edit planning, cheapest-route classification, optimistic concurrency (`TIMELINE_STALE`), and version restore in `backend/studio/editor_service.py` and `backend/studio/editor_routes.py`.
- **References, Cost Settlement, Notifications, Creative QA & CEO Demo:** Added `POST /projects/{id}/media/{asset_id}/interpretations/auto`, `project_settlement_summary` in `GET /usage`, `backend/studio/creative_qa.py`, deduplicated multi-event toast queue + opt-in Web Audio sound alerts + quiet mode in `web/src/app.tsx`, full editor & direct video generation UI in `web/src/editor.tsx`, and `python -m studio seed-ceo-demo` (`backend/studio/demo_seed.py`) with `project/CEO_DEMO_GUIDE.md` and `project/CEO_PRODUCT_OVERVIEW.md`.
- **Status:** **Locally validated and CEO-demo ready.** Live cloud inference/generation, real Docker Python sandbox execution on the target Linux host, admin password rotation, and live YouTube/Instagram OAuth publication remain external release gates.

## Remaining gaps continuation

Use the [gap matrix](REMAINING_GAPS.md) and latest entry in the [verification ledger](VERIFICATION.md). The project and separate audio upgrade now deploy through `0008_usage_reporting`. Milestone A closed archive and local container verification gaps. Password rotation is pending owner authorization. Milestone B adds auditable project usage reporting, managed-session reconciliation, and metered-overrun checks on budget admission. Milestone C adds bounded video/audio references, editable interpretation history, and per-scene assignment during creative-plan regeneration. Automatic semantic analysis and actual reference-byte reuse remain pending. The next implementation milestone is the controlled self-managed coding backend and direct video operation lifecycle.

## Multi-provider Voice AI & Audio Production Upgrade (2026-12-12)

- Separated **Speech Provider**, **Speech Model**, **Voice Identity**, and **Voice Configuration** (`backend/studio/providers/speech_base.py`, `backend/studio/contracts.py`, `backend/studio/providers/speech_registry.py`), preserving existing `OpenAIRealtimeSpeech` and `GET /api/v1/voices/{voice_id}/preview` compatibility.
- Implemented cloud speech adapters with capability gating and standardized errors: `OpenAIRealtimeAdapter`, `ElevenLabsAdapter` (`/v1/user/subscription`, `/v1/models`, `/v1/voices`, `/v1/text-to-speech/{voice_id}/with-timestamps`, voice design, consent-verified cloning), `GeminiTTSAdapter` (single-speaker & 2-speaker `multiSpeakerVoiceConfig`, separate TTS model entitlement validation), `AzureSpeechAdapter` (regional endpoint + XML-escaped SSML), `CartesiaAdapter` (`Cartesia-Version` + `/tts/bytes`), and `DeepgramAdapter` (`/v1/models` + `/v1/speak` + `dg-char-count`).
- Implemented secure self-hosted Kokoro-FastAPI (`self_hosted_kokoro`, Apache-2.0) adapter behind `STUDIO_SELF_HOSTED_TTS_ALLOWLIST` SSRF/metadata/redirect guards, alongside `local_system` fallback.
- Added Alembic migration `0007_voice_audio_platform` extending `stage_artifacts` with speech/QA metadata and adding `custom_voices` with explicit consent verification and safe revocation failure (`CUSTOM_VOICE_UNAVAILABLE`).
- Added `/api/v1/speech/*` endpoints (`backend/studio/speech_routes.py`), `PATCH /api/v1/projects/{id}`, `POST /api/v1/videos/{id}/narration/regenerate`, deterministic `audio_qa.py`, verified `speech_pricing.py`, and frontend UI in `web/src/voice-browser.tsx`, `web/src/operations.tsx`, `web/src/production.tsx`, `web/src/projects.tsx`, and `web/src/review.tsx`.
- Live cloud speech runs remain unverified pending authorized provider API keys/billing (`OPENAI_API_KEY`, `ELEVENLABS_API_KEY`, `GEMINI_API_KEY`, `AZURE_SPEECH_KEY`, `CARTESIA_API_KEY`, `DEEPGRAM_API_KEY`) or a running allowlisted Kokoro server.

## Production platform foundation (2026-12-12)

Phase 0 hardens the source exporter, removes the embedded local setup credential from the working copy, adds a provider adapter for OpenAI Realtime narration, and establishes the [creative benchmark](../quality/CREATIVE_BENCHMARK.md). The current manual and Autopilot fixture videos were re-probed and decoded. Continue with additive project ownership, legacy-job backfill, and authorized media assets. Follow with references and creative-plan review, style and voice auditions, direct generation and self-managed execution, hybrid composition and agent editing, then project usage and notification improvements.

The Projects screen and API now create workspace-owned projects, use their defaults when queuing a video, and show grouped jobs. Migration `0005_creative_projects` gives each existing job its own project. Explicit projects can cap cumulative job reservations. The existing version, artifact, and publication identities are preserved through their jobs. The next step is the isolated reference upload path.

The project reference workflow now accepts bounded still images through the isolated launcher, records role and reuse authorization, serves private previews, and snapshots observable image properties for the creative request. The optional plan gate pauses source generation after Stage 1. The same job can regenerate the plan within its existing budget and iteration limit. All six styles have local playable demos. English system voices support a fixed audition sample. Remaining work includes video and audio references, interpretation corrections and per-shot reference assignments, cloud and other-language auditions, direct providers and self-managed benchmarking, hybrid composition and generative editing, and the requested cost and notification upgrades.

## Product upgrade checkpoint (2026-12-12)

The audit found that Stage 2 defaulted to Astra, lacked a per-job reasoning setting, and merged several account failures. Production settings were tied to connection credentials, and job output visibility depended on final version creation. The upgrade extends the existing durable queue, artifact storage, and review/publishing bindings.

1. Extend the v1 job and provider capability contracts. Make the OpenAI Agents model default explicit, validate effort against the model, store the requested and effective settings, and distinguish session limits from account billing failures.
2. Build workspace model policies and publishing setup on top of the existing connection records and OAuth routes.
3. Use persisted job events and artifacts for the production timeline, notifications, previews, and recovery. Preserve immutable review bindings and test publishing reconciliation.
4. Run local verification and retain the existing live launch gates. The cost-safe test requirement in the upgrade specification requires explicit authorization for live paid generation and publishing.

Workspace model preferences now use a separate authenticated endpoint and are snapshotted when a manual or Autopilot job is queued. The Connections form exposes provider/model choices without showing API keys. Claude Managed has its own model effort mapping and session-budget classification. Next are persisted stage outputs and notifications.

The workflow fixture now verifies range playback of stored narration and persistent notification read state. The browser builds with the job timeline and notification center. A security audit found inherited direct execution of generated Python and a disabled Chromium sandbox. Addressing these launch-gate failures takes precedence over live runs.

Chromium now requires its native sandbox and generated Python requires a disposable networkless container. The default web project contract bundles authored WAV files so that HTML/JS projects can still render locally. The publishing page now explains each OAuth setup and handles callbacks with safe outcome codes. Stage 1 validates model-specific effort before sending provider requests.

The Create Video and Autopilot forms can save and apply named production settings. The setup check probes selected model access without submitting a job. Job detail includes bounded source previews and renderer checkpoint recovery. OpenAI budget continuation updates the existing session after explicit authorization within the job's existing cap. Notification preferences, bulk read state, dismissal, and in-app toasts are wired to persisted events.

Remaining launch work requires a billed managed-agent account, authorization for paid proof runs, an authorized publishing test account, and a Docker worker for isolated Python execution proof. Product gaps include first-class selective regeneration of dependent assets, in-app Claude budget continuation, and full TTS cost accounting and migration. Live launch gates retain their blocked or partial status.

**Updated:** 2026-12-11
**Owner:** BUILDER AGENT / INTEGRATOR

## Completed Architectural Migration (v1 composition-only -> v2 dynamic codegen)
- Replaced `composition.json`-only Stage 2 contract with `contracts/VIDEO_PROJECT_ARTIFACT_CONTRACT.md` (`2.0.0`) validator in `backend/studio/manifest.py` (`validate_project_bundle`, archive traversal/symlink/zip-bomb/executable guards, source SHA-256 verification).
- Upgraded `backend/studio/story.py` and `backend/studio/research.py` so Stage 1 CREATIVE AGENT produces both schema-valid `video_spec.json` and unabridged director-quality `director_brief.md`, plus `genre_topic_candidates` for genre-only manual creation (Journey B).
- Added `backend/studio/media/tts_broker.py` (trusted backend OpenAI `gpt-4o-mini-tts` broker with explicit fallback to local speech engine; zero secrets exposed to Stage 2 sandbox).
- Updated `backend/studio/providers/production.py` and `http.py` to mount full Stage 2 `job-input/*` + `STARTER_RUNTIME.md`, require `project.zip` + `production-manifest.json` (`2.0.0`), support bounded repair/revision with `prior_project/`, and map `credit_balance_exhausted` / `usage_limit_exceeded` to `PAYMENT_REQUIRED` (`blocked_external`).
- Built isolated source-executing renderer in `backend/studio/media/sandbox_runner.py` + `web_render_runner.mjs` (Playwright Chromium with strict `page.route` egress blocking + FFmpeg H.264/AAC encoding + stem audio ducking/loudnorm + `rerender_authored_project`).
- Restored `backend/studio/instagram.py` and wired Instagram OAuth + Reels publishing into `routes.py`, `connections.py`, `workflow.py`, `worker.py`, and `web/src/operations.tsx`.
- Updated `web/src/api.ts`, `web/src/production.tsx`, `web/src/review.tsx`, `web/playwright.config.ts` (genre-only creation, advanced Stage 1/2 controls, `director_brief.md` & generated source provenance viewer).

## Active External Blockers
- Live `tests/prove_dynamic_e2e.py` run (`afbe299f`) succeeded through Stage 1 (`gpt-5.4-mini`), live research/Autopilot discovery, OpenAI TTS stems, and Stage 2 session creation (`gpt-6-astra`), then OpenAI exhausted organization billing credits (`429 type="insufficient_quota", code="credit_balance_exhausted"`).
- Anthropic, Gemini, YouTube OAuth, and Instagram OAuth credentials are not provisioned in this environment.

## V3 checkpoint A

Hallmark redesign baseline recorded in `design/DESIGN.md`. Preserve the dirty V2 tree and the current production and release contracts. Start with Create and its project-scoped references, then the activity and editor.

## V3 checkpoint B

Creator navigation, recent projects, guided Create sections and in-place project reference selection are implemented. Existing routes and legacy project-less production entry remain available. Browser drafts use tab-scoped storage and queue retries reuse the request key.

## V3 checkpoints C–E

Production now shows recorded stage evidence and next actions. Immediate action feedback shares a UI with durable Inbox updates. The project editor uses a real player, frame ruler, clip inspector and URL-backed revision selection. Explicit model planning reports provider failure. Curated job skills and opted-in still image input are now wired to their compatible adapters.

## Production completion baseline

The existing dirty checkout is the integration baseline. Docker Desktop was started after the initial Linux-engine connection failed. Compose configuration validated. The web build passed and the browser baseline returned 22 passed. The backend suite is running with the repository-root-aware invocation. The Unix-socket render boundary, capability checks and container build are in progress.

### Renderer integration checkpoint

Implemented renderer protocol v1 and the Compose renderer service. Both nested execution probes passed in a networkless Linux container with the configured seccomp profile. The final image build and regular worker fixture rendering are in progress.

### Installed-contract checkpoint

The regular Compose stack became healthy with both renderer probes passing. The first fixture failed when the installed worker tried to read the source-checkout path for the manifest JSON schema. The wheel now packages the canonical JSON schemas and the manifest, story, timeline and editor validators use the shared loader. Pending proof uses the rebuilt wheel inside the regular worker.

### Deployed source and audio checkpoint

The rebuilt Compose worker validated installed schemas and rendered three narrated source projects. Chromium reused the original source for both aspect ratios with different layout. Python produced native 1920×1080 frames. All three passed FFprobe, full FFmpeg decode and SHA-256 verification. Representative frames were reviewed. The initial Python fixture named its module signal.py and shadowed the standard library; the same fixture passed after renaming the entry point. Coordinated recovery verification is running.

### Recovery and deployed workflow checkpoint

After a renderer and worker restart, deployment readiness returned. A PostgreSQL/media snapshot restored into a fresh test project and matched all four registered artifacts. The deployed LangGraph fixtures exposed an empty Compose pricing override being treated as invalid JSON in strict mode. Empty now uses the existing verified rate catalog. A separate fixture rerun is exercising the regular worker with the equivalent explicit empty-object override before the rebuilt default is checked.

### Release checkpoint

The deployed manual, scheduled-autopilot, checkpoint recovery, delivery and reference fixtures returned 11 passed. The latest regular Compose image verified installed schemas and strict pricing with an empty override. Stopping the renderer gave render readiness HTTP 503 while control-plane readiness stayed HTTP 200. Restart restored both profiles and all three saved video hashes. The local release verdict is READY_FOR_INTERNAL_TESTING. Public launch remains BLOCKED_EXTERNAL. See FINAL_PRODUCTION_REPORT.md for unresolved local work and the access checklist.


## Final Core Completion — Checkpoint 1: Phase A Local Reliability (2026-12-14)
- **Speech TX Boundaries (`speech_checkpoint.py`, `tts_broker.py`, `speech_service.py`, `worker.py`):**
  - Unified `durable_speech_dispatch` executing external TTS strictly outside DB transactions (`Claim -> Authorize -> Persist Intent -> Execute Outside TX -> Validate -> Finalize -> Reconcile`).
  - Enforced cumulative budget tracking and `custom_voice_validator` across `all_gemini` multi-speaker, `OpenAIRealtimeSpeech`, and single-speaker segments; added `input_fingerprint` stem reuse and terminal budget recommit/release on regeneration.
- **Crash-Safe Artifact GC (`backend/studio/artifact_gc.py`, `__main__.py`, `platform_routes.py`):**
  - Added two-pass `run_artifact_gc` with workspace reference indexing, active `ResourceLease` protection, grace period, quarantine (`quarantine.json` metadata + auto-restore if re-referenced), stale work cleanup, `gc-artifacts` CLI, and `POST /api/v1/operations/artifacts/gc`.
- **PostgreSQL 18 Verification (`tests/test_phase_a_reliability.py`, `tests/test_migrations.py`):**
  - Fixed `test_migrations.py[postgresql]` isolation and verified 18/18 tests passed on disposable PG 18.3 (including quote -> reservation -> LangGraph PostgresSaver -> coding -> Chromium render -> delivery -> 12-point failure injection).
- **Next Unblocked Action:** Checkpoint 2 (Phase B) — strengthen versioned capability registry & durable Stage 2 coding lifecycle.


## Final Core Completion — Checkpoint 2: Phase B Capability Registry & Coding Lifecycle (2026-12-14)
- **Versioned Capability Registry (`backend/studio/providers/capability_registry.py`, `connections.py`, `agents/capabilities.py`):**
  - Added `CAPABILITY_REGISTRY_VERSION = "2026-12-14.1"` recording all 13 required capability/entitlement/billing fields per `(provider_id, model_id)` and exposed it on `GET /api/v1/providers` and `validate_agent_model_capability`.
  - Fixed fail-closed model validation in `validate_managed_effort`, `validate_self_managed_settings`, and `validate_agent_model_capability` so uncataloged models fail with `UNSUPPORTED_MODEL_SETTING` even when `reasoning_effort=None`.
- **Durable Stage 2 Operation Lifecycle (`backend/studio/worker.py`):**
  - Integrated `ProviderOperation(domain="coding_session")` into `Worker.generate()` across pre-dispatch (`state="dispatching"`), timeout ambiguity (`state="unknown"`), `recover_submission`, and `collect_outputs` cost/manifest settlement.
- **Verification & External Blocker:**
  - `tests/test_phase_b_coding_lifecycle.py tests/test_providers.py tests/test_self_managed_coding.py tests/test_studio.py`: **36 passed in 23.26s** (`ruff check` clean).
  - Live managed cloud coding execution remains `BLOCKED_EXTERNAL` (OpenAI credits exhausted / Anthropic managed credentials absent).


## Final Core Completion — Checkpoint 3: Phases C & D Full-Length Benchmarks & Audio (2026-12-14)
- **Full-Length Source-Authored Benchmarks (`backend/studio/benchmark.py`, `tests/test_phase_c_d_benchmarks.py`):**
  - Updated flagship benchmark specs (`mascot` 45s, `doodle` 45s, `animated_documentary` 60s) and verified real end-to-end rendering through Playwright `web_canvas` + FFmpeg + `loudnorm` + `validate_video` + `validate_variant_against_profile`:
    - Case A (`Why do fireflies glow?`, 45s 1080×1920 @ 30fps, IG Reels): `2ed6be2b...` (`passed=True`).
    - Case B (`The water cycle`, 45s 1080×1920 @ 30fps, YT Shorts): `5985dedd...` (`passed=True`).
    - Case C (`Old coastal lighthouse`, 60s 1920×1080 @ 30fps, YT Standard): `b18dd48a...` (`passed=True`).
    - Confirmed 12fps Reels fixture is explicitly rejected (`below minimum`).
- **Human Creative Scorecard & Scene-Level Provenance (`0014_review_scorecard.py`, `creative_qa.py`, `contracts.py`, `workflow.py`, `worker.py`, `production.py`):**
  - Added migration `0014_review_scorecard` + `CreativeScorecard` (all 14 1..5 dimensions) persisted on `Review` without mutating immutable release hashes.
  - Added `build_scene_provenance` tracing `Research -> Storyboard -> Source Code -> Audio Stems -> Rendered Frames -> QA` across both `Worker.qa` and `LangGraph final_assembly_node`.
- **Next Unblocked Action:** Checkpoint 4 (Phase E) — bounded live research adapter, 10-factor topic scoring, follow-up-aware deduplication, and Autopilot verification.


## Final Core Completion — Checkpoint 4: Phase E Research & Autopilot (2026-12-14)
- **Research & Live Web Adapter (`backend/studio/research.py`):**
  - Added optional bounded `firecrawl_search` (`limit <= 5`, `public_link` SSRF filtering, HTML/control-char sanitization, tool cost tracking) integrated cleanly into `dossier(...)` when `FIRECRAWL_API_KEY` is present (never mandatory).
- **10-Factor Ranking, Windowed Dedup & Canonical Autopilot (`backend/studio/autopilot.py`, `contracts.py`, `routes.py`, `worker.py`):**
  - Upgraded `rank_candidate` to evaluate relevance, freshness, evidence quality, audience suitability, creative potential, visual feasibility, novelty, previous coverage, cost fit, and factual risk while rejecting weak/stale/sensitive candidates even with huge trend counts.
  - Added `dedup_window_hours` + `select_novel_topic` distinguishing duplicate topics from legitimate follow-up developments (`evidence_hash` change + >6h newer source).
  - Updated `enqueue_rule` to create canonical `ProductionQuote` + `BudgetReservation` for scheduled and manual rule triggers cleanly.
- **Verification:** `pytest tests/test_phase_e_autopilot.py tests/test_research_policy.py` -> **7 passed in 10.68s** (`ruff check` clean).
- **Next Unblocked Action:** Checkpoint 5 (Phase F) — YouTube/Instagram publishing verification, bidirectional partial-failure retries, and scoped media audit.


## Final Core Completion — Checkpoint 5: Phase F YouTube & Instagram Publishing (2026-12-14)
- **Scoped Media Auditing & Partial Failure Isolation (`backend/studio/instagram.py`, `tests/test_phase_f_publishing.py`):**
  - Updated `instagram.publication_media` to persist an immutable `"publication_media.retrieved"` audit entry on valid scoped token downloads.
  - Verified bidirectional partial failures: (a) IG succeeds + YT chunk upload fails -> retries ONLY YT with zero IG calls; (b) YT succeeds + IG container errors -> retries ONLY IG with zero YT calls; (c) expired/invalid media fetch token rejected cleanly (`403`).
- **Verification:** `pytest tests/test_phase_f_publishing.py tests/test_youtube.py tests/test_instagram.py tests/test_release_policy.py tests/test_multiplatform_delivery.py` -> **18 passed in 64.67s** (`ruff check` clean). Live OAuth channel tests remain `BLOCKED_EXTERNAL`.
- **Next Unblocked Action:** Checkpoint 6 (Phase G) — qualify `langgraph_v1` vs `legacy` on PostgreSQL and set default for new jobs if verified.


## Final Core Completion — Checkpoint 6: Phase G LangGraph Default Qualification (2026-12-14)
- **PostgreSQL 18 Engine Comparison & Default Switch (`backend/studio/contracts.py`, `tests/test_phase_g_langgraph_default.py`):**
  - Head-to-head PG 18 run: `legacy` (`awaiting_review`, `13.547s`, `qa_passed=True`, `scene_provenance_count=1`) vs `langgraph_v1` (`awaiting_review`, `10.468s`, `qa_passed=True`, `ProductionRun.status='completed'`, `scene_provenance_count=1`).
  - Switched `ExecutionFeatures.workflow_engine` and `Settings.default_workflow_engine` to `"langgraph_v1"` for new jobs while preserving historical legacy records and explicit `"workflow_engine": "legacy"` compatibility (`tests/test_e2e_workflow.py`, `tests/test_voice_integration.py`).
- **Next Unblocked Action:** Checkpoint 7 (Phases H, I, J) — invoice adjustment reconciliation, PG restore with pending/ambiguous operations, load concurrency & security qualification.


## Final Core Completion — Checkpoint 7: Phases H, I, J Finances, Restore & Load (2026-12-14)
- **Delayed Invoice Reconciliation (`backend/studio/finance.py`, `platform_routes.py`):**
  - Added `classify_financial_precision` (preserving `unknown` rather than zero) and idempotent `reconcile_invoice_adjustment` + `POST /api/v1/operations/billable-events/{event_id}/reconcile` updating `BillableEvent`, `BudgetReservation`, `BudgetMovement`, and `ProviderOperation` cleanly without double-counting.
- **PostgreSQL 18 Restore, Load & Security (`tests/test_phase_h_i_j_ops.py`):**
  - Verified `pg_dump` -> `psql` + media object restore with ambiguous coding & uncertain publication state (`REMOTE_SUBMISSION_UNKNOWN` fenced, zero blind resends, GC dry-run intact).
  - Measured 2-concurrent (`wall=5.297s`, `[5.297, 5.297]`) and 4-concurrent (`wall=8.032s`, `[7.969..8.032]`) Web Canvas renders plus seccomp, non-root `USER 10001`, zip traversal, and external network abort protections.
- **Next Unblocked Action:** Checkpoint 8 (Phase K) — real-backend browser creator E2E against live FastAPI + real rendered MP4.

## Official product branding

The approved SVG and generated browser assets are integrated with sign-in, session startup, the authenticated error boundary, and responsive navigation. A real sign-in against a disposable local backend produced the desktop, tablet, and mobile captures. The final build and browser suite passed after the compact header spacing fix.

## Creative Intelligence V2

Release classification: **partial implementation, locally verified**.

| Requirement | Delivery and verification | Remaining implementation or proof |
|---|---|---|
| Discovery | `intelligence.py`, migration 0017, both browser surfaces, worker claims, idempotency, retries, recovery and API cancellation. Both selection flows pass immutable evidence into the selected topic's production job. Browser fixtures passed and a live public-source API/worker smoke returned four NASA/Crossref-backed candidates. | Genre/language-aware creative concepts, paid sources and cancellation controls in the browser. |
| Independent operations and finance | Discovery performs public reads and creates no video job or paid model dispatch. | Paid operation reservations, unknown-outcome reconciliation across scopes, independent reference/skill/prompt operations and their operational controls. |
| Skills | Active page supports Markdown, ZIP and folders. Create sends canonical fields. Administrators review exact hashes. Coding adapters receive approved instructions and eligible text resources, never script bytes. Archive and adapter regressions passed. | Repository/CLI imports, skill evaluations, binary resources, broader specialist delivery and live managed-agent resource-use proof. |
| Specialist context | Prompt bundle 2.0.0 is delivered through provider system fields. Reservation estimates include final skill guidance, system instructions, wire schema and supported visual context. Request recovery guards unresolved paid attempts. | Full prompt compiler, context manifests, evaluation and rollout controls. |
| References | Measured observations are in early director context. Authorized video delivery uses adaptive timestamped contact sheets in isolated decoding. Legacy three-frame records remain valid. | Deep audiovisual Reference DNA, persistent analysis reuse, and multimodal interpretation before creative direction. |
| Creative workflow | New jobs pin storyboard 2.0. First drafts can retime scene beats. Multiple shots per scene reach full-project and scene-scoped coding with timed cues and grouped cache dependencies. Explicit manual fiction uses empty claim lists. Existing factual gates and revision timing remain enforced. | Full graph-version registry, broader genre strategy, richer dialogue and production timelines. |
| Production, audio and quality | The existing executable-source contract remains authoritative. Critique samples shot midpoints across the timeline. Hard cuts are recorded without a forced repair. Local fixture production renders and selective scene revision passed. | Preview-first production, licensed asset resolver, expressive audio direction, timestamped structured findings and broader automated repair. |
| Release proof | Local fixtures, browser journeys, migration tests, real isolated media decoding and live public discovery were exercised. | Live managed-source-to-MP4 manual and unattended runs, matched creative benchmark, live provider spend reconciliation, deployed validation and approved social publication. |

Paid acceptance is pending authorization for a benchmark pilot with a defined spend cap and a verified managed coding environment. Publishing proof requires an authorized test destination and human approval of the exact rendered version.

### Continued V2 implementation

- Paid operations support prompt evaluation, exact skill-version evaluation and visual reference analysis. Workspace and project budgets count standalone commitments and invoice-reconciled spend. The worker keeps the hold and fences redispatch when the result is ambiguous. Skills and project references expose explicit spending authorization.
- Repository import uses the normal security approval lifecycle. The source loader verified a public 76-file GitHub package pinned to an upstream commit. Scope is public GitHub repositories and a documented subset of skills installer commands.
- Normalized references retain deterministic peak, RMS and level-rise measurements. Paid visual analysis uses normalized stills or sampled video frames. The model does not receive reference audio. An explicit apply action snapshots accepted guidance into future production before the director call.
- New full-project Studio hybrid runs render an immutable, reduced-resolution technical preview from the validated source before final rendering. The preview endpoint is workspace authenticated and separate from approval.
- Creative critique 1.1.0 binds findings to actual captured samples and exposes those timestamps for review. Automated source repairs use only grounded, actionable findings. Ordered dialogue can use explicitly configured cast speakers.
- Standalone paid idea development now uses the selected immutable discovery result, requested language and genre, and rejects citations missing from its evidence. Remaining work includes broader audiovisual analysis and providers, richer context tooling, licensed catalog assets, wider preview and repair coverage, and live acceptance proof.

### Single-video live pilot

One manual fictional mascot job was admitted with a $0.95 AVS ceiling. OpenAI rejected the creative director request with PAYMENT_REQUIRED. No coding session or MP4 exists. The pilot worker was stopped with no retry. A funded provider connection is the external dependency for resuming this same job.

### Local-only continuation

- The pilot worker remains stopped. Provider-dependent tests use fixtures. No paid calls were made.
- The specialist context compiler records a versioned manifest with final prompt, system prompt and wire schema hashes, token estimates, and skill and media counts. The technical panel exposes the estimate and input counts.
- Create Video and Autopilot now expose cancellation for the actual discovery operation and display its terminal cancellation state.
- Normalized reference clips record coarse cut intervals and between-cut pixel change. Project references display estimated cut times, sampling rate and measured audio levels.

Remaining local work includes the graph version registry, licensed catalog asset sourcing, and preview and repair support beyond the current execution paths. Broader provider and managed video proof remain deferred while live work is paused.

### Graph registry checkpoint

New storyboard 2.0 runs pin graph 2.0.0, and recovery resolves the stored version. Historical versions share a checkpoint-compatible builder. Four registry tests passed.

### Licensed assets checkpoint

Managed LangGraph coding receives selected, normalized source PNGs with explicit project reuse rights. The resolver pins the hash and enforces an aggregate byte limit. Local asset and provider contract tests passed. External catalog search and license acquisition are separate from this project-upload lane.

### Scene-parallel preview and repair checkpoint

Studio scene-parallel runs render the combined executable project at preview resolution before final output. Preview provenance binds the contributing authored scene artifacts. Combined archives preserve scene asset metadata and stable ZIP bytes. Grounded repair plans restrict reuse decisions to actual screenplay IDs, and unscoped findings use the complete target set. Project-authorized managed PNG ingress, preview and repair work used local tests. Third-party licensed catalog discovery, wider preview profiles and live gates remain separate work.
