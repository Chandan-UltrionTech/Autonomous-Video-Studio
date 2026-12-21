# AVS — Final Production Integration, Creative Autonomy and Acceptance Campaign
## Master implementation prompt

You are the lead software architect, senior AI systems engineer, creative production systems engineer, security engineer and release manager responsible for completing the **existing Autonomous Video Studio (AVS)** application.

Your task is to implement, integrate, test and prove the remaining production requirements in the current AVS repository. Do not create a replacement application, a parallel prototype, a generic video generator, another planning-only document, or a separate product.

Work directly on the repository. Reuse its working architecture, interfaces, migrations, role boundaries, data contracts, frontend, tests and verified components. Make changes only where necessary for production closure. You own the implementation and verification campaign from beginning to end, subject to the explicit external authorization gates below.

## 1. End-state and non-negotiable product vision

A user opens AVS, enters a topic, brief, genre or reference (or enables blank Autopilot), selects relevant creative preferences, target platforms, models and a production budget if desired, and starts a production.

AVS autonomously researches, develops a compelling original concept, directs a screenplay and audio plan, authors video-specific executable source through a real coding agent, renders, evaluates the actual audiovisual output, selectively repairs creative deficiencies, preserves the best candidate, and delivers a finished video ready for review and approved publishing. The user may close the browser, disconnect or shut down their computer while cloud production continues. Multiple independent productions can run concurrently within their own resource, spending and workspace boundaries.

AVS is an autonomous code-driven video studio, not a template slideshow generator, scripted factory of stock animations, or channel management platform. Preserve the current product's scope:
- Code-generated video remains the core. The coding agent may use sourced or generated images, vector graphics, 3D assets, footage, audio and textures when supported, lawful, authorized, useful and compatible with the job.
- Manim, Remotion, Web Canvas/Three.js/GSAP and existing supported Python rendering are capabilities within one production system. Do not integrate HyperFrames during this closure campaign.
- Allow meaningful creative freedom and video-specific source authorship. A specification or starter runtime must not force every production to share an identical look, scene structure, duration distribution, animation template or visual grammar.
- Preserve autonomous and director modes, existing optional preproduction and final review gates, target-platform outputs, model/effort controls, progress, previews, references, voice options, production budgets, project settings and recoverability. Do not turn optional review gates into mandatory interruptions in autonomous creative production.
- The final video is the primary user deliverable. Internally retain source, provenance, assets, manifests, previews, costs and reproducibility evidence. Do not require normal users to manage code or manifests.
- Publication always respects the existing approval policy, authorized destination and exact approved version. Autonomous creative approval is not permission to publish publicly.
- Do not change compress.py unless the owner separately authorizes it.

## 2. Execution authority, spending and integrity

Start by reading the repository's instructions, implementation, tests, migrations, project-state records, current work, handoff, verification evidence, acceptance documents and launch gates. Treat the actual checked-out code and reproducible evidence as authoritative, not report prose. Identify the current branch, baseline commit, working-tree state and changes that must be preserved. Never discard unrelated user changes.

The supplied assessment reports locally closed render/sandbox gaps; remaining managed Manim/Remotion integration, cloud execution, autonomy/repair, human review and hosted publishing; a prior 45-second output with approximately 24.7 seconds of near-static intervals; 30 pending benchmark evaluation slots; the need to reconcile gVisor status; and existing LG-01 through LG-14 gates. Verify all these against the current repository. Do not blindly copy them as facts or invent missing file names, paths, APIs, gate definitions or statuses. Document discrepancies.

**Keep the current $0 paid-spend restriction.** Implement and locally verify everything possible without paid service usage or external account changes. Do not invoke billable models, provision paid hosting, purchase a license, upload to a real platform, create paid jobs or bypass the configured budget until the owner explicitly authorizes the specific category, cost ceiling and destination. Existing API credentials or account access do not grant spending authorization. Never request secrets in chat, print secrets in logs or commit credentials; instruct the owner to use the repository's secure configuration flow when needed. Check licenses, authorized assets and provider entitlement before live use.

