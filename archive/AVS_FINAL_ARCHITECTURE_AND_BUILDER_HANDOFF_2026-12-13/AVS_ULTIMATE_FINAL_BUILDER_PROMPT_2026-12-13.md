# AUTONOMOUS VIDEO STUDIO — FINAL PRODUCTION COMPLETION DIRECTIVE

**To:** The BUILDER AGENT implementing Autonomous Video Studio (AVS) in its **current canonical repository**.  
**Mode:** Autonomous, continuous, contract-first engineering; finish the integrated product instead of stopping at plans, TODOs, mocks or demonstration-only UI.  
**Research baseline:** 13 December 2026. Verify time-sensitive API capabilities/prices against official documentation again at execution.  
**Priority:** Correctness, artistically faithful multi-platform output, spending predictability, reliability, security, transparent UX, and verifiable delivery.

## 0. Your mission, without misinterpretation

You are the **BUILDER AGENT**. You write and test the AVS application. You are **not** the **VIDEO CODING AGENT**: AVS itself must continue to invoke that separate coding agent to author **video-specific executable project source**, return `project.zip` plus `production-manifest.json`, and produce a validated MP4 through the existing isolated renderer. Composition JSON, hardcoded motifs, deterministic demo animation, fake provider traces, and a collection of static templates DO NOT satisfy video-generation completion.

The existing AVS already contains real source-authoring drivers, PostgreSQL/SQLite persistence, a FastAPI backend, React/TypeScript frontend, FFmpeg source rendering, user review and platform publishers, a cost ledger, and LangGraph submodules. Your job is to **extend and integrate these** into one honest, reliable production product that can be handed over to a CEO, with the known external credential/permission gates explicitly disclosed. **Do not rewrite the product from scratch.** Do not degrade existing quality, the AI editor, reference handling, voices, model/reasoning controls, notifications, Autopilot, review workflow, security, project management or source export.

Deliver, in this execution, **ALL** the following integrated systems:
1. Automatically generate valid, correctly framed and separately trackable videos for **multiple selected social platforms/accounts**, without asking ordinary users to enter dimensions.
2. Predict and control **per-video, per-day, per-week, per-month and scenario-combination costs**, with pre-run quotes, expense limits, reconciliation and powerful interactive dashboards.
3. Make the existing “Maximum parallel jobs” setting comprehensible, and make job/scene/render/provider concurrency safe and observable.
4. Allow users to **install/import and export/download their own Agent Skills**, version/pin/share them, and safely assign them to specialists.
5. Make the current LangGraph architecture reliably durable, modular, auditable, bounded by cost, multi-destination aware and resilient to partial failures and restarts.
6. Ship corresponding professional UX, backend/API migrations, security checks, independently executable tests, documentation and honest release evidence.

**This is one final implementation directive.** “P0/P1” below means integration/verification order, **not permission to stop after P0 or silently defer P1**. Work continuously through unblocked tasks within your runtime limits. Do not ask me to approve every routine engineering choice; make sound decisions, implement, test and document them. Stop only for destructive operations, unapproved paid provider calls, real public publishing, secrets or other actions that require explicit authorization. If an external service blocks a live journey, implement every locally testable part, report `BLOCKED_EXTERNAL` with an exact credential/scope/action and preserve the truth; **never fabricate an E2E pass**.

## 1. Mandatory repository reconnaissance and control

Before editing code, read:
- `AGENTS.md`, `GOAL.md`, `START_HERE.md`, `ROLE_GLOSSARY.md`, `CLOUD_INTEGRATION_AND_LAUNCH_GATE.md`, the active `project/PROJECT_STATE.yaml`, `project/CURRENT_WORK.md`, `project/CURRENT_HANDOFF.md`, `project/VERIFICATION.md` and `project/LANGGRAPH_IMPLEMENTATION_REPORT.md`.
- `project/V3_KNOWN_LIMITATIONS.md`, `project/REMAINING_GAPS.md`, `architecture/SECURITY.md`, `architecture/LANGGRAPH_MULTI_AGENT.md`, `engineering/VIDEO_CODING_AGENT_EXECUTION.md`, `contracts/VIDEO_PROJECT_ARTIFACT_CONTRACT.md`, `quality/DYNAMIC_VIDEO_E2E_PROOF.md`, and all relevant current acceptance/contracts.
- The actual code paths: `backend/studio/contracts.py`, `db.py`, `workflow.py`, `worker.py`, `routes.py`, `api.py`, `storage.py`, `skills_registry.py`, `usage_analytics.py`, `agents/graphs/production.py`, `agents/graphs/editing.py`, `agents/checkpoint_manager.py`, `agents/services/scene_scheduler.py`, `agents/runtime.py`, `agents/registry.py`, `providers/coding_driver.py`, `providers/self_managed.py`, `providers/production.py`, `media/sandbox_runner.py`, `media/qa.py`, `manifest.py`, `timeline.py`, `editor_service.py`, `instagram.py`, `youtube.py`; also `web/src/production.tsx`, `web/src/skills.tsx`, `web/src/usage.tsx`, `web/src/operations.tsx`, `web/src/review.tsx`, `web/src/editor.tsx`, `web/src/api.ts` and the current route shell.

Facts from the supplied snapshot that you must verify rather than assume have changed:
- `CreateVideo.aspect_ratio` is limited to `9:16`; `CreateProject.output_formats` supports only `9:16`; `RenderOptions.width` 720/1080 and `height` 1280/1920; target duration 6–90 seconds.
- `Settings.max_concurrent_jobs` is **2** by default (1–8), while `scene_parallel` and render `concurrency` are separate controls.
- `db(..., write=True)` currently uses a single PostgreSQL advisory transaction lock identifier `738132700` across **all** write transactions. This can serialize unrelated writes. Do not remove this before concurrency safety tests and scoped-lock replacements are ready.
- `worker.claim` checks eligible jobs, workspace setting and lease ownership; tenant/global/provider capacity needs architectural tightening.
- `Version`, `Artifact`, `Review`, `Publication`, `ProviderOperation`, `Usage`, `ProductionRun`, `AgentRun`, `CreativeArtifact`, `SceneTask` and `ArtifactDependency` already exist and encode important invariants. Extend them; do not establish an incompatible second truth.
- `skills_registry.py` accepts one curated, instruction-only `motion-hierarchy` package and does not permit normal user uploads.
- The current graph defaults to `legacy` unless selected; source project rendering is portrait-constrained; live paid/managed coding and authorized OAuth publication were reported as unverified.

