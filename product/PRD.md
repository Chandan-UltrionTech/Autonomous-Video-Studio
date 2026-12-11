# Product Requirements Document (PRD)

## Product overview
Autonomous Video Studio is a secure web application for researching, scripting, storyboarding, coding/animating, rendering, reviewing and distributing short-form videos. It's a configurable provider-agnostic orchestrator, NOT a single-model prompt editor. Initial use: professional 9:16 vertical Instagram Reels and YouTube Shorts; extensible to other formats, languages and social networks.

## Personas and RBAC
- **Owner/Admin** manages organization/workspaces, AI credentials, budgets, account connections, automation rules, default profiles and roles.
- **Producer** can configure providers, create videos, edit drafts, schedule jobs, request revisions and view costs; cannot publish unless additionally authorized.
- **Reviewer/Approver** sees full evidence and audiovisual preview, can approve/reject/request revision with comments; approval requires explicit identity and audit record.
- **Publisher** may initiate approved publication, manage schedules, inspect remote outcomes and retry safely.
- **Viewer** read-only jobs/library/reports. Minimum viable role separation must be real in API, not just hidden frontend buttons.

## Functional requirements (IDs are acceptance-test anchors)
### Accounts and connectors
- FR-001 Authentication, session management, roles, tenant/workspace isolation, audit trail.
- FR-002 Connect/disconnect/test OpenAI Stage 1, Anthropic Stage 1, Gemini Stage 1 with model discovery/capability and credential validity feedback.
- FR-003 Connect/test OpenAI managed Agents, Anthropic Managed Agents, self-hosted coding-agent environments; display beta eligibility, runtime dependencies, agent sandbox availability, limits and credential errors.
- FR-004 Connect/test YouTube OAuth, Instagram eligible professional account publishing, optional Postiz. Real permission/capability status; token expiry and reconnect.
- FR-005 Provider choice can be explicit or Auto per stage, with costs/constraints, fallback policy, provider pinning, and persisted model versions.
### Brief and autonomy
- FR-010 Manual brief: topic, genre, audience, style, language, length, scene count, format, target platform, voice, music rules, brand guide, source constraints, prohibited topics, priority, budget.
- FR-011 Automatic mode generates topics without user input from configured trend sources; record observation time, geo, origin URLs, freshness and scores; dedupe by semantic fingerprint.
- FR-012 Schedule automation by timezone/cadence/quiet hours; daily quotas, max concurrency, pause/kill switch, failure/backoff and override on provider outage.
- FR-013 Quality-based topic selection includes search momentum, target audience relevance, story potential, source credibility, visual feasibility and safety; uncertain factual claims blocked or flagged.
- FR-014 Autopilot and manual mode converge on one identical pipeline; automation alone never grants publication consent.
### Research, scripting and creative specification
- FR-020 Stage 1 independently selects configured model, gathers primary/secondary citations, records source/time/claim references and factual confidence.
- FR-021 Create layered outputs: research dossier, creative premise, hook variants, beat sheet, screenplay, narrated dialogue, timed scene list, visual/camera/transition/SFX/music directions, production brief, publishing metadata.
- FR-022 Strong storytelling rules: clear hook, stakes/curiosity, rising progression, factual accuracy, purposeful scene boundaries, synchronized sound/captions, platform-appropriate pacing, non-generic conclusion.
- FR-023 Validate schema and timelines (nonoverlap/coverage), narration word budget, rights/safety, style support; reject or repair invalid specification within bounded attempts.
- FR-024 Support script edit, lock facts/voice/style and re-run specified substeps without discarding approved upstream decisions.
### Cloud production and rendering
- FR-030 Stage 2 selects target cloud coding agent/provider; remotely run sandboxed session against reusable project/template and structured spec without human prompt copy/paste.
- FR-031 Persist remote session/task identifiers, provider events, status, activity logs, artifacts, retries, cost, cancellation and recovery.
- FR-032 Generate code/assets/animation/voice/subtitles, return project manifest, source package and/or rendered MP4; verify all output paths/hashes/media streams.
- FR-033 Cloud in-sandbox and hybrid isolated render-worker modes. Detect unsupported modes and graceful permitted fallback.
- FR-034 Standard style library: mascot explainer, doodle/motion graphics, comics; modular animated documentary and complex 3D templates; only mark style supported once render tests pass. Templates versioned/immutable.
- FR-035 Voice selection/language, pronunciation dictionary, audio mixing/ducking, caption generation and collision-safe safe zones. Licensed sound/music provenance.
- FR-036 Video controls: Fast/Balanced/Studio presets and advanced options (research depth, reasoning, renderer concurrency, 720/1080p+, FPS, codec, bitrate/CRF, iteration cap, job priority, max spend, timeout). Expose actual applied options and incompatibilities.
- FR-037 Progress UI shows real step state, logs, frame-based render progress, elapsed times, costs and resource usage. Never invent an overall % for unconstrained agent generation.
- FR-038 Retry failed stage/checkpoint; inspect per-stage logs; cancel/terminate with durable state; ensure output artifact integrity.
### Review and distribution
- FR-040 Automated technical QA (ffprobe, duration, aspect, stream decode, black/silent sections, peak levels, subtitles boundaries, missing assets) plus content QA (claims/source matching, script/video consistency, rights flag).
- FR-041 Human review queue with playable MP4, cover image, script/timeline, source dossier, QA report, provider, cost, version, approval/rejection/revision and comments.
- FR-042 Revision comments targeted to scene/time; preserve versions and rerun affected work when feasible; any new output changes asset hash and invalidates old approval.
- FR-043 Explicit reviewer approval scoped to immutable asset SHA256, title/caption/description, privacy/audience/target accounts; optional scheduled publication. Dual-approval configurable for organization.
- FR-044 Publishing worker uses official OAuth APIs or connected Postiz; platform-specific validation, upload, processing polling, idempotency, retry/backoff, URL/status recording and audit.
- FR-045 Never publish when approval missing/revoked/mismatched, account disconnected, claims flagged, consent/policy conditions unmet; pause on publishing error.
### Library, analytics, operational management
- FR-050 Searchable/filterable video library with all revisions, source inputs, generated prompts, code snapshots, MP4s, thumbnails, captions, historical publication URLs.
- FR-051 Usage and spend dashboard segmented by model/provider/stage/style/video; cost alerts, quotas, administrative hard stop, subscription/billing ambiguity disclosures.
- FR-052 Jobs page supports paginated listing, filters, audit timeline and download package of project + manifests.
- FR-053 Settings includes brand templates, language/voice/style presets, default models, permissions, alerting, retention periods, schedules and callback URLs.
- FR-054 Webhooks/SSE/polling for asynchronous updates; notifications for approval needed, failure, expiring connection, quota threshold and published results.
- FR-055 Accessibility, responsive desktop/mobile, loading/empty/offline states, useful error recovery.

