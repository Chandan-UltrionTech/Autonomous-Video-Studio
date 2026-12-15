## QA final assembly recovery (2026-12-15)

- The saved graph for `f3c8148c-bec5-49c3-ac49-b4b8b6f415a3` resumes at `final_assembly`. The copied checkpoint replay reached review with the original MP4 using the updated code and blocked network connections.
- The local job is now `awaiting_review` on version 1. Recovery reused the checkpoint with network connections blocked and preserved the provider operation and publication counts. The fresh generation worker completed the export-only delivery. The publisher was left stopped.

## Offline speech and benchmark checkpoint (2026-12-15)

- Project References → Reference guidance → Transcribe locally generates a reviewable speech draft, estimated pace and segment gaps for normalized audio. The local English medium.en model recovered both sentences from a Windows SAPI test recording at 109 estimated words/minute. Only reviewed guidance is saved explicitly. Deployment requires Whisper, cached weights and FFmpeg on the API host. General sound classification and embedded MP4 speech are outside this WAV path.
- `npm --prefix web run build` passed. `uv run --frozen python -m pytest -q tests/test_references.py tests/test_paid_intelligence.py tests/test_phase_f_publishing.py tests/test_concurrency_and_finance.py --tb=short` passed 18, skipped four Docker and one PostgreSQL case. `pytest -q tests/test_references.py -k fixture` passed the additional tenant and MIME denial checks.
- `python quality/local_cases.py` produced eight authored local fixtures with distinct scenarios and SAPI speech. All eight decoded fully via FFmpeg. FFprobe records and hashes are in `.studio-data/local-cases/results.json`. Three samples per video were reviewed in `.studio-data/local-cases/review.png`. All narration stems fit their slots. The long examples have substantial pauses. These fixtures exercise technical output. Managed creative performance remains unmeasured.
- No paid calls or pilot actions. Docker was unavailable for a fresh status check. Manual and scheduled managed runs, billing comparison, blind review and approved OAuth publication still require external authorization or credentials.

## Creative Intelligence V2 — Follow-up handoff (2026-12-15)

- Catalog acquisition now verifies provider metadata, and Project References exposes search/import and consented audio-only metrics analysis. Reimport earlier catalog assets for new coding runs. Production Settings exposes admin rollout controls. Partial settings updates preserve saved rollout configuration.
- Previously skipped Docker and PostgreSQL tests passed with the Docker reference sandbox and a disposable PostgreSQL instance. Detailed results are in `project/VERIFICATION.md`.
- The subsequent checkpoint covers speech and fixture rendering. The older benchmark report counted report inputs and separately verified a sample render.
- Keep pilot `4575628b-bed3-4640-afa5-32eb81572387` paused. The pilot worker is exited and this follow-up made zero paid calls. Keep live manual/Autopilot, live billing and model comparison, and approved OAuth publish deferred.

## Creative Intelligence V2 — Earlier Local Release Handoff (2026-12-15)

- **Status at that checkpoint:** Five V2 workstreams had local implementation and test evidence. The follow-up above supersedes this checkpoint's closure assessment.
- **Verified Checks:** `ruff check backend tests migrations` clean; `alembic check` clean; Workstreams 1–4 suites + 30/2-PG-skip cross-cutting backend/benchmark/migration/recovery suite + 40/2-PG-skip lifecycle/security/research/timeline suite + Vitest (`10 files, 22 passed`) + `vite build` (`1.75s`) + Playwright (`13 passed`) + FFprobe/FFmpeg playback & source lineage inspection all passed cleanly.
- **Deferred External / Operational Blockers (`BLOCKED_EXTERNAL`):** Live managed manual & Autopilot paid executions, blind live-model creative comparison, live invoice spend reconciliation, approved YouTube/Instagram OAuth publication, Linux Docker `AVS_TEST_REFERENCE_CONTAINER=1` container runs, and dedicated PostgreSQL 18 `STUDIO_TEST_POSTGRES_DSN` runs (not launched under current pause/no-spend constraints).

## Creative Intelligence V2 — Workstream 4 Handoff (2026-12-15)

