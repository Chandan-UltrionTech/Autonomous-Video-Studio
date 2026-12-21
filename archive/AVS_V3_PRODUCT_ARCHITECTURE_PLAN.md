# Autonomous Video Studio — V3 product, UX and editor architecture plan
**Status:** Architecture and research plan only; no repository changes made.  
**Evidence:** Source-only snapshot `Autonomous-Video-Studio.zip`, examined 12 December 2026; Hallmark, HyperFrames, Runway, Remotion and Agent Skills public documentation.  
**Goal:** Creator-first experience, accurate operational feedback, real reference-aware production, and a video editor that exposes only controls which actually work.  
**Constraint:** CEO handoff within ~2 hours of starting implementation. Never treat unverified features, mocked providers, or pre-recorded demos as proof of end-to-end live execution.

## 1. Decision
Retain FastAPI, SQLAlchemy/PostgreSQL, existing job/event model, canonical hybrid timeline, source-generating coding drivers, isolated render workers, media QC, usage/budget accounting, version immutability and approval/publish gates. Rebuild the frontend application shell and the core creator journey. Add a capability-aware reference delivery boundary, a functional limited editor, a notification/feedback layer and eventually a trusted skills registry. Do not blindly embed HyperFrames Studio or migrate to an experimental new editing SDK during the CEO release.

## 2. Evidence-driven gap analysis
| Area | Verified in current code | Gap | Priority |
|---|---|---|---|
| Creation | `web/src/production.tsx::CreatePage` + `VideoForm`, model and budget fields | One huge form; reference selection only when `?project=` exists; no guided storyboard-to-production journey | P0 |
| Reference ingestion | `ProjectReferences`, isolated upload inspector, scoped private preview, persisted `MediaAsset` | 8 MiB upload and 30-sec AV cap; upload placed on project page; no single-step new project creation with references | P0 discoverability, P1 ingestion |
| Reference fidelity | `projects.py::reference_snapshot`, `workflow.py::enqueue`, `story.py` | Agent receives color/timing observations and optional interpretation, not visual bytes or footage; Stage 1 prompt says so expressly | P0 truthfulness; P1 actual vision delivery |
| AI editor | `editor.tsx::HybridEditorPanel`, timeline revision endpoints | Timeline is text rows, not a synchronized visual editing UI | P0 functional editor shell; P1 direct manipulation |
| Edit planning | `editor_routes.py::PlanEditInput(use_llm=False)`, `editor_service.py` | UI omits `use_llm`; heuristics are default, model failure silently falls back | P0 mode clarity; P1 model planner |
| Notifications | `app.tsx` 5-second polling, first-fetch baseline, queued milestone toasts; `routes.py` durable read receipts | Action feedback fragmented; first fetch cannot surface outstanding events as toasts; no ubiquitous semantic feedback | P0 |
| Job activity | `review.tsx` SSE + event timeline | Developer-focused detail and raw evidence, weak explanation of current/next steps | P0 |
| Agent skills | `providers/production.py` explicitly sets Claude `skills: []`; no independent registry | No user skill selection, execution snapshot, compatibility or audit | P1 full registry; optional P0 curated pilot only if proven |
| Navigation | `app.tsx` ten equal-weight routes, project details embeds references/generator/editor | Architecture follows backend modules, not creator tasks | P0 |
| Demo | `demo_seed.py`, local style preview MP4s | Seeded demonstration is real media but does not prove live remote providers, publishing or production use of new references | Release disclosure |

## 3. North-star product model
AVS entities: Workspace -> Project -> Creative Brief / Reference Assets / Storyboard -> Production Job -> Stage Events -> Version -> Timeline Revision / Edit Session -> Review -> Publication. Distinguish a *project* (persistent creative workspace), *job* (one production attempt), *version* (immutable produced artifact), and *timeline revision* (editable derived state). Use clear user-facing naming and contextual navigation.