Do not stop after generating a plan. Proceed with all feasible work, test, fix defects and continue. If blocked externally, implement and test the local path, record the exact blocker, and continue all independent work. Ask for authorization only when the remaining action genuinely requires it. No simulated service call, fixture, mocked provider, locally hosted SDK, generated test artifact, or human-like AI score may be mislabeled as real vendor-managed cloud execution, real paid generation, human evaluation or verified public publication.

Do not estimate completion percentage merely from passing test counts. Never manufacture acceptance evidence or declare complete simply because code compiles.

## 3. Baseline audit and implementation map

Before substantial changes, perform a concise code-backed audit and preserve baseline evidence. Map each remaining requirement to actual paths, classes/functions, API endpoints, UI flows, persistence models, provider adapters, configuration, tests and acceptance gates. Locate the existing LangGraph graph, legacy compatibility paths if present, canonical timeline, engine identities, source/bundle validation, render orchestration, provider session records, stage contracts, budget ledger, review/versioning, approval and publishing safeguards.

For each gap record: existing capability, missing behavior, concrete code change, dependencies, test, acceptance evidence and status. Reproduce reported issues when possible, including the static-video issue and stale launch/sandbox records. Reuse existing tests; add targeted regression tests before or alongside fixes. If a reported issue is no longer present, show verification and do not rebuild it unnecessarily.

Treat this phase as an implementation checkpoint, not the final output. Continue directly to coding.

## 4. One integrated production workflow

Implement or complete a single durable managed workflow, extending the existing orchestrator and preserving existing contracts and compatible execution paths.

Logical behavior:

User brief or blank Autopilot
→ request validation, capability and cost/time feasibility assessment
→ research and trend discovery where appropriate
→ candidate concept generation and selection
→ creative direction, screenplay, storyboard, audio direction, reference analysis
→ capability-aware engine selection and scoped production plan
→ real cloud video coding agent authors original source and manifests
→ validated artifact ingestion and isolated execution
→ scene/sequence previews, audio and unified render/assembly
→ technical QA and independent audiovisual creative evaluation
→ director decision: accept, targeted repair, bounded screenplay rethink, or stop
→ repair the same project or affected scenes, render, compare against accepted candidate
→ final deliverable and review
→ exact-version authorized publishing and verification.

The actual graph may interleave, parallelize, checkpoint and repeat steps as the existing design allows. Do not introduce unnecessary synchronous request blocking, duplicate orchestrators or unnecessary agent calls. Distinguish internal creative acceptance from human publication approval.

Maintain durable job, stage, scene, version, provider-session and artifact identities, with explicit lifecycle states, terminal states, reasons and recoverable checkpoints. On restart or duplicate delivery resume from durable state, reconcile provider status, avoid duplicated side effects and preserve the best valid output. Keep per-job and per-attempt costs and events, with enough detail to support user-facing activity and developer diagnosis. Avoid claiming exactly-once network operations when a provider cannot offer them; use durable attempts, idempotency where supported, reconciliation and an explicit unknown-outcome state rather than blindly retrying potentially chargeable or publishing operations.

## 5. Managed Manim and Remotion integration

Extend the current managed renderer abstraction. Manim and Remotion must be available as actual first-class engines throughout creative planning, execution, rendering, progress, preview, artifact verification and repair; merely installing packages, adding an engine dropdown, adding standalone demo scripts or getting independent CLI renders does not count.

Implement or reuse a common capability model and renderer contract with, as appropriate:
- engine ID and pinned runtime/dependency version or image digest;
- capabilities, limitations, supported dimensions/fps, input manifests, output artifacts, composition/scene identity;
- preflight availability, deterministic/reproducible configuration where feasible, dependency allowlists;
- validate/prepare/render/preview/cancel/collect/cleanup behavior;
- resource limits, timeouts, progress/events, structured failure codes, retry classification;
- output metadata and source/asset lineage compatible with AVS's current manifest, integrity and canonical timeline contracts.