- **Completed:** Prompt evaluation rubric checks & workspace `rollout_controls` (`contracts.py`, `workflow.py`, `paid_intelligence.py`), deterministic `genre_routing` (`director.py`, `screenwriter.py`, `agents/contracts.py`), dialogue turn offsets & `AudioPlan.timing_summary` (`audio_director.py`), validated `production_timeline` `CreativeArtifact` persistence (`timeline.py`, `production.py`), and approved non-executable `.yaml/.yml/.vtt/.srt/.svg` role-scoped skill resource delivery (`skills_service.py`, `agents/registry.py`, `agents/runtime.py`, `agents/context.py`). Pilot job `4575628b-bed3-4640-afa5-32eb81572387` untouched; live worker stopped; zero paid calls.
- **Verified Checks:** `.\.venv\Scripts\ruff.exe check backend tests migrations` (`All checks passed!`); `.\.venv\Scripts\python.exe -m pytest -v tests/test_workstream4_specialist_skills_workflow.py tests/test_screenwriter_dialogue.py tests/test_skills_platform.py tests/test_skill_source.py --tb=short` -> **13 passed in 34.60s**.
- **Next Workstream:** Run Workstream 5 local release evidence (backend regression, migrations, recovery, security, benchmark harness with local executable-source renders, frontend unit/build/Playwright E2E, playback/lineage/repair inspection).

## Creative Intelligence V2 — Workstream 3 Handoff (2026-12-15)

- **Completed:** Measured motion/editing-rhythm/audio-dialogue cadence extraction (`inspect_reference_av.py`, `reference_media.py`), structured `measured_observations`/`model_inferences`/`limitations`/`consent_and_rights` persistence (`reference_intelligence.py`, `paid_intelligence.py`), exact asset-SHA-256 reuse (`reusable_reference_analysis`, `reference_snapshot`), and pre-Director creative guidance assembly (`director.prepare_reference_direction_guidance`). Zero paid calls; pilot job `4575628b-bed3-4640-afa5-32eb81572387` untouched.
- **Verified Checks:** `.\.venv\Scripts\ruff.exe check backend tests migrations` (`All checks passed!`); `.\.venv\Scripts\python.exe -m pytest -v tests/test_paid_intelligence.py tests/test_references.py --tb=short` -> **10 passed, 4 skipped**.
- **Next Workstreams:** Remaining specialist, skills, and workflow requirements (Workstream 4) and local release evidence (Workstream 5).

## Creative Intelligence V2 — Workstream 2 Handoff (2026-12-15)

- **Completed:** Preview profiles (`fast`, `balanced`, `studio`), Stage 2 preview execution modes (`hybrid`, `auto`, `self_hosted`, `cloud`, `scene_parallel`), bounded actionable preview/scene repair routing reusing original authored source & preserving unaffected scenes/audio stems, immutable version hash approval isolation, budget exhaustion stop (`QUOTA_EXCEEDED`), restart/retry continuity, and unsupported route blocking.
- **Verified Checks:** `.\.venv\Scripts\ruff.exe check backend tests migrations` (`All checks passed!`); `.\.venv\Scripts\python.exe -m pytest -v tests/test_source_repair_plan.py tests/test_preview_and_repair_routing.py --tb=short` -> **4 passed** in `134.06s`.
- **Next Workstreams:** Deeper audiovisual reference analysis (Workstream 3), specialist/skills/workflow completions (Workstream 4), and local release evidence (Workstream 5).

## Creative Intelligence V2 — Workstream 1 Handoff (2026-12-15)

- **Completed:** Verifiable licensed catalog sourcing (`backend/studio/licensed_catalog.py`, `reference_routes.py`, `licensed_assets.py`, `contracts/VIDEO_PROJECT_MANIFEST.schema.json`, `video_coder.py`, `sandbox_runner.py`, `creative_qa.py`, `production.py`, `worker.py`). Pilot job `4575628b-bed3-4640-afa5-32eb81572387` remains untouched and live worker stays stopped (zero paid calls).
- **Verified Checks:** `.\.venv\Scripts\ruff.exe check backend tests migrations` (`All checks passed!`); `.\.venv\Scripts\pytest.exe -v tests/test_licensed_coding_assets.py tests/test_references.py` -> **6 passed, 4 skipped** (Docker reference cases skipped without `AVS_TEST_REFERENCE_CONTAINER`).
- **Next Workstreams:** Preview coverage and repair routing (Workstream 2), deeper audiovisual reference analysis (Workstream 3), specialist/skills/workflow completions (Workstream 4), and local release evidence (Workstream 5).

## Worker Checkpoint Diagnostics & Stale-Worker Hardening Handoff (2026-12-15)

- **Process Hygiene:** Stale `2026-12-14` worker (`PID 6376` / `12236`) was terminated; `studio.db` has 0 active leases (`active/leased jobs: []`, `resource_leases: []`), and `python -m studio.worker --once` succeeded against `0018_intelligence_finance`. Start a single fresh API, worker, publisher, and Vite dev server with `.env` loaded when resuming local testing.
- **Verified Local Checks:** `ruff check backend tests migrations` (`All checks passed!`), `alembic check` (`No new upgrade operations detected.`), `pytest -q tests/test_phase_a_reliability.py tests/test_migrations.py tests/test_production_recovery_matrix.py tests/test_ux_redesign_api.py` (`14 passed, 2 skipped` PG cases without `STUDIO_TEST_POSTGRES_DSN`), `npm --prefix web run test:unit -- --maxWorkers=2` (`10 files, 22 passed`), and `npm --prefix web run build` (`tsc --noEmit` 0 errors, `vite build` `2.38s`).

