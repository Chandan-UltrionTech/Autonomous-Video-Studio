# Autonomous Video Studio — Production Readiness Blueprint
**Repository examined:** `Autonomous-Video-Studio(2).zip`  
**Research date:** 13 December 2026 (Asia/Kolkata)  
**Scope:** destination-specific outputs, forecasting, concurrency, custom skills, LangGraph production hardening, and launch readiness.  
**Evidence convention:** “Confirmed in source” means code inspection; “reported” means a claim in the bundled verification documents; “planned” means the proposed implementation. Static source compilation passed for 119 Python source/test files. Full runtime tests and funded external journeys were not independently executed in this audit.

## 0. Executive verdict
AVS is **ready for further internal validation, not yet a validated public-production release**. The architecture has genuine production features, including immutable asset versions, exact-hash approval, source-authored rendering, a cost/usage ledger, skill role registry, and a durable LangGraph graph. They are not yet integrated into a destination-aware, pre-priced, extensible and externally proven end-to-end user workflow.

**Critical implementation principle:** preserve the current video coding agent as the author of real executable source. Retain existing reference rights, render isolation, human approval, version hashes, and published-asset audit trails. Do not replace the product with a simplistic fixed-template compiler.

## 1. Evidence from uploaded repository

| Area | Evidence | Gap |
|---|---|---|
| Create contract | `backend/studio/contracts.py`, `CreateVideo.aspect_ratio: Literal["9:16"]`, `CreateProject.output_formats` single 9:16, render width/height constrained to portrait pairs | Output production is not selected or validated by destination |
| Creator UX | `web/src/production.tsx` shows portrait size 720x1280 / 1080x1920 and manual CRF/concurrency; accounts are selected elsewhere | User must think about technical settings; platform selection does not generate multiple platform-specific deliverables |
| Release contract | `db.py` Version → Artifact, Publication version_id/asset_hash, `workflow.authorize_release()` binds approval to one version hash | No separate output/validation/approval identity per platform variant |
| Current usage | `backend/studio/usage_analytics.py` supports grouping, accounting basis, reservations, settlements; `web/src/usage.tsx` is filters/tables | No quote before Create; no scenario engine for daily/weekly/monthly projections or graph-rich forecast dashboard |
| Cost enforcement | `workflow.require_budget`, `agents/runtime.check_budget`, separate speech estimates | Safety caps exist; unified full-pipeline prices and invoice-quality reconciliation are incomplete |
| Parallel jobs | `Settings.max_concurrent_jobs` default 2, range 1..8; `worker.claim()` counts leased jobs | This is a maximum, not a minimum; not the same as scene or render concurrency |
| Skills | `skills_registry.py` has one curated instruction-only SKILL.md package (`motion-hierarchy`), compatible with self-managed OpenAI; `agents/registry.py` has inline specialist guidance | No user install/upload/export, workspace lifecycle, signing, or safe executable package support |
| LangGraph | `agents/graphs/production.py` has real nodes, critic/repair, review interrupt and checkpointed resumes; SQLite and PostgreSQL saver in checkpoint_manager | Default workflow still `legacy`; funded cloud and live publisher proof remain open; long-running side effects, operational controls, and product-wide cost snapshots need more hardening |
| Bundled report | `project/LANGGRAPH_IMPLEMENTATION_REPORT.md` reports 110 backend passes, 19 browser tests, 5 fixture outputs; verdict ready for internal testing | These are bundled claims, not independently re-run verification; managed video authorship and OAuth publication unproved |
| Bundled limitations | `project/V3_KNOWN_LIMITATIONS.md` | Direct binary references for managed coding, full editor, brand profiles, nonportrait source rendering, and complete real-provider tests remain incomplete |

### Findings that affect code design
- `workflow.authorize_release` specifically checks `version.sha256`, `Review.release.account_ids`, `Review.release.scheduled_at`, and publication metadata bindings. Preserve and **extend** all of these checks to a *delivery-set manifest plus each deliverable hash*.
- `Publication` currently has uniqueness `(workspace_id, account_id, asset_hash)`; useful idempotency but should reference a precise delivery variant.
- `SceneTask` fingerprint includes width, height, frame rate, and CRF. A multi-variant plan requires a strategy to reuse intermediate source and audio while invalidating only variant-dependent outputs.
- `CreateVideo.target_duration_seconds` is 6–90 seconds, regardless of differing platform capabilities. The production plan should intersect supported durations and optionally fork platform cuts.
- `web/src/skills.tsx` says external installation is unavailable; no user skill management endpoints observed in the reviewed routes.
- `Settings.default_workflow_engine == "legacy"`. “LangGraph complete” cannot be inferred from a feature-flagged, fixture-tested graph alone.
- The video format is currently described in the UI as “9:16 portrait MP4.” Platform decisions must be a first-class *product* choice, not a hidden encoder setting.