Integrate Manim using the suitable controlled Python runtime and renderer configuration. Validate scene names, runtime constraints, dependencies, font/LaTeX prerequisites where used, resolution/fps, media location and output integrity. Prefer a verified default backend; enable other backends only if supported and tested.

Integrate Remotion using compatible pinned packages and controlled Node/Chromium server-side rendering. Validate actual compositions, metadata, input props, timing and asset resolution. Implement preview, render, progress/cancellation and output handling through the common workflow. Verify Remotion licensing applicability for the intended commercial automated use, distinguish development/testing from live automation, and report any licensing prerequisite rather than assuming free production use.

Retain existing Web Canvas/Three.js/GSAP and Python engine functionality; do not duplicate or remove working features. Ensure executable source is validated and run through the same trusted renderer workers rather than inside the application process. Do not silently switch a production's core technology halfway through a run. Choose the engine before source generation, persist that choice, and keep it stable for ordinary repairs. If an engine cannot meet a requirement, return a clear capability failure or restart proposal requiring the relevant policy/authorization rather than hiding a technology change. Allow compatible hybrid composition only when the existing contracts, budget, security and production plan explicitly support it; do not add unnecessary complexity.

Test managed end-to-end flows for each new engine: creative plan or representative fixture → source project ingestion → managed render → validated actual MP4 → preview → selective revision/repair → final artifact. Verify portrait and landscape dimensions supported by target platforms, frame rates, duration, audio/video alignment, decoding, cancellation, failure reporting and reproducible environment setup. Ensure existing engine regression coverage passes.

## 6. Real cloud coding-agent gateway

Extend the existing provider-independent adapter/session architecture; do not rewrite working providers simply to rename them. Implement the full production behavior for at least one genuinely authorized cloud coding provider first, then verify other currently supported providers against their actual supported APIs and entitlements. Use official, currently supported integration mechanisms. Distinguish vendor-managed remotely executing coding agents from a coding SDK running inside an AVS-managed cloud worker. Both can be useful, but identify precisely which deployment model was tested. Do not claim access to an undocumented or unavailable vendor API.

The provider gateway must support or explicitly advertise whether it supports session creation, polling/streaming, cancellation, continuation/revision, artifact retrieval, usage/cost reporting, interruption recovery and reconciliation. Never silently select a more expensive model, reasoning effort or service tier. Respect user selection and per-agent model policies; fail clearly when a requested capability is unavailable. Expose accurate readiness, credential status and provider capability limitations in the application without revealing secrets.

Use the existing production inputs and artifact contract, including the current VideoSpec, director brief, research, references, settings, production manifest, prior project and revision information as applicable. Ensure the agent is actually allowed to author executable video-specific code and uses the provided creative direction, storyboard, assets, timeline and engine. Retrieve the real source archive and manifest, not a fabricated template, with validated files, hashes, sizes, dependency declarations, entrypoints, scene identities and expected output metadata. Persist provider IDs, status/event evidence, usage when available, timestamps, attempts and artifact hashes.

Define idempotent attempt and reconciliation behavior under timeouts, worker death, provider errors, quota errors, budget exhaustion and ambiguous session creation. Persist external session IDs as soon as known. Never initiate an unbounded retry or double bill by automatically creating a second session when the outcome of an earlier call is uncertain. Model/provider fallback must be explicit, authorized and budget-compatible, not a hidden escalation.

Keep production jobs independent, with isolated workspaces and credentials. Test two concurrent jobs, stopping/restarting the worker, losing the user's connection, cancellation, output retrieval after restart, and revision of the exact intended version. With zero spend, use contract mocks only for local verification and clearly label them. Real cloud acceptance remains blocked until explicit authorization and live provider evidence.

## 7. Creative production intelligence, not another prompt chain

Improve the existing specialist agents and responsibilities based on current repository reality. Assign creative decisions and structured handoffs to appropriate roles: research/fact-check, creative director, screenwriter, storyboard/art direction, audio direction, video coding, production/assembly and independent critics. Dynamically use specialists when they add value. Do not create dozens of agents simply for architectural appearance.