## Creative Control Room UX Redesign Handoff (2026-12-15)

- **Status:** `UX_REDESIGN_COMPLETE_LOCAL_VERIFIED` (`BLOCKED_EXTERNAL` remains for live paid cloud provider runs, live OAuth social publishing, and Linux Docker container tests when Docker daemon is not started).
- **Schema Head:** `0016_ux_redesign_foundations` (migrations `0015_ux_redesign_display_title.py` and `0016_ux_redesign_foundations.py` verified via `test_migrations.py` on both SQLite and PostgreSQL 18.3).
- **Frontend Entry & Preserved Engine:** `web/src/app/{AppShell.tsx,AppRoutes.tsx,providers.tsx}` serves all routes cleanly using Tailwind v4 + Radix + TanStack Query + TanStack Table + Recharts + Sonner + Geist Variable with zero pill (`rounded-full`) shapes. `web/src/editor.tsx` (`HybridEditorPanel` frame/timeline engine) and all Stage 1 / Stage 2 coding-agent, budget/quote ceiling, and SHA-256 approval safety gates are preserved intact.
- **API Route Alignments Verified Against FastAPI:** Authenticated identity queries `GET /api/v1/me` (`providers.tsx`), notification settings use `/api/v1/notification-preferences`, LangGraph run diagnostics query `/api/v1/videos/{id}/production-run`, health probes `/api/v1/health/ready`, and workspace accounts `/api/v1/publish-accounts`.
- **Verified Local Checks:**
  - `.\.venv\Scripts\ruff.exe check backend tests migrations`: `All checks passed!`
  - `.\.venv\Scripts\alembic.exe check`: `No new upgrade operations detected.` (`0016_ux_redesign_foundations`)
  - `npm --prefix web run test:unit`: **10 files, 21 passed** (`9.92s`)
  - `npm --prefix web run build`: `tsc --noEmit` 0 errors; `vite build` `1.10s`
  - `npm --prefix web test -- --reporter=list`: **7 Playwright specs passed** (`55.6s`, 24 screenshots in `test-results/ux-screenshots/`, Axe WCAG 2.2 AA 0 serious/critical issues)
  - Full PostgreSQL 18.3 `pytest -q --tb=short -ra`: **160 passed, 4 skipped** (`test_references.py` container cases) in `892.74s`

## LangGraph research evidence checkpoint

Graph and evidence ledger 1.2 add topic coverage and freshness checks before screenwriting. The runtime uses Crossref, Wikipedia, and discovery evidence. Firecrawl is a development research tool for this change. Worker rollout remains pending, and no paid AVS job was started.

## December 14 Stage 1 reliability checkpoint

The generation worker was reloaded after it became idle. One authorized retry then resumed Swiggy job `37842f0e` at the existing $5 cap and reached `awaiting_review` with version 1. The prior invalid operation remains in the audit trail. The returned video explains what drives share prices and states that the retrieved sources lacked Swiggy-specific pricing data. No publication exists for this version.

Job `37842f0e` reached OpenAI `gpt-5.4-mini` fact-checking and failed before screenwriting. The historical response and validator path are unavailable. The fixture reproduces a concrete schema translation defect, and the failed-job regression verifies that no coding session starts when a response violates its contract. The successful fixture run hands the spec and brief to the coding adapter, then renders a local MP4 and reaches human review. Paid-provider handoff proof remains pending spend authorization.

The full suite passed 155 tests against a disposable PostgreSQL 18.3 instance and the configured isolated Docker reference inspector. The disposable server used loopback port 55447.

## Production remediation checkpoint

Preserve owner changes in the existing dirty main checkout. The schema head is `0013_publication_snapshot` after the skill namespace and review migration. The disposable PostgreSQL 18 test cluster used loopback port 55439 and role `avs_test`. The isolated Compose smoke stack used project `avs-remediation-local` and port 15173. Smoke containers and the disposable PostgreSQL server were stopped after verification. Test data was retained. Provider and OAuth environment values were absent from that stack. Docker reference tests used the locally built approved image by immutable ID.

No paid or publishing operation was performed. The deployed render runtime and authorized provider/channel journeys remain the launch blockers. See [Production hardening report](PRODUCTION_HARDENING_REPORT.md).

# Current handoff

## Official product branding

