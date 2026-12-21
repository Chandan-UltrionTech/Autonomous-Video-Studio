# UX Baseline Audit — Autonomous Video Studio

**Audit date:** 2026-12-14  
**Scope:** Full-stack audit of current repository baseline before executing the product-wide Creative Control Room UX rebuild.

## 1. Current Stack & Tooling Inventory
- **Frontend:** React `19.3.1`, TypeScript `5.9.3` (strict), Vite `8.4.2`, React Router DOM `7.0.0`, TanStack React Query `5.108.7`, Lucide React `0.577.0`, `@fontsource-variable/geist` `5.2.0`, Playwright `1.58.0`.
- **Installed/Partially Provisioned UI & QA Dependencies:** `@radix-ui/react-{dialog,dropdown-menu,select,tabs,tooltip}`, `react-hook-form`, `@hookform/resolvers`, `zod`, `recharts`, `sonner`, `class-variance-authority`, `clsx`, `tailwind-merge` are in `web/package.json`; `tailwindcss` `4.3.5`, `@tailwindcss/vite` `4.3.5`, `vitest` `5.1.2`, `@testing-library/react` `16.3.3`, `@testing-library/user-event` `14.6.15`, `jsdom` `29.1.1`, `@axe-core/playwright` `4.14.1` exist in `web/node_modules` and need explicit `web/package.json` / `vite.config.ts` / `vitest.config.ts` wiring.
- **Backend:** Python 3.12+, FastAPI, Pydantic v2 (`extra="forbid"`), SQLAlchemy 2, Alembic (latest applied schema in `.studio-data/studio.db` is `0016_ux_redesign_foundations`, with `0015_ux_redesign_display_title.py` and `0016_ux_redesign_foundations.py` currently 0 bytes on disk and unmapped in `backend/studio/db.py`), PostgreSQL 18 (`initdb`/`pg_ctl` available locally) & SQLite, LangGraph + `PostgresSaver`/`SqliteSaver`.
- **Media Tools:** `ffmpeg.exe`, `ffprobe.exe`, Playwright Chromium/Edge.

## 2. Current Frontend Files & Routes (`web/src/`)
- `web/src/app.tsx`: Auth (`Login`), `ActionFeedback`, toast queue + Web Audio chime, `Notifications`, `Studio` sidebar/topbar shell, routes:
  - `/`, `/create`, `/autopilot`, `/skills`, `/jobs`, `/jobs/:id`, `/videos`, `/videos/:id`, `/projects`, `/projects/:id`, `/notifications`, `/review`, `/library`, `/publishing`, `/connections`, `/usage`, `/settings`.
- `web/src/overview.tsx`: `Overview` (Home), `LibraryCard`, `JobIndex` (`/jobs`, `/library`, `/videos`, `/review`).
- `web/src/projects.tsx`: `ProjectsPage`, `ProjectPage` / `ProjectDetail`.
- `web/src/production.tsx`: `CreatePage` / `VideoForm`, `ProductionFields`, `DestinationSelector`, `PresetControls`, `SpecialistModelFields`, `AutopilotPage` / `RuleForm`.
- `web/src/review.tsx`: `JobPage`, `ProductionTimeline`, `VideoVersion`, `DecisionForm`, `PublishForm`, `MultiPlatformDeliveries` / `DeliveryVariantCard`, `PlanDecision`, `ContinueCodingSession`, `NarrationPreview`.
- `web/src/operations.tsx`: `ConnectionsPage`, `ConnectionEditor`, `WorkspaceModels`, `PublishingPage`, `OperationsPage` (`/settings`).
- `web/src/usage.tsx`: `UsagePage` (forecast KPIs, inline SVG daily bar chart, scenario planner, ledger filters, CSV export).
- `web/src/skills.tsx`: `SkillsPage`, `SkillChoices`, `PackageCard`, `SecurityDecision`.
- `web/src/editor.tsx`: `DirectVideoGeneratorPanel`, `HybridEditorPanel`, `TimelineWorkspace` (preserved core editor engine).
- `web/src/references.tsx`: `ReferencePicker`, `ReferenceUpload`, `ProjectReferences`, `ReferenceInterpretation`.
- `web/src/voice-browser.tsx`: `VoiceBrowserPanel`.
- `web/src/style-previews.tsx`: `StylePreviews`.
- `web/src/ui.tsx`, `web/src/api.ts`, `web/src/styles.css`.
- **Empty placeholder files found in checkout:** `web/vitest.config.ts`, `web/src/design-system/tokens.css`, `web/src/design-system/components/{InlineRename,StatusBadge}.tsx`, `web/src/design-system/patterns/{EmptyState,PageHeader}.tsx`, `web/src/lib/{cn,error-messages,query-keys,status-presentation,status-presentation.test}.ts(x)`.