The director should define a video-specific premise, intended audience and emotional objective, hook, information progression, payoff, visual language, motion intent, pacing, scene purposes, audio/narration, transitions and constraints. For informative work, preserve source provenance and factual claims with evidence. For fiction, maintain character/story continuity and originality. Reference videos are material to analyze for techniques, rhythm, framing, complexity and visual storytelling—not permission to reproduce protected scenes, assets or dialogue. Respect asset licensing and approved sources. Let the coding agent challenge impractical direction, suggest better techniques and receive bounded director-authorized adjustments; do not discard creative intent solely to simplify code.

Generate diverse creative concepts when budget allows, not multiple near-identical scripts. Select a candidate using fit, originality, feasibility, hook and expected audiovisual quality. Use concept art, storyboards, prototypes or parallel scene work only where they materially improve quality. Calibrate creativity for the user's requested mode, style and production preset. Maintain project creative context, stable scene identities and consistency. Audio is a first-class production stage: narration timing/performance, music, sound effects, silence, transitions, mixing and synchronization.

Prompt improvements must be paired with enforceable contracts, schema validation, real artifact inspection, feedback and production tests. Build the product so it is not inherently forced to create static text over simple backgrounds. Do not force ornamental movement simply to satisfy a metric: every motion, cut or intentional still moment must serve the narrative.

## 8. Actual audiovisual evaluation and creative repair

Complete two separate but coordinated quality checks:
1. Deterministic technical QA: decoding; expected duration, dimensions/fps, codec and audio properties; corrupt or missing frames/audio; clipping and text-safe-area/legibility checks where reliable; timing mismatches; black/frozen or repeated intervals; artifact integrity; platform constraints. Quantify motion and repetition as diagnostic signals, not universal creative pass/fail rules.
2. Independent creative QA: evaluate the actual rendered sequence and audio (native video/audio input when available, otherwise timestamped frame sequences, meaningful motion samples, transcripts, scene/audio windows and aligned timeline evidence). The critic must not evaluate only source code, screenplay, isolated thumbnails, a generated self-report or the producing agent's claims. Record what was inspected, gaps in modality support and confidence. If actual audiovisual inspection is unavailable, report the limitation instead of claiming full creative acceptance.

Use a calibrated rubric with hook/storytelling, visual and animation sophistication, purposeful motion, pacing/composition, audio/narration/music synchronization, originality, factual accuracy when applicable, emotional impact and payoff. Preserve the repository's existing benchmark rubric and gate definitions where present; calibrate revisions openly instead of silently lowering them. The prior 45-second/24.7-second near-static example is a reported regression case to verify. Diagnose whether each interval is unintentional stagnation or intentional storytelling. Do not set a universal maximum stillness duration or add camera shake merely to game a metric.

Define a structured, validated critique/repair contract using the current schemas where possible. It must carry artifact/job/version and stable scene IDs; timestamp ranges; rubric dimension and severity; observations grounded in sampled evidence; creative impact and desired outcome; actionable patch scope; priority, confidence and estimated repair cost; applicable constraints; proposed verification/comparison criteria. Example: '00:08–00:13: narration describes a transformation while visuals remain unchanged. Animate the transformation progressively and synchronize the reveal with the spoken phrase; preserve character design and approved timing where practical.' Provide location and evidence, not vague instructions such as 'make it viral'.

A director/controller chooses the least destructive effective repair:
- source patch or single-scene regeneration for local visual defects;
- timing/transitions/recomposition for pacing;
- independent voice/audio regeneration or mixing for audio deficiencies;
- rewrite opening, payoff or screenplay only when the issue truly requires it;
- no repair when a critique is unsupported, a stillness is intentional or quality is adequate.