Use `web/public/logo.svg` as the approved artwork and `web/src/branding.ts` for product display names. Run `node web/scripts/generate-brand-assets.mjs` with Playwright Chromium installed, or append `msedge` to use a local Edge installation. Update the icon URL version in `web/index.html` after regenerating changed artwork.

The desktop sidebar, compact mobile header, navigation drawer, sign-in, startup, and interface error state are locally verified. Screenshots are in `test-results/branding/`. The app has a light interface and supports the favicon in both light and dark browser tabs. The frontend has no web app manifest.

## Production Readiness Upgrade — Checkpoints 7 & 8 Complete (2026-12-13)

- **Status:** `LOCAL_VERIFIED` across all local unit, integration, media, Playwright, and PostgreSQL 18 concurrency tests; live paid cloud coding and OAuth channel publishing remain `BLOCKED_EXTERNAL` until authorized credentials/test channels are provided.
- **Final Verified Commands:**
  - `uv run --no-sync ruff check backend tests migrations compress.py`: **All checks passed!**
  - `npm --prefix web run build && npm --prefix web test`: **`tsc --noEmit` + Vite clean (`503ms`); Playwright 22 passed (`32.3s`, incl. null `cost_per_successful_video_usd` rendering `'Unavailable'`)**
  - `STUDIO_TEST_POSTGRES_DSN=postgresql+psycopg://postgres@127.0.0.1:55433/avs_test uv run --no-sync python -m pytest -v --tb=short`: **113 passed, 4 skipped (`test_references.py` Docker container cases), 0 failed (`432.65s`)**
- **Deployment Notes:** Run `.venv\Scripts\alembic.exe upgrade head` (reaches `0011_production_readiness`) before starting API, worker, and publisher (`python -m studio.worker` / `--publisher`). Note `python compress.py --check` excludes untracked workspace files until staged with `git add` per tracked-file export policy.

## Production Readiness Upgrade — Checkpoints 3–6 (2026-12-13)

- **Backend & API Complete:** All Checkpoint 1–6 backend services, routes (`/api/v1/platform-profiles`, `/production-quotes*`, `/jobs/{id}/deliveries`, `/deliveries/*`, `/delivery-sets/*`, `/usage/forecast`, `/usage/scenarios`, `/operations/capacity`, `/skills/*`, `/projects/{id}/skill-assignments`), delivery variant materialization, and LangGraph billable reconciliation / budget bounds are implemented and verified.
- **Verified Backend Checks:**
  - `tests/test_multiplatform_delivery.py`: 1/1 passed (real Chromium+FFmpeg 9:16 & 16:9 reflow circle geometry proof, byte reuse, partial IG+YT publish retry).
  - `tests/test_skills_platform.py`: 1/1 passed (byte-identical ZIP/MD import+export, traversal/symlink/nested-zip blocking, tenant isolation, mid-job version pinning).
  - `tests/test_production_recovery_matrix.py`: 2/2 passed (ambiguous `dispatching` block, zero double `BillableEvent`, mid-job pinned skill continuity, full LangGraph E2E budget bound).
- **Next Action:** Checkpoint 7 — Update React/TypeScript frontend (`web/src/`) and Playwright suite (`web/tests/control-room.spec.ts`), then Checkpoint 8 final full-repo verification + runbook/handoff.

## Production Readiness Upgrade — Checkpoints 1 & 2 (2026-12-13)

- **Branch / Schema:** `main`, Alembic head `0011_production_readiness` (verified on SQLite & PostgreSQL 18.3).
- **PostgreSQL Concurrency & Finance:** Global `pg_advisory_xact_lock(738132700)` replaced with scoped `lock_workspace` / `lock_row` / `with_skip_locked` + `ResourceLease`. `workflow.enqueue()` and `transition()` now enforce atomic `BudgetReservation`, quote hash validation (`QUOTE_STALE`), target/output-plan materialization, and unused hold release on terminal transitions.
- **Verified Checks:** `tests/test_migrations.py` 2/2 passed (SQLite + PostgreSQL 18.3), `tests/test_concurrency_and_finance.py` 3/3 passed (PostgreSQL 18.3 concurrent race, non-blocking workspaces, date-effective tariffs, idempotent reconciliation), `ruff check` 0 errors.
- **Next Action:** Wire `materialize_delivery_set` into `worker.py`/`production.py`/`timeline.py`, expose Checkpoints 1-4 `/api/v1` endpoints in `platform_routes.py`, wire durable outbox publishing, and prove 9:16 + 16:9 reflow renders + partial publish retries (`tests/test_multiplatform_delivery.py`).

## Production Readiness Upgrade — Checkpoint 0 (2026-12-13)

