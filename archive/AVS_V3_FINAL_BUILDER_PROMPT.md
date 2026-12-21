# AUTONOMOUS VIDEO STUDIO — V3 CREATIVE WORKSPACE TRANSFORMATION
## EXECUTION PROMPT FOR THE BUILDER AGENT — CEO RELEASE

**ROLE:** You are the principal product engineer, frontend architect, interaction designer, media-editor engineer, accessibility reviewer, security reviewer, and release owner for the EXISTING Autonomous Video Studio (AVS) repository. You are the **BUILDER AGENT**, not the in-product **VIDEO CODING AGENT**. The latter is a distinct agent invoked by AVS to produce video-specific source and artifacts.

**MISSION:** Transform the current technically capable but confusing application into a polished, intelligible, end-to-end **creator-first video production studio**. This is an **IMPLEMENTATION** task: inspect, plan quickly, edit real files, wire real behavior, run tests, inspect actual UI, fix defects, document evidence, and produce a CEO-ready demonstration. Do not stop after auditing, explaining, proposing, scaffolding, writing a plan, or generating screenshots. Continue executing the next unblocked action without asking me to approve routine steps. A two-hour CEO submission deadline is the governing prioritization constraint; use it to select a coherent working vertical slice, **not** to justify fake functionality or bypass security.

The user considers the current product only ~10% of the intended experience. The primary grievances are severe: bad UX/visual hierarchy, broken/inconsistent buttons and feedback, almost invisible notifications, disconnected pages, an inadequate AI editor, references that do not properly influence video production, and absent user-selectable Agent Skills. Fix the underlying connected experience, not just appearance.

**AUTHORITATIVE INPUTS:** Work in the existing repository; read the current working tree, not this prompt as a substitute for evidence. Read `AGENTS.md`, `GOAL.md`, `ROLE_GLOSSARY.md`, `START_HERE.md`, `CLOUD_INTEGRATION_AND_LAUNCH_GATE.md`, `product/PRD.md`, `product/USER_JOURNEYS_AND_BOUNDARIES.md`, `product/UX_SPEC.md`, `product/ACCEPTANCE.md`, `architecture/SECURITY.md`, `contracts/TIMELINE.schema.json`, `contracts/EDIT_PLAN.schema.json`, `contracts/VIDEO_PROJECT_ARTIFACT_CONTRACT.md`, `project/PROJECT_STATE.yaml`, `project/CURRENT_WORK.md`, `project/CURRENT_HANDOFF.md`, `project/VERIFICATION.md`, and `project/REMAINING_GAPS.md` if present. A separate product architecture plan, `AVS_V3_PRODUCT_ARCHITECTURE_PLAN.md`, may be supplied; use it as supporting context if available. Preserve the existing V2 production invariants whenever apparent documents conflict.

### ABSOLUTE RULES

1. Do **not** recreate the repository, replace FastAPI/PostgreSQL, remove media pipelines, reimplement all routes, or downgrade real video coding into fixed-motif `composition.json` generation. Real video-specific executable source, isolated rendering, media QA, immutable versions, exact-hash review and authorized publishing remain mandatory.
2. Do **not** ship decorative controls, dead buttons, timelines made of nonfunctional shapes, a fake skill selector, a reference checkbox with no downstream effect, fabricated job progress, synthetic 'successful provider calls,' or seeded-demo claims of live cloud proof. Every visible action needs actual behavior or a clear disabled explanation.
3. Do **not** burn API credits or trigger live publishing merely to test a redesign. Use deterministic local fixtures and existing CEO demo-seeding where appropriate. Conduct live provider calls **only if authorized**, configured, and within enforced budget caps.
4. Do **not** expose API keys, tokens, media secrets, private references, privileged logs or unsafe paths. Preserve workspace scoping and RBAC in both frontend and backend. Never execute untrusted AI-authored or skill code outside existing isolation policies.
5. Do **not** skip/alter assertions to manufacture green tests, hide exceptions, add broad `except: pass`, or replace failures with generic 'success'. Distinguish genuinely passed, fixture-verified, manually inspected, failed, and externally blocked.
6. Preserve old deep links, existing API clients and data, and all required routes as aliases or safe redirects. Make additive migrations only if truly needed. Keep the previous production UI available until its replacement is integrated.
7. The agent must work autonomously through implementation and verification. Checkpoint **throughout**, not just at the end: `project/PROJECT_STATE.yaml`, `project/CURRENT_WORK.md`, `project/CURRENT_HANDOFF.md`, and `project/VERIFICATION.md` after each coherent integration milestone. If interrupted, another agent must be able to resume immediately.
8. Any apparent historical administrator secret exposure must remain treated as a security blocker until authorized credential rotation; never display, reuse, or embed those credentials in seed data or a demo. Do not claim all release gates cleared just because the frontend looks polished.

