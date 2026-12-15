# Autonomous Video Studio — Product-Wide UX Redesign Blueprint

**Status:** Design specification for review; no builder instructions and no code changes  
**Date:** 14 December 2026  
**Basis:** Current attached AVS repository snapshot, supplied screenshots, and cited UX research  
**Boundaries:** Redesign every active user journey; preserve production, budget, security, approval, and publishing contracts. The full AI editor/Hyperframes-style editing redesign remains a separately scheduled scope. Improve navigational integration of the existing editor without rearchitecting it here.

## 1. Design thesis

AVS should feel like an intelligent video studio rather than a monitoring console for AI microservices. A new user should understand five things without external documentation: where their videos are; what is happening; what they must decide; how much they might spend; and what to do once a video is ready. Advanced users must retain model, reasoning-effort, style, execution, budget, diagnostics, and provider control, but advanced configuration must not dominate first-run screens.

**Experience targets:**
1. A creator can start a video from Home in one deliberate action; not through multiple setup resources.
2. Every video and project can be recognized, renamed, searched, and resumed.
3. A production running for 5–10 minutes provides trustworthy status, elapsed time, and last meaningful activity; it never implies fake percentages or ETA.
4. Every ordinary failure includes an explanation, next action, and preserved form state where appropriate.
5. A viewer can distinguish waiting for approval, approved, scheduled, published, failed, and blocked.
6. Settings, financial information, model selection, and diagnostics have role-appropriate hierarchy.
7. Desktop, tablet, mobile, keyboard, zoom, reduced motion, and screen reader behavior are explicitly designed.

## 2. Source-grounded issues that directly influence design

- `web/src/projects.tsx` renders project name + style only; no rename, filtering, thumbnails or last-activity state. Project name can be changed by `PATCH /projects/{identifier}`, but it accepts the full `CreateProject` shape and replaces settings (`backend/studio/routes.py`). Propose a targeted rename endpoint or partial update schema.
- `backend/studio/projects.py:standalone_project()` falls back to **Untitled video**. `web/src/production.tsx` also uses that fallback when a user creates a project to attach references. `web/src/ui.tsx:JobTable` has its own fallback. Resolve both project and video display names with persistent, editable metadata and deterministic provisional titles.
- `web/src/overview.tsx` places five stage columns in a narrow panel and renders every provider in a long readiness list. Primary work and decision cards must move above optional provider inventory.
- `web/src/production.tsx` currently exposes reference upload only after creating a project. Preserve reference access while hiding project mechanics: use a workspace-scoped draft/asset session that is promoted to a project on submit, or an equivalent safe lifecycle with cleanup. This requires deliberate API work; do not fake it in the UI.
- `web/src/production.tsx` includes preset, specialist-agent, model, render and budget settings behind multiple native disclosures. Reorganize into a guided primary path and an explicit advanced configuration page/drawer; keep all existing settings expressible.
- `web/src/operations.tsx:ConnectionEditor` resets fields on failure; preserve appropriate nonsecret inputs after errors and never expose stored credentials.
- `web/src/usage.tsx` mixes multiple cost bases, a small SVG daily chart, cost scenarios, and detailed ledger data. Split overview from forecasting and records, clearly label actual/estimated/reserved/unpriced.
- `web/src/review.tsx` shows preview, live events, scene tasks, production records, plan, editor, narration and publishing in one long document. Reorganize by the job's current task and put technical evidence in a diagnostic panel.
- `web/src/overview.tsx:LibraryCard` fetches full video details for thumbnail information for each item. Return card metadata (safe thumbnail, title, status) with list API and lazy-load detail view.
- `web/src/app.tsx` already has notifications, toast queue, polling and permission-based routes; the redesign is refinement and consolidation, not a replacement of those systems.
- `backend/studio/agents/events.py` already emits `display_title`, `summary` and `action_required`, while job SSE has connection heartbeats. These can inform semantic activity; a heartbeat alone must never be presented as proof of work progress.
- `design/DESIGN.md` already establishes Geist, deep teal, neutral surfaces and responsive intent. Retain and strengthen that identity rather than starting with unrelated colors.

