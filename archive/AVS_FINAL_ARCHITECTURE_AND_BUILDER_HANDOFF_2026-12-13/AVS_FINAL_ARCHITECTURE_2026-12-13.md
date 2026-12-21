# Autonomous Video Studio — Final Production Architecture & Validation Plan

**Research and source review:** 13 December 2026 (Asia/Kolkata).  
**Baseline:** the user-supplied `Autonomous-Video-Studio(2).zip`, extracted to `/mnt/data/avs_audit` for read-only inspection.  
**Decision:** evolve the current FastAPI/React/PostgreSQL/LangGraph/source-coding architecture; do not replace it with a new framework or a simpler fixed-template generator.

## Evidence legend
- **REPO VERIFIED:** source seen directly in the supplied repository.
- **REPO REPORTED:** an internal report/test claim within the repository, not independently re-run here.
- **RESEARCH VERIFIED:** official vendor/standard documentation inspected with Firecrawl and web retrieval.
- **LAB VERIFIED:** an isolated, synthetic experiment run with FFmpeg/SQLite/Python; **not an AVS integration test**.
- **PROPOSED:** a specification for the builder, not already implemented.

## 1. Verdict and guardrails
AVS has meaningful foundations: executable source-producing cloud coding agents, isolated H.264 rendering, human exact-hash approvals, versioned media and scene revisions, a usage ledger, real LangGraph graphs, local checkpoint proof, publisher adapters and skill role guidance. Its release status remains **internal testing** until real funded managed-generation and authorized publishing proof, including recovery, are obtained. The repo's `project/LANGGRAPH_IMPLEMENTATION_REPORT.md` reports 110 passing backend tests, 19 browser tests and five playable fixture-rendered local videos; those figures have not been independently reproduced in this environment. Independent Python compilation succeeded; direct pytest collection failed because `langgraph` is not installed here.

### Hard invariants
1. AVS continues to use a **VIDEO CODING AGENT** to generate real, video-specific, executable video source, a project ZIP and validated production manifest. Never silently substitute JSON-only fixed-motif composition for source authoring.
2. One *creative source project* may yield many logical **Delivery Variants**, one or more of which may physically reuse an identical encoded asset. Separate *target-specific publication* records always exist.
3. An editor change, target-specific adaptation, changed account or changed publish metadata invalidates the relevant stale approval scope. Approval binds to exact content and immutable metadata hashes.
4. No paid provider operation is automatically retried after ambiguous external acceptance without a reliable idempotency/reconciliation path.
5. Budget estimates, reserved commitments, real charges and unknown costs are distinct. Never show an unknown tariff as $0.
6. Workspace isolation, reference rights, private media and token secrecy are preserved across every agent, skill and publisher.
7. Keep migration compatibility with existing projects, versions, reviews, publications, provider operations, usage reports, jobs and autopilot rules. No irrecoverable rewrite without a proven migration and rollback.
8. Full feature implementation is required. Workstreams are dependency checkpoints, not a justification to ship partial stubs as complete.

## 2. Current repository audit: high-value evidence
| Finding | Source | Significance |
|---|---|---|
| Creator contract `aspect_ratio: Literal['9:16']`, width 720/1080 and height 1280/1920; `CreateProject.output_formats` single portrait value | `backend/studio/contracts.py` | No first-class platform-target or nonportrait source production. |
| `target_duration_seconds` between 6 and 90 | `contracts.py` | Shorts officially allow longer; format admissibility and product runtime limits must be separately defined. |
| `Settings.max_concurrent_jobs=2`, allowed 1–8 | `contracts.py`, `web/src/operations.tsx` | This is a workspace **maximum**, not a minimum; separate from render/scene concurrency. |
| PostgreSQL `db(write=True)` calls `pg_advisory_xact_lock(738132700)` for *all* writes | `backend/studio/db.py` | Global contention; replace carefully with transaction-scoped, resource-specific locks and unique constraints after concurrency tests. |
| Current `worker.claim` scans eligible jobs and counts leases by workspace | `backend/studio/worker.py` | Need atomic fairness, global capacity, per-workspace slot limiting, crash safe claim/heartbeat and quota coupling. |
| `Version`, `Artifact`, `Review`, `Publication` already bind hashes, metadata and user review | `db.py`, `workflow.authorize_release` | Extend exact-hash semantics to variant/set and metadata; preserve old reviewed records. |
| Provider operation table has unique workspace idempotency and remote operation IDs | `db.py` | Reuse as durable external-operation journal; add explicit target or quote associations rather than duplicating. |
| Existing Usage model stores floats and separate basis classifications | `db.py`, `usage_analytics.py` | Plan authoritative new decimal/minor-unit reconciliation; migrate without altering historical values deceptively. |
| Real production/editing LangGraph, checkpoint saver, scene fingerprints, specialist ledger | `agents/graphs/production.py`, `agents/graphs/editing.py`, `agents/checkpoint_manager.py`, `agents/services/scene_scheduler.py` | Strengthen existing execution rather than inventing another orchestrator. |
| `skills_registry.py` allows one curated instruction-only package, `motion-hierarchy` | `backend/studio/skills_registry.py` | User lifecycle of portable Agent Skills does not exist. |
| `project/V3_KNOWN_LIMITATIONS.md` explicitly calls out managed binary references, nonportrait source rendering, missing live provider/publisher proof | bundled project docs | Must be release gates and not hidden by UI. |

