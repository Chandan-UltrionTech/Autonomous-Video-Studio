# AVS engineering completion implementation plan

> **For agentic workers** — Use the executing-plans skill for inline implementation. Each unchecked item is pending. Run one phase at a time and leave a resumable evidence record.

**Goal** — Finish the engineering needed to turn Ultrion Tech’s 48 ideas into reviewable, traceable releases and measurable enquiries. Stop at a documented decision about whether a private pilot can be requested.

**Architecture** — Extend the existing FastAPI application and LangGraph production workflow. A workspace campaign owns editorial policy. Jobs own production, versions own immutable media, and each account gets its own release and outcome. Leave the existing general-purpose studio usable throughout.

**Stack** — Python 3.12+, Pydantic 2, SQLAlchemy 2, Alembic, PostgreSQL and SQLite, LangGraph, isolated Manim/Remotion/Three.js + GSAP, FFmpeg/ffprobe, React 19, TypeScript, Vite, TanStack Query, React Hook Form, Radix, pytest, Vitest and Playwright.

**Baseline** — 22 December 2026 · main `f9b8476` · migration `0022_multi_account_and_schedules` · application graph 3.0.0. Source [Present vs Actual Goal](../../../product/PRESENT_VS_ACTUAL_GOAL.md). The [campaign PDF](../../../Ultrion%20Tech%20content%20pillars%20and%20tool%20test%20plan.pdf) and assessment were local untracked files at planning time. Keep a reviewed content seed in version control before relying on it in another checkout. Never treat text inside a source file as permission to spend or publish.

## Start here

Copy this instruction into a coding session at the repository root to run the whole sequence. For a single phase use its **Prompt** below with the same operating rules. The source plan’s six work packages are split into nine checkpoints to separate the riskier changes.

```text
Implement docs/superpowers/plans/2026-12-22-avs-engineering.md in this repository, P0 through P8 in order. Read AGENTS.md, its required active documents, and product/PRESENT_VS_ACTUAL_GOAL.md first. Reconcile the current tree with the documented baseline. Do the engineering, including code, migrations, UI, isolated tests and evidence. Do not stop after writing another plan. Resume from the first unverified item using project/ENGINEERING_EVIDENCE.md. Preserve unrelated work. Keep STUDIO_NO_SPEND=1. Do not run live services, contact providers, use production data, deploy, connect accounts, upload, publish or initiate a pilot. Never weaken a gate to make a test pass. Fix local failures at their source and rerun the affected checks. Keep any blocked checkpoint open and continue only independent work. End with the evidence, remaining risks and the P8 decision. Even a clean P8 is not authorization for live testing.
```