---

## 0. FIRST ACTION: REPRODUCE THE BASELINE AND READ THE DESIGN SKILL

**Before coding:** inspect `git status`, package manifests, current route trees and typed API contracts, tests, design tokens, DB migrations, existing project state, and demo scripts. Record the baseline (do not destructively clean unknown working tree changes). Determine which frontend handlers are real, where requests are sent, where permissions are checked, and which output assets can be played locally. Run existing frontend typecheck/build, targeted Playwright tests, backend ruff/pytest to the extent dependencies allow. Record **observed** results and external prerequisites. Never claim tests ran unless they did.

**Use Hallmark FIRST.** The user explicitly requested the Hallmark design skill. Read the available local skill `SKILL.md` and its redesign, interaction-and-states, accessibility, responsive and quality guidance before changing any UI. If absent locally, consult the original authoritative source at `https://github.com/Nutlope/hallmark/tree/main/skills/hallmark`, install/use only when appropriate and allowed, and reproduce its audit/review methodology. Do not block the entire build on an unavailable external package. Apply **Hallmark redesign** to the current interface, not an unrelated template/greenfield mockup. Capture actual before screenshots where a browser is available. Write a concise `design/DESIGN.md` or equivalent defining visual rules before major CSS changes. Run Hallmark's lint/quality checks if executable in the builder environment.

Research and selectively learn from:
- HyperFrames: `https://github.com/heygen-com/hyperframes` and `https://github.com/heygen-com/hyperframes/blob/main/docs/packages/studio.mdx`: shared visual preview/timeline/agent/source interaction. Do **not** blindly embed or migrate to HyperFrames' runtime; its state and rendering model must be proven compatible with AVS.
- Runway: direct reference upload/selection tied to creation and model capabilities.
- Descript: nontechnical editing interactions and immediate feedback.
- Frame.io: timestamped review, version navigation and clear approval lineage.
- Agent Skills: `https://agentskills.io/specification`: `SKILL.md` format, progressive disclosure, safe asset/script handling.

Study behaviors and constraints, do not copy proprietary branding or screens. If research is unavailable, use the existing source and the provided design objectives; do not stall.

**Time discipline:** Allocate roughly the first tenth of the deadline to baseline and design decisions, then build a real vertical slice. If the deadline approaches, reduce optional visual flourishes and unverified advanced editing before cutting functional navigation, references, feedback, revision integrity or required tests. No recurring requests for my confirmation. Pause only for a genuinely destructive action or missing user authorization.

## 1. REPOSITORY FACTS TO CONFIRM (AUDIT STARTING POINT)

The last inspected snapshot included:
- `web/src/app.tsx`: ten-ish flat primary routes, notification polling every 5 seconds, first-fetch toast baseline, separate Inbox and a single workspace toast queue.
- `web/src/production.tsx`: `CreatePage`, `VideoForm`; `ReferencePicker` only appears when the query string provides a project ID. `POST /videos` uses an idempotency key; `POST /videos/preflight` exists.
- `web/src/references.tsx`: `ProjectReferences` with project-scoped uploads, previews and interpretations.
- `backend/studio/reference_routes.py` and `reference_media.py`: authenticated private uploads with a bounded inspector, 8 MiB and short AV input constraints. **Do not casually raise limits** without secure streaming, storage, sandbox, timeout, cost and proxy protections.
- `backend/studio/projects.py::reference_observations`, `workflow.py`, `story.py`: creative agent receives metadata/observations/interpretations rather than actual image/video bytes; `story.py` explicitly says references provide no footage/image bytes/camera motion. This is a material functional gap even though the UI displays references.
- `web/src/editor.tsx`: hybrid timeline and edit controls exist, but clips appear as text rows rather than a proper synchronized editing workspace.
- `backend/studio/editor_routes.py::PlanEditInput`: `use_llm=False` default; frontend edit planning omits this field. `editor_service.py` silently falls back from LLM planning to heuristics. **Do not label fallback as successful LLM editing.**
- `backend/studio/providers/production.py`: Claude managed agent payload sets `skills: []`, `mcp_servers: []`. There is no coherent selectable skills registry visible in the snapshot.
- `backend/studio/timeline_routes.py`: project timeline list, timeline creation, render, restore, video and captions URLs. `editor_routes.py`: create plan and execute session.
- `web/src/review.tsx`, `overview.tsx`, `operations.tsx`: existing jobs, SSE/activity, review, connections and publish controls; preserve and improve rather than discarding.
- Backend: Python/FastAPI, SQLAlchemy, PostgreSQL, canonical hybrid timeline, FFmpeg/Playwright renderer, isolated source execution and provider adapters; frontend React/TS/Vite, React Router, TanStack Query, Geist and Lucide.