## 3. Data Models & Backend Endpoints (`backend/studio/`)
- **Core tables (`backend/studio/db.py`):** `Workspace`, `User`, `AuthSession`, `Project` (DB has `name_manual`, `is_draft`, `draft_expires_at`, `updated_at`), `MediaAsset`, `Job` (DB has `display_title`, `display_title_manual`), `JobEvent`, `NotificationRead`, `StageArtifact`, `CustomVoice`, `Version`, `Artifact`, `Review`, `Connection`, `Account`, `Publication`, `Rule`, `Topic`, `ProviderOperation`, `TimelineRevision`, `EditSession`, `Usage`, `Audit`, `ProductionRun`, `AgentRun`, `CreativeArtifact`, `SceneTask`, `ArtifactDependency`, `PlatformProfile`, `ProductionTarget`, `OutputPlan`, `DeliverySet`, `DeliveryVariant`, `DeliveryApproval`, `PriceCard`, `ProductionQuote`, `WorkspaceBudget`, `BudgetReservation`, `BudgetMovement`, `BillableEvent`, `SkillPackage`, `SkillVersion`, `SkillRoleAssignment`, `OutboxMessage`, `ResourceLease`.
- **Working endpoints:** `/auth/*`, `/me`, `/videos`, `/library`, `/reviews/queue`, `/videos/{id}`, `/videos/{id}/events` (JSON + 25s SSE), `/videos/{id}/cancel|retry|continue|reviews|draft|creative-plan/review|production-run|scenes/{scene}/regenerate|narration/regenerate|deliveries`, `/projects`, `/projects/{id}`, `/projects/{id}/media*`, `/providers`, `/connections*`, `/model-preferences`, `/production-presets`, `/templates`, `/autopilot/rules*`, `/publish-accounts*`, `/publications*`, `/settings*`, `/usage*`, `/audit`, `/skills*`, `/speech/*`, `/video-generation/*`, `/timelines*`, `/edit-sessions*`, `/operations/capacity|artifacts/gc|billable-events/{id}/reconcile`.