**Baseline discipline:** determine current Git branch/status, clean vs modified files, package lock, migrations head, test tools, hidden external requirements and real provider readiness. Do not discard user changes. Run baseline lint/tests/build where possible and save exact commands/outcomes; identify why any test cannot run. Work in small, integrated, reversible patches. Record decisions in Architecture Decision Records. Use separate agents/worktrees only with file ownership and safe merge policy; do not concurrently alter the same schemas, migrations or app shell.

## 2. Architecture to implement (the selected design)

Do not build independent full video-creation pipelines per network. Instead implement:

```
Creator brief + references + style + voices + model policies + skills
                  + selected platform surfaces/accounts
                              ↓
             Platform Profiles + Capability Preflight
                              ↓
         Deterministic Output Plan + Immutable Cost Quote
                              ↓
       Atomic Cost Authorization + Resource Reservation
                              ↓
            LangGraph CREATIVE subgraph (research,
     fact-check, continuity, screenplay, storyboard, review)
                              ↓
       VIDEO CODING AGENT → real executable project source
                              ↓
        Reusable scene renders / audio / canonical masters
                              ↓
           DELIVERY ADAPTATION / OUTPUT GRAPH
         ↙                    ↓                      ↘
     IG Reels           YouTube Shorts           Landscape etc
     layout + QA        layout + QA              source reflow + QA
         ↘                    ↓                      ↙
       Immutable DeliverySet + individual DeliveryVariants
                              ↓
        Exact content + metadata + target human approvals
                              ↓
        Durable publisher outbox / per-account dispatch
                              ↓
       Reconciliation + published IDs + Usage Intelligence
```

**Principle A — shared creative work, distinct deliverables:** A single video project may select 2–12 destination accounts. Generate creative story/code/audio once when reusable. Group physically equivalent output encodes by **render fingerprint**. However, create distinct delivery records, covers/captions/metadata/QA/approval/publish operations for every target. Do not duplicate the entire Stage 1/Stage 2 paid pipeline merely because two social accounts were selected.

**Principle B — genuine creative adaptation:** When dimensions/aspect differ, do not just `scale=w:h`, crop important subjects, stretch illustrations or bury subtitles. Determine whether a source composition can safely be reflowed; use deterministic camera/geometry adjustments only if it preserves focal content; otherwise ask the VIDEO CODING AGENT to author aspect-specific scene or full-project changes. Keep shot continuity, subtitles, character consistency, safe zones, scene timing and source project lineage. Persist why each variant used `reuse_encode`, `transcode`, `reframe`, `source_reflow` or `fresh_scene_code`.

**Principle C — one durable application:** Keep current PostgreSQL + LangGraph + worker architecture. Do not migrate the entire orchestration to Temporal, do not add Redis as mandatory source-of-truth, do not require LiteLLM/Langfuse as new core dependencies, and do not build a second unrelated queue. Adopt proven concepts: transactional outbox, scoped leases, immutable rate snapshots, structured traces and idempotent external operations. Optional integrations may be added only if they reduce complexity and are actually usable.

**Principle D — truth at every boundary:** Every result must say whether it is a source-authored video, reused output, fixture, estimate, observed cost, provider charge, awaiting reconciliation, live published media, or unsupported capability. Never use polished UI labels to hide unknown states.

## 3. Platform-aware target selection and delivery architecture

### 3.1 Research actual platform requirements again at execution
Use official documentation, not guessed social media pixel values. Seed a **versioned server-owned PlatformProfile registry** for the products AVS actually supports:
- Instagram **Reels**: preferred 1080×1920 at 9:16; verify Meta Instagram IG User Media official API constraints (including codec, `moov` placement, bitrate, size, frame rate, audio and duration) and actual account/API access.
- YouTube **Shorts**: preferred 1080×1920 at 9:16; official YouTube classifies eligible square/vertical videos up to 3 minutes as Shorts; distinguish that eligibility from AVS runtime duration limits and separate from conventional YouTube videos.
- YouTube **standard**: preferred 1920×1080 at 16:9 for widescreen, with an output path that actually supports landscape. If only export is verified, label export-only until live publishing is tested.
- TikTok vertical and LinkedIn portrait/landscape **as integration-capability gated targets**. If no authorized official publisher adapter exists, show Export only / connection unavailable / not supported truthfully. Build an extension path but do not claim live publishing.

Primary references:
- https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-user/media
- https://support.google.com/youtube/answer/15424877
- https://support.google.com/youtube/answer/1722171
- https://developers.tiktok.com/docs/en/content-posting-api-media-transfer-guide
- https://developers.tiktok.com/docs/en/content-posting-api-get-started
- https://www.linkedin.com/help/linkedin/answer/a1311816
- https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/videos-api?view=li-lms-2026-06

Model each profile as **platform + surface + API mode/version**. Include documented `accepted_constraints`, separate `recommended_output`, supported formats/codecs, duration, fps, bitrate, max bytes, cover/caption rules, metadata limits, safe-area guidance, account scopes, capability readiness, verified date, source URLs, expiration/revalidation status. Only publish a profile as supported once its uploader can perform it. Mark unknown rules unknown. Changing the current platform profile must NOT mutate an already frozen production plan.

