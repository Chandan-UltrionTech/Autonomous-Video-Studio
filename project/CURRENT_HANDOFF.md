# Current Handoff

> Older entries prior to 2026-12-21 were rotated to `archive/project/CURRENT_HANDOFF.full-2026-12-21.md` (do not read unless explicitly asked).

## Active Baseline (2026-12-21)

- **Source of truth:** Current working tree + active docs outside `archive/`.
- **Default safety lock:** `STUDIO_NO_SPEND=1` (unset or `1` blocks external paid calls, queues, autopilot, publisher, S3, and realtime speech).
- **Database head:** `0022_multi_account_and_schedules`. Ensure migrations run before starting updated API/worker processes.
- **Documentation policy:** All superseded prompts, dated blueprints, and old reports were moved into `archive/`. Do **not** read files under `archive/` unless explicitly requested by the user.

## Immediate Next Steps (Live Pilot & Hosted Deployment)

1. Review uncommitted workspace changes and freeze a release candidate revision with pinned container images.
2. Provision hosted Linux host with gVisor (`runsc`), PostgreSQL 18, S3-compatible object storage, HTTPS, secrets store, and backups.
3. Authorize funded pilot (`STUDIO_NO_SPEND=0` only when explicitly approved): validate OpenAI Agents API, Claude Managed Agents, Gemini audiovisual review, usage reporting, and file cleanup.
4. Run one short production + one repair cycle with auto-publish disabled; verify executable project, MP4, critique, repair delta, and actual charges.
5. Connect real YouTube/Instagram OAuth test accounts, approve exact artifact hash, and verify uploaded post receipt.
6. Run the registered 30-video blinded benchmark ([quality/CREATIVE_BENCHMARK.md](file:///e:/Autonomous-Video-Studio/quality/CREATIVE_BENCHMARK.md)) with 3 independent reviewers.

See [SANDBOX_AND_PRODUCTION_READINESS.md](file:///e:/Autonomous-Video-Studio/project/SANDBOX_AND_PRODUCTION_READINESS.md) and [FINAL_OFFLINE_AUDIT.md](file:///e:/Autonomous-Video-Studio/project/FINAL_OFFLINE_AUDIT.md) for full details.