## 3. User roles, objects and permissions

**Creator:** Initiates productions, edits drafts, checks progress, reviews scripts if allowed, requests changes, accesses own/workspace videos according to policy.  
**Reviewer:** Checks output and makes approval/revision decisions within authorization.  
**Administrator:** Configures providers, model defaults, organization limits, team, usage and diagnostics.  
**Publisher:** Prepares and publishes approved media within the existing release authorization rules.  
These are UX personas, not permission grants. Always use the actual server-derived roles and enforce permissions server side.

**Project:** A collection that can contain references, a brief, related jobs/videos and later versions. **Video:** A production with user-visible title and lifecycle. **Version:** One rendered output plus associated artifacts and approval linkage. **Job/run:** Operational execution record; keep visible only as support metadata unless debugging.

### Navigation recommendation

Global topbar: workspace label, context-sensitive search (when implemented), notifications, account menu.  
Primary sidebar: prominent **Create video**, **Home**, **My videos**, **Projects**, **Needs review**, **Publishing**.  
Secondary: **Autopilot**, **Skills**.  
Management: **Connections**, **Usage & costs**, **Settings** (role-appropriate).  
Technical events: **Activity** inside video production and **Diagnostics** under admin settings; preserve redirect/alias for existing `/jobs` or bookmarks. Do not silently break deep links.

Roles should determine destinations, but not silently hide a current action's failure explanation. Unauthorized actions must be disabled/absent with accurate server response and no fake readiness.

## 4. Visual language & component tokens

### Brand and color

Use existing Geist Variable and deep-teal accent. Proposed initial tokens for design exploration (must pass contrast checks before implementation):

| Token | Candidate | Purpose |
|---|---|---|
| Canvas | `#F7F8F5` | Work surface |
| Surface | `#FFFFFF` | Panels and lists |
| Primary text | `#1B2926` | Reading and headings |
| Secondary text | `#52646E` | Supporting copy |
| Divider | `#DCE4E7` | Structural separation |
| Primary action | `#185C54` | Create, approve when appropriate, main submit |
| Primary hover | `#10463E` | Interactive response |
| Active/progress | `#255B79` | Running status, not error |
| Success | `#146047` | Ready/success state |
| Warning | `#75530F` | Attention, delays |
| Error | `#A12F36` | Confirmed failure |
| Player background | `#14232B` | Video-centric presentation |

Avoid giant colored cards and colored metric tiles. Let hierarchy come from typography, content and whitespace. Reserve colored surfaces for small, meaningful state indicators and specific interventions. Never rely solely on color: pair icon + text.

### Layout and density

- Base spacing increments: 4, 8, 12, 16, 24, 32, 48 px; no arbitrary 19/27/39 px gaps.
- Sidebar: approximately 224–240 px desktop, compact/drawer navigation tablet/mobile. Content width normally capped near 1,440–1,520 px, with task-specific wider video/editor views.
- Default text: 15–16 px for running body; 13–14 px for noncritical metadata, not 11 px; clear heading hierarchy around 28–36 px for page title, 18–22 px for sections.
- Touch targets: design target 44 px for important buttons and menus; visible keyboard focus and sufficient target separation.
- Border radius: 8–12 px for panels; consistent. Borders should indicate structure, not outline every object.
- Responsive: 1440/1280, 1024, 768, 390, and 320 px widths; test 200% zoom and landscape mobile. Avoid nested horizontal scrolling except deliberate tables and timeline.
- Motion: 120–180 ms subtle interactions, reduced-motion fallback; never infinite animation presented as meaningful progress.

### Shared components (proposed)