**Primary journey:**
1. **Describe:** write the goal, audience, format and desired result, optionally choose a template.
2. **References:** create/reuse a project, upload image/video/audio, tag what to preserve/avoid and reuse rights; select assets for this job.
3. **Storyboard:** choose a plan-review run when desired; present actual Stage 1 draft once it exists, with approve/revise. Do not invent an independent synchronous storyboard API.
4. **Produce:** show effective models, reasoning effort, available skills, expected budget cap and readiness; submit once with idempotency key.
5. **Follow:** stage progression in human language, reliable activity and actionable failures.
6. **Edit:** select clips, seek player, request a verified edit, inspect plan/cost, execute a new immutable revision, compare.
7. **Review/publish:** approve exact hash and destination, preserve published-version lineage and explicit OAuth readiness.

For new videos without existing projects, create a project through the existing POST /projects endpoint before accepting project-scoped references. Make project creation visible and idempotent; do not upload unattached blobs or silently invent a completed job.

## 4. Information architecture
**Primary:** Home, Projects, Library (media and outputs), Review/Publishing, Activity. **Main CTA:** New video. **Workspace/advanced:** Connections, Models, Skills, Usage, Automations, Settings. **Contextual:** project overview, project assets, project jobs, project editor, version review. Keep old routes working as aliases or redirect to their appropriate new destination. Preserve RBAC in both frontend and backend.

### Screens
- **Home:** prompt-first hero; resume latest project; active production and items requiring action. Minimal metrics. Distinct blank state.
- **Create wizard:** stepper, sticky progress, backward navigation, persisted draft and validation; references before production; visible preflight. Only expose advanced fields when opted in.
- **Project:** title, brief, asset thumbnails, recent versions, one-click resume; not 10 stacked technical panels.
- **Activity:** friendly stage list, actual event timestamps, current action, cost incurred, failure guidance; raw JSON only in Developer details.
- **Editor:** left scene/assets rail; central playable viewer; right AI/Inspector tabs; timeline along bottom; version selector, saved/unsaved/processing state, restore and export.
- **Review:** latest version playback, change summary, QC warnings, exact approval target and publishing accounts.
- **Connections:** provider readiness, selected model and effort, pricing/capability notices, OAuth instructions and verification errors.
- **Skills:** curated, verified packages; compatibility and permission details; project/job selection when wired, otherwise truthful disabled state.

## 5. Hallmark-informed visual system
Use the official Hallmark redesign methodology *on existing source*, not a generator's default component theme. Preserve copy, interactive handlers, routes, test selectors and real data bindings while restyling and reorganizing. Preflight: current font = Geist Variable; palette = pale neutrals + deep green (#185c54) accent; current panel/card aesthetic is too repeated. New direction: **Creative Control Room**: light neutral workspace surfaces, restrained teal/green action, warm orange attention, red for errors, dark neutral editor stage. Let media be the most saturated content.

Create `web/src/styles/tokens.css` with named semantic color, typography, spacing, radius, shadow and motion tokens; avoid raw color values outside tokens. 4px spacing rhythm; 44px touch targets; explicit focus, hover, pressed, disabled, loading, error, success states; reduced motion; AA contrast; keyboard use; 320px and 390px layouts. Controlled, purposeful motion only. No all-CSS transitions, fake numbers, emoji icons, generic gradients, decorative dots or every section in nested cards. Hallmark 'silent success' applies when the result is already obvious; async/background actions require clear toast or inline status.

**Mandatory verification:** compare before/after screenshots at 390px, 1280px and 1920px; keyboard navigation; accessibility checks; Hallmark sloplint if installed; repair real defects, no skipping tests by modifying expectations. The Hallmark execution skill is not installed in this reviewing environment; source methodology was read publicly and the automated tool must be run by the builder where installed.

## 6. Frontend architecture
Keep React 19 / TypeScript / Vite / React Router / TanStack Query. Add a `features/` boundary while retaining existing routes as wrappers:
```
web/src/
  app/             shell, auth guards, routes, queries, feedback
  design-system/   tokens, buttons, fields, dialogs, tabs, toasts, states
  features/create/  wizard, references, preflight, cost, draft persistence
  features/activity/ job status mapping, timeline, actions, raw details
  features/editor/  EditorPage, VideoPlayer, FrameTimeline,
                    TrackRow, ClipItem, SelectionInspector,
                    AgentEditPanel, VersionsPanel, editorStore
  features/assets/  uploader, asset browser, asset metadata, reference roles
  features/settings/ provider/model connections, skills
  lib/             existing typed API client, permissions, event subscription
```
Migrate component-by-component; do not bulk rewrite every current file. Zustand may hold editor-local playhead, selection, zoom and panel sizes (not server data); TanStack Query retains server truth, revisions and asset catalogs. URL holds project/job/revision IDs so deep links survive refresh.

