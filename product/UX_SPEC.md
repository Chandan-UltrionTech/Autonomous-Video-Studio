# UX / Interaction Specification

## The primary Generate Video UX
One user brief (or genre-only, or Autopilot blank) → CREATIVE AGENT writes full director brief → selected VIDEO CODING AGENT visibly writes actual project source → renders via cloud/isolated worker → genuine MP4 website player → human review/publish. Provider selector MUST show independent Stage 1 vs Stage 2. Progress distinguishes creative prompt creation, remote source code generation, project build, real rendering and artifact retrieval. Do not show `composition.json`-only output as job success.


## Design principles
Professional control room; high information clarity; platform-specific video preview; states and provenance are visible. Desktop-first responsive, mobile supports review and approvals. Design language: white/neutral base, limited meaningful colors (green complete, amber needs review, red errors), non-decorative progress, no overuse of pills. Keyboard-friendly, WCAG AA contrast, accessible labels and focus, transcripts and captions.

## Navigation and screens
1. **Overview:** KPI cards for active jobs, pending approvals, published/failed, today's spend; pipeline swimlane; latest videos; Autopilot health. Action: New Video.
2. **Create Video:** Manual/Autopilot entry tabs. Manual fields: subject (optional when genre is selected and discovery is enabled), genre, audience/region/language, format, 30/45/60/custom seconds, target channels; style picker previews support status; Stage 1 AI+model; Stage 2 cloud agent+execution mode; Stage 3 QA+publishing; fast/balanced/studio and Advanced drawer. Show estimate labeled 'illustrative' unless measured from history.
3. **Connections:** Cards with provider, type, connection health, available models/capabilities, required scopes, cost caveats and Test button; secrets never read back. OAuth flow browser redirects.
4. **Autopilot:** Master enable/disable, source toggles, category allow/deny, trend region, min source confidence, max daily spend, daily count, max concurrent jobs, schedule/timezone and recent selection rationale. Include dry-run topic discovery.
5. **Jobs:** Search/filter on status, provider, genre, owner, recency. Table with stage and elapsed time; detail uses timeline, logs, costs, source links and actionable errors.
6. **Review Queue:** Big portrait player with scrubbable timestamps and safe-zone overlay, script and sources alongside, QA checks, approval controls. Reviewer may annotate scene/time and choose approve/reject/revise. Explicit platform/title/privacy confirmation.
7. **Video Library:** Card/gallery/list toggle; previews, metadata, revisions, original sources, downloadable project/MP4, publication links, reuse as template.
8. **Publishing:** Scheduled/posted/error calendar; platform-specific metadata preview, account state; retries only on safe idempotent cases.
9. **Usage:** Per-job and per-stage tokens/time/compute/asset costs, provider failure and spend trend; limits and notifications.
10. **Admin:** Roles, retention, feature flags, system audit, render workers, security settings, template registry.

## Interaction rules
- Every button routes to real endpoint; disabled connectors explain why.
- Creating a job returns persistent ID and navigates to detail without blocking request.
- Real-time logs only for authorized workspace; redact secrets and user data.
- User speed preset switches must clearly state which changes apply to **new** jobs or restartable phases only; don't pretend running remote work instantly accelerates.
- Cancel means cancellation requested until provider confirms/worker aborts; don't show 'canceled' prematurely.
- Review revision resets approval and publication eligibility on new version; show diff and version history.
- Upload result always shows remote ID/URL or error; never display fake post success.
- Confirm high-cost settings and publishing targets. Templates show licensing/support status.
- Empty and disconnected states include actionable next steps (Test credentials, connect channel, choose supported style).

## Key UI state vocabulary
`draft`, `queued`, `discovering`, `researching`, `scripting`, `spec_validation`, `generating`, `rendering`, `qa`, `awaiting_review`, `revision_requested`, `approved`, `scheduled`, `publishing`, `published`, `failed`, `cancellation_requested`, `canceled`, `rejected`, `blocked_external`.

## Example copy
'Awaiting your approval: Fireflies, version 3, 46 seconds' / 'The video is ready. Publishing is disabled until you approve this exact version.' / 'Claude Managed Agents unavailable for this credential: missing beta access. Connect another provider.' / 'Rendering 721/1,350 frames (53%)' / 'Agent writing scene 4; completion percentage unavailable.'