`AppShell`, `PageHeader`, `SectionHeader`, `MediaCard`, `ProjectRow`, `VideoRow`, `ResourceSearch`, `FilterBar`, `StatusLabel`, `StatusMessage`, `ActivityFeed`, `ProgressTracker`, `TimeEvidence`, `InlineRename`, `InputField`, `FormErrorSummary`, `ProviderCard`, `ConnectionSetupDrawer`, `ModelSelect`, `CostEstimate`, `BudgetIndicator`, `NotificationCenter`, `EmptyState`, `ErrorState`, `Skeleton`, `ConfirmationDialog`, `PermissionAwareAction`, `VideoPlayerFrame`, `ReviewDecisionBar`, `PageTabs`, `DiagnosticsPanel`. Keep these conceptual and implement with the actual existing stack as appropriate; no unnecessary library migration.

## 5. Global interaction laws

1. One primary action per functional region. Actions are verbs, not naked icons or obscure arrows.
2. Each button has default, hover, focus, pending, disabled, success/error response. Pending actions prevent duplicates using backend idempotency; no optimistic claims for irreversible actions.
3. A changed value displays a save affordance or explicitly says when saved automatically. Server confirmation determines success.
4. Forms retain valid non-secret values after failed requests. Secret credentials are never replayed; reconnection UI should distinguish unchanged stored secrets from blanks.
5. User edits a name inline with edit icon on focus/hover plus a visible **Rename** context menu action; Enter to save, Escape to cancel; max-length guard; explicit saving state.
6. Every zero-data page explains why empty and offers the next relevant action. No fake sample projects in live production.
7. Every async page uses loading skeleton or clear state; every failed fetch offers **Try again**; disconnected live updates show last refreshed time.
8. Critical or recoverable errors persist inline until resolved. Toasts are confirmations, not the sole location of decisions.
9. Use accordions only for truly secondary context. Important settings in tabs, dedicated subpages, segmented selectors or task panels. No large wall of collapsed arrows.
10. Names, statuses, amounts, labels and dates have centralized formatting and user-language dictionaries; raw enums stay in debug views.

## 6. Detailed screen specifications

### 6.1 HOME `/`

**Question:** What requires my attention, and how do I start or continue?

**Desktop layout order:**
1. Header `Your studio` and prominent Create video action. One-line helpful subtitle, no oversized empty hero.
2. Compact three-part state summary, for example Creating / Needs review / Needs attention, each actionable. Do not include published as a dominant KPI unless relevant to the user's workflow.
3. Main column (approximately 2/3): **Continue working** (three to five video rows with thumbnail, name, latest stage, elapsed/updated); **Needs your review** (conditional); **Recent videos**.
4. Side column (1/3): **Studio readiness** (only required provider availability, link to Connections), **Autopilot** summary and next run, **Spending** (admin only) with explicit accounting basis.
5. Optional compact production overview showing grouped counts (Queued, Creating, Reviewing, Ready/Publishing), NOT five cramped Kanban columns.

**Responsive:** Summary cards stack or become two-up; side panels move after work lists; mobile CTA remains visible, no content clipped.

**States:** New workspace gets one clear start card; empty review is hidden rather than showing 0 repeatedly; provider unavailable yields actionable message only if the current workflow needs it.

**Data:** Aggregate counts should be based on a properly paginated full workspace query, not only a limited recent page. Introduce a `home-summary` backend view if necessary.

### 6.2 MY VIDEOS `/videos` (legacy `/library` and `/jobs` retained through redirects)

**Question:** Where is my video, and what can I do with it?

**Toolbar:** Search all videos (server-side), status filters (All, Creating, Needs review, Ready, Published, Failed), Sort (Last updated, Created, Name), Grid/List toggle, New video.

**Grid card:** Actual cover frame (or authored placeholder), edited title, correct format/duration if known, stage badge, updated time and overflow menu (Rename, Open, Duplicate if supported, Move to project if supported). A card action must not show unsupported operations.

**List row:** Title + small thumbnail, stage, project, updated, destination (if published), overflow menu. Keyboard accessible; no N+1 full detail requests for thumbnails.

