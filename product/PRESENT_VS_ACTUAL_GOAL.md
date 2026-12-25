# Present vs Actual Goal
## Autonomous Video Studio for Ultrion Tech

**Engineering decision record and completion plan · 22 December 2026**  
Baseline main at f9b8476 · application manifests 0.1.0 · production graph 3.0.0 · migration 0022  
Business brief [Ultrion Tech content pillars and tool test plan](../Ultrion%20Tech%20content%20pillars%20and%20tool%20test%20plan.pdf), Yug, 21 December 2026, pp. 1–13

**Decision — stay in implementation planning.** Preserve the production engine. Add the campaign rules, long-video path and release controls before inviting anyone to run the PDF checklist. The first blocking example is L1. Its six sections total 390 seconds. The current form and API both stop at 180. Connecting a social account cannot resolve that.

**What finished means.** An editor can open any eligible idea, produce a truthful video, revise it, obtain Yug’s approval for the precise release, and see each platform’s confirmed outcome. On Friday the team can answer “Which video brought a business owner into a conversation, who replied, and did they book a call?” A successful upload answers only part of that question.

This is a static assessment. “Present” means a code path or record exists. “Gap” means a conflict was found or a complete workflow was not located in the reviewed paths. “Proposed” describes work to build. No new test results, provider access, account status or live capability are asserted. The checklist in the PDF is future acceptance material. No jobs, account connections, tests or releases were initiated.

## 1. The scope that drives the architecture

The audience is owners and operations and finance heads in Indian manufacturing, pharma, logistics, trading and hospitals. Each piece opens with a recognisable task, offers one useful idea and asks for one action. Use simple English. Retain the exact spelling Ultrion Tech and its approved black logo.

| Buyer question and service | Bank IDs | Default closing action for shorts | Production constraint |
|---|---|---|---|
| Do they understand my problem? · AI Build | S1–S14, L3–L4 | Message us PROCESS | Show where time is lost. Avoid unsupported savings. |
| Can I trust their advice? · AI Strategy | S15–S24, L1–L2 | Save this for your next AI meeting | Give a decision rule, including when to avoid buying. |
| Can they do it? · Product examples | S25–S32, L5–L6 | Message us PROCESS | Real capture of a working feature using fictional data. Skip unavailable features. |
| Will my people use it? · AI Academy | S33–S40, L7–L8 | Message us TEAM | Show a task a team can repeat. |

**Inventory accounting.** Keep 40 vertical originals at 30–60 seconds and eight horizontal originals at 300–420 seconds. Each short has YouTube Shorts and Instagram Reels destinations. Each long has a YouTube standard destination. Plan two or three vertical cuts per long, starting with two from L1. This creates 16–24 possible derivatives. Record them separately from the 48 ideas. A related short is a suggestion, never proof that an existing cut covers the topic. Default the cuts to Instagram and require explicit selection for extra destinations. Keep a full-length Instagram attempt outside normal delivery as a future compatibility question (pp. 2, 7–8, 12).

**Source precedence.** Save the five supplied scripts and their social copy (S1, S15, S25, S2, S33) and the L1 outline and description separately from the other 42 briefs. Preserve explicit endings over pillar defaults. S2 asks for a comment, L1 offers PROCESS or email and S15 asks for a save. S25 must follow the actual recording even when that requires rewriting the supplied line. Show all script changes to the editor. Never silently add a second CTA.

## 2. Present implementation against the goal

Paths below are relative to the repository. Backend filenames are under [backend/studio](../backend/studio/). The [work record](../project/CURRENT_WORK.md) reports offline verification and says the live pilot is next. That assessment predates proof of this campaign’s full workflow. The [product goal](../GOAL.md), [role boundaries](../ROLE_GLOSSARY.md) and [launch gates](../CLOUD_INTEGRATION_AND_LAUNCH_GATE.md) still apply.