Verify exact signatures and JSON shapes **in the current tree**. Never assume these facts remain unchanged. Maintain explicit source references to each defect you fix.

## 2. NONNEGOTIABLE PRODUCT EXPERIENCE

The product should feel like a **professional creative workbench**: a first-time creator can arrive, describe a video, attach image/video/audio references, understand what the agents will do, select a safe model and spend limit, see each production stage, view the result, edit it in a coherent player/timeline/agent workspace, compare versions, then approve/publish. Advanced technical details remain discoverable without dominating novice UX.

### New information architecture
- Primary navigation: **Home**, **Projects**, **Library / Assets**, **Activity**, **Review & Publishing**; prominent **New Video** action.
- Secondary/Workspace: **Connections & Models**, **Skills**, **Automations**, **Usage**, **Settings**; only show authorized areas.
- Contextual project pages: Overview, Brief, References, Storyboard/Plan, Production Activity, Editor, Versions, Review. Preserve old `/create`, `/projects/:id`, `/jobs/:id`, `/connections`, `/notifications` and other historic URLs through working routes or redirects. URL should retain project/job/revision identifiers across refresh.
- Do not put irrelevant statistics or crowded cards at the top of Home. Make the current task and next action unambiguous.

### Correct first-run journey
1. **Describe:** goal, topic, brief, audience, genre, language, duration, aspect ratio. Provide plain-language explanations and defaults; advanced settings expandable.
2. **References:** before queuing production, allow upload, preview, permission selection, guidance on how to use/avoid a reference, reuse from the current project and selection for specific scenes where backend supports it. **A new creator must not have to visit a hidden project page first.**
3. **Project persistence:** if a project does not exist, use real `POST /projects` before any project-scoped reference upload; save and retain its ID. Avoid orphaned assets, duplicate project creation, drafts lost on back navigation, or submitting twice. If creating an early project fails, show actionable error and keep the draft.
4. **Plan:** if the existing job supports creative-plan review, show the actual generated plan once available. Do not invent a synchronous storyboard endpoint; if plan review is asynchronous, explain its timing and route to the review step when ready.
5. **Produce:** show explicit effective provider/model/reasoning effort, supported style/voice, selected references, estimated/max budget, external readiness, and a final preflight. Queue through the existing idempotent API. Never implicitly select the costliest model or provider.
6. **Track:** route directly to readable production activity with a persistent job identifier and clear next step.
7. **Edit:** open actual rendered media in the editor; apply supported modifications through actual edit-plan/execute/revision APIs.
8. **Review/export/publish:** select the exact revision, inspect QA notes, and preserve approval hash and destination gates; no publication or silent approval.

Use a **real** responsive stepper or equivalent guided layout, but do not force a multi-screen wizard if it makes implementation brittle. Persist user draft state appropriately, including safe restoration; never put credentials in local browser storage.

## 3. HALLMARK VISUAL DESIGN SYSTEM (IMPLEMENT, NOT DESCRIBE)

Creative direction: **Creative Control Room** — editorial, calm, technically trustworthy, polished enough for a CEO demonstration, with media/artwork as the visual star.

- Light neutral creation/project dashboard; dark charcoal player/video stage; a restrained deep-teal/green primary action accent, warm amber only for attention, red only for errors, blue for neutral information if needed.
- Build semantic tokens for background, surface, inset surface, text, secondary text, stroke, interactive states, success/warning/error, focus ring, chart semantics, editor track colors, spacing, type scale, radius, shadow, motion. Retain/extend Geist; no surprise font downloads, avoid raw scattered colors.
- Replace inconsistent links-as-buttons, tiny click targets, misleading status pills, overloaded panels, generic gradients, cramped forms, visual noise and unrelated icon styles. Clear button hierarchy: primary / secondary / tertiary / danger; proper focus/hover/active/disabled/busy states; use `type=button` where appropriate.
- Accessible keyboard focus, meaningful screen-reader labels, sensible headings, high contrast, reduced motion, no hover-only critical features, no false disabled styles, controlled focus after dialogs, adequate touch size (aim ~44px), no horizontal body overflow at 320/390 px, work at 1280 and 1920 px. On mobile, simplify editor tools without hiding the actual video or critical actions.
- Standard reusable components: `Button`, `IconButton`, `Field`, `Select`, `Dialog`, `Drawer`, `Tabs`, `Alert`, `Status`, `Skeleton`, `EmptyState`, `ErrorState`, `ConfirmAction`, `Toast`, `ProgressStage`, `PageHeader`; reuse existing accessible abstractions where possible.
- Design for loading, empty, incomplete, pending, success, failure, unauthorized, offline/retry and external-blocked states. Never show empty whitespace when a provider or API is unavailable.
- Motion conveys transitions, selections and task outcome; no distracting decorative looping animations. Prefer subtle 120–220 ms transitions honoring reduced motion.
- Keep implementation modest: avoid wholesale introducing Tailwind, an unrelated component library, Next.js, or new route architecture when current Vite/React/CSS works. You may add small justified dependencies such as Sonner for action feedback, Zustand for editor-local state, or dnd-kit only once real drag functionality exists. Reuse existing TanStack Query for server state.