**Naming:** New video with topic uses sanitized topic-derived title. Explicit title overrides. Topicless videos use `New video — 14 Dec` or similar provisional label, visibly editable. Generated story/video title may become a *suggestion* only if the user has not renamed manually; never overwrite a human-edited name. Enforce workspace uniqueness only if the product intends to; don't quietly append meaningless numbers.

**Deleted/archived?** Design the UI state but do not promise deletion or archive until backend retention, approvals, and artifact cleanup policies are decided.

### 6.3 PROJECTS `/projects`

**Question:** How are my video series and references organized?

**Desktop:** Header and create button; search/sort; grid/list toggle. Grid: representative media, project name, short description, number of related videos, latest meaningful activity, action menu. List: name, recent video/updated, style if useful, owner if collaboration is supported. A project is a collection, not merely another rendition of a job.

**Project detail:** Hero title with visible inline rename and project actions; 3–4 tabs: **Overview**, **Videos**, **References**, **Project settings**. Editor entry may exist as clearly labeled action for current implementation. Overview: brief, main reference previews, latest videos, defaults, compact budget info.

**Backend:** `PATCH /projects/{id}/name` with `{name}` or non-destructive partial patch; log rename, validate and return canonical name. For video job title, introduce independently editable display metadata (a dedicated video title patch) without mutating creative spec or approved media hashes.

### 6.4 CREATE VIDEO `/create`

**Question:** How do I make the video I imagine without understanding infrastructure?

**Step 1 — Idea:** Clear choice `I have an idea` / `Find an idea for me`; creative topic/brief; optional title; audience, language, intent. If topicless discovery uses Autopilot, present one-off discovery and recurring rules as distinct decisions. Never make automation scheduling the only route to topic discovery.

**Step 2 — Look and sound:** Visual style cards with static image and accessible preview (hover is enhancement, not sole access), aspect ratios/targets, reference uploads including images and clips, role/guidance per reference, voice selection and audition, duration. Upload state must be real (progress if bytes measurable), failure preserving other selections. Use a draft asset session so user never has to manually create a project just to add references.

**Step 3 — Production setup:** `Recommended` and `Custom` selector. Recommended chooses currently verified providers, configured price policy, and appropriate presets; disclose actual choices in summary. Custom exposes research provider/model/effort and coding provider/model/effort, supported skills, render/scene settings, concurrency, agent orchestration overrides, and other existing knobs in organized tabs or a full advanced panel. Unsupported or untested providers clearly indicated. No forced technical jargon in Recommended.

**Step 4 — Review and start:** Video summary (title, duration, style, voice, references, outputs, providers), script-review policy, publishing approval policy, current connections, cost quote (range with uncertainty), hard maximum budget/authorization, and single clear **Create video** action. The separate preflight and quote service operations should run with visible feedback, while retaining server-side checks and fresh quote validity. If a quote expires after a change, explain which changed settings require recalculation.

**Post-submit:** Navigate to the exact video production page after server acceptance; show idempotently queued state, no duplicate jobs on refresh. Persist drafts safely; avoid storing credentials. If automatic project creation is employed, draft cleanup and retention must be explicit.

### 6.5 VIDEO PRODUCTION `/videos/:id` (legacy `/jobs/:id` alias)

**Question:** Is my video progressing and what happens next?

**Header:** Editable title, current status, elapsed time, project link, safe actions (Cancel if supported, Retry only if allowed; no misleading buttons).

**Main desktop layout:** 2/3 left: current phase panel with actual task name and meaning, progress stepper, most recent meaningful activity with timestamp, recent achievements, preview or storyboard when available. 1/3 right: current configuration summary, budget status, approvals/action-required card.

**Below:** Human-readable chronological activity feed with categories and time, readable stage milestones, scene progression where measured; tabs `Overview`, `Script / creative plan`, `Versions`, `Activity`, `Technical details` (admin/operator). For ready videos, preview/review becomes primary content, rather than putting a stale progress panel above it.