## 2. Platform-aware production

### 2.1 Platform rules verified as of research date
| Destination | Recommended starting export | Important verified API rules | Caveat |
|---|---|---|---|
| Instagram Reels | 1080x1920, 9:16 | Meta IG User Media: 23–60 fps; H.264/HEVC; MP4/MOV; 3 s–15 min; max 300 MB; 25 Mbps VBR video; 128 kbps AAC audio; recommended 9:16; max video width 1920 | These are for the documented Instagram publishing path, not every Meta surface or app context |
| YouTube Shorts | 1080x1920, 9:16 | YouTube treats eligible square/vertical videos up to 3 minutes as Shorts; upload guidance recommends MP4 + H.264 and 48kHz audio; 1080p SDR bitrate guideline 8 Mbps at 24–30 fps, 12 Mbps at 48–60 | There is no YouTube Shorts-specific requirement for 1100x2000 |
| TikTok | 1080x1920, 9:16 preferred | Content Posting Media Transfer: MP4 recommended, H.264 recommended, 23–60 fps, both dimensions 360–4096 px, 4 GB max; developers can send up to 10 minutes in upload-init flow, but account publish limit can be lower | API product/access/permissions must be obtained separately; not implemented as existing AVS publisher |
| LinkedIn Page native video | 1080x1920 vertical or 1920x1080 landscape, depending on campaign | Official Page Help: ratios 1:2.4 to 2.4:1, min 256x144, max 4096x2304, 3 s–10 min, up to 5 GB, 10–60 fps | Official Page Help page is comparatively old and should be revalidated before implementing |
| YouTube regular video | 1920x1080, 16:9 starting profile | Official encoding guidance; regular upload is a different publishing surface than Shorts | Scope separately from Shorts |

Keep the profile registry timestamped, source-URL-backed and versioned. `recommended`, `accepted`, and `required` constraints are different fields; distinguish upload ability from format advice and from publishing access. Platform profile overrides should be scoped to a verified integration version, not open user-edited dimensions.

### 2.2 UX
Replace normal-user width/height selectors with “Where are you publishing?” multiselect:
- Instagram Reels; YouTube Shorts; optional YouTube standard; future TikTok / LinkedIn with an accurate “requires connection / planned” status.
- Allow multiple accounts on the same platform; separate metadata, scheduling and authorization.
- Show a small automatic format explanation under every selected destination, including duration eligibility, output size, approximate final file size, safe areas, connection status and upload restrictions.
- Advanced users may *view* chosen profiles and adjust quality bounds when supported, but should not need to know dimensions.
- If no publish account is connected, permit an “Export only” destination and later bind a verified account.

After creative planning, show an output board per destination: `not planned → planning → source ready → adapting → encoding → QA → ready for approval → scheduled → uploading → published/failed/blocked`. Every card includes rendered preview, safe-zone overlays, cover image, caption, hashtags, checksum, expiry/eligibility notes and individual retry.

### 2.3 Technical production graph
```
CreativeBrief
  ↓
Research → Story / Screenplay / Evidence → Creative Approval (optional)
  ↓
Canonical Shot/Timeline + Code-authored, real source project
  ↓
Reusable masters: music/narration, vector/symbolic motion, transparent source scenes
  ↓
DestinationProfileResolver → OutputPlan
  ├─ IG Reels variant → encode → FFprobe + safe zones + publication QA
  ├─ YT Shorts variant → encode → FFprobe + metadata/duration QA
  ├─ TikTok variant → encode → local QA (only if supported/account ready)
  └─ 16:9 variant → intelligent recomposition/camera reframe or separate source regeneration when necessary
  ↓
Immutable DeliverySetManifest {variants + hashes + profile versions}
  ↓
Exact-hash, destination-specific human approval
  ↓
Separate publisher operations, independently idempotent
```
**Key tradeoff:** create separate logical deliverables for each selected destination; *do not bill full Stage 1 + Stage 2 generation repeatedly when identical media can be reused*. Deduplicate the final bytes if all requirements match, but retain distinct delivery records/metadata for accountability. A different ratio can require fresh creative adaptation, not blind FFmpeg scale/stretch. Recomposition must reposition text, subjects and captions, respect platform UI overlays, and preserve editorial intent.