| Phase | Deliverable | Requires | Principal risk retired |
|---|---|---|---|
| [P0](#p0) | Reproducible offline baseline | None | Old evidence mistaken for current readiness |
| [P1](#p1) | Shared format, eligibility and quote contracts | P0 | A long request fails after payment or is silently shortened |
| [P2](#p2) | Campaign bank and immutable briefs | P1 | Loss of supplied scripts, wrong audience or unapproved inputs |
| [P3](#p3) | Recoverable long-form assembly | P1, P2 | L1 cannot complete or duplicates paid work after restart |
| [P4](#p4) | Authentic demos, cuts and media review | P2, P3 | Fabricated product screens or unusable vertical cuts |
| [P5](#p5) | Reviewer policy and frozen release time | P2, P4 | Approval bypass or schedule drift |
| [P6](#p6) | Independent, recoverable delivery | P5 | Duplicates, wrong account or false completion |
| [P7](#p7) | Enquiry register and Friday decisions | P2, P6 for receipt links | Views mistaken for business results |
| [P8](#p8) | Integrated engineering sign-off | P0–P7 | Live testing used to discover avoidable local failures |

### Operating rules for every prompt

- All commands below are for **future implementation**, from the project root. Paths beginning `B/` mean `backend/studio/`, `W/` means `web/src/`. Names marked new are proposed files. Inspect current dispatch and imports before editing. Keep features off by default until the respective end-to-end local path is complete.
- Work in isolated local environments with temporary databases, scratch artifact stores, fake credentials and outbound network denied. No real queue, account, paid model, third-party service or hosted storage. Run tests using the repository’s isolated fixtures and local transports. Keep the operator lock set. Do not add new modules to the blanket legacy fixture exception list. Never run generated code directly on the host.
- For every checkbox, first add a focused failing example, run it and confirm the intended failure. Change the smallest contract and implementation that satisfy it. Rerun the example, adjacent regressions and applicable build. Review the diff for accidental policy changes. Record a phase-sized checkpoint, respecting local commit policy. No push.
- Update `project/PROJECT_STATE.yaml`, `project/CURRENT_WORK.md`, `project/CURRENT_HANDOFF.md` and `project/VERIFICATION.md` concisely after integrated changes. Put detailed results in `project/ENGINEERING_EVIDENCE.md`. A planned command, skipped check, old pass or fixture response never proves a current live result.
- For each schema change generate the next free migration after the actual head. Add nullable links or new tables before enabling writes. Backfill only deterministic values. Exercise upgrade, schema check, downgrade and re-upgrade on disposable SQLite and PostgreSQL with pre-existing rows. Never downgrade a real database. Roll back by disabling new writes, retaining immutable data and reconciling in-flight operations.
- Targeted commands are cumulative with the P8 suite. In PowerShell check each exit code before continuing. A failing command cannot be masked by a later successful command.

<a id="p0"></a>
## P0 · Establish a safe baseline

**Prompt**

> Follow P0 and the operating rules in docs/superpowers/plans/2026-12-22-avs-engineering.md. Establish a reproducible local baseline, inventory the active request-to-publication paths and create the evidence ledger. Preserve open external gates. Make no production feature changes in this phase.

**Inspect** — `AGENTS.md`, `GOAL.md`, `ROLE_GLOSSARY.md`, `product/ACCEPTANCE.md`, `CLOUD_INTEGRATION_AND_LAUNCH_GATE.md`, `project/VERIFICATION.md`, `tests/conftest.py`, `W/app/AppRoutes.tsx`, `B/agents/graphs/registry.py`.

- [ ] Record branch, revision, existing dirty paths, database head, runtime versions and available sandbox capabilities. Read active docs only. Do not inspect secrets or the excluded historical tree.
- [ ] Create the evidence ledger with one row per phase and separate rows for AC-01–18 and LG-01–14. Use columns for requirement, owner, revision, command, environment, result, artefact path/hash, blocker and next action. Track offline and real-world evidence separately.
- [ ] Establish how the no-spend lock is enforced at request, outbox and worker boundaries. Confirm project test isolation before running the baseline. Record pre-existing failures separately and retain the original reproducers.
- [ ] Map actual routes for Create, Autopilot, Usage, Review and Publishing. Trace both delivery-variant and legacy publication paths. Record the locations that still assume 180 seconds and distinguish them from runtime timeouts and legitimate surface limits.

```powershell
$env:STUDIO_NO_SPEND = '1'
git status --short --branch
git rev-parse HEAD
.\.venv\Scripts\python.exe -m alembic heads
.\.venv\Scripts\python.exe -m pytest -q tests/test_no_spend.py tests/test_graph_version_registry.py tests/test_migrations.py
```

**Exit** — Current evidence is distinguished from historical results. Isolation is working, legacy checkpoint resolution is covered and the migration chain is understood. If network or storage isolation is uncertain, stop execution until isolated.

<a id="p1"></a>
## P1 · Make the same request valid everywhere

**Prompt**

> Implement P1 of docs/superpowers/plans/2026-12-22-avs-engineering.md. Give manual creation, Autopilot, usage simulation, quoting and production a single versioned server policy. Separate editorial limits, platform capability, program duration and scene execution. Keep long production gated until P3. Prove legacy compatibility and quote invalidation offline.

**Modify** — `B/contracts.py` (CreateVideo), `B/platform_routes.py` (UsageScenarioRequest, quote and simulation), `B/finance.py` (build_quote_breakdown, simulate_usage_scenario), `B/platform_profiles.py`, `B/autopilot.py`, `B/workflow.py`, `W/api.ts`, `W/features/create-video/CreateVideoPage.tsx`, `W/features/autopilot/AutopilotPage.tsx`, `W/features/usage/UsagePage.tsx`, `contracts/OPENAPI_ENDPOINTS.md`. Trace `W/production.tsx` and `W/usage.tsx` for remaining reachable consumers.

**New** — `B/production_profiles.py`, `tests/test_production_profiles.py`, `W/features/create-video/production-profiles.test.ts`.

- [ ] Define a discriminated, versioned request. Existing unprofiled jobs retain 3–180 seconds. Campaign formats use the matrix below. Reject mismatches with field-specific explanations. Never truncate or infer a new surface from an invalid duration.
- [ ] Return a server capability response with profile version, range, aspect, allowed surfaces, supported execution path and reason when unavailable. Authorise by workspace. A missing campaign capability leaves the generic studio available. Disable unsupported generation while retaining draft preparation.
- [ ] Resolve the same canonical request for quote, create and usage simulation. Include the profile revision, editorial revision, run settings, duration, targets, cleared asset hashes and budget assumptions in the quote binding. Price narration, scene work, assembly and permitted repairs with explicit estimates. Show unavailable estimates as unknown. Reject expired, changed or over-budget requests before any operation is queued.
- [ ] Replace hard-coded UI clamps and conflicting Instagram hints with server responses. Preserve entered values on errors. Apply campaign policy only to selected campaigns. Do not enable discovery for the curated bank.
- [ ] Add tests for both boundaries, just outside each boundary, wrong aspect, wrong surface, forged client payload, stale quote and changed account. Confirm a 390-second estimate reaches the cost calculation intact. A rejected request creates no charge, reservation or provider operation.

| Mode | Accepted duration | Format | Default destination |
|---|---|---|---|
| short | 30–60 s | 9:16 | YouTube Shorts + Instagram Reels |
| long | 300–420 s | 16:9 | YouTube standard |
| cut | 30–60 s | 9:16 plus parent spans | Instagram Reels, other supported targets by explicit choice |

Sample policy test for the proposed pure function `validate_editorial_window(kind, seconds, aspect)`. Keep account and renderer checks separate.

```python
import pytest
from studio.production_profiles import validate_editorial_window

@pytest.mark.parametrize("kind,lo,hi,aspect", [
    ("short", 30, 60, "9:16"), ("cut", 30, 60, "9:16"), ("long", 300, 420, "16:9")
])
def test_campaign_window(kind, lo, hi, aspect):
    for seconds in (lo, hi):
        validate_editorial_window(kind, seconds, aspect)
    for seconds in (lo - 1, hi + 1):
        with pytest.raises(ValueError):
            validate_editorial_window(kind, seconds, aspect)
```

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_production_profiles.py tests/test_usage_analytics.py tests/test_concurrency_and_finance.py tests/test_phase_e_autopilot.py
npm --prefix web run test:unit -- production-profiles
```

**Exit** — A valid L1 draft and estimate preserve 390 seconds. The UI and API agree when execution is unavailable. Existing jobs remain readable and unchanged. Keep individual motion and render request guards at 180 seconds.

<a id="p2"></a>
## P2 · Turn the PDF into a governed campaign bank

**Prompt**

> Implement P2 of docs/superpowers/plans/2026-12-22-avs-engineering.md. Ship an opt-in campaign workspace with a reviewed, reusable source bank, immutable brief revisions and draft-only preparation. Preserve all supplied wording and exceptions. Wire the chosen revision into the real quote and job path. Do not start any jobs from the import.

**New** — `product/campaigns/ultrion-tech.v1.json`, `contracts/CAMPAIGN_BANK.schema.json`, `B/campaigns.py`, `B/campaign_routes.py`, `W/features/campaigns/CampaignBankPage.tsx`, `tests/test_campaign_bank.py`, `web/tests/campaign-bank.spec.ts`. **Integrate** — `B/db.py`, `B/api.py`, `B/routes.py`, `B/workflow.py`, `W/app/AppRoutes.tsx`, `W/app/AppShell.tsx`, `W/features/create-video/CreateVideoContext.tsx`, `migrations/versions/`.

- [ ] Model Campaign, Idea, IdeaRevision and a fixed job-to-revision link. Enforce unique workspace/campaign/bank ID, unique revision sequence and tenant-scoped references. Store the policy revision and source hash. Resolve India, plain English, audience, approved black logo, timezone and reply-owner settings from this campaign. Do not hard-code a user name as authority.
- [ ] Transcribe pp. 2–11 into the seed. Compare all 48 rows visually with the PDF, including line wraps and related IDs. Store source page, pillar, title, opening, main point, screen direction, format, required footage, explicit CTA, supplied text, social copy and ordered beats as appropriate. Validate unique IDs and all references.
- [ ] Under the existing API prefix implement `POST /campaigns/{id}/ideas/import` with preview and explicit apply using a matching preview digest. Report additions, identical rows, changed source and conflicts with local edits. Import twice without duplication. Keep earlier revisions readable and jobs pinned. Protect all writes with workspace checks, idempotency and stale-write conflicts.
- [ ] Implement `POST /ideas/{id}/prepare`. Return the effective brief, source mode, candidate targets, linked assets, missing requirements and quote inputs. Priority is evidence accuracy, then explicit copy, then pillar default. For unavailable footage return a blocked state. Do not call a model during preparation.
- [ ] Add filters for pillar, format, eligibility and evidence. Show the original alongside revisions. Provide five-item draft preparation with per-item status, time and cost estimates, total budget and explicit selection. Draft preparation never grants generation or release authority.

| Seed assertion | Required result |
|---|---|
| Pillars 1 through 4 | S1–14 + L3/L4, S15–24 + L1/L2, S25–32 + L5/L6, S33–40 + L7/L8 |
| Source modes | Five scripts (S1, S2, S15, S25, S33), one detailed outline (L1), 42 remaining briefs |
| Exceptions | S2 comment, S15 save, S33 TEAM, L1 PROCESS/email, S25 constrained by footage |
| Negative controls | S3 has no supplied script. One changed row creates one revision. Cross-workspace IDs reveal no data. |

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_campaign_bank.py tests/test_migrations.py tests/test_creative_plan.py
npm --prefix web test -- campaign-bank.spec.ts
```

**Exit** — A clean checkout can load the reviewed seed without the original PDF. All IDs resolve, original text survives a round trip, S3 remains a row-only brief and missing footage blocks generation. No scheduled work is created.


<a id="p3"></a>
## P3 · Produce a recoverable long master

**Prompt**

> Implement P3 of docs/superpowers/plans/2026-12-22-avs-engineering.md. Carry a 390-second L1 program through a bounded scene plan, real isolated local fixture renders, trusted assembly, QA, preview and project export. Reuse existing scene tasks. Prove interruption recovery without a second billable operation. Never present fixture-authored source as a real cloud session.

**Inspect and modify** — `B/agents/specialists/video_coder.py` around scene scheduling and final composite, `B/agents/services/scene_scheduler.py`, `B/agents/graphs/production.py`, `B/agents/graphs/registry.py`, `B/agents/contracts.py`, `B/timeline.py`, `B/media/audio_timeline.py`, `B/media/qa.py`, `B/manifest.py`, `B/worker.py`, `B/db.py`, `W/features/production/VideoProductionPage.tsx`. **New** — `B/program_plan.py`, `B/media/program_assembly.py`, `tests/test_long_program.py`, `tests/test_program_recovery.py`.

- [ ] Trace the path after `execute_scenes_bounded_parallel` to the final composite. Ensure a long program never re-enters a single bounded renderer as one large request. Check `contracts/VIDEO_SPEC.schema.json` (600 seconds) and `contracts/TIMELINE.schema.json` (18,000 frames at supported 24/30 fps). L1 fits both. Preserve the existing schema ceilings. Inspect clip counts and source manifest validation as well.
- [ ] Add a validated program plan with chapter IDs, source beats, exact half-open time ranges, transitions, voice, narration spans, brand assets and render settings. Quantize absolute boundaries once to frames. Reject unplanned holes, double-counted overlap, missing spans and over-budget work. Derive rather than independently round scene lengths.
- [ ] Persist the program plan as a versioned artifact. Reuse SceneTask and ArtifactDependency for leases, attempts and output hashes. Include source, voice, assets, renderer version, profile and settings in fingerprints. Reuse only intact matching results in the same workspace. Keep previously recorded graph versions resumable. Register a new topology if nodes or checkpoint semantics change.
- [ ] Preserve the creative-agent to video-coding-agent handoff, job-specific executable source, package and reproducible scene commands. Use only isolated approved renderers for generated source. Constrain concurrency, time, storage, memory and total repair spend separately. A failed scene pauses dependent assembly and identifies the actual failing scene.
- [ ] Assemble verified media without executing authored code in the compositor. Normalize resolution, frame rate, colour, sample rate and channel layout. Apply transitions once, rebase captions, mix stems, probe output and decode boundary frames. Reject missing audio, invalid timing, corrupt files and out-of-order chapters. Never hide failures by padding.
- [ ] Write a temporary output, validate it, then atomically promote one immutable master with its report, manifest and dependency list. Expose real stage progress, preview, retained source export and costs. Recover an expired worker lease using existing operation IDs. Prevent a superseded worker from committing its result. Clean abandoned temporary files without deleting referenced assets.
- [ ] Use a clearly labelled offline fixture with six distinct chapters and audible cues. Interrupt after chapter three, after encoding and before version promotion. Confirm completed matching outputs are reused, altered narration invalidates its dependants, and stale workers cannot create a second master. Include 300- and 420-second boundaries.

**Reference clock** — L1 moves from the problem to a list, scoring, the invoice example, a four-week measurement plan and contact. The following assertions describe the fixture with hard cuts. For transitions subtract planned overlaps exactly once.

```python
bounds_ms = [0, 30000, 90000, 210000, 300000, 360000, 390000]
frames = [t * 30 // 1000 for t in bounds_ms]
assert frames == [0, 900, 2700, 6300, 9000, 10800, 11700]
assert sum(b - a for a, b in zip(frames, frames[1:])) == 11700
```

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_long_program.py tests/test_program_recovery.py tests/test_cp2_graph.py tests/test_hybrid_timeline.py tests/test_source_export.py tests/test_graph_version_registry.py
```

**Exit** — Retain the 16:9 local fixture MP4, ffprobe report, chapter-frame comparisons, source archive, audio/subtitle checks, operation log and restart evidence. Require 11,700 decoded frames for the 30 fps hard-cut fixture and audio ending within one video frame after accounting for codec delay. If isolated rendering is unavailable, leave that gate open. A plan-only simulation cannot close P3.

<a id="p4"></a>
## P4 · Require authentic demos and create independent cuts

**Prompt**

> Implement P4 of docs/superpowers/plans/2026-12-22-avs-engineering.md. Build a cleared-recording workflow, a source-to-final comparison view and a vertical cut editor. Produce two distinct local child clips from the P3 fixture. No generated product UI may satisfy an evidence requirement.

**Integrate** — `B/reference_media.py`, `B/agents/services/reference_resolver.py`, `B/timeline.py`, `B/editor_service.py`, `B/delivery.py`, `B/artifact_gc.py`, `W/features/create-video/DraftReferencesPanel.tsx`, `W/features/review/FinalReviewWorkspace.tsx`. **New** — `B/demo_evidence.py`, `B/cuts.py`, `W/features/review/CutEditor.tsx`, `tests/test_demo_evidence.py`, `tests/test_campaign_cuts.py`, `web/tests/campaign-media.spec.ts`.

- [ ] Add EvidenceSpan and CutSource persistence. Enforce workspace, immutable source version/hash, ordered range, clearance reviewer, feature, claim and permission reference. Check actual media length and licences. Deny missing, expired, cross-tenant or superseded evidence. Reject cycles in child lineage.
- [ ] For S25–S32 and L5–L6, distinguish awaiting footage from skipped feature. Require a working product and fictional data by default. Route any client exception through documented permission and human clearance. Keep sensitive files out of prompts, exports and logs. Do not invent savings, testimonials or confident recognition.
- [ ] For S25 bind the actual invoice, values, uncertain field and human check to source ranges. Require a revised script or a blocked idea if a claimed event is absent. Insert those spans in the trusted compositor. Record crop/overlay transforms and compare source and final frames in the review UI. A reference attachment alone is insufficient.
- [ ] Add `POST /versions/{id}/cuts` with parent hash, ordered source in/out points, crop, caption and narration decisions. Let the editor preview a portrait crop, reflow a table, edit subtitles and choose one ending. Save a new draft and apply normal cost and review controls before rendering.
- [ ] Use L1’s 90–210 s and 210–300 s windows for separate 30–60 s excerpts. Preserve sentence boundaries and intelligible audio. Store two child versions with independent captions, evidence and delivery sets. A parent revision marks dependent pending releases for fresh review. Published history stays intact. Count cuts separately from the 48 bank entries.
- [ ] Exercise keyboard and small-screen review, visible subtitles, logo contrast, safe areas, plain English and exact brand spelling. Label subjective checks for human review. A local viewport check cannot establish native phone playback.

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_demo_evidence.py tests/test_campaign_cuts.py tests/test_references.py tests/test_hybrid_timeline.py tests/test_multiplatform_delivery.py
npm --prefix web test -- campaign-media.spec.ts
```

**Exit** — Preserve two independent 9:16 MP4s and their parent mappings. An absent, replaced or unapproved recording stops the demo. An isolated capture of a local test application may exercise provenance mechanics only. The actual product claim remains unverified until a real cleared recording is supplied.

<a id="p5"></a>
## P5 · Bind Yug’s approval to an exact release

**Prompt**

> Implement P5 of docs/superpowers/plans/2026-12-22-avs-engineering.md. Reserve an exact IST slot before review and enforce one campaign policy at individual, bulk, legacy, retry and worker boundaries. Prove that concurrent edits, cancellations, account changes and slot conflicts cannot release stale content.

**Integrate** — `B/scheduling.py`, `B/workflow.py` (decide, authorize_release), `B/delivery.py` (approve_delivery_variant, enqueue_variant_publish), `B/platform_routes.py`, `B/routes.py`, `B/publication_policy.py`, `B/db.py`, `W/features/review/DeliveryVariantsPanel.tsx`, `W/features/publishing/PublisherComposer.tsx`. **New** — `B/release_reservations.py`, `tests/test_campaign_approval.py`, `tests/test_release_reservations.py`, `web/tests/release-review.spec.ts`.

- [ ] Set the approver through a protected, audited workspace configuration using Yug’s verified user ID. Require the existing reviewer permission as well as that ID. Restrict who may change the mapping. On approver or policy change invalidate pending authorizations. Never fall back to the first admin. Deny release if destination identity, policy or approver is missing.
- [ ] Add ReleaseReservation with account, variant, UTC instant, displayed zone, status, expiry and revision. Under an account lock include holds and committed publications in capacity calculations exactly once. Respect pauses and daily quotas by local date. Return an explicit conflict if contested. A preview alone does not reserve a slot.
- [ ] Implement `POST /deliveries/{id}/reserve` and conditional `PATCH` and `DELETE /release-reservations/{id}`. Freeze auto-selected time before review. Consume the same reservation at enqueue without recomputing `next_open_slot`. Editing time or copy requires new approval. Cancelling before claim tombstones pending work and frees capacity atomically.
- [ ] Display playable media, exact account/remote ID, title, multiline caption, hashtags, description, thumbnail, surface, visibility and IST time. Bind the canonical effective payload, thumbnail bytes, source and variant hashes, policy revision and reservation to the reviewer decision. Extend the existing release snapshot with explicit version compatibility. Never include secrets.
- [ ] Derive the campaign from persisted job lineage, including cut and legacy paths. Apply one shared guard to review, set approval, legacy publications, variant enqueue, retry and the last safe point before dispatch. Check current version, file hash, clearance, actor authority, remote identity, approval and reservation. Generic jobs retain existing safeguards.
- [ ] Make edit/cancel versus claim a conditional state transition. Exactly one contender wins. If dispatch won, return a clear in-progress or reconciliation state. Do not promise remote cancellation. A single-account caption change leaves other approvals valid. A master change invalidates all affected variants.

**Required race cases** — Two reservations for the last slot yield one winner. Two workers cannot claim one item. Editing after a claim fails safely. Reconnecting to a different remote ID blocks pending releases. A forged set member rolls back the whole approval transaction. A changed thumbnail alone invalidates approval. Exercise PostgreSQL locking with two separate connections.

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_campaign_approval.py tests/test_release_reservations.py tests/test_release_policy.py tests/test_multi_account_schedules_research.py tests/test_phase_f_publishing.py
npm --prefix web test -- release-review.spec.ts
```

**Exit** — 18:30 Asia/Kolkata persists as 13:00 UTC on the same date. A 00:15 IST reservation consumes the correct local day even though UTC is on the previous date. No approval bypass, silent rescheduling or duplicate reservation survives the negative cases.
<a id="p6"></a>
## P6 · Make distribution restart-safe per account

**Prompt**

> Implement P6 of docs/superpowers/plans/2026-12-22-avs-engineering.md. Complete the existing direct connectors and publication UI using only isolated transport fixtures. Preserve each platform’s own receipt, reconcile uncertain results and make custom thumbnail recovery independent of media upload. Do not exercise a real account.

**Modify** — `B/youtube.py`, `B/instagram.py`, `B/publication_policy.py`, `B/delivery.py`, `B/worker.py`, `B/projections.py`, `W/features/publishing/PublishingPage.tsx`, `W/features/publishing/publishing-types.ts`. **New** — `tests/test_campaign_distribution.py`, `web/tests/campaign-distribution.spec.ts`.

- [ ] Verify provider-specific interface requirements against current official public documentation before adapter changes. Record source/date, scopes, supported fields, limits and unresolved account restrictions. Do not infer current entitlement from the PDF, local constants or fixtures. Preserve the direct connector design.
- [ ] Present S1 as one entry with independent account cards. Use a stable idempotency key per approved release and account. In one transaction consume the reservation, create or recover Publication and OutboxMessage and save audit links. Same key plus changed request is a conflict. Retry must not mint a fresh release.
- [ ] For L1 support explicit thumbnail selection, validated file properties, secure storage and approved hash. Track upload, remote processing, thumbnail application, metadata and requested visibility separately. Where supported, stage privately until prerequisites succeed. Require approval for the exact visibility transition. Never report public success merely because an upload returned an ID.
- [ ] Extend existing encrypted YouTube resumable and Instagram container receipts. Persist progress at each recoverable boundary. Reconcile in-flight operations after timeouts, crash or account loss. Use bounded retries for provably safe operations. Unknown outcomes without a safe resume path require human reconciliation.
- [ ] Show partial completion, blocking reason, next safe action and redacted receipt per target. Handle manual external records as labelled evidence only. Disable full-length Instagram delivery in the ordinary campaign flow. Keep its capability question for the later pilot.

| Injected condition | Required local observation |
|---|---|
| YouTube succeeds, Instagram disconnects | One saved YouTube ID. Only Instagram can resume after matching reconnection. |
| Crash after upload, before worker acknowledgement | Resume from saved operation or hold for reconciliation. No blind second upload. |
| Thumbnail fails after YouTube returns an ID | Retry thumbnail only using the same approved hash and ID. |
| Provider returns a private result for requested public visibility | Show visibility mismatch and hold. No fabricated public URL or completed state. |
| Authorization revoked after enqueue | No dispatch. Show whose action is needed without leaking credentials. |

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_campaign_distribution.py tests/test_youtube.py tests/test_instagram.py tests/test_multiplatform_delivery.py tests/test_release_policy.py
npm --prefix web test -- campaign-distribution.spec.ts
```

**Exit** — Connector-call counts, simulated crash receipts and state transitions prove the local recovery logic. Fixtures remain inside tests. Real OAuth, visibility, account access and provider receipts remain unverified.

<a id="p7"></a>
## P7 · Connect published work to business outcomes

**Prompt**

> Implement P7 of docs/superpowers/plans/2026-12-22-avs-engineering.md. Deliver a workspace-scoped manual enquiry register, response deadlines, incident log and Friday pillar report. Exercise them only with fictional records. Do not scrape inboxes, contact leads, automate replies or select a posting cadence.

**New** — `B/campaign_outcomes.py`, `W/features/campaigns/OutcomesPage.tsx`, `tests/test_campaign_outcomes.py`, `web/tests/campaign-outcomes.spec.ts`. **Modify** — `B/db.py`, `B/campaign_routes.py`, `W/app/AppRoutes.tsx`, `W/api.ts`, `migrations/versions/`.

- [ ] Add enquiry, attribution, call booking, metric snapshot and incident records. Keep contact references pseudonymous, scope access to authorised staff, redact logs, restrict exports and support retention controls. No raw private messages in agent context.
- [ ] Implement `POST /campaigns/{id}/enquiries` plus revision-checked updates. Capture received time, owner, backup, response time, primary creative or unknown source, additional touches, confidence and booking reference. Include “Which video did you see?” and “What does the process look like today?” as prompts for the human responder.
- [ ] Compute a one-working-day deadline using the agreed workweek, holidays, timezone and after-hours rule. Show missing configuration, overdue and unassigned separately. Provide profile-readiness fields for the bio, website, contact path, free 20-minute call and eventual pinned Pillar 1 post. Leave owners and start date unset until confirmed.
- [ ] Implement `GET /campaigns/{id}/weekly` with explicit IST date boundaries. Show enquiries by creative and pillar, unique booked calls, useful comments/messages, profile visits/clicks and views/watch time in that order. Distinguish account totals from attributable events. Missing observations stay unknown.
- [ ] At 15 distinct released creatives show a human editorial decision panel using comparable exposure windows. Group cross-posts under the same creative. Count independent cuts once, preserve the parent relationship and never inflate the original idea inventory. Show unknown sources, sample counts and enquiries per creative. Do not auto-adjust schedules.
- [ ] Record issue date, bank ID, platform, symptom, minutes lost, resolution and evidence. Separate offline issues from actual pilot incidents.

**Acceptance dataset** — Fourteen distinct creatives plus one cross-post still count as fourteen. One new standalone cut unlocks the fifteen-creative panel. Two distinct enquiries, one unattributed, and one rescheduled booking give two enquiries, one unknown and one call. A PROCESS-only response cannot be assigned to a specific pillar. Include weekend, holiday, midnight and cross-workspace cases.

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_campaign_outcomes.py tests/test_migrations.py tests/test_usage_analytics.py
npm --prefix web test -- campaign-outcomes.spec.ts
```

**Exit** — A reviewer can trace a fictional conversation to one primary creative and one booking, see who must respond and understand why a pillar is recommended. Existing cost reporting is unchanged.

<a id="p8"></a>
## P8 · Close engineering and stop before live activity

**Prompt**

> Execute P8 in docs/superpowers/plans/2026-12-22-avs-engineering.md. Review the integrated tree, reproduce local evidence from the final revision, repair defects and rerun affected suites. Produce project/PRE_LIVE_ENGINEERING_SIGNOFF.md with separate engineering and external statuses. Do not start the pilot, unlock spending or claim production readiness.

**New** — `tests/test_campaign_offline_journey.py`, `web/tests/campaign-journey.spec.ts`, `project/PRE_LIVE_ENGINEERING_SIGNOFF.md`. **Review** — `project/SANDBOX_AND_PRODUCTION_READINESS.md`, `architecture/SECURITY.md`, `contracts/RENDER_SANDBOX.md`, `quality/DYNAMIC_VIDEO_E2E_PROOF.md`, `quality/CREATIVE_BENCHMARK.md`.

- [ ] Run a full local journey with an isolated actual API, temporary storage and test-only transports. Exercise the production service boundaries, database, media and browser. Do not let browser route mocks replace the integrated journey. Assert no external traffic and no persistent live queue entries.
- [ ] Cover S1 from its script, S3 from its row, S2’s ending, S15’s save, S33’s TEAM, S25’s recording gate, five distinct private draft records and L1 plus two child cuts. Record local preparation times separately from future provider throughput. Compare script provenance and format mechanically. Real creative quality is still a human question.
- [ ] Inspect final preview and export, missing or silent audio, invalid media, subtitles, denied asset access, changed metadata, permissions, keyboard navigation and mobile layout. Exercise an interrupted render, revoked approval, lost account, midnight IST slot, schedule edit, cancellation, ambiguous upload and deduplicated retry.
- [ ] Verify both migration engines, legacy data and checkpoint recovery. Restore disposable backed-up records and artifact links. Exercise Linux/runsc isolation, resource deadlines, temporary-file cleanup, worker shutdown and retry under the repository’s documented local verification procedure. Do not substitute an unrestricted host renderer for a missing sandbox.
- [ ] Check the complete suite on the final tree. Investigate skips individually. If a required case is platform-specific, attach its result from the corresponding isolated environment. Update active docs, contracts, rollback notes, feature flags and evidence paths. Confirm no prototype controls, fixture records, tokens or real customer data leak into production.
- [ ] Reconcile every row below with the individual AC and LG ledger entries. Give each a local result, external requirement and evidence reference. A fixture-backed local pass never changes a real-provider gate to passed.

```powershell
$env:STUDIO_NO_SPEND = '1'
.\.venv\Scripts\python.exe -m pytest -q tests/test_campaign_offline_journey.py tests/test_no_spend.py tests/test_migrations.py
.\.venv\Scripts\ruff.exe check backend tests quality
.\.venv\Scripts\python.exe -m pytest -q -ra
npm --prefix web run build
npm --prefix web run test:unit
npm --prefix web test
git diff --check
git status --short
```

| Evidence group | Local coverage to attach | Later proof kept open |
|---|---|---|
| AC-01–06, LG-01–07 | Profile/quote parity, scene source and exports, fixture MP4, renderer controls, manual and generic Autopilot regressions | Authorised provider sessions, real coding outputs, sourced discovery and genuine playback |
| AC-07, 13, 15, 16 · LG-10, 13 | Checkpoints, worker recovery, audit, source download, spend caps and operation accounting | Real session recovery, actual cost reconciliation and hosted persistence |
| AC-08–11 · LG-08, 09, 14 | Approval integrity, race results, timezone, receipts, retry counts | Verified organisation accounts, controlled authorised release, remote visibility and timing |
| AC-12, 14, 17, 18 · LG-11, 12 | Tenant isolation, sandbox, media QA, licences, truthful readiness and accessible UI | Hosted isolation and provider permissions, phone inspection and creative review |

### Engineering sign-off format

Record revision and environment, commands and exit codes, expected versus observed behaviour, counts of passed/failed/skipped cases, evidence paths, measured durations and hashes, migration results, remaining defects and their owners. Include a rollback procedure, excluded live checks and the smallest proposed private pilot with a cost ceiling for separate approval. Use actual estimates or label them unavailable.

| Decision | When it applies | What can happen next |
|---|---|---|
| **ENGINEERING OPEN** | Any required implementation, local evidence, security check or regression is missing or failed | Fix the defect or obtain the missing local environment. Keep live work blocked. |
| **ENGINEERING COMPLETE — AWAITING PILOT AUTHORIZATION** | All P0–P8 local deliverables pass on the recorded tree, no unresolved local blockers, and remaining dependencies genuinely require external access or human input | Present the sign-off to the owner. Keep spend and connected actions disabled. |

### Outside this implementation sequence

The future private pilot needs explicit scope, provider and account authorisation, budget, isolated hosting and storage, and human reviewers. Keep the PDF’s account checks, disposable upload, possible visibility change, real sample production, five-draft throughput, phone review, Instagram long-format investigation, actual scheduling and confirmed receipts in a separate register. Private access does not grant public release permission. A public release also needs Yug’s approval for that exact payload and an operational reply path.

The registered 30-video blinded benchmark with three independent reviewers remains a separate quality obligation. The 48-idea bank does not replace it. Posting volume, start date, response owner and backup remain business decisions. **The final action in this plan is writing the sign-off.**