**Status evidence:** SSE connection, worker heartbeat, and meaningful production event are separate fields and must be independently conveyed. `Connected to updates` does NOT imply `Still rendering`. If progress is indeterminate, show current task + elapsed duration + last meaningful update; do not invent 63% or `2 min remaining`. If a measurable stage has n completed of m units, show `8 of 12 scenes rendered` and stage-local progress.

**Stalled detection:** Build observability predicates based on historically calibrated task durations and worker lease health. Do not equate 5 minutes without an event with failed. Show `Taking longer than usual` only when evidence supports that comparison. Present recovery only when confirmed safe and authorized.

**Notifications:** Review-ready, blocked, render-ready, failed, published; one notification per meaningful event, grouped and deep linked, with opt-in sound and quiet hours.

### 6.6 NEEDS REVIEW `/review`

**Question:** What decision is waiting for me?

**Queue:** Actionable cards/rows with thumbnail, title, creator, requested decision type, submitted time. Distinguish `Review creative plan` from `Review finished video`. Optional batch metadata is fine, but never batch approve unique video outputs without appropriate review.

**Video review:** Large actual player and version selector; concise summary of automated checks; compare versions only if available; approval and **Request changes** fixed in a clear decision bar. Revisions get a human-readable comment field, optionally scene-specific when supported. Confirmation shows what approval authorizes and preserves existing exact-version/hash approval rules.

**Only then:** Detailed script, scene list, narration assets, production evidence, provenance and tech diagnostics accessible by appropriate tabs.

### 6.7 PUBLISHING `/publishing`

**Question:** Where can my approved video go and what is its publishing state?

**Sections:** Ready to publish, Scheduled, Published, Needs attention. Distinguish export-only target from a connected platform. Composer displays actual thumbnail/video, destination, title/caption, privacy, planned publication time and timezone, platform-specific warnings, and a confirm step if action is externally visible.

Show post link after confirmed remote publishing. Keep approval hash and authorization gating; don't let cosmetic controls bypass it. Failures get specific reconciliation/retry states, never imply a post was published solely because API accepted a request.

### 6.8 CONNECTIONS `/connections`

**Question:** What capabilities do I have and how do I connect what is missing?

**Top:** `Your studio is ready to create videos` or a specific missing dependency. Readiness based on selected/default workflow, not every optional provider. Group cards: Creative AI, Video production, Voice & audio, Publishing platforms. Within a group show connected/verified/needs test/not configured/unavailable as distinct states.

**Provider card:** Logo or letter mark, name, short purpose, account info if safe, verified time, capability tags, `Connect`, `Configure`, `Test`, `Disconnect` actions as supported. No walls of accordion summaries.

**Configuration panel/drawer:** short provider-specific instructions, securely entered credentials, live validation feedback, model catalog (fetched capabilities where available), model selection and reasoning effort, budget implications and test result. Show sensitive entries as configured/not configured; never echo secrets. Keep model defaults in separate `AI defaults` tab, not above connection cards. Raw provider IDs and limits in `Advanced` only.

**Status names:** `Not connected`, `Connected — not tested`, `Verified`, `Test failed`, `Unsupported for this action`; don't collapse these into `Ready`.

### 6.9 USAGE & COSTS `/usage`

**Question:** How much did I spend, on what, and what might I spend next?

**Tab 1 Overview:** date range and timezone; primary cost KPI; reserved budget; unpriced usage indicator; spend over time chart with accessible table; by-video, by-provider and by-stage breakdowns; clickable top-cost videos. Each KPI specifies source `provider reported`, `observed`, `estimated` or `reservation`; never double count.

**Tab 2 Budget & forecasts:** caps, remaining headroom, estimated monthly spend with methodology and confidence, scenario planner (existing backend), quote accuracy with sample counts. Never present low-confidence prediction as guaranteed spend.