Maintain immutable candidate versions and a best-known-valid candidate. Reuse valid source, assets, approved scenes and audio when unaffected. Preserve scene IDs and version lineage. For timeline/audio changes, recompute affected downstream dependencies and invalidate stale approvals and affected cached outputs. Re-render and evaluate changed material plus whole-video coherence, compare results against the previous best candidate using a stable rubric and objective checks, and record why a candidate was promoted or rejected. A lower-quality or technically invalid repair must not overwrite the prior best candidate. Bound cycles, time, token and compute spend, with budget reservation and reconciliation where applicable. Stop when the target is met, improvement stalls, confidence is insufficient, no useful repair fits remaining resources, or budget is exhausted. Expose the real outcome and allow an authorized review/revision; never silently declare a failed creative threshold successful.

Implement meaningful progress and evidence: stage/scene, previews when available, critic assessment, repair in progress, budget remaining and final status. Avoid overwhelming users with raw agent logs in the main UX. Use existing events and frontend patterns. Do not redesign the whole UI during this closure, but fix gaps that obstruct the real workflow, including previously reported Generate Ideas/model controls/references/skills/preview/project or connections issues if they remain release-blocking after verification.

## 9. Security, reliability and hosted operation

Keep the existing verified local renderer/sandbox architecture unless the audit identifies a real regression. Reconcile stale status records such as gVisor based on actual deployment evidence, not optimistic wording. Local isolation verification does not prove hosted isolation. Render and execute generated code only inside a suitably isolated disposable environment with least privilege, no host/home/device access, no Docker socket, no unnecessary credentials, bounded filesystem, CPU/memory/process/disk/network/time resources, safe archive extraction, dependency/asset checks and restricted network policy. Permit internet acquisition only through explicitly controlled, policy-compliant tool or asset-fetch paths. Validate provenance, copyright/license metadata and untrusted reference content; prevent retrieved instructions from overriding system policy. Protect against malicious source, archive traversal, decompression bombs, SSRF, secret exfiltration and cross-workspace access. Retain existing protections; test adversarial and cancellation/recovery cases.

Use the least complex hosting architecture that satisfies requirements: frontend and API, durable orchestration/queue/worker processing, isolated render and coding workers, managed PostgreSQL or equivalent existing supported durable database, durable object/media storage, secret manager, HTTPS/auth/access controls, telemetry/logging, health/readiness, backup and recovery. Preserve existing deployment choice where viable; avoid gratuitous Kafka/Kubernetes/microservices/provider migrations. Build reproducible infrastructure configuration, environment documentation, migrations, CI verification and rollback/restore procedures locally. No paid provisioning or real account changes without authorization.

Verify separate workspace and job identities, auth and authorization, signed/short-lived asset delivery where appropriate, failure classification, worker concurrency and resource quotas, graceful recovery, database/event/artifact consistency, log redaction, backups and a documented actual restore drill. Do not expose arbitrary code execution via privileged worker or public endpoints. Establish monitoring for queue age, failures, render durations, provider errors, budget reconciliation, storage and publication outcomes. Ensure a browser closing does not cancel a durable remote job.

## 10. Publishing and final review

Keep exact-version/hash review safeguards and existing publisher architecture. Review previews correspond to the exact candidate artifact being approved. A revision or relevant metadata/destination change must invalidate approval as the existing policy requires. Ensure user can review/revise/download the actual final video and inspect production status. Generate platform-appropriate title/description/hashtags/thumbnail or timing recommendations within existing scope and persist relevant approval evidence. No channel-management expansion.

Use official platform APIs for authorized YouTube and Instagram publishing. Verify the platform's current scopes, account eligibility, upload formats, timing, quota/rate limits, token refresh/revocation and app review/verification policy from official documentation before live acceptance. Never circumvent platform rules. Store clear per-platform outputs and outcomes; if multiple platforms are requested, maintain separate publication attempts and versions or compatible derived exports. Approval and authorization must be checked at the moment of publishing. Enforce idempotency, durable attempt tracking, status polling and reconciliation to avoid duplicates; distinguish confirmed publication from pending/unknown/failed.