### 2.4 Proposed schema
- `platform_profiles(id, platform, surface, version, constraints_json, recommended_json, source_url, verified_at, status)`
- `production_targets(id, job_id, account_id_nullable, platform_profile_id, surface, profile_version, metadata_json, state)`
- `delivery_variants(id, job_id, source_version_id, target_id, manifest_hash, file_asset_id, media_sha256, width, height, fps, duration_ms, file_size, qa_json, status)`
- `delivery_sets(id, job_id, version_number, manifest_sha256, status)`
- `delivery_approvals(id, delivery_set_id, variant_id, media_sha256, metadata_sha256, account_id, actor_id, expires_at)`
- Add `Publication.delivery_variant_id`; preserve original `Version` and existing approval audit as the migration bridge.

Backward compatibility: map existing 9:16 versions to `legacy_9x16` profile, preserve their source hash and reviews as historical records, do **not** fabricate approved variants on old records.

### 2.5 Endpoints
- `GET /api/v1/platform-profiles` — return active/disabled and source metadata
- `POST /api/v1/production-quotes` — input creative plan and targets; return forecast
- `POST /api/v1/jobs` — accepts target IDs, quote ID and snapshot hash
- `GET /api/v1/jobs/{id}/deliveries`
- `GET /api/v1/deliveries/{id}/preview`
- `POST /api/v1/delivery-sets/{id}/request-approval`
- `POST /api/v1/deliveries/{id}/publish` — explicit permission/hash/idempotency
- `POST /api/v1/deliveries/{id}/rerender` — profile version or specific QA fault

### 2.6 QA and invariants
- Use `ffprobe` to measure actual codec, resolution, frame rate, duration, channels, bitrate, and size.
- Verify audio/video timestamp monotonicity, `yuv420p`, correct orientation, decodability, loudness, subtitle burn-in or sidecar compatibility, text area, title/cover visibility, copyright rights declaration.
- Hard-block only real platform blockers; warn on recommended values or uncertain constraints.
- Wrong destination profile, unknown publishing privilege, unapproved variant, stale hashes or overlength should never enter uploader.
- One failed destination does not invalidate an otherwise approved independent destination; modified variant requires renewed scoped approval.
- Add destination-specific golden QA fixtures for Instagram Reels and YouTube Shorts, then test future platforms before exposing “Publish”.

## 3. Financial intelligence and usage forecasting

### 3.1 What exists and what must change
Current `usage` records track stage/provider/model, amount, basis (provider_reported, observed, estimated, unavailable), project/job and timestamps. The screen supports sorting, filtering, CSV export, grouped sums and reservations. This is a *historical ledger*, not a full predictive planning engine. Keep it, do not replace it.

**Design three linked views:**
1. **Before Create: Cost Preview** — best-case / expected / conservative range; assumptions, supported models, planned calls, repeat count, additional costs for each delivery target; explicit authorization.
2. **During production: Budget Console** — forecast vs committed vs actual vs unpriced vs remaining; retry scenario, current stage, provider acceptance unknown; stop/approve extra budget.
3. **Usage Intelligence** — historical spend and per-outcome unit economics, per-day/week/month forecasts, cohorts, by provider/model/agent/style/platform/project, failure waste, costs avoided by reuse, and downloadable export.

### 3.2 Cost driver ledger
Cost calculator must support:
- Research: search tool fees, input/output/cached tokens, retrieval credits.
- Creative specialists: model, reasoning effort, context length, retry counts, cached tokens, tool calls, batch/flex tiers.
- Cloud coding: priced session model, token usage, non-token tool charges and provider-specific session billing; **never assume external session fees are a token rate**.
- Direct video generation (optional): seconds, resolution, model quality, image-to-video, retries, model quotas.
- Voice: characters/tokens/seconds, voice cloning, premium voice models, fallback audio generation.
- Image/stills and vision inspection: per-image/per-frame billing and tokens.
- Render: CPU/GPU seconds, retry frequency, transcoding, egress and storage (differ by hosting model).
- Platform fan-out: composition/reframing cost, variant encoding, cover generation, platform-specific QA and retries. Publication API cost is zero only where provider rates establish that, and hosting/bandwidth may still cost.
- Quality: critic calls, targeted repairs, sampled previews, optional human/editor revision.
- Fixed and tiered infrastructure: minimum charges, retention, subscription/licensing, tax/FX if relevant. Present base USD costs; currency conversion is display-only and explicitly dated.
- Unknown tariffs: show **unknown**, not $0.