## Non-functional requirements
- NFR-001 Reliable durable jobs across process restart, external outages, retries and network timeouts.
- NFR-002 Data integrity: immutable version artifacts, secure uploads, write-ahead state events and idempotent publication.
- NFR-003 Isolation: sandbox generated code, deny secrets to untrusted execution, egress restriction, quota CPU/memory/disk and AV/license scanning where appropriate.
- NFR-004 Observability: trace IDs, structured logs, metrics, exceptions, actual per-step latency, source freshness.
- NFR-005 Performance: responsive first load, server-side pagination, streaming progress, asynchronous heavy work, configurable throughput; define SLOs from observed baselines.
- NFR-006 Source/release compliance: truthfulness, policy, music/media rights, moderation and dispute handling.
- NFR-007 Portability: provider adapters and publish connections replaceable without modifying workflow core.
- NFR-008 Multitenancy: user/connection/job isolation even when multiple workspaces share compute.

## Out of scope of unauthorized behavior
No scraping private accounts, no bypass of subscription/API limits, no fake OAuth, no posting before approval, no promises of deterministic generation times, no use of copyrighted visual/audio assets without permission.

## Core UX pages
Dashboard, Create, Autopilot, Jobs, Job Detail/Trace, Review Queue, Video Viewer/Revision, Library, Publishing Calendar, Connections, Templates/Styles, Settings, Usage & Audit; detailed in `UX_SPEC.md`.

## Product measures
Approval-ready success rate, first-pass approval rate, p50/p95 production times by stage, total cost/video, QA rejection causes, retry rate, Autopilot topic quality, duplicate-topic rate, successful posts, failed posts, user time per approval, policy violations (target 0).