- **Branch / Schema:** `main`, Alembic head `0010_multi_agent_langgraph`.
- **Baseline Tests:** `ruff check` clean (0 errors), `npm --prefix web run build` clean, `npm --prefix web test` 19 passed, `compress.py` restored (`tests/test_source_export.py` 5 passed; baseline full pytest was 100 passed, 5 skipped, 5 failed before `compress.py` fix).
- **Environment:** PostgreSQL 18, FFmpeg 8.1.2, FFprobe 8.1.2, Node v24.11.1 available locally. `.env` has `OPENAI_API_KEY`, `GEMINI_API_KEY`, `GOOGLE_OAUTH_CLIENT_ID`/`SECRET`; `ANTHROPIC_API_KEY` and `INSTAGRAM_APP_ID`/`SECRET` are empty.
- **Next Action:** Implement Checkpoint 1 (`db.py`, `migrations/versions/0011_production_readiness.py`, scoped PostgreSQL locks, platform profiles, and delivery/quote/skills/outbox tables) and verify SQLite + PostgreSQL 18 migrations & concurrency.

## LangGraph narration-only revision

The narration route verifies the current base and queues two worker checkpoints for mix and QA. Source and video hashes are checked. The source manifest keeps its original spec hash while the version records the revised spec and predecessor. The exported proof index under `.studio-data/closure-evidence-2026-12-13/` records the manual, scheduled Autopilot and scene-revision fixture artifacts. Cloud-only final audio and mixed projects with an inseparable track need the editor or a fresh production run.

The final suite passed 110 backend tests and 19 browser fixture tests. A separate real FastAPI and built-frontend smoke test played the local fixture video in Edge. The release verdict is READY_FOR_INTERNAL_TESTING.

## Recoverable edit execution

Keep a production worker running for edit sessions returned as HTTP 202. A saved clip operation is advanced before final timeline assembly. If the base changes, the edit fails with a stale-version result and a completed clip remains in project media. If a self-managed source attempt has an ambiguous dispatch, reconcile the saved attempt before trying again. Legacy standalone speech still uses the earlier recovery behavior.

## Narration, edit planning and reference verification

Paid graph speech and model edit planning reuse the existing provider-operation and usage tables. Review unknown outcomes through the operation ledger before proceeding. Live visual adherence and managed coding with binary reference inputs still need authorized provider evidence or further implementation.

## Operation recovery closure

Use the job detail to select a paused scene and authorize only its additional budget. For historical scene records without an error code, the worker verifies whether the provider still reports a budget pause. Ambiguous direct video submissions remain in reconciliation with their durable attempt references. The reported production records were inspected read-only. No existing job was resubmitted or authorized for extra provider spend.

## Recovery checkpoint

Worker-owned review resume and final assembly changes are in `backend/studio/agents/graphs/production.py`. The resume alias uses the existing `CreativePlanReview` contract. Continue with coding dispatch reconciliation, budget enforcement and scene source reuse. See the verification ledger for current-run evidence.

Graph 1.1.0 uses existing `provider_operations`, `usage`, `scene_tasks` and creative artifact storage. No new schema migration was added. The current scene source and render cache must match its dependency fingerprint and stored hashes. Test coverage exercises a two-scene scoped revision and a restart after a paid storyboard result was written to the local ledger using fixture transport. The next work is a fully reconciled speech and paid editing path, actual multimodal video/reference support and live proof against authorized, funded provider and OAuth accounts.

Use `preview_only` on the editing graph endpoint to inspect its plan and cost before applying the saved session. The existing basic editor route remains available. For live production proof, follow the `DG` and `LG` matrices. Verify funded research and managed coding first, run one manual and one scheduled Autopilot job, then collect exact-hash approval and publication evidence with authorized test channels. The fixture benchmark documents the measured local comparison and its limits.

See the [implementation report](LANGGRAPH_IMPLEMENTATION_REPORT.md) for the integrated scope, verified behavior, remaining limitations and operating procedure.

## 2026-12-13 LangGraph Multi-Agent Architecture

- **Schema & Checkpointer:** Alembic head is now `0010_multi_agent_langgraph`. Tested upgrade/downgrade/`alembic check` and `PostgresSaver` checkpoint roundtrip on PostgreSQL 18 (`migrations/env.py` excludes LangGraph internal `checkpoints`, `checkpoint_blobs`, `checkpoint_writes`, `checkpoint_migrations` tables).
- **Activation & Rollback:** New jobs default to `legacy` unless `execution.workflow_engine = "langgraph_v1"` or workspace `default_workflow_engine = "langgraph_v1"` is selected (`PATCH /api/v1/settings`). Toggling back to `"legacy"` reverts newly queued jobs immediately while active `langgraph_v1` jobs complete using their enqueue-time snapshot and existing `Version`/`Artifact`/approval records stay untouched.
- **Documentation & Verification:** See [../architecture/LANGGRAPH_MULTI_AGENT.md](../architecture/LANGGRAPH_MULTI_AGENT.md) and the top section of [VERIFICATION.md](VERIFICATION.md). External live-provider/OAuth/Docker gates remain as listed under Live Readiness.