## 7. Hybrid video editor contract
**Canonical timebase is integer frames**, never floating seconds stored as the source of truth. Define `{projectId, revisionId, fps, totalFrames, selectedClipId, playheadFrame, zoomPxPerSecond, activeTool}` in editor state. Translate frame->seconds for HTMLVideoElement seeking; actual playback remains the source of truth until server compiles a new revision. Render clips with absolute frame positions in a horizontal scroll pane and track bands (video, audio, music, captions, overlays) from existing timeline JSON. Use a shared ruler and one playhead. Selection and seeking must work first; support keyboard arrows, Home/End, Space outside fields, and screen-reader labels.

**CEO editor scope:** video plays; thumbnails where available; clip selection highlights and seeks; track durations and transitions visible; actual model/heuristic edit planning clearly labeled; proposed operations/cost shown; user confirms; backend returns a new immutable revision; prior revision remains accessible. Avoid cosmetic dragging, fake keyframe handles or live transforms without proper source/renderer support. If latency is significant, say `Render in progress`, keep the prior playable video, and show new video when verified.

**Post-CEO:** validated manual trim/split/move/update-caption operations routed to backend with optimistic concurrency; waveform previews and thumbnail sprites; snapping/drag with keyboard parity; source-coded scene inspection; hybrid frame preview adapter; canvas object selection only when the source runtime can actually address objects. HyperFrames `@hyperframes/studio` is component-level, not an out-of-box embedded editor for AVS; evaluate adapter integration in a separate proof-of-concept. Remotion SDK is experimental; do not replace existing renderer in deadline sprint.

## 8. References and multimodal fidelity
**P0:** integrate existing project-scoped uploader into Create wizard; explicit project creation step; present thumbnails/previews, roles, usage permissions, limits, errors and server-confirmed upload completion. Ensure selected IDs appear on the final job submission and in job details. Fix `authorized_reuse` label to handle all media (not just images).

**P1 actual agent reference delivery:** a `ReferenceResolver` takes `(workspace, job, selected IDs, agent capabilities)` and returns safe normalized artifacts, previews, restricted access paths/handles and observations. The creative agent uses actual image/video frames when its model supports vision; otherwise a trusted vision/caption adapter produces structured observations with provenance. A video agent receives assets only when authorized and supported; inspiration-only assets remain analysis-only, not reproduction or publishable source media. Enforce rights and workspace permissions in backend and sandbox, not merely in prompt text. Record per-scene assignments, instructions, hashes, versions and influence/use in the artifact manifest.

P2: chunked uploads, async AV transcoding, larger limits, thumbnails/contact sheets, segment selection and opt-in global library. Avoid raising 8MiB/30sec caps without revisiting storage, DoS, security and runtime constraints.

## 9. Agent Skills platform
Portable package: `SKILL.md` + optional references/assets/scripts per agentskills.io spec. Registry fields: id, name, description, version, content_sha256, origin, trust_level, compatibility, tool_permissions, asset_scope, approved_by, active/disabled. User chooses skills per project/job; orchestrator creates a frozen `skills_manifest.json` for each job. Provider-specific adapters translate manifests into supported managed-skill bindings, safe file mounts, or controlled instruction contexts; no provider should silently ignore a selected skill. Track `requested`, `resolved`, `supplied`, `used/evidenced`, and `failed` states separately. Never auto-execute arbitrary skill scripts in API process. Start curated + audited; user-uploaded packages require zip-slip/symlink/size validation and authorization, and executable scripts require a dedicated sandbox policy.