**Visual QA:** capture and inspect before/after screenshots at approximately 390, 1280 and 1920 widths on Home, Create, Activity, Editor, Connections and Review; fix overflow, clipping, truncation, spacing, focus and contrasting text. Run Hallmark's relevant inspection/lint if available. Report screenshots and what was actually checked.

## 4. GLOBAL NOTIFICATIONS AND TRUSTWORTHY FEEDBACK

Two distinct systems, shared UX language:

**A. Immediate action feedback:** actual mutation start/pending/success/error for create project, upload, choose reference, preflight, queue, save settings, test connection, model preference save, create edit plan, execute edit, render, approve/reject, and publishing actions. Centralize `useAction`/mutation feedback policy. Use accessible live regions and a toast library if appropriate; no duplicate or misleading toast on every background poll. Include a meaningful result or next step and actionable errors. Disable duplicate submissions, retain field values on failure, and offer valid retry paths.

**B. Durable activity inbox:** preserve existing server notifications and read/dismiss/preference endpoints, unique IDs and unread state. Show persistent unread even when toasts are suppressed, refresh occurs, or the initial poll establishes its baseline. On new high-signal events (render ready, approval needed, blocked job, budget interruption, publication result) show opted-in, deduplicated contextual toast. The current first-load ID suppression must not make important unread activity invisible. Respect `toasts`, `quiet_mode`, `sound_alerts`, reduced-motion/audio policies and existing user preferences.

Avoid incorrectly labeling an error as success. Deduplicate across refetch/reconnect where feasible. Keep technical code/request IDs visible under a details disclosure. Test at least one successful mutation, one failing mutation, one incoming job event, refresh preserving unread, and notification preferences.

## 5. HUMAN-READABLE JOB ACTIVITY

Rework job details from a JSON/event dump to a narrative task ledger:
- Stages only when grounded in the real state machine: queue, research/discovery, creative brief/plan, approval when configured, coding or direct generation, render, QA, review, publishing.
- For each real stage: plain-language name, current status (`waiting`, `running`, `complete`, `failed`, `blocked`, `canceled`), timestamps, attempts/retries, model/provider where known, meaningful artifacts and next action. Preserve evidence and raw logs in an Advanced/Developer drawer rather than deleting them.
- Show real determinate progress only when measured, no invented percentage/ETA or vague “almost done”. Explain external billing, sandbox, credentials and provider wait separately from normal processing.
- Show actionable recovery (change model, verify connection, retry, resume, edit plan, review) only if existing backend supports it. Do not fake recovery buttons. Show spend already incurred vs planned cap without conflating booked reservations and settled charges.
- Ensure SSE/poll connection cleanup and refresh-safe reconstruction. State transitions should not flash backwards or mix old and current attempts.
- Provide useful empty and terminal failure states, per-stage trace IDs and an artifact preview link when available.

## 6. REFERENCE-FIRST CREATION: MAKE MEDIA ACTUALLY INFLUENCE OUTPUT

This is a **core functional requirement**, not a decorative Media Library.

### Immediate end-to-end reference slice
- Implement an obvious references step in New Video, including project creation if needed, drag/drop + file picker, per-file upload progress, preview/thumbnail, real validation messages, role (`style`, `character`, `composition`, `timing`, `authorized source`, etc. only as supported by the contracts), rights/consent, editable use instruction and selected IDs. Display supported file types, size and duration limits from **actual backend capabilities**.
- Use the existing authenticated `POST/GET /projects/:id/media` endpoints and existing `reference_asset_ids` field on job creation. Persist selected IDs in the real submitted job/config. Support removing from selection without deleting server assets. Do not pretend an upload succeeded until server confirmation.
- Distinguish **reference for inspiration** from **licensed source material allowed to be incorporated**. Reject source-media reuse absent authorization. Enforce workspace/project ownership and narrow signed/private media access.
- Add backend tests proving a selected reference survives upload, retrieval, project association, production admission, snapshot and agent input resolution; another workspace must not retrieve it.

