# Autonomous Video Studio — LangGraph Multi-Agent Integration Blueprint

**Date:** 13 December 2026  
**Status:** Detailed architecture and migration plan only; no project code has been modified.  
**Evidence baseline:** `Autonomous-Video-Studio.zip` uploaded 12 December 2026, the December 12 delivery report and `AVS_V3_PRODUCT_ARCHITECTURE_PLAN.md`. The local repository may have changed since the archive.  
**Scope:** Integrate specialized creative agents, shared production intelligence, versioned intermediate artifacts, scene-level production, agent-aware editing and transparent operations while retaining the existing platform.

## A. Executive decision

Adopt **LangGraph as the creative orchestration engine**, not as a replacement for the API, durable job records, media workers, timeline compiler or publishers. Use **small custom LangGraph agents/subgraphs** first, with **Deep Agents** for specialists that actually require autonomous planning, files and skills. Continue to invoke existing managed/self-managed VIDEO CODING AGENT sessions through `CodingAgentDriver`, and execute generated source only through the existing isolated render boundary.

Do **not** simultaneously introduce LangGraph, Temporal, Redis, a new renderer, a new editor framework and a full skills marketplace. Each is an independent architectural decision and operational cost. Keep a working legacy pipeline behind a per-job feature flag until quality, reliability and cost are demonstrated.

## B. Repository-grounded current state

| Current source | Confirmed role in uploaded snapshot | Planned integration |
|---|---|---|
| `backend/studio/api.py` / `routes.py` | FastAPI, RBAC, jobs, SSE, review, connections, notification endpoints | Preserve public routes; add additive graph/agent observability and controls |
| `backend/studio/workflow.py` | Transactional job state machine, budget reservation, approvals | Keep as public state authority; graph outputs projected into it |
| `backend/studio/worker.py` | Leased task claiming, research, script, coding generation, rendering, QA, retry, cancellation | Initially call a creative graph at a bounded stage; later route graph-enabled jobs to a graph worker without double claims |
| `backend/studio/research.py` / `story.py` | Topic/source dossier and Stage 1 structured VideoSpec/director brief | Refactor into research, fact check, screenwriting and director-review modules with legacy adapters |
| `backend/studio/providers/coding_driver.py` | Unified managed OpenAI/Claude and self-managed OpenAI coding driver | Keep; add task-scoped adapter supporting full project, single scene and source edit |
| `backend/studio/providers/video_gen.py` / `video_gen_service.py` | Capability-checked direct video generation with durable operation records | Make it an optional scene/clip tool; avoid pretending it is a code renderer |
| `backend/studio/media/sandbox_runner.py` and `manifest.py` | Validate generated source archive, execute isolated source, produce MP4 | Preserve security/source-authorship validation; extend scene-level manifests only after full-video compatibility remains sound |
| `backend/studio/media/tts_broker.py` + speech adapters | Narration, voices, speaker casting and audio stems | Reuse as trusted audio tools; Audio Director produces plans and edit operations, not a new speech platform |
| `backend/studio/timeline.py` + `timeline_routes.py` | Frame-exact canonical hybrid video timeline and compiler | Keep timeline as composition source of truth; graph produces or updates validated timeline revisions |
| `backend/studio/editor_service.py` | Structured edit plans, heuristic/optional LLM routing, guarded revisions | Build a separate editing graph around plan → validate → cost approval → execute → QA → immutable revision |
| `backend/studio/reference_media.py` + `projects.py` | Reference upload/normalized media, visual facts and scoped project selections | Add vision-based reference understanding, reference-to-scene binding and creative continuity |
| `backend/studio/creative_qa.py` | Technical-derived creative warnings; subjective dimensions explicitly left for human review | Add optional multimodal critique and cross-scene comparisons as separately labeled evidence |
| `backend/studio/db.py` | Project/MediaAsset/Job/JobEvent/StageArtifact/Version/Artifact/TimelineRevision/EditSession/Usage/Review | Add versioned intermediate creative artifacts, graph execution, agent runs, dependency records |
| `web/src/production.tsx`, `review.tsx`, `editor.tsx`, `app.tsx` | Create flow, activity, human review, timeline editor and notifications | Integrate Director-led planning, stage cards, agent panel, scene actions, budgets, approvals |
| `contracts/*.schema.json` | Strict VideoSpec, edit plans, timeline and source manifests | Add versioned AgentTask, CreativeBible, EvidenceLedger, ShotPlan, SceneProduction and GraphEvent contracts |
| `compose.yaml` | PostgreSQL, API, worker, publisher, web and shared media volume; no dedicated graph service | Pilot in current worker deployment; optionally isolate graph worker when throughput or resilience demands it |