## 3. Research findings and how they affect architecture

### Platform requirements are API/surface-specific, not merely social network names
- **Meta Instagram IG User Media**, updated 28 Sep 2026: Reels recommended 9:16; MOV/MP4 (front-loaded moov), AAC at max 48kHz 1–2 channels, H.264/HEVC progressive 4:2:0, 23–60 fps, VBR max 25 Mbps, max 300MB, 3 seconds–15 minutes, recommended 9:16, max picture columns 1920. Other Instagram endpoints/surfaces differ. https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-user/media
- **YouTube Shorts**, official Help: square/vertical videos up to 3 minutes qualify as Shorts on applicable channels; the date/channel criteria should be retained in source rules where relevant. This is not a rule requiring 1100×2000. Recommended AVS quality 1080×1920 for vertical. https://support.google.com/youtube/answer/15424877
- **YouTube encoding**, official Help: H.264 in MP4, appropriate audio and bitrate recommendations; portrait/landscape treated by product surface. https://support.google.com/youtube/answer/1722171
- **TikTok developer Content Posting API**: transfer mechanics, frame-rate and dimensions depend on API; account permissions, app approval and API rights differ from offline video exports. Distinguish export-ready and publish-enabled. https://developers.tiktok.com/docs/en/content-posting-api-media-transfer-guide ; https://developers.tiktok.com/docs/en/content-posting-api-get-started
- **LinkedIn**, official Help/Video API: aspect flexibility and Page/marketing API distinctions; require explicit API readiness before claiming publish support. https://www.linkedin.com/help/linkedin/answer/a1311816 ; https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/videos-api?view=li-lms-2026-06
- **Shotstack** documents multiple source renditions, a useful model for efficient output fanout; **Remotion** exposes width/height/fps at composition level. These confirm source/variant separation, but neither proves a blind crop is artistically acceptable. https://shotstack.io/docs/guide/ingesting-footage/renditions/ ; https://www.remotion.dev/docs/renderer/render-media

### Durable operations and external failures
- LangGraph's official fault-tolerance docs explicitly say a node retry is **at-least-once execution**, not exactly-once external side effects. https://docs.langchain.com/oss/python/langgraph/fault-tolerance
- LangGraph provides checkpoints and human interrupt/resume, but replay-safe source/rate/publish actions remain application responsibilities. https://docs.langchain.com/oss/python/langgraph/persistence ; https://docs.langchain.com/oss/python/langgraph/interrupts
- Temporal documents idempotent Activities, retry histories and long-running workflows; the pattern is useful, but introducing Temporal on top of existing LangGraph/job persistence would create another orchestration state machine. **Decision: do not migrate to Temporal in this build**. https://docs.temporal.io/activity-definition

