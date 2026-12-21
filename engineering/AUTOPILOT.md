# Autonomous discovery and selection

## Sources and compliance
Provider adapters for (1) allowed Google Trends RSS, where available; (2) YouTube Data API, noting popular-video data is not a universal trend forecast; (3) publisher RSS/news search; (4) authorized Reddit data; (5) optional Firecrawl/MCP search connectors. Record source URL, permission/rate limit, published/observed time and geography. Never imply access to restricted platform trend APIs.

## Discovery algorithm
Fetch candidates within fixed geo/time window → clean/dedupe titles and semantic fingerprints → classify topics/taxonomy → gather multiple independent evidence links → reject stale/unsupported/restricted/conflicting claims → score relevance, growth/momentum proxy, freshness, story potential, visual feasibility, audience fit, source confidence, safety and cost → rank with transparent score components → check recent video history and channel diversity → select -> create ordinary pipeline job. Auto mode must function with no user genre/style; defaults are configurable. Trend API unavailability creates clear fallback evidence or no-job event, not invented trending claims.

## Autopilot rule fields (updated 2026-12-21, Alembic `0022`)
`enabled, timezone, schedule_rrule_or_cron, genre_allowlist, topic_blocklist, audience, language, region, source_set, max_topic_age_hours, min_sources, min_evidence_confidence, style_policy, stage1_policy, stage2_policy, publication_targets, target_account_ids, per_account_daily_cap, format_class, use_global_schedule, max_videos_per_day, max_daily_spend, max_parallel_jobs, quiet_hours, review_required=true, notification_policy, cooldown_days, pause_on_repeated_failures`.

## Multi-account scheduling & caps
- Rules target explicit social accounts via `target_account_ids` and enforce `per_account_daily_cap` per account alongside workspace-level caps.
- `format_class` scopes rule output format (e.g., short-form vs landscape) to match connected destination accounts.
- `use_global_schedule` enables automatic slot assignment from the workspace global schedule with next-slot preview in `DeliveryVariantsPanel.tsx` and `GlobalSchedulesPanel.tsx`.
- Management UI lives in `web/src/features/autopilot/AutopilotPage.tsx` and `web/src/features/connections/SocialAccountsPage.tsx`.
- Under `STUDIO_NO_SPEND=1` (default), autopilot execution queues are held until explicitly enabled.

## Safety
Only create content when evidence is adequate. For public health, sensitive news, legal/financial advice, use higher source requirements, neutral framing and human fact check. Avoid misinformation, defamatory assertions, personal privacy violations and unauthorized likeness/voice. Automated research should not add unsupported 'certainty'. Avoid duplicate or excessively similar topics in rolling window.

## Scheduling reliability
Lease unique `(rule_id, scheduled_window_start)` before spawning; UTC internal, local timezone for human rule; handle DST and missed runs explicitly (skip/catch-up configurable). Quota and budget check before generation. Kill switch stops new work, optionally cancels queued/running jobs; never auto-publish unreviewed content.

## Trend evaluation fixtures
Test candidate ingestion, source-time precedence, independent corroboration, missing sources, dedup, topic bans, spending cap, timezone, scheduler restart, deterministic score reproducibility. Store rationale for chosen and rejected top candidates.