**Important known limits:** Stage 1 is substantially combined in `story.prepare()`. `CreateVideo` has `stage1` and `stage2` model settings, not per-specialist settings. `CodingAgentDriver` currently works at video-job/session granularity. `creative_qa.py` does not perform real multimodal subjective analysis. `reference_media.py` bounds uploads (8 MiB; up to 30 seconds for audio/video in snapshot). `providers/production.py` has an empty `skills` configuration for Claude. The file-backed project source bundle is a job-level artifact, not proof of independently editable per-scene source. Existing event/read-state/SSE and canonical timeline should be reused, not duplicated.

## C. Target component architecture

```mermaid
flowchart TB
    UI[Existing React creator/editor/control room] --> API[Existing FastAPI API and permissions]
    API --> JOB[(PostgreSQL Jobs/Projects/Review/Usage)]
    API --> RUN[Graph run coordinator]
    RUN --> G[LangGraph Creative Production Graph]
    G --> DIR[Creative Director / router]
    DIR --> RES[Research + Fact verification]
    DIR --> REF[Reference + Continuity]
    RES --> SCR[Screenwriter]
    REF --> SB[Storyboard / Shot Planner]
    SCR --> SB
    SB --> CODE[Video Coding specialist]
    SB --> AUD[Audio Direction]
    CODE --> DRV[Existing CodingAgentDriver]
    AUD --> TTS[Existing speech broker]
    DRV --> BLOB[(Immutable source/assets)]
    BLOB --> RENDER[Existing isolated renderer]
    TTS --> RENDER
    RENDER --> TIME[Existing canonical timeline/compiler]
    TIME --> QA[Technical QA + Creative Critic]
    QA -->|selective fixes| DIR
    QA --> APP[Existing review and exact-hash approval]
    APP --> PUB[Existing publisher]
    G --> RUNS[(Graph checkpoints and agent-run ledger)]
    G --> EVENTS[Job events / notification projector]
    EVENTS --> UI
```

**Ownership rules**
1. `jobs` + existing `workflow.transition()` remain the authoritative **public production lifecycle**, not LangGraph-internal node names.
2. LangGraph checkpointer tracks **graph execution state**; it is *not* an alternative database of accepted video versions, permissions, balances or approved publications.
3. Versioned `CreativeArtifact` / `SceneTask` records identify **which source/decision actually produced an output**.
4. `TimelineRevision` remains the authoritative **frame-level composition/editing representation**.
5. `Version` and its SHA-256 artifacts remain the authoritative **finished-video outputs**.
6. An outbox/reconciler keeps checkpoint changes, job status projections and notifications convergent even if their storage transactions cannot be committed atomically.

## D. Agent roles, not an agent for every function