| Area | Present evidence | What remains for Ultrion Tech |
|---|---|---|
| Entry | [CreateVideo](../backend/studio/contracts.py#L327) takes topic, brief, audience, region, style, voice and targets. Defaults include US and a general audience. | Add an India campaign preset, source IDs, immutable script/outline revisions and eligibility checks. Keep generic defaults for other workspaces. |
| Duration | [Manual form](../web/src/production.tsx#L262), [Autopilot](../web/src/features/autopilot/AutopilotPage.tsx#L697), [CreateVideo](../backend/studio/contracts.py#L349) and [usage scenario](../backend/studio/platform_routes.py#L92) have 180-second limits. | All eight long briefs exceed this request contract. Extend planning, quoting, assembly and final validation together. |
| Rendering | [Motion service](../backend/studio/media/motion_service.py#L25) and [render service](../backend/studio/media/render_service.py#L98) bound accepted durations. Graph code, timeline dependencies, workers and creative QA already exist. | Keep bounded scene execution. Establish a separate full-program assembly budget, measured total duration and recovery per chapter. |
| Demo integrity | Reference media, timeline and artifact modules supply inputs and dependencies. | A reference alone does not require the real pixels to appear in the final MP4. Add mandatory source spans, human clearance and final comparison. |
| Delivery | [delivery.py](../backend/studio/delivery.py#L160) materialises variants and stores measured properties. [Platform profiles](../backend/studio/platform_profiles.py) distinguish surfaces. | A resized whole master cannot stand in for a standalone excerpt. Add cut selection, new framing, caption timing and independent review. |
| Approval | [Variant and set routes](../backend/studio/platform_routes.py#L264) and [approval records](../backend/studio/delivery.py#L776) include media, metadata, source and schedule hashes. | Bind the campaign to Yug’s verified workspace user ID. Cover all approval paths, thumbnail and exact destination. Recheck at dispatch. |
| Scheduling | Migration 0022, GlobalSchedule, account caps and [slot resolution](../backend/studio/delivery.py#L847) exist. Auto selection can resolve a slot at enqueue before comparing the schedule hash. | Freeze the chosen instant before review. Surface conflicts, edits and cancellation for each pending post. Do not silently move approved time. |
| Publishing | [YouTube](../backend/studio/youtube.py#L571) handles privacy and resumable uploads and [Instagram](../backend/studio/instagram.py) handles staged publication. | Confirm intended account identity later. Channel thumbnail lookup is separate from setting a custom video thumbnail. Complete that action and its recovery. Remote visibility is unproven. |
| Outcomes | Usage analytics, financial records and job events support production accounting. | Add manual enquiry attribution, response deadlines, calls and Friday reporting. A provider receipt cannot identify an enquiry. |

One concrete inconsistency is the manual form’s 180-second Instagram hint versus 900 seconds in the repository’s Reels profile. Neither number establishes current account permission. Separate editorial limits, generation capability and target eligibility. Display the reason for each rejection from the server. Keep current platform policy verification for the authorised integration phase.

## 3. Proposed architecture and technology choices

Keep one application with a web client, API and durable workers. Add campaign-specific policy around the existing graph. Avoid a second orchestration system and avoid hard-coding Yug or Ultrion Tech into generic video production.

~~~text
Campaign bank → immutable brief revision → eligibility and quote
                       ↓                         ↓ blocked reason
             existing Job + graph ← cleared assets and source ranges
                       ↓
          creative plan → authored project → isolated scene renders
                       ↓
          trusted assembly → measured master Version
                   ↙                      ↘
       new cut from source spans       original delivery set
                   ↓                      ↓
             child Version → account-specific DeliveryVariants
                                         ↓
             Yug reviews exact release → scheduled Publication
                                         ↓
                 direct connector → verified remote ID per account
                                         ↓
                manual enquiry attribution → Friday pillar report
~~~

| Layer | Stack and responsibility | Change boundary |
|---|---|---|
| Editor | Existing React 19, TypeScript, Vite, TanStack Query, React Hook Form and Radix | Add a campaign list, brief comparison, cut editor, release calendar and results view. Use API state for permissions and status. |
| Application | Python 3.12+, FastAPI, Pydantic 2, SQLAlchemy 2, Alembic | Add campaign, editorial policy and reporting modules. Reuse workspace authentication, jobs, audit trail and error conventions. |
| Persistence | PostgreSQL with psycopg for hosted use, SQLite for local work, existing LangGraph checkpoints | Store references and state in SQL. Keep heavy files in existing artifact storage with immutable keys. Use private object storage for hosted files. |
| Production | LangGraph 3.0.0 application graph, existing model adapters, managed video coding agent | Creative agent plans, coding agent writes executable video-specific source. Preserve the project and dependencies alongside the MP4. |
| Media | Existing Manim, Remotion, Three.js + GSAP engines inside Linux gVisor/runsc. FFmpeg and ffprobe for trusted assembly and inspection | Prefer Remotion for timed text, recordings and office examples. Use other engines when the scene needs them. Never run generated code in the API process. |
| Distribution | Existing database-backed workers, HTTPX connectors, OAuth, timezone data | Keep direct YouTube and Instagram integrations as the recommended answer to the PDF’s connector question. Add no intermediary until a concrete capability gap warrants one. |
| Operations | Job events, audit records, usage analytics, private storage, backups and HTTPS | Correlate idea, version, variant and publication IDs. Exclude tokens, private messages and raw customer files from logs and agent inputs. |

Stack references include [Python dependencies](../pyproject.toml), [web manifest](../web/package.json), [sandbox contract](../contracts/RENDER_SANDBOX.md) and [project artifact contract](../contracts/VIDEO_PROJECT_ARTIFACT_CONTRACT.md). Graph 3.0.0 is the application workflow version.

## 4. Build the campaign and production path

### A. Make the content bank the starting screen

Create a reviewed, versioned JSON seed from pp. 2–11. Store the source page, idea ID, pillar, audience, title, opening, main point, screen direction, related IDs, source mode, script or timed outline, caption, hashtags, description, CTA and footage requirements. Preserve paragraph breaks. Import by workspace, campaign and idea ID. Reimporting identical content does nothing. Changed content creates a new revision without overwriting edits or queued releases.

Give the editor filters for pillar, format, readiness and missing evidence. Opening S3 shows its row and the four input fields that drive script generation. Opening S1 shows its supplied wording and a comparison against any rewrite. Opening S25 exposes the required capture before generation. Bulk draft creation must show per-item quotes, missing assets and eligibility. It must never imply bulk approval. Keep discovery and automatic posting off for this curated bank.

### B. Resolve long production end to end

1. Introduce a versioned production profile for short, long and cut. Return allowed aspect, duration range, target combinations and blocking reasons from the API. Reuse it in manual creation, Autopilot, usage estimation and server validation. Preserve old request semantics for existing clients. Keep Shorts constraints scoped to Shorts.
2. Store a program timeline in integer milliseconds with ordered chapter IDs, narration beats, source spans, scene budgets and transition overlap. Validate that the total equals the intended program after overlaps. Estimate narration, generated code, render time, storage and repair allowance before enqueue. Reject unsupported budgets explicitly.
3. Pass the same voice, glossary, logo asset, typography and example data through all chapters. Have the coding agent author the scenes. Split expensive chapters into smaller scenes within existing renderer limits. Persist source, audio, captions and scene outputs keyed by their input hashes. A changed narration beat invalidates the affected timing and downstream assembly.
4. Normalize frame rate, resolution, audio format and colour settings before joining. Assemble in a trusted worker with a separate whole-program resource ceiling. Rebase captions to the master clock, mix narration and music, and measure the actual output. Hold a shortfall, overrun, gap or missing audio for repair. Never pad a failed segment with blank frames.
5. Create one immutable master only after assembly. Preserve completed scenes on interruption. Retry failed work within the approved budget. A new master needs fresh review and leaves the old version traceable.

**L1 as the design reference**

| Clock | Content | Production direction |
|---|---|---|
| 0:00–0:30 | Choosing a tool before choosing work | Open on an office task, then show the buying decision. |
| 0:30–1:30 | List five repeated tasks | Build a readable list and carry the same examples forward. |
| 1:30–3:30 | Score frequency, time and consequence of error | Reveal columns one at a time. Label example values as illustrative. |
| 3:30–5:00 | Choose supplier invoice entry | Show why review is practical and who checks mistakes. |
| 5:00–6:00 | One team, four weeks, one metric | Show a measurement plan without claiming a result. |
| 6:00–6:30 | PROCESS or contact email | Keep the supplied description and legible black logo on a light background. |

### C. Enforce genuine product footage

For S25–S32 and L5–L6, require a product owner to identify the working feature, recording version, approved time ranges and fictional dataset. Keep client material blocked by default. Any exception needs documented written permission and a separate review. An unavailable feature moves to skipped with a reason. A missing recording moves to awaiting footage. Neither state should trigger generation.

For S25, mark the invoice, extracted fields, uncertain field and human review on the source timeline. If the product never flags uncertainty, remove the claim and reconsider whether the idea is still accurate. Preserve mistakes. Permit crops, zoom and callouts that leave the actual UI visible. Assemble required evidence spans from the original recording in the trusted compositor. Show source and final timestamps side by side for sign-off. Generated replacement interfaces cannot satisfy a required span.

### D. Make cuts independent editorial objects

The editor selects a sentence-aligned range and previews it in 9:16. For L1, start with a 30–60 second explanation of scoring within 1:30–3:30 and a second excerpt on choosing the invoice task within 3:30–5:00. These are candidate windows. Choose precise boundaries after narration exists. Recompose tables for vertical reading, retain actual screen content, retime subtitles and supply a complete opening and one closing action. Store the parent version, source ranges, crop decisions and new audio. Each cut gets its own MP4, caption, approval and receipt. Flag descendants for review if the parent is superseded. Never change a released cut in place.

## 5. Release design and failure handling

**One editorial entry, separate platform outcomes.** For S1 the editor opens one review page with the real MP4 and two destination cards. Each shows the connected account name and stable remote ID, final caption with line breaks, visibility, scheduled IST time and preview. For L1 add the YouTube title, description and custom thumbnail. A phone preview should show subtitle safe areas and logo contrast. Actual device inspection remains a later human step.

1. Allowlist the organisation’s account IDs per campaign. A connection belonging to the right user can still point to the wrong channel. Block unknown accounts and show which account needs attention.
2. Resolve the slot in Asia/Kolkata and persist its UTC instant before approval. Reserve it transactionally against account capacity. A lost reservation returns a conflict with a new proposal. Leave cadence unset until the owner decides.
3. Require Yug’s configured user identity on individual, bulk and legacy release paths. Fail closed if no approver is configured. Record the source version, final media hash, caption and hashtags, title, description, thumbnail hash, account, surface, privacy and exact time. Show the effective payload before signing off.
4. In one transaction, validate approval, reserve the publication and write the durable work item. On dispatch, recheck current approval, account identity, media, time and cancellation state. A changed caption or time revokes the affected approval. A media revision invalidates every affected destination.
5. Allow edits and cancellation until a worker claims the release. Use a conditional state update so a worker and editor cannot both win. After handoff, show the actual remote state or “outcome unknown” until reconciled. Do not promise remote deletion.
6. Persist resumable session or container references securely. After an ambiguous response, reconcile against the known remote operation before considering retry. If YouTube succeeds and Instagram disconnects, retain the YouTube receipt and recover only Instagram. If a thumbnail step fails, retain the video ID and retry only that step. Show partial completion until required metadata and visibility are confirmed.

**Public access is a separate dependency.** The PDF raises possible YouTube visibility restrictions and Instagram account requirements. Record those as unresolved external questions. Confirm permissions and actual visibility only in a later authorised phase. A private upload does not establish public reach. If an owner later elects manual publication, record an external receipt separately after the same human review. It cannot count as proof of automatic delivery.

## 6. Proposed persistence and API changes

Use additive Alembic migrations after 0022. The names below are design proposals. Reuse Job, Version, Artifact, Account, DeliveryVariant, DeliveryApproval and Publication. Keep their current ownership and immutable history.

| Proposed record | Minimum fields and invariant |
|---|---|
| Campaign | workspace, name, audience, timezone, approver user, allowed accounts, brand artifact, reply owner, policy revision. No release while required fields are missing. |
| Idea and IdeaRevision | unique campaign + bank ID, pillar, source page, revision number, structured payload, content hash. Link jobs to a fixed revision. |
| EvidenceSpan | artifact hash, in/out milliseconds, demonstrated claim, clearance, reviewer, permission reference. Validate ranges against measured source duration. |
| ProgramSegment | job, chapter, ordinal, planned and actual timing, input hash, output artifact, state, attempt. Reuse only matching inputs. |
| CutSource | child version, parent version, ordered source ranges, framing and caption offsets. Reject circular dependencies. |
| Release reservation | account, UTC instant, format, variant, revision, state, expiry. Check capacity under lock. Extend existing approvals with any missing release fields. |
| Enquiry and attribution | workspace, pseudonymous contact reference, received time, owner, reply due, first reply, call booked, source publication or idea, confidence. Permit unknown source. |
| Metric snapshot and issue | publication, period, source, metric values. Separately store issue date, bank ID, platform, symptom, minutes lost, fixed status and evidence. |

Add routes under the existing versioned API prefix. Authorise every lookup by workspace and role. Require idempotency keys for commands and revision checks for edits. Reject stale writes with a conflict response and the current revision.

| Proposed operation | Result |
|---|---|
| POST /campaigns/{id}/ideas/import | Preview added, unchanged, conflicting and incomplete rows before committing. |
| POST /ideas/{id}/prepare | Return the resolved brief, required assets, eligible targets, quote inputs and blocking reasons. Submit through existing job creation. |
| POST /versions/{id}/cuts | Save a child production request with source ranges and independent editorial metadata. |
| POST /deliveries/{id}/reserve | Return a frozen target and time for the existing approval flow. |
| PATCH or DELETE /release-reservations/{id} | Invalidate stale approval or cancel pending work, preserving audit history. |
| POST /campaigns/{id}/enquiries and GET /campaigns/{id}/weekly | Capture a manual lead and return weekly totals, sources and overdue replies. |

Roll out behind workspace capabilities. Existing jobs retain their original contracts. Seed only the selected workspace. Disable new campaign creation independently from draining queued work. Preserve receipts, source artifacts and approval records through rollback.

## 7. Complete the enquiry loop

Before public release, assign a human reply owner and backup. Confirm the profiles identify the businesses Ultrion Tech helps, link to ultriontech.com and provide PROCESS and contact@ultriontech.com. Pin the strongest Pillar 1 example when available. Keep these as human operating tasks with an owner and completion date.

The responder asks “Which video did you see?” and “What does the process look like today?” Record the answer and offer a free 20-minute call on one process. Calculate the one-working-day deadline using an agreed business calendar in IST. Flag unassigned and overdue items. Start with manual entry. Store only the minimum contact reference needed for follow-up. A PROCESS message alone cannot distinguish Pillar 1 from Pillar 3.

| Friday review order | Counting rule |
|---|---|
| 1. Enquiries by video and pillar | Count distinct enquiries, link one primary source and show unknowns separately. Keep other touches as context. |
| 2. Calls booked | Count unique bookings and show how many enquiries reached a call. Exclude reschedules from new bookings. |
| 3. Messages and useful comments | Tag substantive process questions separately from reactions. Do not count every comment as a lead. |
| 4. Profile visits and website clicks | Keep account-level values separate where a post cannot be identified. |
| 5. Views and watch time | Show by platform and reporting window. Missing observations remain unknown. |

At 15 published videos, review conversations by pillar alongside number of videos and days live. Under the proposed counting rule, one creative released on two platforms counts once, with two receipts. A distinct standalone cut counts once and keeps its parent link. Compare enquiries per published creative over comparable exposure periods. Show raw counts and unknown attribution before changing the mix. Give more space to the pillar starting conversations. Leave the decision with the owner.

## 8. Recommended delivery sequence

| Order | Owner and implementation package | Evidence required before moving on |
|---|---|---|
| 1 | Product + backend · define campaign policy, approver, source modes, duration contracts and migration design | All 48 IDs mapped, six supplied inputs preserved, exception rules documented, long requests representable across quote and creation. |
| 2 | Media + backend · chapter planning, trusted assembly, recoverable artifacts and full-program resource accounting | L1 has a complete 390-second path from request through final validation. No dependency on one oversized scene. |
| 3 | Editor + media · bank UI, authentic footage controls, child cuts and caption review | S3 requires no supplied script, S25 cannot bypass footage, L1 can yield two independently reviewable cuts. |
| 4 | Backend + frontend · approval policy, thumbnail lifecycle, account restrictions, schedule changes and recovery | Every release route enforces the same policy. Partial failures have a visible recovery path. |
| 5 | Operations + product · enquiry register, incident log, Friday report and profile readiness | A responder can trace an enquiry back to a creative and a booking without double-counting cross-posts. |
| 6 | Engineering lead · reconcile implementation with [acceptance](ACCEPTANCE.md) and [hosted readiness](../project/SANDBOX_AND_PRODUCTION_READINESS.md) | Document remaining external dependencies, estimated spend, stop conditions and explicit authority for the next phase. |

**First engineering change.** Start with the shared production profile and usage estimate. Trace every consumer of target duration through the graph and renderer contracts. Define the difference between program length and scene length before changing any numeric limit. This removes the highest-impact design conflict and gives the editor, scheduler and media worker a common contract.

### Future evidence register — deliberately deferred

The following maps PDF pp. 11–13 to later evidence. None of these activities is authorised by this document.

| Later question | Evidence to retain |
|---|---|
| Are both organisation accounts eligible? | Account IDs, permission state and actual visibility result for a separately authorised disposable YouTube upload. Public transition requires separate approval. |
| Can AVS create the required formats? | S1 supplied script, S3 row-only comparison, L1 measured horizontal master, two child cuts, five private drafts in one day with individual queue, render, review and total times. |
| Does editorial control hold? | Yug’s decision on exact media and copy, blocked unauthorised release, phone inspection of subtitles, punctuation, line breaks, hashtags and black logo. |
| Does delivery work? | One short with two receipts, long YouTube release with thumbnail, separate Instagram long-format finding, intended and actual IST timestamps. |
| Does recovery work? | Disconnection error, deduplicated retry, schedule edit and cancellation history, issue log with minutes lost and resolution. |

The wider AVS launch still requires the repository’s LG-01–LG-14 and AC-01–AC-18 evidence, hosted isolation, real runtime coding and rendering, cost reconciliation, recovery and the registered 30-video blinded benchmark with three independent reviewers. The 48 campaign ideas do not automatically satisfy that benchmark. Keep the no-spend lock in place.

**Decisions left open.** Yug or the business owner must name the responder and backup, confirm the approver identity and organisation handles, and choose cadence and start date after later evidence. Engineering should give a private-phase date only after the implementation dependencies and available hosting are known. Direct connectors are the recommended design. No launch date, daily quota or live approval is assumed.