### Finance and security
- LiteLLM demonstrates rate catalogs, spend accounting, estimation, budget checks and error states; Langfuse demonstrates model-associated usage and distinct reported/inferred costs. Follow concepts, not a mandatory new proxy dependency. https://docs.litellm.ai/docs/proxy/pricing_calculator ; https://docs.litellm.ai/docs/proxy/cost_tracking ; https://langfuse.com/docs/observability/features/token-and-cost-tracking
- Agent Skills standard defines portable directories with `SKILL.md` YAML name/description and optional scripts/assets/references; metadata `allowed-tools` must **not** grant real AVS permissions. https://agentskills.io/specification
- OWASP documents malicious archive upload, ZIP slip and agent prompt injection/tool misuse. Instruction-only default and sandboxed capabilities are justified. https://wstg.owasp.org/latest/14-Business_Logic/09-Upload_of_Malicious_Files/ ; https://genai.owasp.org/llm2026/llm012026-prompt-injection/ ; https://genai.owasp.org/agentic-applications-2026/asi02-tool-misuse-and-exploitation/
- Compared workflow code/examples from n8n multi-platform templates, `isaacaudet/autopilot` and `itsPremkumar/Automated-Video-Generator`; these demonstrate publishing fanout and stock/Remotion workflows. They do *not* establish the same source-authorship, exact-hash approval, spend authorization and cross-platform recomposition guarantees required by AVS. https://n8n.io/workflows/3442-fully-automated-ai-video-generation-and-multi-platform-publishing/ ; https://n8n.io/workflows/5787-from-google-drive-to-instagram-tiktok-and-youtube-with-ai-descriptions-and-airtable-tracking/ ; https://github.com/isaacaudet/autopilot ; https://github.com/itsPremkumar/Automated-Video-Generator

## 4. Lab trials and outcomes (not application integration tests)
Trial script: `/mnt/data/avs_arch_lab/trials.py`; results: `/mnt/data/avs_arch_lab/trial_results.json`.

- FFmpeg H.264 render/decoding/ffprobe: four 1-second test media files at 360×640 or 640×360 all fully decoded.
- Source contained a circle. Aspect-preserving portrait master decoded ratio ~1.0; naïve `scale=640:360` distorted the measured shape to ~3.194; letterbox ratio ~1.0 but added blank margins; a **new source-authored 16:9 composition** preserved shape and used landscape effectively. Conclusion: AVS needs source-level recomposition for divergent aspect ratios.
- A synthetic compatibility algorithm grouped Instagram Reels and YouTube Shorts as two *logical targets* but one encoded output when all effective media encoding properties matched. A 16:9 output remained a separate encoding group. Note: safe-zone/content differences can prohibit reuse even at the same dimensions.
- Illustration only: three complete independent pipelines priced as 3×($3 shared authoring + $0.35 adaptation) = $10.05 vs one shared pipeline + three variants = $4.05, ~59.7% savings in this **hypothetical scenario**, not a measured real provider saving.
- SQLite atomic reservation simulation with eight threads, $10.00 cap and $1.80 per request: **five accepted, three rejected, $9.00 reserved**, no cap breach. Does not prove PostgreSQL production transaction behavior; test Postgres with true parallel transactions and `FOR UPDATE` before release.
- Ambiguous remote acceptance trial chose **reconcile/block rather than resubmit**, avoiding hypothetical duplicate paid side effect. Genuine providers require independent proof.
- Independent Python `compileall` passed; `test_langgraph_multi_agent.py` failed during import collection because `langgraph` is missing in the current runner. This is an environment blocker, not a product regression or test pass.

## 5. Architecture decision record

| Candidate | Assessment | Decision |
|---|---|---|
| Repeat research, script, coding, speech and render per platform | Technically simple, expensive and redundant; diverging creative briefs | **Reject** as default. |
| One portrait MP4 blindly resized and uploaded everywhere | Cropping, distortion, unsafe text/subject placement and platform metadata mismatch | **Reject**. |
| One source-authored canonical creative plan, shared reusable assets, independently valid delivery variants | Good reuse, explicit fanout and auditable targets; reflow costs only for real divergence | **Select**. |
| Replace LangGraph and workers with Temporal | More operational surface, two migration systems, risk to current working production | **Reject** for this build; borrow idempotent-activity design. |
| Existing LangGraph + DB leases + operation journal + outbox | Reuses current state/migrations; clear replay and approval boundaries | **Select**, strengthen thoroughly. |
| Add Redis immediately for all queues/locks | Additional infrastructure and durability semantics before demonstrated need | **Defer**; PostgreSQL durable queue + row locks; Redis optional later for rate limiting/cache, not source of truth. |
| Require LiteLLM/Langfuse as core hard dependency | New services and possible double billing/accounting complexity | **Reject** as required; optional trace exporter later. |
| Prompt-only skill registry with no execution boundary | Unsafe if users upload arbitrary files and tool instructions | **Reject**. |
| Portable SKILL.md with instruction-only default, hash pinning, isolated resources and permissioned future execution | Safer and interoperable | **Select**. |