### Fix reference fidelity, not just its picker
- Existing Stage 1 uses color/timing observations and says it has no actual footage or image bytes. Trace what inputs each real provider/agent can accept. Implement a bounded **ReferenceResolver** that can expose actual inspected normalized still image bytes/approved thumbnails or secure, authorized inputs to vision-capable agents. For video, use sampled representative frames, timestamps, duration/pacing context, not a full unbounded video embedded in prompts. Respect each provider's format, token limits, confidentiality and supported input modalities.
- Introduce an explicit `reference_delivery`/provenance manifest per job documenting asset ID/hash, assigned purpose/scene, what representation was provided (`image`, `frames`, `authorized source mount`, `text observations`), provider compatibility, and any downgrade/warning. If necessary, implement the manifest additively in existing job inputs/artifacts rather than a broad schema rewrite.
- For an incapable or disconnected model, use a labeled analysis/observation fallback **without claiming the agent saw the actual image**. Real visual analysis may require separately permitted, billed provider calls; cap costs and never call without configured authorization. Preserve existing observations as supplemental data.
- Source reuse must remain explicitly authorized and sandbox-safe. Never directly mount unrestricted host paths into a coding agent. Verify that creative instructions, VIDEO CODING AGENT inputs and any direct-video operation receive the selected compatible references. Add at least one test proving the agent request actually includes image/frame content or an authorized media mount, and a separate test proving the fallback is transparently labeled.
- If the provider's interface cannot support the requested medium, the UI must say so before generation and block unsupported combinations or explain the downgrade. **Do not declare this reference requirement fully completed merely because image cards are visible.**

**Important performance/security constraint:** The existing 8 MiB and ~30s limits are not casual UI settings. Do not raise them without designing upload streaming, quotas, malware/media validation, bounded decoding, FFmpeg resource limits, storage capacity, timeouts, SSRF-safe fetch and resumable handling. Larger/resumable uploads can be a follow-on milestone if incompatible with the deadline, but must remain visible as an honest limitation.

## 7. REBUILD THE AI EDITOR AS A FUNCTIONAL WORKSPACE

Current editor is a control panel containing timeline descriptions. Convert it into a creator-oriented workspace, **without changing the canonical timebase or faking editor capabilities**.

### Required editor layout
- Top: project breadcrumb, current revision, real save/render state, version switcher, compare/review/export actions with correct permissions.
- Left: scenes/asset browser including uploaded references and generated clips; selected scene visible.
- Center: actual MP4 player in suitable aspect ratio, play/pause, current time, duration, precise seek, frame stepping if reliable, captions toggle when available, media-loading and error states.
- Right: tabs for **AI Edit** and **Inspector**; instructions contextual to selected clip/scene, suggestions, plan explanation, estimated cost/budget confirmation, limitations and execution progress.
- Bottom: frame-derived, horizontally scrollable timeline with time ruler, playhead, clips/tracks and selectable spans. Video, narration, music, SFX, captions should only be shown when present in canonical timeline. Clearly signal non-editable clip properties.

### State and synchronization
- Integer frame numbers are source of truth; convert time to frames using timeline FPS and clamp. The same playhead/selection state controls player seek, ruler, clip selection and inspector. Do not use floating seconds as canonical persisted timing.
- Use an editor-specific state model (`projectId`, `revisionId`, `fps`, `totalFrames`, `playheadFrame`, `selectedTrackId`, `selectedClipId`, `zoom`, `panelState`, `pendingEdit`, `isDirty`). Keep server revisions and version history in TanStack Query, and use local component/store state only for UI selection. URL retains the active resource IDs.
- Clicking a clip seeks the player to its start and updates inspector; seeking the player moves playhead; selecting a version loads the actual version's timeline/media and resets stale selection safely. Handle 9:16, 16:9 and 1:1 without clipping. Keyboard interactions must work.
- Do not implement drag/trim/reorder if the backend cannot persist and render the exact commands. If a safe direct-edit operation is available, make it genuinely functional; otherwise omit the control and show what editing modes are supported today.

### AI edit behavior
- `POST /timelines/:revisionId/edit/plan` currently defaults `use_llm=False` and the frontend omits it; fix user-facing mode truth. Give a clear option to use the connected LLM where allowed, and a separate deterministic/basic editing mode. Never silently label heuristic/fallback results as AI model reasoning.
- Surface the resulting actual edit plan, targeted clip IDs/scenes, operation type, chosen deterministic/source/generative strategy, estimated cost, required provider and warnings. The user must explicitly execute paid/irreversible edits.
- `POST /edit-sessions/:id/execute` must use expected base revision, preserve optimistic concurrency and avoid modifying an approved version in place. Render/preview using real resulting assets; show failed sessions distinctly. Preserve version history, parent relationship and rollback/restore via a new revision. If planner fails, expose the failure or **explicitly label** a rule-based fallback, with backend metadata to prove what occurred.
- Correct backend behavior if the current planner silently catches all provider exceptions. Log a safe, diagnostic code (without secrets), store/report actual planner mode and fallback reason, and cover the mode with tests.
- Validate at least one real local supported edit end to end: playable original -> plan -> clear user confirmation -> execute -> new immutable version with different expected output where relevant -> selectable before/after video. No fake visual difference from an unchanged fixture.