### 3.2 Creator UX
Replace the ordinary create form's pixel input with “Where do you want this video to go?” multiselect cards and connected account picker. Select more than one platform and more than one connected account per platform. Show resolution/aspect automatically as read-only informative text, clear duration compatibility, export-only warning, metadata/caption fields and connection guidance. Keep detailed encoder controls in **Advanced / Render quality**, only within validated preset bounds. Never ask nontechnical users to decide 1080×1920 vs other pixels.

Show selected platform preview cards and an honest per-target support status. If one requested platform cannot be published, allow explicit **export-only** mode, not silent omission or fake successful upload. Confirm cost differences before the production starts.

### 3.3 Schema & contracts
Add migrations and typed models (names may be adjusted to local conventions but relationships/invariants are mandatory): `PlatformProfile`, `ProductionTarget`, `OutputPlan`, `DeliverySet`, `DeliveryVariant`, `DeliveryApproval` and target-specific `Publication` link. A `DeliveryVariant` must hold a media hash, source version, target/surface/profile snapshot, render fingerprint, actual width/height/fps/duration, QA, metadata hash and status. Track physical asset storage separately to allow de-duplication; still create all logical delivery records.

Preserve `Version`/`Review`/`Publication` historical semantics and implement migration/backward-compatible reading of existing 9:16 approved output. Do not silently create retroactively approved new media from old approval hashes. Add immutable delivery-set manifests with deterministic canonical SHA-256. Cache keys must include all **render-affecting** decisions (source hash, scene version, font/assets, dimensions, frame rate, crop/reflow, safe-area-dependent layout, codec/profile, audio and captions). Account-specific upload captions/tags may differ without altering encoded bytes; these remain separate target metadata identities and approvals.

### 3.4 Rendering and quality
Extend coding/renderer schemas to support source-authoring 16:9 alongside existing 9:16 without breaking existing Web Canvas/Python runtimes. Validate package manifests and source files as before. Implement only supported preset profiles; render in isolated workers with FFmpeg; reuse precomputed audio stems/scene renders when compatible.

For every actual delivery output:
- FFprobe/FFmpeg decode and verify pixels, aspect, codec, pixel format, fps, timebase, duration, size, bitrate, audio and streaming suitability.
- Check required platform constraints vs recommended guidance; hard block only genuine blockers, warn on uncertain/recommended changes.
- Check visual safe-zone overlays and caption/focal-object layout; for automated QA distinguish deterministic bounds from subjective AI quality scores.
- Produce immutable MP4, cover, caption transcript/subtitle sidecar, per-platform caption text and upload metadata; user can preview/edit target-specific metadata before approving.
- If user edits scenes, target-specific layout or audio, selectively invalidate dependent variants and scoped approvals. Preserve and reuse unaffected source hashes and already valid variants.

**Critical:** the same 1080×1920 file may be re-used for Instagram Reels and YouTube Shorts when all media and creative requirements match; the app must still report them as two separate deliverables, and each upload must have its own account, approval and metadata.

### 3.5 Publishing
Evolve `workflow.authorize_release`, `backend/studio/instagram.py`, `youtube.py`, `Publication`, API routes and UI. Require exact variant media hash + metadata hash + target/account + reviewer + optional schedule authorization. Add a unique idempotent outbox operation per account/variant/publish intent. Reconcile partial success and remote post IDs; retries for one target must never repost a successful target. Persist temporary external upload/session IDs, auth failures and rate-limit blocks. No automatic public posting without explicit final human approval. Handle API restrictions and refresh/revocation errors without retry storms.

## 4. Forecasting, expenses and budget enforcement

### 4.1 Build a real Cost Intelligence domain, not a graph over old spend only
The existing `Usage` model, `ProviderOperation`, `Job.reserved`, `workflow.require_budget` and `usage_analytics.py` must remain readable. Extend with a **PriceCatalog/RateSnapshot**, `ProductionQuote`, `QuoteBreakdown`, `BudgetReservation`, append-only `BudgetMovement`, deduplicated `BillableEvent`, per-target cost allocation and calibration observations. Use `Decimal` or integer micro-USD/minor units for **authoritative** cost math, not binary float for settlements. Backfill old float usage with clear historical `estimated/observed/reported/unknown` basis; do not claim precision retroactively.

### 4.2 Price every relevant operation category
This includes researched sources/tools/search credits, vision/image inputs, director/researcher/writer/storyboard/critic/revision specialists, model reasoning outputs and cache hits/writes, cloud coding session token/session billing, direct image/video providers if active, TTS/voice cloning/speech, local/cloud compute, FFmpeg encoding, audio mix, thumbnails, separate aspect-ratio reflow, storage/egress, QA, retry/revision distributions and publisher overhead. Recognize free/self-hosted resources may still have machine costs. Do not invent a $0 vendor price when no tariff is known.

Provider billing adapters must support per-token input/output/cached, tier/region/context-size-specific billing, per-second/video/minute/image/character/request/session, and mixed fixed+variable charges. Model availability and price must be versioned by **effective date and official source**; `provider_price_effective_at` snapshot is part of every approved quote. Prompt cache and reasoning tokens must not double count. Actual provider-reported charges supersede estimates by reconciliation event, not by appending another “charge” that doubles totals. Distinguish unbilled estimated use from cash actually charged.

Verified research references:
- https://developers.openai.com/api/docs/pricing
- https://ai.google.dev/gemini-api/docs/pricing
- https://docs.anthropic.com/en/docs/about-claude/pricing
- https://docs.litellm.ai/docs/proxy/pricing_calculator
- https://docs.litellm.ai/docs/proxy/cost_tracking
- https://langfuse.com/docs/observability/features/token-and-cost-tracking