### 3.3 Forecast algorithm
For operation `i`:
```
cost_i = rate(model, tier, region, as_of) × billable_units_i
expected_cost_i = Σ [ P(attempt k executed) × estimated_charge_i,k ]
best_cost = sum known minimum costs, without optional retry
expected_cost = baseline + expected repairs + target-specific delivery costs
conservative = p90/p95 historical scenario or bounded estimated attempts
job_cost = shared_story_cost + shared_source_cost + shared_audio_cost
           + Σ destination_variant_cost + nonshared_destination_story_cost
           + estimated_provider_retry_cost + infrastructure
weekly_cost = projected_jobs/week × scenario mean cost/job + fixed_weekly_cost
monthly_cost = projected_jobs/month × scenario mean cost/job + fixed_monthly_cost
```
Use *three classes of quantities*: **provider-reported actual**, **AVS-observed estimate**, and **forecast**. Never sum “reserved” dollars with actual spend as if both are incurred charges. Keep committed liabilities distinct from paid/invoiced usage. For missing provider information, show a confidence rating and error bound, not false precision.

### 3.4 Pricing architecture
- `pricing_catalog`: `provider, model, capability, unit, input_rate, output_rate, cache_read_rate, cache_write_rate, region, tier, effective_from, source_url, fetched_at, verified_status`.
- `usage_events`: append-only operation events keyed by `provider_request_id` and event type; reconcile later provider actuals instead of creating duplicates.
- `quotes`: immutable per-job pricing snapshot, assumptions, target list, model policy, expectation range, expiry, applicable currency, final cost ceiling, hash.
- `cost_allocations`: map each billed event to project/job/agent/scene/destination/shared vs incremental. Shared costs allocated using a documented policy when displaying per-destination unit costs.
- `budgets`: immutable reservation/approval actions and independent actual charges. Idempotency and row-lock budget authorization; optimistic concurrency alone is not enough for multi-worker overspend prevention.
- `forecast_observations`: stage-level predicted vs actual, for calibration by provider/model/genre/duration/render policy.
- Provider adapters: official pricing API or documented URLs plus overrides with effective dates; alert on tariff changes/unsupported rates; never silently change an accepted quote.

### 3.5 Dashboard components
- KPI strip: spent today/week/month, remaining budget, committed, unpriced, per-completed-video, jobs completed, forecast delta.
- Cumulative daily burn area chart: actual historical, current forecast, high-case bound, daily cap.
- Stacked bars by stage: research/story/coding/render/audio/QA/publish; by provider; by project.
- Sensitivity panel: compare `2/5/10 videos daily`, `1/2/3 destinations`, model combinations, 15/30/60/90s, retries 0/1/2, 720/1080 output, cached share, and reuse.
- Unit-economics waterfall per video; forecast-vs-actual scatter and error buckets; cost outlier list.
- Alerts: 50/80/100% budget, projected month-end overspend, provider pricing unknown, runaway retry, coding cost > expected, stuck external paid session.
- Accessibility: keyboard/tooltip labels and accessible tables beside charts, timezone selector and explicit currency units.

### 3.6 Non-negotiable finance rules
- All spending uses decimal or integer minor units, not binary floats for authoritative settlements.
- Every estimate has `source`, `assumptions`, `effective_at`, and confidence tier.
- Provider-reported actual overrides estimates without double counting.
- A project with six logical variants but one reused encoded master is **not** billed six identical creative generations.
- A canceled or failed job can still incur real charges; expose them.
- Forecast is **not an invoice or guaranteed maximum** unless backed by enforced budget controls and known tariff contracts.
- Recompute quote when target, model, duration, references, voice, or relevant rates change.

## 4. Parallel jobs explained and improved