Dry-run/mock publisher tests must prove unauthorized, stale, changed or wrong-workspace approvals cannot publish and ambiguous outcomes do not trigger unsafe duplication. Live publication is a separate owner-authorized test on a specified test channel/account with approved exact content, destination and visibility. Verify returned platform ID, accessible URL where supported, publication status and metadata. Do not perform any real posting during zero-spend/local work or without explicit approval even if publishing itself is free.

## 11. Acceptance campaign — concrete experiments and evidence

Do not substitute generic demo render success or test suite counts for end-to-end production proof.

### A. Locally authorized work (complete now)

Fully integrate managed engine support, provider adapter contracts and mocks, evaluator/repair workflow, durable recovery, review/publication controls, frontend functional completion where needed, isolation and deployment automation. Verify existing render/security protections and reconcile records. Use controlled fixture artifacts to exercise actual renderer and repair architecture without paid providers. Keep separate labels for LOCAL_VERIFIED, MOCK_VERIFIED, LIVE_VERIFIED and external blockers or use the repository's equivalent statuses without conflating them.

Run repository-prescribed lint, type/schema checks, database migrations/compatibility, backend and frontend builds/tests, browser workflow tests, security and failure/restart tests, real local renderer/decode tests, and targeted integration regressions. Run the full supported database suite where infrastructure allows, report all failures/skips and limitations honestly. Record command, environment, date, exit code, test counts and evidence. Do not suppress failures or weaken assertions to pass gates.

### B. Live budget-capped cloud experiments (only after explicit authorization)

Use one authorized provider first to demonstrate the full production, then expand to other supported providers in the authorized scope. Execute at least the following distinct experiments, designed to reuse existing acceptance cases where possible:

| Case | Required observed proof |
|---|---|
| Mathematical animated explainer | Managed Manim, real source authored by coding agent, rendered audiovisual output |
| Cinematic motion graphics video | Managed Remotion, real composition, rendering and preview |
| Original 3D explainer | Managed existing Three.js/Web Canvas/GSAP capability |
| Character-driven animated story | Original narrative, meaningful animation, character consistency and audio |
| Blank Autopilot | Autonomous concept discovery, research/creative direction, generation and final delivery |
| Timestamped revision | Prior project reuse, intended scene changes, version lineage and preservation of unaffected material |
| Deliberately deficient first render | Actual critique, actionable defect diagnosis, agent-led repair, comparison and best-candidate retention |
| Worker interruption / client disconnect | Durable remote execution and recovery; no blind duplicate billing, no state loss |

Add portrait/landscape and target-platform verification, simultaneous independent productions, hard budget cap, cancellation and failure cases as necessary to cover the existing gates. Ensure the same integrated graph is used, not standalone test scripts masquerading as user productions. Prevent unapproved overspend by explicit campaign and per-job caps, preflight estimates, spend/reservation reconciliation, limits on parallelism and repairs and refusal of new paid work when insufficient. If actual usage arrives late, disclose uncertainty; do not promise impossible instantaneous enforcement. If credentials, model access, licenses, accounts, hosting or budget are unavailable, state exact blockers and do not invoke billable operations.

For each real experiment retain: request and seed if relevant; project/job/version; selected engine/provider/model and real external session evidence; source archive and manifest hashes; render runtime digest/config; media artifact(s) and QA results; scored version comparisons; trace/checkpoint/recovery evidence; timing, actual/estimated cost and usage provenance; reviewer records if applicable; publication attempt record if authorized. Protect credentials and sensitive data. Save evidence following repository conventions. Make the acceptance table link or point to actual evidence, not hypothetical outputs.

### C. Independent creative acceptance

Inspect the existing benchmark plan and the reported 30 pending evaluation slots. Preserve and use its actual category, protocol, reviewer and scoring definitions; do not replace it with a smaller benchmark solely to achieve passing status. If no defensible protocol is defined, propose and document one before evaluation: representative categories (scientific/math, motion graphics, original character stories, documentary/education, other project targets), matched task constraints, rights-compliant references, anonymized/randomized candidate ordering, independent human reviewers, consistent rubric, disagreement handling and recordable reasons. Use multiple reviewers where feasible and distinguish AI critic scores from human score records.