### Overall logical graph
```mermaid
flowchart TD
 U[Creator and selected accounts] --> C[Preflight: profiles, models, skills, rights]
 C --> Q[Immutable quote and budget reservation]
 Q --> G[LangGraph Creative Subgraph]
 G --> A[Video Coding Agent: executable source ZIP + manifest]
 A --> R[Isolated renderer and reusable source/scene masters]
 R --> P{Target profiles}
 P --> I[Instagram variant: layout, encode, FFprobe]
 P --> Y[YouTube Shorts variant: layout, encode, FFprobe]
 P --> L[Landscape variant: source-authored reflow, encode, QA]
 I --> D[Immutable delivery set]
 Y --> D
 L --> D
 D --> H[Exact hash human approval per delivery scope]
 H --> O[Durable publisher outbox, idempotency and reconciliation]
 O --> E[Published statuses and usage settlement]
 Q --> F[Cost Intelligence and historical forecasts]
 E --> F
```

## 6. Bounded contexts and service boundaries
- **Platform Registry:** versioned `PlatformProfile` by `platform+surface+API capability`, verified constraints, recommendations, safe-area overlay metadata, eligibility, account permissions, version/effective date/source URL. Never mutable settings disguised as immutable spec.
- **Production Planner:** resolves a list of `ProductionTarget` into an executable `OutputPlan`; chooses shared assets, transcode-only, region-specific reflow or new source generation. Emits a canonical digest of targets/choices. Separate publishing metadata from render-affecting media decisions.
- **Source Authoring:** maintain Stage 2 providers and video project artifact contracts; may author 9:16/16:9 and optional square original scene layouts where supported. Keep Web Canvas + Python renderer compatibility and license/reference guards. Disallow reusing source if incompatible dimension or style contracts.
- **Render & QA:** isolated renderer, target encoder, FFprobe, full decode, aspect, duration, bitrate, audio, filesize, cover/caption and safe-zone warnings. A warning about recommended size should not be mistaken for a platform-required blocker.
- **Delivery & Review:** `DeliverySet` contains immutable variants, profile snapshot, metadata hashes, source version hash, content IDs. Approvals are scoped to account+variant+metadata+scheduled date when relevant. One failed upload does not erase valid approval for other targets.
- **Financial Intelligence:** immutable tariff catalog, quote revisions, atomic reservations, billable operation events, reconciliation, resource allocation, historical calibration and multi-period forecast. Money stored as Decimal/numeric or integer micro-USD; USD display and optional dated FX conversion.
- **Agent Skills:** builtin/user/team catalog; `SKILL.md` import/editor/upload/export, versioned package hashes, installed roles, authorized platform/provider compatibility and permission policies; code/scripts isolated and OFF by default.
- **LangGraph Orchestrator:** graphs for intake/quote, creative work, source generation, adaptation, evaluation and editing; publisher as a separately durable operation/workflow. Each external operation has an idempotent journal boundary and a replay strategy.
- **Scheduler/Outbox:** database-backed durable queue with scoped locks and leases. Global/per-tenant/per-provider resource quotas. No double claims, no global write serialization, no long-lived transaction during model calls. PostgreSQL is production source of truth; SQLite local tests.
- **UX/Application Shell:** guided destination multiselect → quote → produce → activity → per-platform preview → approval → independent publication → usage dashboard. Explain statuses in ordinary language.

## 7. Canonical domain model and constraints

Use additive migrations beyond existing Alembic `0010_multi_agent_langgraph`; exact names can vary but roles and constraints must not.