**Two-hour constraint:** do not ship a fake Skills page. If engineering time permits, ship one real curated, non-executable skill as job-bound instructions and demonstrate via recorded job manifest. Otherwise label functionality as architecture-complete, implementation pending, not `complete`.

## 10. Notifications and state communication
Two independent layers:
- `ActionFeedback`: mutation started/finished/failed; contextual inline state plus one accessible toast for failures or background results. Network and validation errors contain what happened + how to fix + retry/navigation when applicable. No duplicate spam when the page already makes success obvious.
- `ActivityInbox`: durable `JobEvent`-backed events with unread, read, dismiss, cursor paging, deep links, optional sound, and subscriptions. Prefer existing SSE for job detail, 5s polling for workspace-level events as interim. Migrate to notification stream if it improves reliability. Keep server IDs and dedupe across page refresh and multiple tabs. First-load outstanding unread notifications appear in Inbox; high-priority fresh events may toast depending on preferences. Never discard them because a toast was suppressed on initial load.

Create one `useAction` notification policy that individual mutations can opt into; do not globally spam every poll or retry. Translate backend errors to short user language but preserve code/request ID in expandable technical details. Support quiet mode/reduced motion.

## 11. Job activity and cost transparency
Event projection `{stage, state, title, explanation, initiated_at, completed_at, last_update, attempt, provider, cost, actionable_error}` from existing job events; track lifecycle `queued -> research -> storyboard -> coding/generation -> render -> QA -> review -> publish` with branches (blocked, failed, canceled, retried, paused). Only show measured progress and known completion; no invented percentage, ETA or open-ended 'almost done'. Separate stage completion from external readiness; surface model provider and budget details before submission and in events, with secret-free logs for developer mode. Render step views for non-technical creators, raw events only behind disclosure.

## 12. Proposed APIs / state contracts
Minimal CEO sprint should reuse existing paths. Add only necessary optional fields and avoid migrations unless a feature cannot work without one:
- `POST /projects` then `POST /projects/:id/media` then `POST /videos` with `project_id` and `reference_asset_ids`.
- `GET /projects/:id/timelines`, `POST /timelines`, `POST /timelines/:id/edit/plan`, `POST /edit-sessions/:id/execute`, `POST /timelines/:id/render`; preserve optimistic version checks.
- `GET /videos/:id/events` SSE; `/notifications` and `/notification-preferences` existing.
- For edit planning, explicitly expose `mode` (`heuristic`, `llm`, `fallback`) and `fallback_reason`, or return a visible provider error instead of silently downgrading. Only advertise `AI edit` if the model path was used; no fake success.
- Post-CEO `POST /projects/:id/skill-bindings`, `GET /skills`, schema migrations with versioning; `POST /reference-resolutions` is service-level internal, not necessarily public endpoint.

## 13. Two-hour shipping sequence: vertical slice first
These timeboxes are allocation targets, not guarantees.
| Time | Build | Exit gate |
|---|---|---|
| 0–12m | Repo backup / baseline, identify existing tests, design tokens, choose route owners | Preserve working branch, baseline captured |
| 12–32m | Hallmark-informed shell, Home creator CTA, project navigation, button/field components | No dead navigation; keyboard and 390px pass |
| 32–55m | Creation journey: project creation -> reference upload/choose -> provider/budget -> submit | Selected refs persist in actual job request; errors actionable |
| 55–75m | Global feedback and activity stages; keep raw developer details | Toast/inline feedback, visible pending, failed and review states, route-safe event history |
| 75–100m | Real video editor shell + synchronized player/clip timeline + plan/execute/version select | One actual supported edit creates new immutable revision; no fake editable tools |
| 100–110m | Connections readiness and review-page continuity; fix critical UX regressions | Model selection, limited preflight, approval links work |
| 110–120m | Run build, focused Playwright and backend tests, check responsive states, seed demo, write evidence and blockers | Green critical flows or explicit rollback/no-go |

**If slipping:** scope down visual customization before cutting correctness; preserve new creation/ref flow, readable events, notification failures and truthful editor. Cut optional animations, complex drag-and-drop and advanced settings redesign. Never compromise security, approvals or immutable versions.