| Specialist | Concrete task | Existing integration | Limits |
|---|---|---|---|
| Director / Production Supervisor | Interpret brief, select production mode, allocate budgets, enforce creative intent and review feedback | `story.director_brief`, `workflow`, existing project settings | Cannot bypass permissions, rewrite approved versions or publish |
| Researcher | Source-backed topic research and evidence collection | `research.dossier`, external search tools | Must emit sources, claim IDs and uncertainty |
| Fact Checker | Validate material claims and contested assertions against sources | `story.publication_blockers`, evidence ledger | Cannot label uncited claims verified |
| Screenwriter | Hook, screenplay, narration, language, scene beats and pacing | `story.prepare`, `VIDEO_SPEC.schema.json` | Produces structured script artifacts, not render source |
| Storyboard / Shot Planner | Shot type, timing, camera, scene transitions and visual constraints | VideoSpec scenes + canonical timeline | Must satisfy frame timebase and duration budget |
| Reference & Continuity Specialist | Explain user-supplied assets, visual identity, motion rules and evolving world state | `reference_media`, interpretation revisions | Authorized media only; explicit inspiration versus reuse |
| Video Coding Specialist | Create or edit executable source with selected skills and renderer | `CodingAgentDriver`, `manifest.py` | Managed sessions not assumed to support arbitrary skill/tool interfaces |
| Audio Director | Voice casting, pronunciation, cue map, SFX/music instructions and timing checks | Speech broker, StageArtifact, audio QA | External synth calls remain trusted services with per-call budgets |
| Film Critic | Inspect video frames/audio and compare to brief, storyboards and refs | `creative_qa.py` + existing technical `qa.py` | Subjective findings marked as model judgment; bounded repair loop |
| Revision Coordinator | Decide smallest affected scene/track and dependencies | `editor_service.py`, `EditPlan`, `TimelineRevision` | No silent re-authoring of approved scenes |

Start with **five actual agent nodes** (Director, Research/Fact Check, Screenwriter, Storyboard/Continuity, Critic) plus existing coding and audio services. Split responsibilities further only when experiments show a measurable benefit. A specialist may be a LangGraph node, subgraph or Deep Agent depending on its real tool/step complexity.

## E. Two graph families

### E1. Production graph

`intake → preflight → [optional discover] → parallel(research, reference analysis) → fact-check → screenplay → storyboard/continuity → creative-plan approval (optional) → production allocation → [per-scene source/video + audio tasks] → compile → technical QA → creative critique → targeted repairs / review → ready_for_review`

Workflow decisions are **deterministic where feasible**: stage requirements, hard approvals, source availability, cost ceilings, aspect ratio, executor capabilities and task completion. LLMs decide creative content within explicit bounds, not workflow safety rules.

**Simple video path:** skip optional specialists when no sources or references are required; use a compact creative development subgraph and a single full-project coding session. **Complex video path:** scene-scoped production, continuity checks, explicit handoffs and selective repair. Maintain user-selected model and cost policies in both.

### E2. Editing graph