**Current code**:
- `Settings.max_concurrent_jobs = 2` (allowed 1–8).
- `worker.claim` counts other jobs with a valid active lease in the workspace.
- `RenderOptions.concurrency` is another parameter (up to 4): renderer parallelism.
- `ExecutionFeatures.scene_parallel` is separate again.

**Meaning:** with 6 eligible jobs and a cap of 2, at most 2 leased jobs per workspace may be active simultaneously; remaining jobs wait until a lease frees. A cap of 2 does not *guarantee* two jobs run; it also depends on number of workers, model provider capacity, CPU/RAM/GPU and queue health. It is not a speed multiplier or minimum.

**UX:** rename to “Maximum videos processed at once”; add a tooltip and a separate advanced capacity panel for:
- Active jobs/workspace
- Scene coding tasks/job
- Renderer workers and max FFmpeg processes
- Provider request limits (RPM/TPM, concurrent sessions)
- Global capacity across workspaces
- Queue position, current running count, estimated cost exposure

**Scheduler design:** job lease + DB lock, fairness among workspaces, explicit shared resource semaphores, provider quotas, bounded queue, cost-reservation tokens, cancellation propagation, timeouts and heartbeat. Parallelism should **not** authorize extra spend by itself. Include throttling when the observed error rate, provider 429s, or memory pressure increases.

## 5. User skill marketplace/library

### 5.1 Terminology and UX
“Download their own skills” can mean **import/install** downloaded skills and **export/download** their private packages; implement both. Start with `SKILL.md` text-only support, then consider separately sandboxed scripted skills later.

Tabs: **Built-in**, **My Skills**, **Team Library**, **Import Skill**, **Updates**. Actions: install from ZIP, import SKILL.md, create in editor, inspect contents, assign to specialist, test in dry-run, enable/disable, version pin, export original ZIP, download AVS-generated manifest, archive, rollback. URL/Git installation is optional and must fetch server-side through allowlisted mechanisms after validation; never execute post-install hooks.

### 5.2 Agent Skills standard
The published `agentskills.io/specification` describes a directory with required `SKILL.md`, YAML frontmatter (`name`, `description`), and optional `scripts/`, `assets/`, `references/`. The user’s requested import/export is compatible with this standard. However, AVS's existing `skills_registry.py` intentionally allows *only bounded prose* to limit risk, so the implementation must introduce an explicitly designed trust boundary.

### 5.3 Safety model
- Validate filename, upload size, extension, archive entry count, compression ratio, nested depth, symlinks, hard links, traversal, zip bombs, Unicode normalization, hash integrity and declared licensing.
- Parse frontmatter with strict schema. Do not treat `allowed-tools` metadata as automatically granting privileges.
- Scan content for secrets, private key material, executable payloads, prompt injection and policies that attempt to bypass runtime permission checks; provide review warnings. Detection does not itself provide security.
- Default uploaded skills to **instruction-only**. Store in object storage by digest; never mount skill-provided scripts into the video renderer or main API.
- Scripted skills, if later enabled, run as a separate unprivileged sandbox with explicit capability grants, no default network, read-only resource mounts, per-run filesystem, CPU/memory/time quotas and audited tool requests.
- Enforce workspace isolation, author roles, reviewer approval for shared/team skills, signature provenance, immutable versions and per-job snapshot.
- External content is untrusted, regardless of the model producing or suggesting it. A skill cannot override developer/system safety policies or change the rights attached to user references.

### 5.4 Proposed schema/API
`SkillPackage`, `SkillVersion`, `SkillInstallation`, `SkillAssignment`, `SkillRunEvidence`, `SkillPermissionGrant`, `SkillReview`, `SkillDependency`.
- Import: `POST /api/v1/skills/import` (multipart ZIP/SKILL.md)
- Catalog: `GET /api/v1/skills?scope=mine|team|builtin`
- Inspect/version: `GET /api/v1/skills/{id}/versions/{version}`
- Export: `GET /api/v1/skills/{id}/versions/{version}/download`
- Test: `POST /api/v1/skills/{id}/test` (isolated no-paid dry run)
- Approve: `POST /api/v1/skills/{id}/approve`
- Assign: `PUT /api/v1/projects/{id}/skill-assignments`
- Pin package versions and hashes to the agent job manifest. Show “supplied to agent” separately from “agent actually followed instructions.”