## V3 checkpoint F

Start with [CEO_DEMO_GUIDE_V3.md](CEO_DEMO_GUIDE_V3.md), [V3_VERIFICATION.md](V3_VERIFICATION.md) and [V3_KNOWN_LIMITATIONS.md](V3_KNOWN_LIMITATIONS.md). The seeded demo is local. Live approvals and provider funding remain separate launch gates. Use the existing SQLite/PostgreSQL schema head and the pinned Linux inspector image.

## 2026-12-12 final completion & CEO delivery

The repository is **locally validated and CEO-demo ready** through Alembic head `0009_studio_completion`. See [CEO_DEMO_GUIDE.md](CEO_DEMO_GUIDE.md) for the executive walkthrough, [CEO_PRODUCT_OVERVIEW.md](CEO_PRODUCT_OVERVIEW.md) for architecture/cost/readiness, [REMAINING_GAPS.md](REMAINING_GAPS.md) for the closure matrix, and [VERIFICATION.md](VERIFICATION.md) for exact command evidence.

### Deployment and incident status

- Install locked dependencies and apply Alembic migrations (`0009_studio_completion`) before starting the API, worker, and publisher. Both disposable SQLite and PostgreSQL 18.0.3 passed upgrade, `alembic check`, downgrade, and re-upgrade.
- A read-only hash comparison previously matched the historical README password to one administrator account in the local SQLite installation. The owner must authorize resetting that account via `python -m studio rotate-admin-password --workspace <slug> --email <admin-email>`.
- Source exports (`python compress.py --check`) enforce tracked-file completeness by default; review untracked source additions and stage intended files with `git add` before producing a full handoff ZIP.
- Seed the repeatable local CEO demonstration with `python -m studio seed-ceo-demo --workspace studio`. Offline demonstration media uses clearly labeled deterministic fixtures (`demo_fixture`).

### Live readiness

| Capability | Current evidence | External dependency |
|---|---|---|
| OpenAI research | Historical live structured result, current fixtures | Current account and model access |
| OpenAI Managed Agents | Current fixtures, historical live session creation and billing failure | Billed authorized API project and real source-authorship proof |
| Anthropic Managed Agents and Gemini research | Current fixture coverage | Authorized keys and applicable production resources |
| OpenAI Realtime and other cloud speech | Current protocol and adapter fixtures | Authorized model access and live output/usage check |
| Local narration and web source rendering | Current local workflow tests | Installed renderer and speech dependencies per target |
| Isolated image ingestion | Fixture and local Linux Docker evidence in the ledger | Approved image on each deployment |
| YouTube and Instagram authorization and publishing | Current HTTP fixtures | Authorized OAuth applications and test accounts, exact-video approval, and verified returned platform ID |
| Direct generation | API investigation | Implementation, account entitlement, and approved spend |

Older reports mentioning `0006` as head or Realtime as unimplemented are historical. The launch gates still require authorized live evidence. Full paid end-to-end runs and real social publication require explicit authorization.

### Resume work

Follow the active milestone in [CURRENT_WORK.md](CURRENT_WORK.md). Keep provider charge evidence distinct from job reservations. Extend the established project, artifact and audio contracts. Preserve generated source and approval bindings when adding further provider or editing engines.

Project usage reports all filtered records with separate cash, estimate, unavailable and reservation fields. Managed-session reconciliation retains one ledger record and a history of changed charge observations. Reference observations and accepted interpretations are snapshotted in each job. Scene reference assignments are bound to the regenerated plan and reach the creative request. Live adherence, broader reservation settlement, provider execution, composition and editing remain open.

## V3 checkpoint A

Active V3 scope is in `AVS_V3_FINAL_BUILDER_PROMPT.md`. Baseline build and 15 browser fixtures passed. Use `uv run --no-sync python -m pytest -q` for repository imports. A disposable local workspace is being prepared for media verification.

## V3 checkpoint B

Create now uses the existing idempotent project route before reference upload. The upload still requires the isolated media inspector. Continue with production activity, notifications and the frame-synchronized editor.

## V3 checkpoints C–E

Use the isolated Linux runtime digest recorded in the verification ledger for uploads. The disposable studio at port 4184 demonstrated browser upload, private preview, creative guidance and queue admission. The editor demonstrated creating a new MP4 and comparing against its parent. Final browser, backend and release checks are underway.