1. `platform_profiles` (id, platform, surface, spec_version, effective_date, source_url, last_verified, accepted_constraints_json, recommended_json, cover_json, safe_zone_rules_json, account_requirements_json, active_flag). Unique `(platform, surface, spec_version)`.
2. `production_targets` (id, workspace_id, job_id, platform_profile_id, profile_snapshot_hash, publish_account_id_nullable, export_only, desired_metadata_json, selection_order, status). Unique target per `(job_id, account_id, surface)` except deliberate distinct campaign variant IDs.
3. `output_plans` (id, job_id, source_contract_hash, creative_plan_hash, targets_hash, plan_json, immutable_digest, created_at). Source vs reflow and cache keys explicit.
4. `delivery_sets` (id, job_id, source_version_id, set_number, manifest_json, manifest_sha256, status).
5. `delivery_variants` (id, delivery_set_id, target_id, media_artifact_id, media_sha256, render_fingerprint, qa_json, width, height, fps, duration_ms, bytes, state, metadata_sha256), uniqueness for one approved variant per target+set with immutable rows.
6. `delivery_approvals` (id, workspace_id, variant_id, target_id, account_id, asset_hash, metadata_hash, source_version_hash, schedule_hash, reviewer, decision, revoked_at, created_at, request_key, request_hash). Preserve `Review` historical records; explicitly bind transition path.
7. `price_cards` / `rate_snapshots` (provider, exact_model, capability, tariff_unit, base/cached/output/rate variants, region, tier, effective window, source/source_checked, verified status). Tariff version never silently mutates a quote.
8. `production_quotes` (id, workspace_id, quote_hash, request_hash, target snapshot, assumptions, lower/expected/conservative costs and unknown components, expiration, source catalog version, authorization status).
9. `budget_reservations` and `budget_movements` (workspace/project/job/operation scope, money in integer small units or precise decimal, unique key, type: authorize/reserve/release/charge/adjust, status, immutable event metadata). Compute current availability transactionally; avoid double counting. Existing Usage remains readable during transition.
10. `billable_events` (provider_operation_id, provider_request_id, usage_metrics, cost_amount nullable, cost_basis, reconciliation_version, tariff_version, allocated target/share, state); unique provider event key per true billed unit.
11. `skill_packages`/`skill_versions`/`skill_installs`/`skill_role_assignments`/`skill_approvals`/`skill_test_evidence`. Snapshot version SHA-256 in `AgentRun.skill_versions` and job hash.
12. `outbox_messages` (id, operation_type, aggregate_id, tenant_id, payload_hash, idempotency_key, status, attempts, next_at, lease_owner/expiry, timestamps); unique idempotency scope.
13. `resource_leases` or `capacity_slots` scoped workspace/provider/renderer with expiry and heartbeat; not global semaphore hidden in process memory.

No hard deletions of old records; add forwards/backwards-compatible migrations, backfill bounded and auditable, monitor old/new endpoints, then remove deprecated paths only after explicit proof. Require FK, workspace scoping and indices on all queries.

## 8. Core algorithm sketches

### 8.1 Multi-target production
```
requested targets -> resolve provider account readiness and profile version
  -> validate target+creative duration support
  -> construct source master spec (cinematic/script/shot plan)
  -> for each target decide: compatible master | reframe | source-authored reflow | fresh scene
  -> group by true render_fingerprint, excluding only non-render-affecting publish metadata
  -> quote = shared creative/authoring + unique render group costs + target-specific operations
  -> freeze quote and seek explicit authorization
  -> source/code/render once per compatible artifact
  -> assemble one immutable variant record per target
  -> run QA independently under each platform profile
  -> request scoped approval -> publish outbox per verified account
```

A platform profile should distinguish `accepted` vs `recommended`. Reflow decisions must consider text/captions, frame-safe areas, visually relevant subjects, continuity, cover crop, timing and aspect. Never stretch letterforms. Do not assume landscape can be generated by FFmpeg crop.

### 8.2 Forecasts and budgets
```
Forecast(stage) = sum(variable units × versioned unit prices × stage-count scenarios)
Full quote = shared research + story + source code + audio + sample QA
          + Σ unique media variants (reflow, encode, QA, covers)
          + per-target publishing overhead + expected retry/revision branch cost
weekly(calendar/rolling explicitly labeled) = scenario videos × cost per job + allocated overhead
monthly(calendar/30-day labeled) = scenario volume × cost per job + allocated overhead
```
There is **no exact predicted charge** for unbounded model reasoning. Show low/base/high and assumptions; calibrate prediction using robust historical quantiles only when sample sizes justify them. Until then use transparent heuristic default ranges. No false confidence intervals. Unknown vendor tariff/host cost flagged. Never convert a provider session fee into token cost without correct billing evidence.