## 4. Known UX, Architectural, and Data Debt
1. **Broken migration chain (`P0`):** `0015_ux_redesign_display_title.py` and `0016_ux_redesign_foundations.py` are 0-byte files while `.studio-data/studio.db` is stamped at `0016_ux_redesign_foundations` and `db.py` lacks the new mapped columns/indexes. `alembic current` and `alembic heads` currently error out.
2. **Naming & destructive `PATCH` (`P0`):** `backend/studio/projects.py::standalone_project` falls back to `"Untitled video"`; `web/src/ui.tsx::JobTable` and `web/src/production.tsx` repeat `"Untitled video"`. `PATCH /projects/{id}` takes full `CreateProject` and overwrites settings. No targeted project rename or independent video `display_title` rename endpoint exists.
3. **Home (`/`) clutter (`P0`):** `Overview` (`web/src/overview.tsx`) has a large `home-start` hero, a cramped 5-column `.lanes` Kanban (`minmax(94px, 1fr)`), an unbounded full provider-readiness list in the sidebar, and places summary metrics at the bottom of the page.
4. **N+1 thumbnail waterfall & incomplete list metadata (`P1`):** `LibraryCard` (`web/src/overview.tsx`) performs `GET /videos/{id}` per card solely to extract a thumbnail URL. `GET /videos` only searches `Job.topic` (not `display_title` or `Project.name`), ignores `updated_at` / title sorting, lacks `meta` pagination info, and `/reviews/queue` omits `awaiting_plan_review` unless requested.
5. **Projects (`/projects`) thin UI (`P0`):** Only lists `project.name` + `style_id`, with no thumbnails, video counts, search/sort, inline rename, or structured tabs on detail.
6. **Create (`/create`) complexity & reference friction (`P0`):** Single long scrolling form using native `<details>` disclosures for presets, style previews, voice browser, advanced render settings, LangGraph controls, and specialist overrides; forces manual "Create project for references" before attaching images/clips; mixes Recommended defaults with raw infrastructure controls; lacks clear 4-step progress and integrated Review & Create summary.
7. **Live Production (`/videos/:id` & `/jobs/:id`) opacity (`P0`):** Shows everything (timeline, LangGraph runs, video review, deliveries, hybrid editor, direct gen, narration, script, reviews, raw JSON `DataDetails`) in one long scroll. Does not separate SSE transport state, worker lease/heartbeat health, and `last_meaningful_event`, leaving 5–10 min AI steps feeling frozen.
8. **Needs Review (`/review`) & Publishing (`/publishing`) separation:** `/review` only lists a table without video-first/plan-vs-final distinction; `/publishing` mixes OAuth setup disclosures with destination/publication tables and lacks Ready/Scheduled/Published/Needs attention sections and composer flow.
9. **Connections (`/connections`):** `ConnectionEditor` calls `formElement.reset()` on `catch` (wiping nonsecret inputs on error); renders an ungrouped/unsearchable grid of ~18 provider cards below model defaults; lacks selected-workflow readiness banner.
10. **Usage (`/usage`), Settings (`/settings`), Autopilot (`/autopilot`), Skills (`/skills`), Notifications (`/notifications`):** Usage uses a tiny hardcoded 140px SVG bar chart and mixes overview/forecasts/ledger; Settings dumps capacity, policy, add member, raw health JSON, and audit log on one page; Notifications lacks grouped video/category tabs (`Needs action`, `Updates`, `All`).
11. **Design system & styling debt:** `styles.css` uses raw CSS with no Tailwind v4 tokens, contains `border-radius: 50%` dots/avatars (violating no-pill requirement if expanded to chips/pills), and uses native `<details>` disclosures as primary navigation.

## 5. Planned Changes Requiring Backend Schema / API Work
- **Schema (`0015` & `0016` + `db.py`):** Restore `jobs.display_title`, `jobs.display_title_manual`, `ix_jobs_workspace_updated`, `projects.name_manual`, `projects.is_draft`, `projects.draft_expires_at`, `projects.updated_at`, `ix_projects_workspace_updated`, `ix_projects_is_draft`, with safe backfill of historic records (no `"Untitled video"`).
- **Endpoints & projections:**
  - `PATCH /api/v1/projects/{id}/name` (non-destructive rename) and `PATCH /api/v1/videos/{id}/title` (independent display title update).
  - `POST /api/v1/drafts`, `GET /api/v1/drafts/{id}`, `POST /api/v1/drafts/{id}/media`, `DELETE /api/v1/drafts/{id}/media/{asset_id}`, plus atomic draft promotion/attachment in `enqueue()`.
  - `GET /api/v1/videos/{id}/progress` (truthful `JobProgressView` separating worker lease, SSE/events, queue position, measurable units, elapsed, empirical-only estimate, action required).
  - `GET /api/v1/home/summary` (workspace-wide counts, active work, needs action, recent videos, workflow-scoped readiness, autopilot, admin-only spend).
  - Enhanced `GET /api/v1/videos` / `/library` / `/reviews/queue` and `GET /api/v1/projects` with batch-loaded thumbnails/counts/project names, `q` across `display_title`/`topic`/`project`, `sort`/`status_group`/`review_type`, and envelope `meta` pagination.
  - `GET /api/v1/settings/members` (read-only member listing without secrets) and enhanced `/notifications` category/grouping fields.

## 6. Baseline Verification Snapshot
- `ruff check backend tests`: 0 errors.
- `npm --prefix web run build`: clean (`tsc --noEmit` + Vite `476ms`).
- `npm --prefix web test`: 22/22 Playwright baseline specs passed (`28.9s`).
- `alembic current`: failed prior to migration restoration due to 0-byte `0015`/`0016` files.