## 14. Roadmap after CEO
**Release 1:** creator-first frontend, real reference selection, reliable feedback, accurate basic clip editor and stable demo.
**Release 2:** reference-resolver with actual vision frames and authorized inputs, job-level skill registry, visual storyboard review, manual timeline editing, typed edit-plan diagnostics.
**Release 3:** live source-aware frame preview, element inspection/selection, keyframes, video waveform/thumbnail generation, provenance UI, resumable uploads, robust media proxies and performance profiling.
**Release 4:** optional HyperFrames integration evaluation, richer permissions and skill ecosystems, multi-user review/collaboration, scalable storage and event delivery.

## 15. Acceptance and release gates
1. A new creator can start a video and attach a reference without visiting an unrelated hidden project page.
2. Reference media is visibly uploaded and selected, and the resulting job retains the selected IDs. Actual visual-contents-to-agent delivery is separately labeled until proven.
3. Buttons, dialogs, forms and navigation have real handlers; no misleading no-op controls.
4. Success/failure/pending feedback appears for critical user actions; persistent notifications survive refresh.
5. Job progress is explained in non-technical language, with raw JSON only in Developer details and no fake percentages.
6. Editor plays a real MP4, seeks to selected clips, shows frame-derived timing, calls an actual edit action, and preserves parent revision.
7. Edit-planning mode is truthful; LLM provider failure cannot silently masquerade as an AI-generated plan.
8. Model/provider controls reflect supported capabilities; preflight never guarantees a live render if only read access was verified.
9. Review still signs exact artifact hash, and new edits invalidate prior approval as before.
10. Cross-workspace asset access and key leakage tests pass; untrusted source executes only in isolation.
11. Build, targeted Playwright, backend test suite and visual mobile checks actually run; failures reported with trace.
12. Demo seeded artifacts are labeled local deterministic fixtures; no claim of live cloud end-to-end/publishing absent authorization.

## 16. CEO demo (3–5 minutes)
1. Open Home: one brief, primary Create action, a resumable project.
2. Create a project, upload a reference, declare its role, preview it, select it.
3. Choose provider/model/effort, review spend cap and preflight, queue a job (or show a clearly labeled seeded job if live providers unavailable).
4. Open Activity: explain script -> coding -> rendering -> QA and a blocked/retry state in plain language.
5. Open Editor: play MP4, click a timeline clip to seek, submit a supported edit, preview operation/cost, compare prior/new version.
6. Show exact-version human approval, connections and publishing readiness, with externally blocked tasks labeled.

## 17. Sources checked (research references)
- Hallmark official skill: https://github.com/Nutlope/hallmark/blob/main/skills/hallmark/SKILL.md
- Hallmark redesign: https://github.com/Nutlope/hallmark/blob/main/skills/hallmark/references/redesign.md
- Hallmark interaction states: https://github.com/Nutlope/hallmark/blob/main/skills/hallmark/references/interaction-and-states.md
- HyperFrames source and docs: https://github.com/heygen-com/hyperframes ; https://github.com/heygen-com/hyperframes/blob/main/docs/studio/index.mdx ; https://github.com/heygen-com/hyperframes/blob/main/docs/packages/studio.mdx
- Runway references: https://help.runwayml.com/hc/en-us/articles/52963720640275-Using-reference-media-to-guide-your-generations
- Agent Skills standard: https://agentskills.io/specification
- Remotion experimental SDK: https://www.remotion.dev/docs/sdk/adding-to-your-app

## 18. Engineering handoff discipline
Before touching files, run baseline and record actual commands/outputs. Keep old routes and public contracts compatible. Limit files touched per workstream; no parallel edits to `app.tsx`, `api.ts`, shared schemas or the same CSS without integration ownership. After each integrated vertical slice, update `project/PROJECT_STATE.yaml`, `project/CURRENT_WORK.md`, `project/CURRENT_HANDOFF.md` and `project/VERIFICATION.md`. Complete with a concise demo guide, honest feature verification matrix, screenshots at 390/1280/1920 and a known-blockers table. Do not equate fixture tests, UI stubs or seeded video with live production proof.