`parse instruction → identify requested edit(s) and target scene(s) → route` to deterministic timeline edit / narration regeneration / source-code revision / generative replacement → validate plan → preflight cost / approval if required → execute → targeted technical QA → create immutable timeline revision + video → review.`

Do not replace the existing `EDIT_PLAN.schema.json` or `editor_service.execute_edit_session()` initially. The graph wraps them. Surface actual routing (`heuristic`, `model_planned`, `fallback`) rather than silently presenting heuristic results as AI work.

## F. Core state and artifact contracts

GraphState should be **small and reference-based**, e.g. identifiers for job, production run, project, graph revision, selected models, approved artifact revisions, scene-task IDs, review requirements and budget snapshot. Do **not** put video bytes, large image data, full source archives, secrets or credentials inside checkpoint state.

New versioned schemas (the exact names are proposals):
- `CreativeBible`: project creative intent, audience, approved style, tone, visual and audio constraints, language, rights and restrictions.
- `EvidenceLedger`: claims with source IDs, URLs, evidence excerpts or checksums, publication dates, confidence and verification status.
- `ReferenceSpec`: per-asset role, intended usage, visual/audio characteristics, frame/clip references and allowed reuse.
- `ContinuityBible`: characters, logos, locations, objects, state transitions, invariant appearance and scene-specific exceptions.
- `Screenplay`: hook, arc, scene narration/dialogue, shot intent and timing targets; reference to evidence claims.
- `ShotPlan`: scene IDs, shots, integer-frame start/duration, transitions, asset dependencies, captions and visual requirements.
- `SceneProductionTask`: immutable input hash, code-model/provider settings, source scope, asset dependencies, limits, status and attempt.
- `AgentResult`: agent identity/version, model, effort, skill manifest, tool trace references, outputs, token usage, cost, latency and validation findings.
- `CritiqueReport`: issue IDs, objective findings, model judgments, severity, affected scene IDs, evidence references, suggested minimal corrections.

Preserve and validate existing `VIDEO_SPEC.schema.json`, `TIMELINE.schema.json`, `EDIT_PLAN.schema.json`, and `VIDEO_PROJECT_MANIFEST.schema.json` at the interfaces. Avoid incompatible in-place schema changes; add versioned translators if new fields cannot be represented in old contracts.

## G. Database and persistence migration

**Minimal additive tables:**
1. `production_runs`: ID; job/project/workspace; parent run; graph name/version; engine flag; deterministic thread ID; state; budget snapshot; created/updated timestamps.
2. `agent_runs`: ID; production_run/scene; specialist, prompt/skill versions, model/provider/effort, input artifact hashes, output artifact IDs, status/attempt, token/cost/latency, error and timestamps.
3. `creative_artifacts`: ID; workspace/project/job/run/optional scene; type and schema version; content hash; storage key; parent and dependency hashes; producer agent run; created timestamp. Required because `artifacts` currently attaches to a **finished Version** and many agent outputs precede that version.
4. `scene_tasks`: per-run/scene/stage; deterministic task key; dependency fingerprint; job owner/lease; status; attempts; output artifact; error; retry date.
5. `artifact_dependencies` (or equivalent normalized join table): input artifact → consumer artifact/task with change-sensitive dependency classification; support selective invalidation.

**Reuse**: `Job`, `JobEvent`, `StageArtifact`, `MediaAsset`, `Version`, `Artifact`, `Review`, `TimelineRevision`, `EditSession`, `ProviderOperation`, `Usage`, `Audit`, `Connection`. Avoid introducing a second notification, account or publisher subsystem. Keep migration backfill non-destructive and SQLite/PostgreSQL tests green.

**Graph checkpoints**: Use official PostgreSQL checkpointer in production. Namespace thread IDs by workspace and job/run; enforce tenant isolation at application operations, not merely through guess-resistant IDs. Persist graph schema/version so older executions are resumable or explicitly restartable after deployment.

**Exactly-once warning**: Network calls, model charges and render submissions are at-least-once from the perspective of crash recovery. Use stable operation IDs, idempotency keys and persisted remote operation references; on resumption reconcile remote status before retrying. Never rely solely on a LangGraph checkpoint to prevent duplicate paid requests.

## H. Model choice, costs and capabilities

Keep existing `stage1` and `stage2` selections as backwards-compatible defaults. Add an optional versioned `agent_model_policy` snapshot to production requests / project configuration:
- Agent role → provider, connection, model, reasoning effort, capability requirements and fallback order.
- Per-agent spend limit, retries, token ceiling, timeout; overall job and workspace ceilings remain authoritative.
- Cost estimates distinguish quoted, estimated, actual provider charge, unavailable and reserved, compatible with existing `Usage` accounting.
- Explicit permission before escalating beyond user-selected budget or model policy.
- Capability discovery checks structured outputs, tool use, image understanding, context limits and configured reasoning effort; do not pretend all providers have the same controls.
- Every agent run records the **effective** selected model and reasoning settings, not only the user's preference.

Start with simple defaults: research/writing share existing Stage 1 settings, coding uses existing Stage 2, audio retains voice settings. Enable independent specialist overrides only after capability and cost tracing work. Do not silently select a premium default model.

## I. Reference interpretation and continuity

Preserve rights flags (`inspiration_only`, `authorized_reuse`) and existing normalization/privacy controls. Expand through separate steps:
1. Ingest and hash file, validate mime/size and store normalized original.
2. Create representative image frames / audio sample metadata; bound frame count and inference cost.
3. Multimodal interpretation produces structured `ReferenceSpec` from actual pixels/audio, not just color palettes or operator notes.
4. User may approve/correct interpretation; approved revision is the one fed into production.
5. Director/Storyboard binds specific references to scene IDs and permitted uses.
6. Continuity agent tracks characters/props/environment across scenes and flags violations.
7. Coding agent receives scoped approved source assets or safe derived references through supported provider upload mechanisms; missing provider capabilities must be disclosed.

Do not advertise visually faithful reference usage until a real provider execution proves the video source actually received and used the asset. Consider larger uploads, direct-to-object-storage transfer and proxy media as separate ingestion improvements; current snapshot limits are not suitable for long source footage.

## J. Scene architecture and source generation

**Current reality:** `CodingAgentDriver` takes a job/session and returns a complete source project. The source manifest is job-level. Forcing parallel scene coding immediately would risk continuity, source consistency and compatibility with rendering.

**Transition:**
- **J1**: Keep one coding session per video but supply improved approved Bible/ShotPlan/ReferenceSpec; measure result. This is the first usable multi-agent vertical slice.
- **J2**: Add `ProductionCodingTask` abstraction with `scope = full_project | scene | source_edit` while wrapping existing `CodingAgentDriver`. The wrapper supplies compatible task-specific package and validates provider capability.
- **J3**: Define scene source/output contract: scene ID, frame range/timebase, engine, source tree/hash, assets, pre/post-roll, transparency/audio policy, render entrypoint, repeatability and dependency hashes.
- **J4**: Prove independent scene rendering for supported engines via sandbox; preserve existing full-project fallback for unsplittable source projects.
- **J5**: Schedule independent scene tasks in bounded parallelism. Shared visual components or global scene dependencies require serialization or controlled artifact sharing.
- **J6**: Assemble only validated scene outputs using the **existing canonical hybrid timeline**, then run end-to-end QA.
- **J7**: Targeted editing invalidates the smallest dependency closure. If narration timing or global style changes, invalidate all affected frames/audio and recompile; do not promise unconditional single-scene changes.

A renderer interface may eventually allow Remotion, HyperFrames or other engines, but switching render engines is not a prerequisite for LangGraph. Test licensing and source reproducibility before adding any new engine. Direct video generation remains a different adapter from coding-based production.

## K. Notifications, activity and UI integration

Do not show raw graph state or model messages to non-developers. Translate agent/run/task state into semantic `JobEvent` records. Reuse `/api/v1/videos/{id}/events` SSE and `/api/v1/notifications`, extending fields compatibly with optional `production_run_id`, `agent_run_id`, `scene_id`, `stage`, `display_title`, `summary`, `action_required`, and measured counts.

UI additions should fit current or updated V3 UX, whichever is present in the actual branch:
- **Director panel**: brief interpretation, overall plan, assumptions and approved creative direction.
- **Agent activity**: what each specialist is doing, output and evidence, failures, retry/cancel where authorized; developer detail separate.
- **Storyboard**: scene previews, shot plan, reference assignments, approve/revise action.
- **Timeline/editor**: select scene/clip, describe a change, inspect impact, cost and generated edit plan before execution; compare immutable versions.
- **Model & budget controls**: compact preset with advanced per-agent overrides, effective model and spend visibility.
- **Notification inbox**: persisted important events, clear actions and first-load outstanding blockers; don't confuse SSE delivery with persisted notification state.

Never fabricate ETA, progress percent, completed research, model/tool action or visual quality approval. Completion of a node must be recorded after durable output acceptance, not when the LLM says it is finished.

## L. Safety and release governance

- Validate all graph input/output with Pydantic and versioned schemas.
- Treat retrieved web content, user-uploaded assets and agent-generated source as untrusted.
- Keep secrets in trusted backend connection resolver; never inject YouTube/Instagram tokens into graph state or generated source.
- Enforce workspace scoping, tool permissions, max-token/spend budgets, bounded search and critique iterations.
- Keep source execution isolated with no host credentials, dangerous mounts or unrestricted network; preserve existing ZIP traversal/security checks.
- A coding agent cannot mutate production DB records, rotate keys or publish.
- Human approvals remain bound to **exact final media hash and metadata** and are invalidated after relevant revisions.
- Publisher stays independent from the creative graph; no autonomous agent bypasses the existing review authorization.
- Record agent versions/prompts/skills/model settings and the source asset hashes required for an audit trail.

## M. Migration phases and exit gates

### Phase 0 — Reconcile snapshot with live repository
Compare branch/commit, migrations, frontend source, recent V3 changes, test status and current production flow against the 12 December ZIP. Produce a live `CURRENT_ARCHITECTURE_INVENTORY` and conflict matrix. Capture a clean baseline, backup DB/assets, identify existing migration head, avoid overwriting any newer work.
**Gate:** unchanged current branch builds and existing QA/review/publishing flows are characterized; differences from snapshot explicitly noted.

### Phase 1 — Contracts, model gateway and observability
Add graph package dependencies locked to tested versions, new Pydantic schemas, `AgentRuntime` and `AgentTask` interfaces; per-agent provider snapshot inheriting Stage1/2 defaults; run/event telemetry and cost guards. Set up graph checkpointer in Postgres with migration tests. Introduce additive run and artifact tables. No user-facing behavior changes.
**Gate:** synthetic graph runs persist/resume; no duplicate public events; multi-tenant isolation and budget blocks tested.

### Phase 2 — First real creative subgraph (highest-value pilot)
Replace one oversized `story.prepare()` call on **feature-flagged new jobs only** with Research/FactCheck → Screenwriter → Director/Storyboard validation; output current `VideoSpec` and `director_brief` unchanged. Use existing coding agent for the whole project, existing render, QA and reviews.
**Gate:** real video reaches same exact-hash review lifecycle; current tests pass; A/B quality/cost/latency measured. Disable flag to restore legacy path without data loss.

### Phase 3 — Creative Bible, evidence and references
Store immutable evidence and design decisions, add real multimodal reference interpretation and continuity artifacts. Snapshot approved briefs/references to coding sessions. Preserve all existing reference rights and scoped URLs.
**Gate:** uploaded reference is actually used by an authorized provider, with evidence of delivered input and observed adherence; no cross-workspace leak.

### Phase 4 — Multi-agent director + scene-aware production
Build Director/router and dependency-aware scene task planning, add scene source contracts and scene renderer support one engine at a time. Keep full-project fallback. Introduce bounded scene-level concurrency, per-scene QA and selective rework.
**Gate:** two independent scenes can complete concurrently with valid source provenance; failure/restart does not regenerate completed scenes; final composite plays correctly.

### Phase 5 — Editing and revision intelligence
Add Editing Graph around existing edit plans, timeline and source revision paths; clear strategy, budget, affected-scene preview, optimistic concurrency, compare/restore, selective invalidation, renewed exact-hash approval.
**Gate:** scene-local edit affects only necessary outputs; an intentional full-video/global change correctly propagates; stale editor requests are rejected.

### Phase 6 — Creator-facing agent control room
Integrate current V3 shell/editor (if applied), show specialist activity, storyboard approvals, model overrides, source/asset evidence, semantic events and actionable notifications. Preserve existing routes and accessibility.
**Gate:** Playwright journeys cover create/review/edit/cancel/retry; reconnect shows complete durable history; no visible no-op actions.

### Phase 7 — Production resilience / hardening
Crash-injection tests across graph checkpoints, remote coding submission, video generation billing, scene rendering, review and publishing. Conduct cost-constrained A/B benchmarks across diverse video styles, finalize rollback and operating procedures. Consider Temporal only if existing worker durability is insufficient under real workloads.
**Gate:** no duplicate paid operation on ordinary replay/reconciliation, bounded retries, demonstrable quality improvement, accurate provider cost and no regression to source-authored coding requirements.

## N. Feature flags and migration safety

- `workflow_engine=legacy|langgraph_v1` snapshotted per job; never reclassify an in-flight legacy job.
- `multi_agent_stage1`, `reference_vision`, `scene_parallel`, `creative_critic`, `agent_editor` separated to permit staged rollout.
- New graph-aware workers must not claim the same jobs as legacy workers. Update claim filters or use separate queues with atomic lease semantics.
- Keep old API schema accepted; optional new request fields and additive response fields only.
- Persist graph code/version for each run and retain graph-version-specific resumption/compatibility behavior.
- On rollback, existing completed versions stay valid; unfinished graph runs can be safely stopped, reconciled or moved through a documented compatibility path, not silently dropped.
- Changes to the production manifest and timeline are versioned; no reinterpretation of historical hashes.

## O. Verification matrix

**Contract:** malformed agent outputs rejected; schema migration SQLite and Postgres; old CreateVideo payload unchanged.  
**Workflow:** plan approved/rejected, paused work, cancellation, bounded retries, checkpoint resume and stale versions.  
**Paid side effects:** crash before/after submit; recover remote session and charge correctly; no duplicate operation IDs.  
**Media:** cloud-authored source remains custom and executable; sandbox enforces limits; accurate output provenance; FFprobe and real frame checks.  
**Creative:** human blind A/B vs legacy on brief adherence, story, pacing, visuals, continuity and reference fidelity.  
**Editor:** frame-exact changes, optimistic concurrency, version compare, revert and approval invalidation.  
**Security:** tenant segregation, approval bypass rejection, secret handling, malicious tool output, malicious source archive.  
**Frontend:** accessible stage activity, notifications across reconnect/reload, no fake progress, budgets/model choices shown.  
**Operations:** graph visibility, dead-letter/blocked tasks, alerts, provider health and rollback rehearsal.

For each capability report `PASS`, `FAIL`, `BLOCKED_EXTERNAL` or `NOT_RUN` with actual evidence. Fixture-mode and CEO seeded videos do not prove successful paid remote source authoring or real social publishing.

## P. Decisions deferred pending live repo comparison

1. Exact LangGraph/Deep Agents versions and integration style, after dependency resolution and compatibility tests.
2. Whether current worker handles first LangGraph stage directly or a separate graph-runner service is immediately needed; start with the least invasive reliable option.
3. Whether scene-source output is feasible for `web_canvas` first, then `python_frame`/`remotion`.
4. Whether existing media storage needs object storage at current project scale; preserve current storage until evidence requires migration.
5. Whether Temporal or Redis materially improves dispatch and reliability enough to justify operational cost.
6. Whether HyperFrames supplies useful rendering/editor components beyond what the current canonical timeline already supports.
7. The provider-specific implementation of skills, vision inputs and model thinking controls.
8. Per-agent default configurations and overall budgets, chosen from measured success/cost data rather than guessed tiers.

## Q. Explicit non-goals

Not a rewrite of FastAPI/React. Not a requirement to move away from `VIDEO CODING AGENT`. Not a fixed motif renderer. Not an automatic publisher. Not a promise of expert filmmaking from agent count alone. Not a wholesale frontend redesign duplicated from V3. Not installation of additional infrastructure without measured need. Not a claim that any unverified third-party provider already works live.

## R. Reference documentation

- LangGraph persistence: https://langchain-ai.github.io/langgraph/concepts/persistence/
- LangGraph subgraphs: https://langchain-ai.github.io/langgraph/concepts/subgraphs/
- LangGraph interrupts: https://langchain-ai.github.io/langgraph/concepts/human_in_the_loop/
- LangGraph graph execution/fan-out: https://langchain-ai.github.io/langgraph/concepts/low_level/
- LangGraph functional API/task side effects: https://langchain-ai.github.io/langgraph/how-tos/use-functional-api/
- Temporal integration catalog: https://docs.temporal.io/integrations
- Temporal idempotent activities: https://docs.temporal.io/activity-definition
- Existing AVS specs: `architecture/SYSTEM_ARCHITECTURE.md`, `contracts/VIDEO_SPEC.schema.json`, `contracts/VIDEO_PROJECT_MANIFEST.schema.json`, `contracts/TIMELINE.schema.json`, `contracts/EDIT_PLAN.schema.json`, `quality/DYNAMIC_VIDEO_E2E_PROOF.md`.

**Final recommendation:** First prove an improved Stage 1 creative subgraph feeding the **unchanged Stage 2 and Stage 3** pipeline. Then introduce shared continuity and scene-scale work. This creates observable improvements without trading away the current source-authorship, editing, billing and approval guarantees.