### 5.5 Initial acceptance
Import a safe standard package; inspect/hash; export/reimport identical bytes; pin a version to a Video Coder role; change the package while a job is running without changing that job; reject path traversal, symlinks, nested archives and post-install scripts; verify workspace A cannot access workspace B’s skills; prove remote-agent skill compatibility is accurately disclosed.

## 6. LangGraph production hardening

### 6.1 Honest status
There is a real graph in `agents/graphs/production.py`, not a placeholder:
- Intake, direction, research, fact checks, reference continuity, screenwriting, storyboard, consistency review, interrupt-based plan approval.
- Production execution, film critic, bounded targeted repair and final assembly.
- A separate editing graph, agent run ledger, scene tasks, SQLite/PostgreSQL checkpointers and workflow flags.
- Bundled report describes replay, selective scene coding and narration-only revision fixtures.

**Not complete for public launch:** the engine defaults to legacy, externally paid/cloud production and true OAuth publication have no bundled live proof, the reference transport to managed coding is partial, and the new multi-destination/cost/skills requirements are absent. Calling it “finished” would conflate architectural implementation with production validation.

### 6.2 Recommended graph domains
Use one top-level orchestrator with smaller versioned subgraphs, not one giant graph function:
```
StudioOrchestrator
 ├── IntakeAndQuoteGraph
 ├── CreativeGraph
 │    ├── Research + Claims
 │    ├── Screenplay + Reference Continuity
 │    └── Storyboard + Plan Approval
 ├── AssetAuthoringGraph (video coding agent remains mandatory)
 │    ├── Scene Authoring Map/Fanout
 │    ├── Render + Technical Validation
 │    └── Critic ↔ Bounded Targeted Repair
 ├── DeliveryAdaptationGraph
 │    ├── Target profile resolution
 │    ├── Variant adaptation/encoding/QA
 │    └── Delivery-set manifest freeze
 ├── ReviewGraph (human exact-hash approval)
 └── PublishGraph (per-destination independently idempotent)
```
Treat `PublishGraph` as a separate durable workflow with its own state and permissions. Provide pause/resume/cancel at legitimate boundaries; don't make publishing depend on re-running video code.

### 6.3 Reliability rules
- Stable `thread_id`, workspace_id and graph version. Persist graph version and support running a previous in-flight graph version after deploying new code.
- Every external operation is first recorded as a durable *intent*, then dispatched with provider idempotency key if supported, then reconciled using saved external ID. Unknown acceptance must be `reconciliation_required`, never a blind retry.
- Nodes must be replay-safe, particularly anything before `interrupt`. Side effects are managed with separate idempotent task wrappers / transactional outbox.
- Resource contention: queue claims, DB locks, quota tokens, provider rate backoff, scene concurrency, controlled timeouts, jittered exponential retries and circuit breakers.
- Persist independent agent budget, global job budget, target adaptation budget and provider limit. Reconciled estimates and actuals feed the forecasting service.
- Plan, reference, scene, code bundle, audio stems, delivery variant, cover and publication metadata each need content hashes. Cache/reuse only across compatible hashes/profile versions; never reuse a variant when aspect, required safe zone, codec, license, content changes.
- Bound critic loops by quality score, repair count, and cost ceiling; distinguish objective technical failure from subjective review notes.
- On startup, run orphan/recovery sweeps for stale leases, pending external calls, failed child runs, half-written video assets and interrupted reviews. Operator intervention when unavoidable.
- Unified event stream drives job activity/notifications. Use human-readable state names with technical trace expandable.
- Structured metrics and OpenTelemetry spans: run ID, stage, model, tokens, estimate, actual, pending operation ID, retries, artifact ID, profile version and failure class. Strip secrets and sensitive content.
- Support immutable “creative decision log” and evidence provenance; enable reproducible builds in fixtures with pinned assets/model/config and acknowledge that stochastic models are not guaranteed bit-for-bit reproducible.
- Graph version migration plan and rollback/feature flags; avoid switching active threads to a new graph shape inadvertently.