### 4.3 Quote-before-Create engine
Before enabling **Generate**, produce an immutable quote from precisely the user's selected models, reasoning effort, genre/style, target duration, voices, references, selected platforms/accounts, expected source sharing, expected variant adaptation and budget policy. Return:
- **Low / expected / conservative range**, with clearly disclosed assumptions and confidence status.
- Breakdown into shared creative, shared source generation, audio, destination increments, QA, publishing overhead, known taxes/fees and **unknown** components.
- Separate estimated *provider charges*, *render infrastructure* and *storage/egress* where reasonably measurable.
- User-defined spending ceiling, warning thresholds and policy (`stop_new_paid_work`, `require_extra_approval`); expected cost vs cap.
- Quote hash, tariff sources/version, timestamp and expiration; any changed model, duration, platform, skill, voice or relevant price invalidates its existing authorization.
- A lower-cost model combination comparison when supported; **never silently switch to an expensive model** such as a top-end coding model without explicit selection or the authorized policy.

Create quote/API and a **short transactional reservation** before dispatching cost-incurring work. A real hard cap can block **future new paid calls**, but an already-accepted provider session may continue billing outside AVS control: state this caveat explicitly. If pricing is unknown, block bounded auto-spend or require acknowledged unknown-price authorization depending on workspace policy; never present exact guarantees.

### 4.4 Forecast and scenario math
Expected cost = shared production + unique media variants + expected retries + priced external overhead. **Do not repeat Stage 1 and Stage 2 charges for each social target if reused.** Build robust scenario projections:
- Per individual video; by source project, job, target, platform, provider, model, specialist, scene, style, duration, status (successful/failed/canceled).
- Videos/day, videos/week, monthly forecast (distinguish **rolling 30 days** from **calendar month**), yearly forecast and custom period (if offered), timezone-aware daily boundaries.
- 1/2/3+ destination comparisons, 15/30/60/90 seconds and supported longer durations, model permutations, quality profiles, reasoning levels, retries and budget modes. Avoid generating exponential UI combinations; show controllable factors and feasible scenarios.
- Best/base/high cost **bands** from known inputs. Calibrate from historical p50/p90 only after minimum credible observations; until then transparent heuristic assumptions, not fictional p95 statistics.
- Forecast accuracy reports and unpriced/unknown count; high-case overflow and cost anomaly detection.
- Explicit distinction `actual_charge`, `observed_estimate`, `forecast`, `held_reservation`, `refunded/released`, `unpriced`.

Build an interactive React dashboard: KPI metrics, cumulative spend vs forecast trend, stages/providers stacked bars, per-video waterfall or breakdown, forecast horizon selector, usage/budget filters, scenario comparison panel, budget gauge and alerts, cost per successful video, cost waste from failed/retried runs, and CSV/JSON export. Make chart data derived from server totals and accessibility tables, not client mock values.

### 4.5 Finance concurrency and idempotency
- Use serializable/row-locked **per-workspace/per-project budget rows** or a proven equivalent so N concurrent workers cannot each authorize the same remaining balance.
- Enforce unique provider request IDs and event deduplication, and never double sum `reservation + charge` as actual spend.
- `prepared → reserved → dispatching → submitted → running → completed → settled`; separate `failed_chargeable`, `failed_unchargeable`, `unknown`, `reconciliation_required`.
- Record an operation **before** external dispatch. After `dispatching` with missing provider acknowledgement, do not automatically repeat the paid call unless provider guarantees idempotency with a reusable key or safe reconciliation proves no previous call accepted.
- Partial credits/refunds/adjustments must be append-only corrected movements, not silent edits to historical billed values.
- Preserve distinct project, workspace, job, per-agent, per-day and monthly caps. Warnings/notifications should report the scope that was exceeded.

## 5. Maximum parallel jobs, scheduler, resource controls and UX

The existing label “Maximum parallel jobs” means the upper bound of **videos in active processing concurrently within the workspace**, not minimum concurrent jobs. Rename it to **“Maximum videos processed at once”** and provide one-line help and meaningful active/queued count. Preserve existing settings on migration.

Manage distinct resource dimensions, ideally via an `Operations → Advanced capacity` panel:
- workspace active video jobs;
- total global worker concurrency;
- scene coding parallelism per job;
- render process concurrency, CPU/RAM/GPU memory and storage;
- provider active sessions, requests/minute, tokens/minute and backoff;
- upload concurrency and API-specific platform quotas;
- cost exposure of concurrent in-flight sessions;
- queue position, health and blocked/paused state.

Implement a fair and crash-safe scheduler with bounded leases, heartbeat, owner fencing, cancellation, priorities with starvation protection, quote/reservation checks, provider quotas, 429 handling and exponential backoff + jitter. Production on PostgreSQL should use tested row-level lock/`SKIP LOCKED`-equivalent resource claims and unique constraints instead of serializing all writes under one global advisory lock. Do not hold DB transactions open during network/model calls or rendering.

**Important migration challenge:** replacing the current `pg_advisory_xact_lock(738132700)` cannot be a blind deletion. Find all invariants it currently protects; migrate each to narrow row locking/atomic insert/unique index/transaction boundaries and verify under simultaneous independent connections and worker replicas. Test on PostgreSQL, not merely SQLite, before claiming concurrency-safe production. Scene tasks and quota slots must not leak on canceled, failed or crashed workers.

Show a friendly state timeline and persistent notifications for plan approval, quote approval, source created, target render completed, failure, spending warnings, publication success, reconnect-needed and blocked external permissions. Use real checkpoint data, not arbitrary progress percentages; raw tool JSON belongs under optional “Developer details.” Preserve notification delivery after refresh, browser sound opt-in and accessibility.

## 6. User-owned Skills: portable, secure, actually usable

The user must be able to **import/install** downloaded skills **AND export/download** any skills they own. Follow the portable Agent Skills specification at https://agentskills.io/specification without granting arbitrary privileges. A skill is a directory with a required `SKILL.md` file (YAML frontmatter `name`, `description`), and optional `assets/`, `references/`, `scripts/` and other files. For AVS support a truthful initial compatibility subset and safely preserve downloadable original packages.