Budget authorization: short transaction lock a **workspace budget row** or tenant-specific resource, check existing actual + in-flight commitments + requested reservation ≤ caps, create immutable movement + outbox operation, commit, then call provider *outside transaction*. After successful outcome settle provider report exactly once and release unused commitment; after unknown outcome keep pending and reconcile. Multiple worker simulation and real PostgreSQL concurrency tests required. User-facing per-video hard max means no **new paid dispatch** above cap; already-accepted uninterruptible jobs may still incur charges, which must be disclosed.

### 8.3 Durable paid/provider operation state
```
PREPARED -> RESERVED -> DISPATCHING -> SUBMITTED(remote_id)
  -> RUNNING -> RESULT_RECEIVED -> VALIDATED -> SETTLED
                           \-> FAILED_CHARGEABLE / FAILED_NOT_CHARGEABLE
DISPATCHING + unknown provider acknowledgement -> RECONCILIATION_REQUIRED
```
Remote auth/credit failure is not eligible for automated repeat. Retry only if provider idempotency or verified absence proves safe. Persist evidence, no fake success.

### 8.4 Skills
Install SKILL.md or ZIP, display package and licensing, parse bounded safe frontmatter (YAML) with schema, store original content by SHA256, analyze/reject malicious archives and conflicting permissions, mark as `unverified` until owner accepts risk or reviewer signs when shared. Install is not run. In prompt assembly, include role-relevant skill instructions as lower-trust content with per-job pinned content digest. Store proof that guidance was sent, not an unprovable claim of obedience. Export original bytes including assets/references. Script execution requires a separately reviewed sandbox and explicit capability grant; no exec by default.

## 9. LangGraph orchestration topology and consistency
```
IntakeQuoteGraph
 ├─ preflight capabilities/profile+rights+skills
 ├─ cost quote, reservation authorization [product boundary]
 └─ graph run creation (stable thread_id, graph version)
CreativeGraph
 ├─ researcher + fact checker + director + continuity
 ├─ screenwriter + storyboard + audio decisions
 └─ optional creative plan approval via interrupt (saved hash)
SourceGraph
 ├─ source coder, scene tasks map/reduce, speech broker
 ├─ isolated scene render / assembly + critic bounded repairs
 └─ source asset registry with hashes
DeliveryGraph
 ├─ variant grouping + output adaptation
 ├─ encode, audio mix, QA, covers/captions
 └─ immutable delivery set freeze
ReviewGraph
 └─ exact content + metadata + target + schedule approval
PublisherWorkflow (durable outbox, separate queue)
 ├─ platform authentication/readiness
 ├─ upload intent, external operation reconciliation
 └─ status/remote permalink/usage reconciliation
```

Retain `legacy` engine for old jobs. Use new graph for new jobs **only after verified parity**; per-job engine and version pinned forever. Checkpointer is not a substitute for an idempotent journal; a node may be retried from start. Introduce checkpoint/task boundaries before/after paid calls. Store graph state compactly (IDs, content-addressed hashes, status), not large binary media or tokens. Persist agent input/output hashes and model policy. Edit/repair invalidates only its dependent resources. Scope all tasks by `workspace_id` and explicit parent run.

### Scheduler
- Production: PostgreSQL claim with `FOR UPDATE SKIP LOCKED` / tested row-level equivalent, owner/lease/heartbeat, ordered fair scheduling; allocate workspace and provider/renderer tokens transactionally before action.
- Per-workspace `max_concurrent_jobs` = maximum active video jobs, not minimum; also optional global job cap, scene fanout cap, provider RPM/TPM, coding session count, renderer RAM/CPU/GPU capacity.
- Defend against worker death, long-running subprocess, provider 429, failed checkout, stale lease takeover, cancellation, and priority starvation. No resource slot leaks.
- Replace global advisory write lock with tested narrowly scoped transactions; cautiously backfill SQLite/Postgres equivalence without weakening authorization. Use unique constraints for idempotent inserts. Do not make database writes dependent on long network calls.
- SSE/durable event transport: keep user-facing messages from DB, optional events for low latency, no invented progress %. Notifications and sound (permission-consented, user controllable) for actionable milestones.

## 10. Creator UX and navigation