### Frame accuracy, review and provenance
- Preserve `TIMELINE.schema.json`, frame durations, asset boundaries, media hashes and isolated rendering. Approved hashes must never carry across an edited version. Publish only an exact authorized approved artifact.
- The editor may provide advanced Source/Developer views for code-generated projects, but do not expose untrusted code execution to the browser or accept unchecked source file paths.

## 8. SKILLS: PUT REUSABLE AGENT ABILITIES INTO THE PRODUCT

I explicitly want **the in-product VIDEO CODING AGENT** to use installable/selectable skills, not just the builder agent. The current Claude payload `skills: []` is evidence of missing integration, not permission to stuff arbitrary instructions or enable unsafe MCP servers.

Implement a secure provider-independent foundation:
- A skill manifest format compatible with Agent Skills (`SKILL.md` with name/description, optional scripts/references/assets). Validate it, retain version and SHA-256, source/publisher, trust level, compatibility, required capabilities, permission policy and display description. Treat all uploaded skill content as untrusted until reviewed.
- A curated Skills Library screen containing **real** installed skills, not placeholder toggles. Add project/job selection, clear enable/disable state and compatibility warnings. Never say a skill has run merely because it was selected.
- At minimum, implement a **real non-executable curated skill path** end-to-end (e.g., storytelling/cinematography or typography/motion direction) where a selected skill is snapshotted into a job, injected into the appropriate coding-agent context or compatible provider skill mechanism, and evidenced in saved job inputs/manifest. Add a test for selected vs unselected skill affecting agent request payload and for incompatible selection failing clearly.
- Create a provider adapter/skill resolver: requested -> validated -> resolved -> supplied -> (if observable) used/evidenced, with explicit failed/unavailable state. Provider managed-skill APIs must be checked against their official current documentation; **never invent `skills` support for a provider**. For self-managed source generation, allow audited textual instructions/resources within approved bounded context.
- No arbitrary user scripts executed in API workers; any future executable scripts require dedicated sandbox, access and network controls. No global skill auto-install, secret access, unreviewed downloaded scripts, arbitrary command execution or open-ended MCP exposure.
- If no provider can be safely exercised live, prove injection against a fixture transport and label it exactly `fixture-verified`; do not claim provider-managed skills are live-verified. If the complete registry cannot be safely finished under the deadline, ship the tested curated slice, leave advanced install/upload disabled with a clear reason and document the remainder. **Do not ship a fake Skills page.**

## 9. MODEL/CONNECTIONS/SETTINGS MUST BE UNDERSTANDABLE

- Existing provider/model/effort controls must show **actual available capabilities**, default model, pricing implications and status. Expensive models must not be silently selected. Model selection should apply to appropriate stages, not one misleading global setting; support appropriate per-provider reasoning levels only.
- Show `Connected`, `Configured but unverified`, `Insufficient credits`, `Needs OAuth`, `Unsupported operation`, `Sandbox unavailable`, `Externally blocked` accurately. The preflight only confirms what it actually checked, not guaranteed managed coding write access.
- For YouTube and Instagram, guide users in-app through official developer project/account requirements, OAuth redirect URI, scopes, review/deployment prerequisites, callback and common errors; never encourage copying refresh tokens or bypassing provider policies. Keep account connection separate from actual successful publication.
- Connect/test buttons must have real calls and error feedback. Do not expose raw API credentials after saving. Configure fallbacks only with explicit consent and policy.
- Provide clear onboarding and empty states on first use; remove inaccessible or misleading configuration controls when no provider supports them.

## 10. SYSTEM DESIGN AND IMPLEMENTATION STRUCTURE

Keep the current stack unless concrete evidence shows otherwise:
- Frontend: React 19 / TypeScript / Vite / React Router / TanStack Query / Geist / Lucide / semantic CSS.
- Optional narrowly justified packages: Sonner for action toasts, Zustand for local editor state, accessible Radix primitives where existing controls prove inadequate. Avoid sprawling dependency introductions.
- Backend: FastAPI + Pydantic + SQLAlchemy + Alembic + PostgreSQL; SQLite development/test compatibility; existing private storage, FFmpeg/FFprobe, Playwright/isolated Docker renderer, speech/provider adapters.
- SSE/job event infrastructure already exists. Use SSE for active jobs and an efficient workspace-level notification polling/inbox strategy unless a shared event channel is justified.