**Tab 3 Records:** sortable/filterable ledger, amounts/units/source/created at, CSV export. User-visible descriptions first, technical identifiers on demand.

**Chart quality:** Replace tiny fixed-height SVG with responsive chart/table, readable axis labels, hover/focus tooltips, empty and no-data states, legend and unit clarity. Show exact time range; honor local timezone while explaining budget enforcement timezone.

### 6.10 SETTINGS `/settings`

**Question:** How do I configure the workspace safely?

Settings landing categories: **Workspace** (name and preferences), **Team & access**, **Spending limits**, **Production defaults**, **Notifications**, **Advanced diagnostics** (administrator only). Each category has a clear header, plain-language help, saved state, and scoped save/cancel. Operation health, raw readiness report, queue leases, audits, and infrastructure numbers belong in diagnostics.

Security and budget modifications should include confirmation when risk is nontrivial; explain which changes affect current versus future jobs. The UI must never claim that a setting was applied if API validation failed.

### 6.11 AUTOPILOT `/autopilot`

**Question:** What will AVS discover and create without me?

At-a-glance schedule, next run, active rule count, recently proposed topics, created videos, cost usage. Rule editor: `When to look`, `What interests me`, `How many videos`, `Budget and approval`, `Video style`. Preview a natural-language rule summary before saving. Distinguish one-time topic discovery from a recurring scheduled rule. Expose source provenance and freshness when topics are suggested. A paused rule must be visibly paused; don't claim it ran successfully without job evidence.

### 6.12 SKILLS `/skills`

**Question:** What does a skill improve?

Skills catalog categorized by creative purpose (Storytelling, Visual quality, Research, Audio, Format/platform). Every card: benefit, recommended task, compatibility with selected agent, installed/enabled state, primary action. Detailed version history and install/security reports exist in an administrator view; never hide important security warnings.

### 6.13 NOTIFICATIONS `/notifications`

**Question:** What changed and which actions remain?

Tabs `Needs action`, `Updates`, `All`; groups by video and event; clear timestamps, one destination per item, mark-as-read and clear read where supported. Keep unrecoverable/unresolved failures persistent at the relevant video. Avoid 25 unread duplicates from low-level events. A closeable toast does not substitute for inbox persistence. Preferences allow on-screen notifications, optional sound, quiet hours, event selection if supported.

### 6.14 SIGN IN & FIRST RUN

Keep login simple and accessible. Workspace slug should only require explanation when necessary for the user's environment. After login, show a brief readiness checklist if first-run setup is incomplete; otherwise go directly to Home. Do not bury the next action under generic onboarding tour cards. Account menu must reveal roles and workspace without truncation problems.

## 7. Unified state & feedback contract

**Project/video status UI map (presentation, not backend rename):**

| Backend examples | User language | Tone | Main action |
|---|---|---|---|
| `queued`, `discovering` | Waiting to start / Discovering an idea | neutral/working | View progress |
| `researching`, `scripting`, `spec_validation` | Researching / Writing your script / Checking the plan | working | View progress |
| `generating`, `rendering`, `qa` | Creating visuals / Rendering video / Checking quality | working | View progress |
| `awaiting_plan_review` | Script ready for review | attention | Review plan |
| `awaiting_review` | Video ready for review | attention | Review video |
| `approved` | Approved, not yet published | success | Publish or download |
| `publishing`, `scheduled` | Publishing / Scheduled | working/neutral | View distribution |
| `published` | Published | success | View published post |
| `failed`, `blocked`, `blocked_external` | Creation stopped / Needs your help | danger/attention based on cause | Resolve / retry if supported |
| `cancellation_requested` | Stopping creation | working | No duplicate cancel |
| `rejected`, `revision_requested` | Changes requested / Creating revision | attention/working | Follow revision |

Status is a **model**, not a color class. Store `phase`, `state`, `severity`, `action_required`, `next_action`, `event_at` and optional progress information in a presentation projection where possible. Consider versions and review state authoritative. No status icons without accessible text.