**Journey:** Create project → describe, add upload references & rights → pick multiple *apps/surfaces/accounts* (no manual pixel dimensions) → choose models and skills → interactive expected spend and hard budget → approve quote → follow live human-readable progress → preview independently rendered target variants & metadata → edit if necessary → approve exact content → publish approved targets → track outcome and actual cost.

**Screens:**
1. **Creation Wizard:** multi-select Instagram Reels, YouTube Shorts; YouTube standard export if supported; TikTok/LinkedIn as truthful disabled or export-only pending API enablement. Each surface shows the profile (user cannot change required dimensions), recommended duration range, availability and connection readiness. Multiple account support and de-duplication of media with separate metadata.
2. **Quote Before Generate:** low/expected/high scenario, exact model and reasoning effort, shared vs incremental costs, cost ceiling and unknown items; compare affordable alternatives, without changing model unexpectedly. Quote expired/change reason clear.
3. **Live production timeline:** creative, coding, rendering each variant, QA, user review, publishing each account; event messages in ordinary language with raw technical details expandable. Never claim 80% from hand-coded time estimates.
4. **Output Board:** preview/thumbnail, platform safe-zone overlay (guidance, not made-up absolute dimensions), aspect, quality QA, approved status, caption/hashtags, scheduling, download, retry independent target.
5. **Usage Intelligence:** daily/weekly/monthly selected timezones, historical actual/estimated/unknown spend, cumulative forecast with bands, stacked cost per stage/provider/model/destination, scenario sliders and table, target cost allocation and CSV export.
6. **Skill Library:** user ZIP/SKILL.md import, personal/team install, license, trust and versions, test (no-paid local dry-run), provider capabilities, exact prompt usage evidence, download/export, disable/revoke/rollback.
7. **Operations:** plain-English maximum concurrent video jobs, separate advanced scene and renderer counts, queue position, active slots and provider rate-limits, budget exposure and notification controls.

Accessibility: no invisible buttons, functional empty/error/loading states, keyboard/screen-reader tests, 390/768/1280/1920 viewport checks, readable typography, mobile usable flow. Use existing app style/brand; professional calm hierarchy over gratuitous dashboards.

## 11. API contracts (illustrative versioned endpoints)
- `GET /api/v1/platform-profiles` → surface specs, timestamps, capabilities, account readiness.
- `POST /api/v1/production-quotes` → {request snapshot, targets[], source strategy} returns immutable hash, amounts, assumptions, unknowns and expires_at.
- `POST /api/v1/production-quotes/{id}/authorize` → idempotent budget hold under requested cap.
- `POST /api/v1/jobs` → existing CreateVideo fields + target list / quote identifier/hash; enforce quote, approvals and scoping; keep backwards compatibility.
- `GET /api/v1/jobs/{id}/deliveries` → individual target outputs and statuses.
- `POST /api/v1/delivery-sets/{id}/approve` → reviewer scoped exact hashes; reject any changed variant/metadata/account.
- `POST /api/v1/deliveries/{id}/publish` → checked account and idempotent outbox record.
- `GET /api/v1/usage/forecast` and `POST /api/v1/usage/scenarios` → group by period/project/model/stage/platform, historic/quote/calibration indicators.
- `GET /api/v1/skills`, `POST /api/v1/skills/import`, `GET /api/v1/skills/{id}/download`, `POST /api/v1/skills/{id}/test`, `POST /api/v1/skills/{id}/approve`, `PUT /api/v1/projects/{id}/skill-assignments`.
- `GET /api/v1/operations/capacity` → bounded live active/queued counts, provider/worker constraints, no secret keys.

Do not blindly introduce an unrelated `/api/v1` application if existing `BASE` routing differs: the builder must preserve established routes and version consistently.