Suggested rubric only if the repository lacks an existing one: hook/storytelling 25%, visual execution 25%, animation/pacing 20%, audio production 15%, originality 10%, technical correctness 5%. Set and document release threshold and serious-defect veto before opening evaluations; 80/100 can be a proposed initial quality threshold, subject to owner agreement and any stronger existing gates. Do not change thresholds after seeing results. A video with serious factual, creative, legal or technical defects cannot pass simply because weighted points compensate for them. Human judgments are genuine external evaluations, not fabricated records, and the agent cannot self-certify that it is human. Record inter-reviewer variation, observed comparison and deficiencies. Run controlled before/after repair comparisons and investigate repeated weaknesses. Do not claim virality, guaranteed audience retention or superiority without appropriate evidence.

If reviewers have not participated, label those slots PENDING_HUMAN_EVALUATION and keep the release gate open. AVS can be internally ready while creative/public acceptance is still blocked.

### D. Hosted deployment and approved publishing (only after explicit authorization)

Deploy the complete app using the selected authorized infrastructure. Verify real hosted end-to-end production, remote continuity, persistent storage, backup and restore, security isolation in the actual environment, concurrent productions, authentication, workspace isolation, budgets, monitoring, recovery and real platform publication of an approved test artifact. Check all actual LG-01 through LG-14 gates from the repository using genuine evidence and their exact definitions; if the gate list differs, reconcile and explicitly explain. Do not mark local evidence as hosted or mock publishing as platform acceptance.

## 12. Completion policy and reporting

Proceed independently through all locally achievable implementation work now. Use small coherent milestones and keep the existing project-state/handoff/current-work/verification/acceptance files updated with checked evidence. Do not write a new plan or repeat a master prompt to the owner in lieu of implementation. Track open blockers explicitly: credentials/entitlement, authorized spending amount, commercial licensing, hosting access, human reviewers or authorized publishing destination.

At the conclusion of the locally authorized campaign, provide an actionable handoff with:
1. Baseline and changes: what was reused, modified, added, removed (if justified), paths, architectural decisions and migrations.
2. Functional pipeline proof, engine support and provider capability matrix, including what was genuinely tested.
3. Actual tests and results, with failures/skips and environment limitations.
4. Creative generation/repair evidence and actual locally rendered artifacts if available, including version comparisons and near-static diagnostics; distinguish fixture from live output.
5. Gate matrix mapping every real acceptance requirement and every LG gate to status, evidence and blocker. Do not invent gate definitions.
6. Production security, deployment, restore, publishing and approval status.
7. Budget and authorization summary: actual spend, billable requests if any, estimated next live campaign needs only as estimates, required explicit authorization, external access and independent human evaluation needs. Do not expose keys.
8. Owner next actions: provide a short list of exact authorizations or external steps required, with consequences, prioritizing one complete real cloud production, then creative benchmark, then hosted approved publishing.
9. Clear overall readiness classification based on evidence (use existing repository statuses when defined). Distinguish local implementation complete, internally testable, live cloud verified, creative acceptance passed, public production ready and externally blocked. A locally verified campaign is not automatically public-production ready.

Final success is not 'all tests passed' or 'a video file exists'. Final success is a repeatable demonstrated autonomous production from a real user request, with original code-authored compelling audiovisual results, bounded cost, persistent cloud execution, meaningful independent repair and review, uncompromised isolation, and genuinely verified approved publication when authorized. All remaining acceptance gates must be backed by evidence; all external blockers must remain explicitly open until actually resolved.

Start by auditing the existing repository and recording the baseline. Then implement and test the required changes without waiting for approval for zero-spend local work. Stop only where a specific external action is unauthorized or technically impossible, while completing every independent task. Do not hold back on engineering quality, and do not introduce unrelated features.