### 6.1 UX and lifecycle
Create a professional Skills library with tabs for **Built-in**, **My Skills**, **Team Library**, **Imports/Updates**. Support:
- ZIP or SKILL.md upload (plus text editor/create-new), package preview, frontmatter and license inspection.
- Install/enable/disable, assign to creative specialist role (director, researcher, writer, storyboard, coder, critic, editor), version pin, clone, rename display name, update, roll back, archive, export original byte-identical package and download.
- Compatible agent/provider indicators and instructions usage evidence; if managed cloud provider cannot accept a portable skill, show `guidance-only` or `unsupported` rather than falsely claiming native provider-side install.
- Workspace owner/team share approval and role-based access; no cross-tenant package exposure. Editing a skill creates a new immutable version; in-flight jobs remain pinned to the earlier digest.
- Local no-paid dry-run/instruction-check test, with transparent messages when a live AI skill execution is not verifiable without credentials.

### 6.2 Security boundary
Validate uploads for path traversal, absolute paths, Windows drive/UNC paths, symlinks/hard links, duplicate/case-insensitive names, `..`, decompression bombs, declared/actual size, nested files, file count, executable file types and MIME ambiguity. Limit scope and decompression resources. Store original package by content digest in private object storage; render content safely (no active HTML/JS from Markdown). Scan for obvious secrets and dangerous instructions; **scanning is a warning layer, never the sandbox**.

Default user packages to **instruction-only**, with no executable scripts, unrestricted shell, network access, platform publisher permissions, secret read or host filesystem mounts. `allowed-tools` frontmatter never grants actual capabilities. If executable skills are implemented, they must run in an isolated nonprivileged container with explicit permission manifests, disabled network by default, read-only staged resources, bounded CPU/RAM/time/disk and audited tool calls; no automatic package hooks. Do not add scripts support just by pointing a model at a path and trusting it.

Version package bytes with SHA-256, store provenance/license/reviewer/policy and record exact `skill_versions` in `AgentRun`, `ProductionRun` and output manifest. Associate skill claims with actual inclusion evidence rather than assuming the AI followed them. Preserve safety and higher-priority system policies against instruction injection via skills or reference content.

### 6.3 API/data
Add workspace-scoped skill package/version/install/role assignment/approval/test evidence tables with authorization and unique version/digest constraints. Expose list/detail/preview/import/export/enable/disable/assign/test/approve APIs. Add rollback and DELETE/archive behavior with safe retention for in-flight job hashes. Update `skills_registry.resolve_skills()` and `agents/registry.py`/model prompt assembly to consume frozen records, not only the one curated package. Keep built-in curated skill intact and migrate existing job references.

Test valid imports/round trips, Unicode/CRLF frontmatter, missing/oversized metadata, malicious ZIP, nested archive, symlink escape, skill version race, cross-tenant access, unsupported provider, revoked shared skill and in-flight snapshot stability.

## 7. LangGraph: truly production-grade with minimal disruption

The repository's LangGraph implementation is **not empty**. Preserve its tested specialist graphs, stable thread IDs, human creative plan interrupts, scene-level fingerprints, editing graph, audio reuse and `ProductionRun`/`AgentRun` audit. The bundled report includes recovery/parallel scene/fixture evidence, so do not replace working behavior with a large untested rewrite.

The missing work is production boundary correctness, target variant orchestration, quote integration, safe provider operation retry, model/skill pinning and observability. Official guidance: https://docs.langchain.com/oss/python/langgraph/persistence ; https://docs.langchain.com/oss/python/langgraph/interrupts ; https://docs.langchain.com/oss/python/langgraph/fault-tolerance. **Node retries are at-least-once execution, NOT exactly-once paid or publishing effects.**

### 7.1 Proposed bounded subgraphs
- **Intake/Quote**: validate references, rights, platform profiles/accounts, model/voice/skill capabilities; price shared and per-target work; authorize against budget.
- **Creative**: research/evidence/fact check → continuity → director → screenwriter → storyboard → optional plan hash approval; preserve source citations/claim IDs.
- **Source**: real coding agent per scene/project, audio director, source archive validation, isolated source render, deterministic technical QA, bounded critic and targeted repairs, saved hashes and staged artifacts.
- **Delivery**: profile resolution, variant grouping, aspect-specific source reflow, encode, media QA, cover/subtitle/metadata generation, immutable delivery set hash.
- **Review/Edit**: exact asset metadata/account/schedule approvals; targeted re-edits; unchanged downstream artifacts reused; edits never silently inherit invalid approvals.
- **Publish**: separate durable workflow/outbox per account/variant, OAuth and idempotency checks, external acceptance/reconciliation, remote post proof, partial failure and retry.

### 7.2 Reliability requirements
- Persist graph version, config and deterministic workspace/job/run/thread IDs; **do not migrate active threads onto a changed graph shape unintentionally**. Keep legacy engine available for historical jobs until safe completion; new LangGraph default only after feature parity proof.
- Never store raw MP4, huge transcripts or binary references in checkpoint state; save content-addressed artifact IDs/hashes and immutable versions.
- Short node/paid operation transactions with saved intents; replay-safe operations or separate durable tasks before external calls; no duplicate provider submits on crash after acceptance.
- Structured retryable errors vs not-retryable (bad credentials, invalid inputs, quota exhaustion, unknown accepted charge, approval stale); bounded maximum attempts, incremental caps and exponential backoff; supervisor/governor can pause only new paid work.
- Scene fanout with consistent reducers/unique task IDs; preserve audio stems, reference snapshots, source manifests and unaffected scenes across revisions. Do not recompute paid specialist work when dependency hashes are unchanged and checkpoint trust is valid.
- Aggregate agent and job cost events to the quote actual/forecast. Critic/repair loops must terminate after explicit max repair count and approved cost ceiling.
- Versioned events in human language plus raw developer trace, correlation/span IDs, measurable durations, rate limits, cost basis and source hashes. Redact API keys, private reference binaries, OAuth tokens and untrusted prompt content from logs.
- Durable notification/outbox process, startup recovery sweeps for stale leases/unfinished external uploads and explicit manual reconciliation queue for genuinely unknown acceptance.
- Add health/readiness checks for database, checkpointer, renderer, providers, queue and platform integrations. Production backup restore, migrations, safe rollback and documented operational runbook.