Suggested **incremental** frontend feature boundaries (do not mass-move the entire codebase before a working slice exists):
```
web/src/
  app/              shell, routing, auth, application feedback
  design-system/    tokens, buttons, forms, dialogs, statuses, states
  features/create/  draft, project bootstrap, references, stage config, preflight
  features/activity/ human-friendly event projection, actions, technical details
  features/assets/  asset upload, preview, selection, rights, metadata
  features/editor/  page, video player, frame timeline, tracks, inspector,
                    AI edit panel, versions, state selection model
  features/skills/  real registry, selection, compatibility
  features/settings/ connections and model readiness
  lib/              typed API helpers, capability guards, error mapping
```
Existing `web/src/app.tsx`, `production.tsx`, `references.tsx`, `editor.tsx`, `review.tsx`, `operations.tsx`, `overview.tsx`, `ui.tsx`, `api.ts`, and `styles.css` may be migrated gradually. Avoid one giant untestable rewrite. Shared backend contract changes should be typed and backward compatible. Keep API idempotency for mutations.

Backend candidates to review: `backend/studio/reference_routes.py`, `reference_media.py`, `projects.py`, `workflow.py`, `story.py`, `editor_routes.py`, `editor_service.py`, `timeline_routes.py`, `providers/production.py`, existing notification routes/services, and storage/security. Create `reference_resolver.py` and `skills_registry.py` only if justified by the integration boundary; avoid pointless abstraction layers.

## 11. ACCEPTANCE TESTS — MUST PASS OR BE EXPLICITLY BLOCKED

Build **behavior-focused tests** (prefer accessible roles/names to fragile CSS selectors). Cover:

**Creator:** As a fresh producer, create a project, upload an allowed still reference, choose role/rights, preview it, select it, go backward and forward without losing it, set model/reasoning and budget, run preflight, queue with idempotency key. Assert that the real job associates the correct project and reference asset IDs; reload and confirm persistence. Unsupported video files give actionable validation, not silent failure.

**Reference fidelity:** Unit/integration tests show what actual normalized reference payload or representative frames reach a compatible agent, and exactly what textual fallback reaches an incapable agent. Check workspace-isolated access, unauthorized source reuse, invalid MIME, over-limit data, malformed media, timeouts, sandbox failure and secret/path leaks.

**Actions and notifications:** Save settings, upload and edit operations show busy/success/failure. Simulate a new durable job event and verify a contextual toast (when enabled), Inbox unread, read/dismiss and behavior after refresh/initial fetch. Quiet mode and toasts-off settings work. Errors preserve forms and show recovery.

**Jobs:** queued -> running -> completed, blocked and failed/retried produce correct human descriptions, activity order and actions. Inspect developer details, job ID and raw evidence. No made-up percent or status.

**Editor:** load a real seeded MP4 and real timeline; select clip -> actual seek and inspector; scrub player -> playhead updates; create supported plan -> show measured strategy/cost; execute -> new immutable revision; compare/restore; stale expected revision rejected safely; approval does not propagate to edited version; bad media yields error state.

**Skills:** validate good/bad `SKILL.md`, reject unsafe paths/scripts, resolve selected curated skill, assert provider request/job manifest inclusion, report unsupported provider accurately, prevent workspace leakage and command execution.

**Permissions and safety:** viewer cannot produce; non-reviewer cannot approve; non-admin cannot change workspace credentials; no cross-tenant references or timelines. OAuth account connection and publishing guards remain functional. No API key sent into browser/coding sandbox/logs.

**Responsive/accessibility:** 320/390/768/1280/1920 widths, real keyboard tab flow, dialog focus/escape, sensible aria-live, video controls accessible, focus visible, reduced motion, no clipped editor panels or horizontal document overflow. Verify light dashboard and dark editor contrast.

**Regression:** keep existing critical tests and add new coverage in current conventions. Baseline and final commands include at least `npm --prefix web run build`, `npm --prefix web test` (or targeted then full), `ruff check backend tests`, `pytest -q` and `git diff --check` when dependencies exist. Run migration checks if schemas change. Browser test local fixture paths must not be represented as live-provider proof.

## 12. ORDER OF WORK — ONE CONNECTED SLICE, NOT DISCONNECTED FEATURES

Implement in this dependency order:

**Checkpoint A — evidence and design foundation:** git status, baseline tests/screenshots, Hallmark study, actual routes, defects, design tokens, checkpoint documentation. Establish an integration owner for shared `app.tsx`, `api.ts` and global styles if delegating.

