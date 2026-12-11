# Operator runbook

## Setup
1. Read GOAL/architecture/security, provision Postgres, object storage, queue, sandbox runner, and frontend/API origins. 2. Acquire separate provider API credentials and confirm managed-agent eligibility; consumer web plans are not substitutes. 3. Install FFmpeg, Chromium and pinned renderer dependencies in isolated worker. 4. Configure OAuth callbacks and connect a designated test YouTube/Instagram account. 5. Run migration + preflight tests; add validated animation templates. 6. Start worker, scheduler and API; verify readiness, run test job, inspect MP4. 7. Enable Autopilot only after budget cap and review requirement configured.

## Routine actions
- **Pause autopilot:** disable rule and stop scheduled submissions; existing jobs policy configurable.
- **Emergency stop:** disable all new generation and publication dispatch; ask workers to cancel safe tasks; publishing outbox remains audited and paused.
- **Cancel job:** request provider cancellation if possible; mark cancellation requested until confirmed; local renderer termination and temp cleanup.
- **Retry failed job:** inspect last event, identify root cause, reconcile remote session first, rerun failed stage only with new attempt and cap.
- **Rotate API key:** create new secret, update connection reference, test, revoke old secret; revalidate pending jobs.
- **Publishing recovery:** before retry, query remote upload ID/permalink; mark published if already external, otherwise safe retry with same idempotency key.
- **Suspected unauthorized post:** freeze publisher, revoke affected tokens, audit approval history/outbox, notify owner and investigate.

## Incident severity
SEV1 unauthorized publishing/credential leakage/multitenant read; immediate kill switch, key revocation and incident report. SEV2 widespread generation failures, persistent queue deadlock, quota spend breach. SEV3 isolated provider outage/render style failure. Document timestamps, impact, resolution, prevention.

## Backups/recovery
Postgres PITR and object store retention/versioning; restore test quarterly. Job events and artifact checksums allow reconciliation. Never replay publication outbox indiscriminately after restoring snapshot; query remote platform state first.

## External blockers
For missing API beta access, OAuth app review, platform policy, renderer license, undocumented quota: set exact connector/status `blocked_external`, include official link, account action and last checked time; never simulate real success.