### 7.3 Do not introduce a competing orchestration engine
Do not add Temporal/Celery/Redis merely because another open-source example uses them. The current application already has persisted jobs, provider operations, scene tasks and a checkpoint manager. Extend those boundaries; introduce a dependency only if measured reliability/scale needs justify it and it demonstrably simplifies the architecture.

## 8. Data migrations, API versioning, and backwards compatibility

Implement additive Alembic migrations beyond current head `0010_multi_agent_langgraph` (verify exact head). Add `platform_profiles`, `production_targets`, `output_plans`, `delivery_sets`, `delivery_variants`, `delivery_approvals`, `price_cards`, `production_quotes`, `budget_movements`, `budget_reservations`, `billable_events`, `skill_packages`, `skill_versions`, `skill_installs`, `skill_role_assignments`, `outbox_messages`, resource capacity state and indices as justified. Keep names aligned with existing conventions; avoid duplicate tables already provided by the current branch.

Use unique composite keys, sensible tenant FK constraints and datetime/financial precision. Source version, target account, edition, quote and approval scopes must not become an updateable blob without integrity checks. Backfill prior single-output jobs to readable `legacy_9x16` delivery records; never forge approval on derived outputs. Keep existing API clients functional or provide tested explicit v2 migration and redirects. No leaked source/skill artifacts across tenants. Ensure deletion respects historical audit and legally required retained records.

Set output/media version and approved metadata hashes using canonical serialization; define signed/canonical content rules and regression tests for ordering/case/whitespace where applicable. `Publication` should point to the exact approved variant and preserve legacy foreign keys. Update all impacted API schemas and frontend typings together. Keep OpenAPI contract documents current.

## 9. Precise user journeys to ship

**Journey A — dual portrait destinations.** A new user starts a project, attaches legal reference material, chooses Instagram Reels + YouTube Shorts, selects a low-cost creative/coding model and skill, previews the expected quote, authorizes a spending ceiling, generates once, sees accurate activity and two separate per-target outputs and captions, approves each, then publishes independently to authorized owned accounts. If both use identical bytes, show reuse savings without charging Stage 1 twice. Downloads work even without publisher permission.

**Journey B — genuinely different formats.** User chooses Instagram Reels 9:16 and YouTube standard 16:9. Quote includes creative/source adaptation where necessary. Render both as fully decoded correct-aspect MP4s. Text and characters must not be stretched, and dominant subject must not be blindly cropped. Show individual previews and cover-safe-zone guidance, hash lineage and QA. This is not fulfilled by a hardcoded aspect label alone.

**Journey C — spending control.** An expensive coding session approaches the authorization. Show stage-level committed vs incurred and allow safe pause before another paid dispatch; failure/cancellation does not erase already incurred charges. Model is never silently upgraded. New authorization is logged with a fresh quote/reservation; provider acceptance unknown is explicitly `Needs reconciliation`.

**Journey D — Skill ownership.** User uploads a portable skill ZIP/SKILL.md, inspects the package, installs/pins it to a specialist, tests no-paid compatibility, exports the exact package, updates to a new version and verifies an already-running job continues to use the old pinned hash. An untrusted script cannot access secrets or execute by default.

**Journey E — parallel work.** Six jobs are queued under a maximum of two active videos; at most two can hold correct active capacity leases. Independent provider and render limits are respected. A worker crash does not lose finished outputs, double reserve money or spawn another billable session without reconciliation. Queue and activity show meaningful statuses.

**Journey F — interrupted publishing.** Instagram uploads successfully, YouTube fails and requires a retry. AVS recovers, confirms the saved Instagram post and does not re-post it; retries YouTube only under its own approved intent. Metadata/scheduled date changes force new scoped approval where needed.

**Journey G — Autopilot.** An automatic genre/topic choice uses the same target plans, cost caps, actual skill snapshots, model policies, variants, human approval and publisher outbox. No hidden publishing bypass or unbounded automatic charges.

**Journey H — legacy compatibility.** A pre-existing project/video, previous timeline edit, voice sample, source ZIP, approval and publication still load with original hashes. Migration does not silently alter old media or fabricate proof of new capabilities.

## 10. Verification plan: trials, tests, mistakes and repairs

You must actually test the system, not merely create test filenames. Record commands and results. Have three classes of tests visibly labeled: **unit/fixture**, **integrated local with real renderer/DB**, and **funded live external**. Do not substitute one for the other.

### 10.1 Baseline and migration
- Lint, types, Python backend pytest, frontend build and Playwright; inspect generated media/manifest bytes; mark failures from current baseline.
- `alembic heads`, upgrade fresh SQLite and real PostgreSQL where accessible, upgrade an existing sample DB with old jobs/reviews/publications/skills, document downgrade/backfill limitations, replay and rollback test.
- Two independent PostgreSQL workers with no global advisory serialization; load and timing comparisons for independent writes, no lost reservation/duplicate claim.

### 10.2 Platform media tests
- Golden 1080×1920 IG and YouTube Shorts; 1920×1080 landscape; correct orientation/size/codec/fps/AV sync; full `ffmpeg -f null -` decode and `ffprobe` proof; MP4 `moov` fast-start where required; captions/cover hashes.
- Aspect composition test with circle, text, character and focal object: **blind stretch must fail QA**; legitimate source layout/letterboxing policy must produce acceptable results.
- Multi-target with identical encode fingerprint shares stored media but retains separate variants/publish metadata; different safe-area render fingerprint causes separate outputs even at same resolution.
- Duration/profile mismatch, account lacks scopes, asset too large, unverified platform profile, missing caption, stale profile snapshot or changed metadata blocks publish correctly.