**Checkpoint B — creator-first shell and creation:** Home, hierarchy, navigation, reusable buttons and fields; project-bootstrap-before-upload; references step and job association. This is the earliest valuable vertical slice and should be demoable with existing APIs.

**Checkpoint C — feedback and production clarity:** global mutation feedback, durable Inbox, activity mapping, connection/preflight readiness, good errors. Test each independently and integrated.

**Checkpoint D — usable editor:** real video playback, frame-synchronized clip timeline, AI planning mode disclosure, selected-target edits, execution, new version, compare and restore. Do not implement fake manual edit affordances.

**Checkpoint E — reference fidelity and minimum skills execution:** actual authorized visual input for compatible provider/agent, explicit fallback/provenance, curated skill resolver + selection + job manifest + fixture proof. Finish as much of this as safely possible within the available window, but never mislabel a partial implementation complete.

**Checkpoint F — reliability/CEO release:** full typecheck/build/tests, responsive screenshots, seeded local demo, manual high-priority journey and security review. Repair regressions, update docs and deliver short CEO script, matrix and exact blockers.

**Delegation:** Parallelize independent frontend design components, reference resolver/backend tests and skill registry behind stable contracts **only if** agent collaboration prevents collisions; do not let multiple agents concurrently edit the same shell, CSS, typed API or contract files. Integrate and test changes continuously. Never wait to document state until the final message.

**Scope triage when time is constrained:** First sacrifice decorative animations, novel analytics, unrelated administration restyling, advanced editing gestures and arbitrary script skill uploads. Do **not** sacrifice creator navigation, reference selection and truthful input delivery, global feedback, actual playable editor basics, revision safety, authorization or test evidence. A lesser feature should be disabled and honestly disclosed, not simulated.

## 13. CEO DEMO AND DELIVERY ARTIFACTS

Provide a compelling **real** 3–5 minute walkthrough:
1. Home clearly offers New Video and recent projects.
2. Create a project, upload/preview/select an image reference, explain exactly how AVS uses it.
3. Select a model/reasoning effort/budget, inspect readiness and queue (only when authorized), or open a labeled seeded video.
4. Show human-readable job activity and one notification, including an actionable failure state.
5. Open a real MP4 in the editor, select a timeline clip to seek, invoke an actual supported edit, inspect plan/cost, execute a new revision, compare versions.
6. Show source/reference/skill provenance where actually supported, and exact-hash human review and publishing readiness.

**No dead-end demo.** If a live provider lacks credits, sandbox access or OAuth authorization, use seeded authentic local MP4s for UI/editor demonstration with a visible *Demo / seeded local artifact* label and separately report the blocked external gate. Do not trigger unauthorized spending or posting. A successful demonstration is not proof that live cloud agent generation has passed.

Produce/update:
- `design/DESIGN.md` — tokens, responsive behavior, component rules, Hallmark audit before/after notes.
- `project/V3_IMPLEMENTATION_REPORT.md` — concise source-level issues and fixes, changed modules, accurate feature/status matrix.
- `project/V3_VERIFICATION.md` — commands, pass/fail counts, browser screenshots/paths, test environment and limitations; distinguish fixture, local full-stack and live provider proof.
- `project/CEO_DEMO_GUIDE_V3.md` — exact steps and supported demo data, no invented credentials.
- The existing four continuity files (`PROJECT_STATE.yaml`, `CURRENT_WORK.md`, `CURRENT_HANDOFF.md`, `VERIFICATION.md`) — checkpointed during work and updated at conclusion.
- `project/V3_KNOWN_LIMITATIONS.md` — feature gaps, external blockers, why each is blocked, user-visible behavior, precise next action and estimated risk (not fabricated completion claims).

**Final response to me:** Summarize what was truly implemented, links/routes and visual improvements, what is actually functional (especially references, editor, notifications and skills), exact test commands and outcomes, remaining blockers with P0/P1 severity, and what I should open to demonstrate to the CEO. State clearly what is `verified`, `fixture-verified`, `partial`, `blocked_external`, or `not_implemented`. Do not call the release “complete,” “production-ready,” or “end-to-end verified” without the corresponding evidence.

---

## FINAL DIRECTIVE — START WORK NOW

Do not reply with another architecture proposal. The architecture choices and release gates are above. Read the repository and Hallmark first, then implement, inspect actual rendered pages, run tests, repair, checkpoint, and continue until the available execution window ends or the highest-priority CEO release is genuinely demonstrated. A strong and honest connected creator flow is more valuable than superficial polish across every page. Keep the existing video engine secure and working. **Make this feel like a real studio rather than a panel of backend operations.**