### 6.4 Acceptance fault matrix
Run a real Docker/Postgres/worker environment and inject failures:
1. Kill worker after external intent persisted, before sending request.
2. Kill after provider accepts request but before AVS gets provider ID.
3. Lose network during remote billing and resume without duplicate paid operation.
4. Provider 429/5xx, timeout, malformed payload, zero-credit failure, cancellation.
5. Simultaneous claims of same job by multiple workers.
6. Revoke skill package mid-job (in-flight snapshot remains consistent).
7. Update platform profile after quote but before render (require explicit revision).
8. Edit a scene while another variant is rendering (stale publish blocked).
9. Two reviewers race or alter metadata; stale hash invalidates approval.
10. Publish to Instagram succeeds but YouTube fails; retry YouTube only.
11. DB restart/restore with checkpoints and job ledger intact.
12. Revision of narration/one scene reuses only legally and technically compatible assets.
13. Quota exhausted mid-job prevents new paid work, preserves completed artifacts.
14. Consumer revokes OAuth token and reconnects; no duplicate posts.
15. Concurrent user jobs cannot exceed reserved budget even at 8 workers.
16. Verify no skill escape or access to other workspace files/credentials.

## 7. Competitive research and adaptation
- **n8n full AI video-to-social workflow** demonstrates orchestration of idea → video → metadata → publishing with a tracking ledger, but a workflow template is not proof of hardened per-destination output validation. AVS can differentiate through first-class editable source projects, immutable version approval, budget forecasts and scene revision.
- **n8n Drive → Instagram/TikTok/YouTube template** uses one publishing service plus Airtable tracking and shows how account distribution and statuses are useful. AVS should build native publisher adapters for official integrations where feasible and clearly disclose third-party gateways.
- **Remotion** documents composition dimensions and deterministic render outputs; useful design inspiration for one source composition with multiple profiles, not a reason to replace AVS’s chosen coding-agent architecture.
- **LiteLLM** has both a cost-estimation calculator and tracked spend/budget controls. AVS can adopt rate-card architecture and user-visible before/after estimation without having to adopt LiteLLM as mandatory runtime infrastructure.
- **LangGraph primary docs** emphasize durable checkpoints, interrupts, idempotency and retries. AVS should use those primitives carefully rather than equating `graph.compile(checkpointer=...)` with end-to-end exactly-once side effects.
- **Agent Skills standard** demonstrates portable SKILL.md packages with referenced assets; AVS can follow the packaging interface with stricter execution policy than a developer's personal workstation.

## 8. Recommended implementation order (finish dependencies before polish)

### P0: contract and launch-blocking reliability
1. Baseline repository checkpoint, migration smoke tests and independent verification command ledger.
2. Versioned platform profile registry and no-dimension normal UX.
3. Target selection and multi-output delivery schema; safe backward compatibility and hash migration.
4. Reusable canonical source + destination adaptation; per-variant ffprobe QA and variants download.
5. Scoped approval and per-target publishing; eliminate stale-asset releases.
6. Quote service with exact rates where supported, unknown-price states, cost ceilings, immutable quote hash and rate freshness.
7. Worker/paid operation idempotency and budget concurrency correctness under DB locks.
8. Integration proofs: funded managed cloud coding, real 1080x1920 source render, owned Instagram/YouTube test publication (approved accounts only).

### P1: product completeness
9. Historical usage dashboards + per-video/per-week/per-month forecasts and calibration.
10. Skill import/export versioning, digest security, workspace RBAC, role assignment and package dry-run.
11. LangGraph DeliveryAdaptation and Publish subgraphs, event-driven progress/notifications, partial failure recovery.
12. Parallel jobs UX renamed and resource-aware scheduler, quotas, queue position and overload policy.
13. Complete reference delivery to managed source authorship, legal rights and source adaptation tests.
14. Exact creative QA and multi-format safe-zone preview, thumbnails/captions/metadata per destination.

### P2: extension and optimization
15. TikTok/LinkedIn only after app access and full platform verification; separate account/product gates.
16. Historical p50/p90 forecasts, model-cost recommendations, budget optimization and provenance.
17. Scripted skill sandbox with explicit reviewed grants, if product needs it.
18. A/B creative quality evaluations using actual providers and independent raters.
19. Production observability, privacy, security review, back-up restore, accessibility and load testing.