### 10.3 Financial tests
- Decimal precision, date-effective price cards, cached token math, expensive model pricing, thinking tokens, per-session charge/unknowns, rate change after authorization, foreign currency display rounding, no negative projected balance, no double charging when provider usage arrives twice.
- Sixteen truly concurrent PostgreSQL operations reserving under a shared cap, including workspaces/projects/agents; impossible to spend more than authorized new-call limit. Synthetic SQLite race is not enough.
- Quote permutation matrix across models, providers, 1/2/3 targets, durations, retry policies, 0/1/2 costly revisions and reused vs new source. Forecast self-consistency and clear uncertainty.
- Failed paid session, canceled job, partial refunds, retry after timeout, unknown acceptance and reconciliation. No double counting or invisible spending.

### 10.4 Skills/security
- Safe ZIP and SKILL.md import/export byte-equivalence, frontmatter constraint/UTF-8 handling, role assignments, package hash pinning, arbitrary script rejection, unsafe path/symlink/bomb, cross-tenant user enumeration, malicious Markdown, forbidden provider/tool permission and secret exposure tests.
- Untrusted source/video code executes only inside existing sandbox. Private media reference URLs do not leak to unrelated workspaces. OAuth CSRF, token encryption/refresh and public publish permission checks.

### 10.5 LangGraph and publishers: mandatory failure injection
1. Kill worker before request intent is committed; no remote call.
2. Kill after committed intent but before dispatch; restart dispatches at most once safely.
3. Kill after remote provider acceptance but before AVS receives ID; recovery requires idempotent lookup or manual reconciliation, no blind paid resend.
4. Kill after coding scene completes but before assembly; resume reuses completed verified bytes.
5. Kill after audio TTS billed; must not repeat the paid speech request if output/reconciliation is recoverable.
6. Retry graph after creative plan approval; no repeated upstream paid specialist on identical input.
7. Force 429, 5xx, timeout, revoked token, unsupported capability, quota exhaustion, malformed manifest, video QA fail, CRF/profile change.
8. Two workers claim one job and scene; exactly one winner, loser backs off, no duplicate charges.
9. Force critic to reject a scene repeatedly; bounded repair cycles and budget stop.
10. Modify a skill/version/reference mid-job; job snapshot remains stable and hash lineage is valid.
11. Edit a single scene or narration and regenerate only affected downstream variants; old release approval scoped accordingly.
12. Publish one target, kill worker, resume another target without duplicate Instagram/YouTube post; prove external state with returned remote IDs when authorized.
13. Interrupt/restart database/checkpointer; graph version pinned and state coherent.
14. Verify all workflow/notification states after refresh and across browser tabs.

### 10.6 External release proof
If paid model credits and OAuth test accounts are present and **explicitly authorized for paid/external actions**, perform manual + autopilot live source-authoring, FFprobe, real artifact playback, target-specific approval and actual Instagram/YouTube test publishing. Capture relevant provider operation IDs, sanitized logs and success URLs. If missing, mark `BLOCKED_EXTERNAL` with exact setup steps/permissions and do not claim a public-launch pass. Do not ship simulated publisher success into production.

## 11. Design and accessibility

Make the entire workflow appropriate for a non-developer creator, without compromising existing engineering controls. Preserve the established calm professional visual language and re-use existing design patterns. Main creation should have progressive disclosure and meaningful context-specific summaries, not an enormous form.

- **Create:** goal → references → platforms/accounts → models/skills/voice → quote → submit. Keep editable review if enabled.
- **Activity:** “What is happening now”, “What happens next”, cost incurred/committed, individual target state; raw JSON in developer drawer; actual sound/visual notifications for important events. Do not fake progress %.
- **Deliveries:** individual platform variants, optional synchronized before/after previews, accurate safe-area guides, per-target metadata, download and truthful publisher readiness.
- **Usage:** interactive charts with tables, filters, cost confidence and forecast horizon; highlight assumptions, unknown prices, model cost differences, retry losses and reuse benefit.
- **Skills:** inspect, upload, use, version, export; permissions always visible.
- **Operations:** renamed parallel setting with explanatory help, provider/renderer concurrency separate and queue health visible.

Test keyboard focus, labels, screen-reader semantics, toasts, confirm/retry dialogs and screens at approximately 390px mobile, 768px tablet, 1280px laptop, 1920px desktop. All controls must have real backing behavior; unsupported options must be disabled and explained, not no-op. Keep navigation/direct routes working.

## 12. Implementation order and checkpoints (keep moving until completed)

**Integration checkpoint 0 — baseline:** Read repo, reproduce tests, enumerate existing routes/migrations, capture clean checkpoint, write ADR of selected architecture and explicit code ownership plan. Fix only critical baseline blockers without deleting features.

**Checkpoint 1 — foundational contracts and transaction safety:** Versioned platform profiles, target/output/variant schemas, exact hash identity, additive Alembic migrations and well-tested tenant-scoped concurrency primitives. Maintain legacy outputs.

**Checkpoint 2 — quote/control plane:** Immutable rate snapshots, quote engine, capacity reservations, unknown price handling, exact model policy, user-facing quote API and first UI. Verify concurrency/financial algebra before charging anything.

**Checkpoint 3 — full multi-target video production:** Destination picker, source strategy, aspect-aware source code generation/render variants, per-profile QA, immutable delivery set and scene lineage; two portrait platforms + meaningful 16:9 landscape support or an explicit verifiable blocker where source provider genuinely cannot author it. Do not call it complete with FFmpeg stretch.

**Checkpoint 4 — review/publish:** Scope approvals to exact variant/account/metadata; per-target durable outbox, retries, reconciliation and all existing YouTube/Instagram publisher regression. Export/download if publisher not connected.

**Checkpoint 5 — user skills:** Full import/export/lifecycle, versioned role compatibility, safe package ingestion, prompt inclusion evidence, UI, test matrix. Default instruction-only.

**Checkpoint 6 — LangGraph completion:** New subgraph boundaries and source/variant reuse, model+skills+budget snapshots, replay-safe provider operations, bounded critic loops, queue fairness, orphan recovery and cost events.

**Checkpoint 7 — Cost Intelligence and complete UX:** Dashboard forecasting, alerts, scenarios, reconciliation, activity and transparent notifications; responsive usability and documentation.