### Progress data contract (proposed)

```
job_id
presentation_phase
presentation_status
current_task: { code, title, explanation, started_at }
last_meaningful_event: { id, title, summary, occurred_at }
worker: { heartbeat_at, healthy: boolean | null, source }
updates: { connected: boolean, last_received_at }
queue: { position: number | null, sampled_at }
work_units: { completed, total, label } | null
elapsed_seconds
completion_estimate: { min_seconds, max_seconds, sample_count, confidence } | null
needs_action: { reason, action_label, safe_destination } | null
```

This is a suggested API/view model. Existing SSE, events, job records and capacity endpoints provide partial inputs; unimplemented fields must be explicitly represented as unavailable. `last meaningful event` must be differentiated from mere network or worker heartbeat. Times are derived from authoritative server timestamps with client display rules. ETA requires actual empirical calibration and confidence thresholds; never fabricated or displayed from stage-count alone.

## 8. Necessary backend/API improvements

| Change | Reason | Priority |
|---|---|---|
| Targeted project rename endpoint/partial patch | Avoid overwriting unrelated settings | P0 |
| Separate video display title update | Fix video naming independently of project | P0 |
| Deterministic provisional title + stable manual rename flag | Avoid repeat untitled names and unexpected AI overwrites | P0 |
| Draft reference asset lifecycle | Remove mandatory manual project creation for uploads | P0/P1 |
| Lightweight video/project list-card summary endpoints | Avoid frontend N+1 calls, power full search and pagination | P1 |
| Semantic job progress projection | Safe status, task, last meaningful activity, queue/worker evidence | P0 |
| Central error reason/next-action mapping | Actionable user-facing failures | P0 |
| Verified provider capability summary per selected workflow | Avoid false overall unreadiness | P1 |
| Spend basis and budget-headroom DTO | Avoid mixing actual, projected, reserved amounts | P1 |
| Dedicated notification severity and deduplication rules | Prevent repetitive noise; preserve actionable events | P1 |

Keep quote validity, idempotency, cryptographic approval linkage, platform OAuth and publishing confirmation, worker isolation and secrets handling unchanged in intent. Make API additions backward-compatible with legacy routes and snapshots.

## 9. Implementation sequence (planning, not a coding prompt)

**Workstream A — shared foundation.** IA, copy/status dictionary, design tokens, accessible components, route aliases, error semantics; prototype mobile and desktop layouts. Establish golden visual/behavioral test cases.

**Workstream B — high-trust creator path.** Naming, My videos, Projects, Create, draft references, production progress and notifications. This is the highest-value release slice.

**Workstream C — decisions and release.** Review workflow, approval/version navigation, publishing view, video lifecycle consistency. Verify hashes and permissions.

**Workstream D — management surfaces.** Connections, Usage, Settings, Autopilot, Skills, diagnostics, member management, provider capability discoverability.

**Workstream E — hardening.** All empty/error/stale states, responsiveness, 200% zoom, keyboard/screen reader, cross-role testing, performance, visual regression and usability sessions.

These are coordinated streams, not invitations to ship incompatible intermediate states. Shared foundation precedes individual page restyling.

## 10. Test plan and acceptance gates

### Core tasks

- Create a video with a meaningful title and reference assets without navigating to manual project creation; resume draft; verify one job created.
- Rename both a project and an individual video. Refresh; verify changes persist, no unrelated settings overwritten, no approval/content hash mutated.
- Find a video not in the first 30 results via server-side search and sorting; verify gallery and list show equivalent state.
- Queue a long-running video; at 5–10 minutes show truthful task, elapsed time, latest meaningful update, and worker connection evidence. Simulate stale SSE and lost worker separately.
- Differentiate approved, review requested, scheduled, published, blocked and failed; show one safe next action in each state.
- Connect an invalid provider credential. Form retains nonsecret state, shows focused error guidance, never logs/displays secret.
- Create a budget quote, change model, confirm quote invalidates; don't queue with stale authorization.
- Review real video version, request change, approve exact version; validate review and publishing permission rules remain intact.
- Distinguish actual, estimated, reserved and unknown usage. Correct timezone and source details; no double counting.
- Test role-based nav and every action with server-side authorization enforcement.