## 9. Release gate checklist
An external production release requires **all** of:
- Trusted login, workspace isolation, encrypted provider tokens, rotated previous compromised credentials, production secret storage.
- Zero broken database migrations; Postgres backup and recovery drill.
- Working platform selection → one or more source-authored variant videos → per-variant QA.
- Up-front quote with ranges and explicit unknown prices; enforceable authorization limits; consistent ledger.
- Verified no duplicate paid model requests or duplicate posts under crash/retry.
- Skill upload, malicious archive rejection, workspace isolation and provenance.
- Correct concurrent queue limits, provider quotas, cancellation and progress.
- Exact approved hashes bind outputs, target account, copy and scheduling.
- **Live** funded managed production (not fixtures only) and **live** approved YouTube/Instagram test publication, including one failure/recovery scenario.
- Mobile/desktop accessibility checks, QA and preview, audit logs, monitored alerts and support runbook.
- Product handoff: deployment manifests, admin guide, operations runbook, limits disclosure, demo journey and service ownership.

## 10. Key product acceptance stories
**A. Two destinations:** A user chooses Instagram Reels + YouTube Shorts, 30 seconds, selected model, references and style. AVS quotes cost once, preserves shared creative output, produces two delivery records with validated media and platform-appropriate title/caption, shows both for approval, publishes independently, and records actual spend correctly. If identical encoded bytes are reused, both records remain independently traceable.

**B. Distinct ratio:** A user chooses YouTube regular (16:9) and Instagram Reels (9:16). AVS plans both ratio-specific compositions and cinematic reframing, never stretches text/characters, shows additional adaptation cost, renders both, and validates separate safe zones.

**C. High-cost run:** A cloud coding session consumes its authorization. AVS stops *new* billable dispatch, shows spend incurred, a remaining estimate and next step, and requires the user to authorize more budget. Recovering the session never double charges a reported operation.

**D. Skills:** A workspace producer imports `my-visual-storytelling/SKILL.md` as a package, tests safe guidance, approves it, exports identical bytes, and runs one permitted specialist with an immutable skill version. External scripts do not execute by default.

**E. Recovery:** AVS crashes after Instagram upload completes while YouTube has not begun. On recovery it checks the saved Instagram post ID, does not repost it, continues YouTube only, and preserves signed approval evidence.

## 11. Sources used
Primary current sources:
- Meta Instagram IG Media specs: https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-user/media
- YouTube Shorts classification: https://support.google.com/youtube/answer/15424877
- YouTube encoder guidance: https://support.google.com/youtube/answer/1722171
- TikTok media transfer and restrictions: https://developers.tiktok.com/docs/en/content-posting-api-media-transfer-guide
- LinkedIn Page video specs (older, recheck before implementation): https://www.linkedin.com/help/linkedin/answer/a1311816
- Agent Skills specification: https://agentskills.io/specification
- LangGraph persistence: https://docs.langchain.com/oss/python/langgraph/persistence
- LangGraph interrupts: https://docs.langchain.com/oss/python/langgraph/interrupts
- LangGraph fault tolerance: https://docs.langchain.com/oss/python/langgraph/fault-tolerance
- OpenAI pricing: https://developers.openai.com/api/docs/pricing
- Anthropic pricing: https://platform.claude.com/docs/en/about-claude/pricing
- Gemini pricing: https://ai.google.dev/gemini-api/docs/pricing

Comparable implementations and reference designs:
- n8n full video/publishing flow: https://n8n.io/workflows/3442-fully-automated-ai-video-generation-and-multi-platform-publishing/
- n8n multi-platform distribution: https://n8n.io/workflows/5787-from-google-drive-to-instagram-tiktok-and-youtube-with-ai-descriptions-and-airtable-tracking/
- Remotion render API: https://www.remotion.dev/docs/renderer/render-media
- LiteLLM pricing calculator: https://docs.litellm.ai/docs/proxy/pricing_calculator
- LiteLLM cost tracking: https://docs.litellm.ai/docs/proxy/cost_tracking

## 12. Explicit unresolved questions for implementation validation (not blockers to plan)
- Which official publisher accounts and application permissions can be provisioned for funded, owned end-to-end tests?
- Which managed cloud coding provider bills by actual tokens and which by session/package? The rate adapters must match contract terms.
- Is TikTok publishing to be licensed/enabled now or treated as export-only until API approval?
- Which repository remains the live canonical source after this zip? Changes must land in the correct branch, not in the audit copy.
- Which real GPU/CPU/storage infrastructure and region will host production? Needed to replace placeholder render/egress costs with measured rates.

No source or test run in this review establishes a guaranteed exact cost. The system must disclose estimated ranges, actuals, and unavailable pricing instead of promising precision it cannot deliver.