**Checkpoint 8 — production validation:** Full real local/PG/FFmpeg/Playwright tests and failure injection, owned funded live integrations only when authorized, restore/rollback, launch instructions, CEO demo guide and readiness assessment.

After **each meaningful checkpoint**, immediately update `project/PROJECT_STATE.yaml`, `project/CURRENT_WORK.md`, `project/CURRENT_HANDOFF.md`, `project/VERIFICATION.md`; include what changed, exact migration, what was tested, what failed, what remains, current git commit, uncommitted changes and a next-action command. Do this during work, never postpone all documentation until the end. Continue automatically to the next unblocked item. If your context or run stops, next builder must resume precisely from source and state files.

## 13. Final deliverables and honest acceptance contract

At the end, hand back:
1. **Working modified repository**, not a proposal-only file, with source code, migrations, frontend, tests and build scripts integrated.
2. **Architecture/ADRs**, ER/domain diagram, versioned API/profile/quote/skills contracts, provider matrix and rate catalog documentation.
3. **Validation evidence**: exact test commands, pass/fail counts, FFprobe/decode proof, output sample paths and SHA256, concurrency/reservation/failure-injection results, screenshot/accessibility outcomes, backfill and rollback notes.
4. **CEO demo guide** and a user-facing workflow from creator input to multi-platform files/reviews/publishing, with cost estimates, skill use and readable live progress.
5. **Operations and deployment runbook**: PostgreSQL/worker scaling, environment variables by provider, OAuth scopes and account prerequisites, secret rotation, logs/alerts, backup restore, data retention, cost ceilings and troubleshooting.
6. **A truthful release gate table**, marking each capability `LIVE_VERIFIED`, `LOCAL_VERIFIED`, `PARTIAL`, `BLOCKED_EXTERNAL` or `FAILED`, with an exact evidence link/command and next action. Never rename a failure as success.
7. **Remaining blockers** only when actually unresolvable within this environment (e.g. no paid credits, no authorized OAuth test accounts, provider lacks necessary API). List exact missing permissions, not vague “needs testing.”

### Release hard gates — no exceptions
- One creative production can create **at least two independently accounted, validated destination delivery records** without manual dimensions.
- A genuinely different landscape aspect yields a **source-aware** correct composition, not stretched media.
- Financial quote is shown before generation and accepted explicitly, balances are collision-safe and spending is reconciled without double counting.
- User-owned skills can be safely installed and exported, and exact versions are pinned to jobs.
- Parallel controls are understandable and honored by live workers.
- LangGraph checkpoints and external provider/payment/publisher replay tests avoid unsafe duplicate operations.
- Per-account publication requires exact current hash/metadata authorization; a failed target never causes a successful target to be republished.
- Autopilot, editor, model selection, voices, reference handling, persistent notifications and existing source-export features have not regressed.
- Existing installed data and old videos remain functional after migrations.
- Tests, render proof and security verification are real, not generated claims or mocks presented as live.
- **No public deployment recommendation** until owned funded managed-production and authorized platform publishing have been genuinely verified, with infrastructure/secret/recovery readiness.

## 14. Research lessons you must consciously apply

- A source/rendition strategy exists in Shotstack: https://shotstack.io/docs/guide/ingesting-footage/renditions/. Reuse the **idea**; do not copy a proprietary library without checking terms or abandon code-authored AVS.
- Remotion accepts explicit composition dimensions: https://www.remotion.dev/docs/renderer/render-media. Use this as a design reference for independent layout profiles, not a reason to swap renderers wholesale.
- n8n workflows demonstrate creator-to-multi-platform fanout but often depend on third-party publish gateways: https://n8n.io/workflows/5787-from-google-drive-to-instagram-tiktok-and-youtube-with-ai-descriptions-and-airtable-tracking/. Preserve AVS’s official-adapter readiness and human approval.
- LiteLLM and Langfuse show cost estimate/reporting patterns but warn against pricing mismatches and duplicate accounting. Apply correct provenance/actuals and per-tenant quotas, with minimal new dependencies.
- Agent Skills specification supports portable directories but not implicit privilege grants: https://agentskills.io/specification.
- LangGraph official docs explicitly require application-level idempotency for retried side effects: https://docs.langchain.com/oss/python/langgraph/fault-tolerance.
- OWASP prompt injection, tool misuse, malicious archive and path traversal: https://genai.owasp.org/llm2026/llm012026-prompt-injection/ ; https://genai.owasp.org/agentic-applications-2026/asi02-tool-misuse-and-exploitation/ ; https://wstg.owasp.org/latest/14-Business_Logic/09-Upload_of_Malicious_Files/.

### Evidence from isolated architectural experiments (not existing AVS functionality)
One 1-second synthetic media trial found a portrait circle retained 1.0 width/height ratio, whereas naive `scale=640:360` visibly distorted it to ~3.194; aspect-preserving letterbox preserved geometry but not the composition, while new landscape source reflow achieved correct 16:9 framing. An independent SQLite eight-thread budget exercise with a $10 cap and eight $1.80 requests admitted five and rejected three, holding $9 total. A hypothetical reuse comparison showed $4.05 for shared source + 3 encodes versus $10.05 for 3 independent source productions. **These are design proofs only**, and PostgreSQL / real video coding provider / approved live publishing proof still must be executed.

## 15. Final instruction

Do **not** return just an assessment, prompt, architecture document or “suggested next steps.” Proceed with engineering in the repository immediately, keep a durable verification ledger, preserve the two distinct agent roles, and implement the *whole integrated product*. Whenever a decision is ambiguous, favor the smallest safe extension of current verified behavior, document the tradeoff, test it, and continue. Avoid speculative large rewrites, hiding unsupported options, inventing exact cost estimates or treating generated demo media as proof of live cloud production.

When the entire locally implementable scope is complete, provide evidence-based results, explicit external blockers and the final CEO-ready handoff. **That is the definition of done.**