## Production completion handoff

Start with the renderer build and health probes. The baseline showed missing Chromium, Node and Playwright in the worker and an unavailable Docker-based Python boundary. Keep the protected ZIP scripts at their initial hashes and use only disposable, provider-disabled validation deployments.

### Renderer integration checkpoint

Both namespace probes succeeded with seccomp enabled. The service stages one request at a time. Chromium needs the unprivileged chroot setup and Ubuntu dynamic-library aliases. Python uses its own post-mount seccomp filter to restrict further namespace creation. Continue with the final Compose build and worker media proof.

### Installed-contract checkpoint

The Compose worker successfully connected to the socket. The first media fixture exposed a packaging defect in source manifest validation. Finish the rebuilt wheel proof before recording deployed media readiness.

### Deployed source and audio checkpoint

Use the three copied videos, manifests, QA files, local speech sample and source ZIPs under the desktop evidence folder compose-media-proof. Both source engines passed in the normal Compose worker. The fixture authorship was local and the artifacts keep that provenance. Verify recovery with operations/compose_backup.py against a disposable PostgreSQL project.

### Recovery and deployed workflow checkpoint

Backup/restore passed for revision 0013_publication_snapshot, with a persisted fixture job awaiting review and verified media, project, original manifest and caption hashes. A pricing default correction followed the deployment fixture failure. Preserve strict pricing and confirm the rebuilt image with the default empty override.

### Release checkpoint

The regular provider-disabled proof stack is healthy. The separate restore environment retained the PostgreSQL and media evidence with dispatch stopped. Use FINAL_PRODUCTION_REPORT.md for the fixture matrix and launch gates, and operations/RUNBOOK.md for the supported deployment and restore commands. The remaining local implementation includes hybrid-editor and legacy speech transaction boundaries, provider invoice reconciliation, crash-safe orphan cleanup, and sustained load qualification. Live spending and remote publication require owner authorization.


## Final Core Completion — Checkpoint 1 (2026-12-14)
- **Checkpoint Status:** `LOCAL_VERIFIED` for Phase A (core speech TX boundaries, cumulative speech budget guards, crash-safe artifact quarantine/GC, isolated PG 18 LangGraph E2E, failure-injection matrix).
- **Passing Verification:**
  - `uv run --no-sync ruff check backend tests migrations`: `All checks passed!`
  - Disposable PG 18.3 (`127.0.0.1:55441`): `tests/test_phase_a_reliability.py tests/test_migrations.py tests/test_concurrency_and_finance.py tests/test_e2e_workflow.py tests/test_production_recovery_matrix.py tests/test_multiplatform_delivery.py` -> **18 passed in 110.35s**.
- **Environment Notes:** Local Docker Desktop Linux engine pipe unavailable; PostgreSQL 18.3 + Node/Playwright/FFmpeg verified locally; no live paid provider credits spent.
- **Resume From Next:** Checkpoint 2 (Phase B capability registry + durable coding operation lifecycle) -> Checkpoint 3 (full-length creative benchmarks & audio) -> Checkpoints 4–9.


## Final Core Completion — Checkpoint 2 (2026-12-14)
- **Checkpoint Status:** `LOCAL_VERIFIED` for Phase B local capability registry, model/effort enforcement, durable coding lifecycle & source validation; live cloud managed coding remains `BLOCKED_EXTERNAL` pending funded OpenAI credits or Anthropic Managed Agents credentials/agent IDs.
- **Verification:** `ruff check backend tests migrations` clean; `pytest tests/test_phase_b_coding_lifecycle.py tests/test_providers.py tests/test_self_managed_coding.py tests/test_studio.py` -> **36 passed in 23.26s**.
- **Next Unblocked Action:** Checkpoint 3 (Phases C & D) — full-length 45–60s benchmark outputs (Mascot, Doodle, Documentary), human reviewer scorecard persistence, scene-level provenance, and audio QA.


## Final Core Completion — Checkpoint 3 (2026-12-14)
- **Checkpoint Status:** `LOCAL_VERIFIED` for full-length (45–60s @ 30fps) Chromium/FFmpeg rendering, EBU R128 audio mixing & ducking, WebVTT caption alignment, 14-criterion `CreativeScorecard` review persistence, and scene-level provenance; live managed coding benchmark generation remains `BLOCKED_EXTERNAL`.
- **Verification:** `pytest tests/test_phase_c_d_benchmarks.py` -> **3 passed in 280.77s**; `0014_review_scorecard` migration verified on SQLite & PostgreSQL 18.
- **Next Unblocked Action:** Checkpoint 4 (Phase E Live Research & Autopilot).