### Quality gates

- WCAG 2.2 AA target with manual keyboard and screen-reader passes; programmatically announced status messages; color independent semantics.
- Desktop 1440/1280, tablet 1024/768, mobile 390/320, zoom 200%; no accidental nested horizontal scrolling.
- Handles 100+ projects, hundreds of video jobs, 60+ character names, no-thumbnail assets, out-of-order events, reconnect and offline intervals.
- Screens tested across loading/empty/error/partial/permission/stale states and text localization expansion.
- Visual regression for every page type and representative state; Playwright end-to-end for production, review, publishing and settings.
- Validate page weight and request waterfalls after list-view metadata changes; eliminate per-card full-job N+1 fetches.
- Run regression suites for budget safety, approval hashes, quote expiry, secrets, OAuth, platform publishing, worker leases, and data migration.

### Research/usability validation

Recruit at least five representative participants across novice creator, experienced creator, reviewer, and administrator contexts (a starting research sample, not a statistically sufficient population claim). Measure: create-with-reference completion, rename/find speed and success, long-running progress comprehension, provider error recovery, costs understood correctly, review/release distinctions. Iterate on actual failures before declaring redesign finished.

## 11. Explicit non-goals of this design stage

- No builder/agent prompt.
- No application code or API migrations executed.
- No artificial redesign images presented as actual implemented screens.
- No full overhaul of the AI editor or integration of an external editor (separately scoped).
- No visual change that bypasses provider, expense, access, rendering, security, review or publishing constraints.

## 12. Source references

**Reviewed local source:** `web/src/app.tsx`, `overview.tsx`, `projects.tsx`, `production.tsx`, `review.tsx`, `operations.tsx`, `usage.tsx`, `ui.tsx`, `styles.css`, `references.tsx`; `backend/studio/projects.py`, `routes.py`, `contracts.py`, `agents/events.py`; `design/DESIGN.md`; supplied page screenshots. Some conclusions are proposals not runtime-verified bugs; localhost was not live-tested.

**External research:**

- Nielsen Norman Group, system status: https://www.nngroup.com/articles/visibility-system-status/
- Nielsen Norman Group, long waits: https://www.nngroup.com/articles/designing-for-waits-and-interruptions/
- Nielsen Norman Group, progressive disclosure: https://www.nngroup.com/articles/progressive-disclosure/
- Nielsen Norman Group, accordions: https://www.nngroup.com/articles/accordions-on-desktop/
- Atlassian, status labels: https://atlassian.design/components/lozenge
- Atlassian, progress bar: https://atlassian.design/components/progress-bar/usage
- Atlassian, message design: https://atlassian.design/foundations/content/designing-messages
- Adobe Spectrum, color fundamentals: https://spectrum.adobe.com/page/color-fundamentals/
- GOV.UK Design System, error messages: https://design-system.service.gov.uk/components/error-message/
- GOV.UK Design System, error summary: https://design-system.service.gov.uk/components/error-summary/
- W3C WAI, WCAG 2.2: https://www.w3.org/WAI/WCAG22/Understanding/
- Grafana, dashboard best practices: https://grafana.com/docs/grafana/latest/visualizations/dashboards/build-dashboards/best-practices/
- Descript Drive view: https://help.descript.com/hc/en-us/articles/10163815138061-Drive-view
- Linear project organization: https://linear.app/docs/projects

---
**Decision for current stage:** This blueprint establishes the target UX system, not a visual-mockup pixel-perfect proof. The next artifact, if desired, is a static wireframe/component-by-component design package evaluated against this document before any builder prompt.