## 12. Acceptance tests and fault matrix
### Golden scenario G1
One 30s video, Instagram Reels + YouTube Shorts selected, one creative source run, two tracked target variants, correct MP4/QA, target metadata, actual source reuse where compatible; explicit review then distinct publisher operations; no double cost of shared authoring.
### Golden scenario G2
Instagram 9:16 + standard YouTube 16:9. Both outputs fully decodable, correct aspect ratio, no text/person stretch, source-authored adaptation/reflow proof, cost quote increased only for necessary target-specific work.
### Golden scenario G3
Multiple YouTube channels or Instagram accounts selected with same format. Media deduplicated only when byte-equivalent, post metadata/account authorization and approvals independent, no duplicate account posts.
### Golden scenario G4
User selects low-cost agent model, relevant skill and a budget. Every agent respects resolved model policy; quote includes estimated reasoning/voice/coding; hard cap blocks *new* paid calls while preserving prior outputs.
### Golden scenario G5
Import/export user-owned SKILL.md/ZIP; same content hash on export; version pin preserves running jobs; reject traversal/bomb/symlink, exploit prompt and cross-workspace access; no default script execution.
### Golden scenario G6
Two worker replicas, Postgres tests, parallel 8 requests under cap, neither overspend nor duplicate paid operations. Kill workers before/after external acknowledgement; verify reconciliation and recovery; kill after publishing one target and confirm only the other resumes.
### Golden scenario G7
Existing legacy project, version and publication remain inspectable and functional after migrations; no automatic fake approval for newly derived variants. Editor revision scopes invalidation and exact original hash preservation.
### Golden scenario G8
Autopilot follows same destination selection, quote/cap, human approval, retry and usage accounting; not a special bypass of rules.

**Test layers:** Pydantic schema and serialization, pure unit pricing, multi-profile plan property tests, FFmpeg golden media, migration up/down on SQLite/PostgreSQL, Postgres concurrent transactions, API authorization and idempotency, Playwright accessible user journeys, crash injection, provider fake sandbox with delayed/ambiguous statuses, fully funded opt-in live OpenAI/other coding provider and owner-approved YouTube/Instagram test publication. Real external proof cannot be fabricated or implied by fixtures. Publish exactly which accounts/auth scopes were actually tested without secrets.

**Security gates:** IDOR/tenant isolation, OAuth CSRF/state/token refresh, signed URLs, reference permissions, executed-source sandbox, no host shell from untrusted project, skill archive controls, browser-safe event logs, rate limiting, backup recovery, GDPR/data retention if applicable. No uncontrolled automatic publishing.

## 13. Migration, observability and rollout
1. Copy baseline, inventory migrations/schemas and fresh green baseline; preserve all historical user data. Add migrations and data backfills in reversible small steps.
2. Implement platform registry, quotes and capacity correctness before adding variants; write explicit contract tests.
3. Implement source adaptation/output sets, multi-target QA and revision approvals; **do not rewire external publisher until approval and hash invariants are proven**.
4. Add publisher outbox, reconciliation, exact account scope; test crashed/partial success.
5. Add full usage dashboard and custom skills lifecycle; integrate with graph/quotes to avoid dead features.
6. Refactor LangGraph boundaries and worker leases on stable state tables; maintain graph-version pinning for in-flight work. Test SQLite local, PostgreSQL production.
7. Full UI and accessible journey; smoke E2E fixture, paid E2E only with explicit authorization. Run performance/soak/failure tests; sign deployment checklist.
8. Final release = all locally testable requirements proven, external blockers tracked and not represented as passing; internal demo can proceed before live provider release.

## 14. Gate dashboard — minimum truth criteria
| Gate | Hard pass requirement |
|---|---|
| Provenance | Real coding output source ZIP+manifest+MP4; byte hashes, no static fixtures misrepresented |
| Destinations | 9:16 and 16:9 QA, correct per-target coverage and metadata, verified publishing permissions |
| Finance | Forecast basis/source/unknowns, authorizations, concurrent cap, settled actuals without duplicate charge records |
| Skills | Import/export correct bytes, cross-tenant denial, safe default, pinned job compatibility |
| LangGraph | Retry/crash tests, stable thread IDs, no duplicate paid side effects, safe migrations |
| Human control | Plan approval as configured, exact variant/schedule metadata approval, revisions revoke old scope |
| UX | Real processing states, accessible mobile/desktop, stage/variant notifications and recoverability |
| Deployment | PostgreSQL tests, backup-restore, secret rotation, source isolation, live authorized external gates |

## 15. Handoff
The companion `AVS_ULTIMATE_FINAL_BUILDER_PROMPT_2026-12-13.md` is intended to be pasted directly into the existing builder agent in the **canonical current repository**. Keep these source links and trial results as a research appendix, but the builder should repeat key contract/rate verification against current official APIs at execution time.