## Final Core Completion — Checkpoint 4 (2026-12-14)
- **Checkpoint Status:** `LOCAL_VERIFIED` for Phase E research enrichment (`firecrawl_search`), 10-factor topic scoring, follow-up-aware windowed dedup, canonical quote-backed Autopilot admission, and review gate; live paid cloud Autopilot execution remains `BLOCKED_EXTERNAL`.
- **Verification:** `pytest tests/test_phase_e_autopilot.py tests/test_research_policy.py` -> **7 passed in 10.68s**.
- **Next Unblocked Action:** Checkpoint 5 (Phase F YouTube & Instagram Publishing & Reconciliation).


## Final Core Completion — Checkpoint 5 (2026-12-14)
- **Checkpoint Status:** `LOCAL_VERIFIED` for YouTube resumable upload, Instagram Option B scoped URL fetch + audit logging, delivery approval hash binding, and bidirectional partial-failure retry safety; live channel publishing remains `BLOCKED_EXTERNAL`.
- **Verification:** `pytest tests/test_phase_f_publishing.py tests/test_youtube.py tests/test_instagram.py tests/test_release_policy.py tests/test_multiplatform_delivery.py` -> **18 passed in 64.67s**.
- **Next Unblocked Action:** Checkpoint 6 (Phase G LangGraph qualification and new-job default evaluation).


## Final Core Completion — Checkpoint 6 (2026-12-14)
- **Checkpoint Status:** `LOCAL_VERIFIED` — `langgraph_v1` qualified and set as default for new jobs; historical legacy jobs and explicit legacy compatibility preserved.
- **Verification:** `pytest tests/test_phase_g_langgraph_default.py` on PG 18 -> **2 passed in 31.28s** (`PHASE_G_COMPARE`: legacy 13.547s vs langgraph_v1 10.468s).
- **Next Unblocked Action:** Checkpoint 7 (Phases H, I, J Invoice Reconciliation, In-Flight Restore, Load & Security Qualification).


## Final Core Completion — Checkpoint 7 (2026-12-14)
- **Checkpoint Status:** `LOCAL_VERIFIED` for delayed invoice reconciliation, PostgreSQL 18 restore with ambiguous/pending operations, concurrent render capacity, and host security controls.
- **Verification:** `pytest tests/test_phase_h_i_j_ops.py tests/test_usage_analytics.py` on PG 18 -> **5 passed in 24.51s**.
- **Next Unblocked Action:** Checkpoint 8 (Phase K real-backend browser creator E2E).

## Creative Intelligence V2 checkpoint

Apply migration `0017_intelligence_operations` before deploying the updated API and worker. No deployed environment was migrated. The operation table is additive. Existing code projects and publishing approval paths remain in place.

The shared discovery client polls the durable public-source worker. A selected candidate is checked against its requester, workspace, topic and immutable identity before copying sources into the job. Skill imports preserve the original package for review and export. Coding providers receive approved guidance and bounded UTF-8 resources as input data. New jobs pin storyboard contract 2.0 and may use manual-fiction evidence rules. Previously queued jobs continue to use the historical storyboard contract.

The live managed-provider benchmark and publication gates remain open. Review CURRENT_WORK.md for implementation gaps and VERIFICATION.md for commands and results.

### Continuation checkpoint

Apply migration 0018_intelligence_finance to add nullable standalone financial links. Existing video and reservation records keep their normal paths. The shared production worker handles paid intelligence and public GitHub imports. Administrators resolve ambiguous standalone charges through the existing invoice reconciliation endpoint.

No deployed stack was migrated. OpenAI credentials passed read-only research model and managed session checks. Live paid proof requires explicit spending scope. Publication still requires authorized test destinations and human approval of the exact final render.

### Live pilot outcome

The dedicated avs-creative-v2-pilot stack migrated successfully using PostgreSQL 18. The running API and renderer retain the trial state; its worker is stopped. Job 4575628b-bed3-4640-afa5-32eb81572387 was the only live video requested. OpenAI returned PAYMENT_REQUIRED before coding. The USD 0.95 reservation was fully released and the provider ledger recorded no charge. A funded OpenAI connection is required before restarting the worker and resuming the same job. No Autopilot, standalone evaluation or publication was dispatched live.

### Local-only continuation

The dedicated pilot worker remains stopped. No live job was resumed. The specialist context manifest is additive and requires no migration. Reference observations are optional for compatibility with historical uploads. The technical panel and project references display the new records when available.

Graph run identity now routes through the compatibility registry. No migration is required.

Managed project source assets use the authorized asset inventory. Inspiration-only media remains observation-only.

Scene-parallel Studio preview and source repair are integrated without a migration. The paid pilot worker remains stopped.
