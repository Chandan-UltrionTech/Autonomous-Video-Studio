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

For the PostgreSQL and local-media Compose deployment, take a coordinated
offline snapshot. Pause admission and autopilot, allow in-flight work to reach
a durable checkpoint, and stop all application services. With only PostgreSQL
running, use the following commands on the deployment host.

```powershell
docker compose -p autonomous-video-studio stop web api worker publisher renderer
python operations/compose_backup.py --project autonomous-video-studio --env-file .env backup E:/avs-backups/snapshot-001
python operations/compose_backup.py --project autonomous-video-studio --env-file .env verify E:/avs-backups/snapshot-001
```

Use a restricted backup directory. The tool writes the PostgreSQL dump,
media volume archive, and checksums. Keep deployment configuration and the
Fernet key in the approved configuration and secret backup systems.

For a recovery drill, configure a separate Compose project and start only its
fresh database with `docker compose -p avs-restore-drill --env-file .env.recovery
up -d --wait db`. Run the tool with `--project avs-restore-drill --env-file
.env.recovery restore` and the original snapshot directory. The restore
checks the archive and rejects a populated target. A failed attempt can be
repeated in a new disposable project. Application services remain stopped.
Inspect restored jobs, artifact hashes, approvals, reservations and external
operation receipts before starting dispatch. For production recovery,
reconcile operations against providers before starting the worker or
publisher. A database rollback can predate a remote acceptance.

## External blockers
For missing API beta access, OAuth app review, platform policy, renderer license, undocumented quota: set exact connector/status `blocked_external`, include official link, account action and last checked time; never simulate real success.

## Research evidence

The LangGraph worker ranks discovery evidence and results from Crossref and
Wikipedia. It saves each retrieval batch before calling the research model and
can make one targeted follow-up with those same sources. `EVIDENCE_REQUIRED`
means the saved citations did not establish an answer before screenwriting.
Inspect the evidence ledger and refine the topic if the available sources cannot
answer it. Current claims require a date for the evidence itself.

## Recover a paused coding scene or an ambiguous direct clip

- Open the failed job and select a saved scene under **Continue saved coding session**. The form shows the remaining authorization and the minimum increase for the selected session. The worker checks whether the existing remote session is paused before applying the new total. OpenAI reports budget and consumption in cents, and charges can lag behind observed consumption. [OpenAI managed-session budget controls](https://developers.openai.com/api/docs/guides/agents-api/sessions/manage)
- Direct clip polling applies to direct-generation operations. Use job activity for coding sessions. When a direct submission has an unknown result, reconcile its saved attempt against the provider before retrying. The worker preserves the original submission intent.
- A timeline edit that returns HTTP 202 remains in progress. The production worker advances the saved clip operation and verifies the current base before assembly. If the base has changed, find any completed clip in project media and plan a new edit against the current revision. A self-managed source attempt with an ambiguous dispatch also requires reconciliation before resubmission.
- A narration-only revision of a LangGraph version with separate stems keeps its encoded video stream. The production worker remixes the saved audio and updates captions, runs QA and issues a new version for review. For an inseparable cloud or final mix, the narration route reports that separate remixing is unavailable.
- A direct clip remains active if the provider cannot confirm its cancellation. Refresh its status before treating it as canceled.

## Recover paid narration and edit planning

- A graph speech operation with a saved response can restore the same narration bytes on worker replay. Reconcile `dispatching` or `unknown` speech and edit-planning requests against the provider before attempting fresh paid work. These synchronous provider calls may lack a remote ID when a response is lost.
- An equivalent model-edit planning request on the same timeline can load its saved response. That response is validated against the timeline before the app creates a plan. Rendering the plan still requires the current base revision and explicit confirmation for paid execution.
- Enable **Send sampled reference video frames to the creative model** only for approved MP4 references. The isolated local runtime produces three timestamped stills for an eligible creative provider. Check the delivery record for the frame times and any metadata-only fallback. [OpenAI image input format](https://developers.openai.com/api/docs/guides/images-vision)

## Production Readiness Operations (Multi-Platform, Financial Ledger, Skills & PG Concurrency)

- **Database Migrations:** Apply Alembic head `0013_publication_snapshot` (`alembic upgrade head`) before launching API or workers.
- **Scoped PostgreSQL Locks & Leases:** Global transaction advisory serialization (`738132700`) is removed in favor of scoped workspace/row locks (`lock_workspace`, `lock_row`, `SELECT ... FOR UPDATE SKIP LOCKED`) and durable `ResourceLease` records. Startup workers call `reclaim_stale_leases` to clear expired crash leases cleanly. Monitor `GET /api/v1/operations/capacity` for active jobs, render slots, and budget exposure.
- **Budget periods and holds.** The workspace daily cap uses UTC. A charge is included on the UTC day of its first billable event. A later reconciliation updates that event’s amount and appends an adjustment at the settlement timestamp. Active unspent commitments carry across midnight. A terminal transition can leave a hold open when an external outcome is unknown. Review the recorded provider operation before releasing exposure. Dashboard reporting can use a different display timezone.
- **Quote changes.** A quote binds one user and one effective production plan. Calculate a fresh quote after changing the plan or ceiling. A held amount may fund one matching job. An expired unattached hold is released on the next reservation transaction. Historical quotes from before the plan version need recalculation.
- **Publication recovery.** Use `POST /api/v1/deliveries/{variant_id}/retry-publish` for a failed deliverable with a usable receipt or a known remote post. An ambiguous release with no usable receipt needs verification in the connected channel. Do not requeue a missing receipt or change identity fields to force a new upload. If restoring a backup with in-flight records, inspect the remote account before enabling publishing.
- **Delivery recovery.** The job page displays pending and failed delivery preparation. Request `POST /api/v1/jobs/{job_id}/deliveries/recover` to prepare missing variants from the active saved source version. A new production worker claim can resume expired delivery operations. Check the source hash and platform QA before approval.
- **Skills review.** New imported and authored packages require review for each exact version. An administrator can open Security review to approve pending versions and reject flagged content. Correct flagged instructions in a new package version. Source archives retain their bytes and uploaded scripts are never executed as part of skill delivery.
- **Render readiness.** Use `docker compose up -d --build --wait` and check `GET /api/v1/health/render` through the web proxy. Both the startup Chromium encoding probe and the Python write probe must pass. `GET /api/v1/health/ready` checks the control plane. Check `docker compose logs renderer` for a failing render profile.

## Authored-source isolation in Compose

The worker and API exchange bounded ZIPs over a Unix socket with the separate
`renderer` service. It runs as UID 10001 with no Docker socket, provider keys,
database access, durable media mount, or network interface beyond loopback.
Every execution gets its own PID, mount, user and network namespaces with
read-only source and writable temporary/output directories. Chromium starts
with its own sandbox. Python disables further user namespaces. The renderer
has one execution slot, a bounded connection queue, four CPUs, a 2 GiB memory
limit without swap, a 256-process limit, file-size and temporary-volume limits,
and per-request execution deadlines. These settings are deployment limits.
Measure capacity on the deployment host before increasing them.

Use a dedicated Linux VM or stronger host isolation and complete a security
review before exposing arbitrary third-party input. The Linux kernel and host
security policy must permit nested unprivileged user namespaces. Keep capability
drops, seccomp, read-only mounts, and the network boundary enabled. An incompatible
host fails readiness. The profile in `infra/render-seccomp.json` is based on the
Playwright 1.66.0 profile, with the mount and chroot system calls needed by the
unprivileged namespace launchers. [Playwright container guidance](https://playwright.dev/docs/docker) ·
[Docker security model](https://docs.docker.com/engine/security/) ·
[Docker resource limits](https://docs.docker.com/engine/containers/resource_constraints/)

For a disposable Compose deployment, copy `quality/prove_compose_renderer.py`
to `/tmp/prove_compose_renderer.py` in the worker and execute it with a new
path under its media volume. The script uses local eSpeak narration and authored
fixture code for both execution profiles. It writes the source ZIPs, manifests,
QA, captions and final videos. The evidence contains no managed-provider calls.
Check API and worker readiness again after restarting the renderer and worker.

## Optional private motion worker

Use a dedicated Linux render host with runsc registered on its private Docker engine. Preload the reviewed images from infra/manim and infra/remotion. Record each complete sha256 image ID from docker image inspect. Verify the deployment's Remotion license before enabling it. Set STUDIO_REMOTION_LICENSE_DETERMINATION to free_tier_eligible or company_license only when supported by that review. Leave unavailable image settings empty.

1. Install the same AVS backend release in a dedicated virtual environment. Run the broker under a separate service account with access only to the isolated render daemon. Treat that daemon as privileged. Keep application credentials, provider keys, other workloads and public listeners off it.
2. Provision /run/avs-motion on startup with broker ownership, worker group 10001 and mode 2750. Set AVS_MOTION_SOCKET_DIRECTORY to this path for Compose. Configure identical STUDIO_MANIM_IMAGE, STUDIO_REMOTION_IMAGE and license settings on both sides. Supply STUDIO_MOTION_SOCKET=/run/avs-motion/render.sock and STUDIO_NO_SPEND=1 to the broker. Launch python -m studio.media.motion_service with the private DOCKER_HOST. Keep application environment files out of its working directory.
3. Wait for startup probes. From the worker account, check studio.runtime_adapters.available_runtimes() for the intended image IDs. An absent socket, mismatch or unavailable runtime must prevent selection. Use docker compose -f compose.yaml -f infra/compose.motion.yaml config --quiet before applying the override to the worker. Only the worker receives the read-only directory mount. Never mount the engine socket into the application.
4. Run python quality/verify_motion_graph.py in a test environment with both image IDs, licensing, broker access and media dependencies. It requires both fixture cases to execute. Verify output receipts, full decode and queue limits before sending real jobs. Check service errors, queue age and abandoned containers after interruption.
5. Drain work before SIGTERM. The service stops accepting requests and active renders check for shutdown during progress. Confirm no remaining containers before removing a stale socket after a crash. Roll back by restoring the previous worker configuration and corresponding pinned images. Preserve historical pins for replay. Reconcile uncertain billing and session IDs before resuming interrupted jobs.

## Scene cache and transient provider uploads

Apply `alembic upgrade head` including `0021_upload_cleanup` before starting updated workers. Keep the worker data directory private. Cache entries under `motion-cache/<workspace>/<job>` contain silent user video. Include them in tenant erasure and retention. Remove expendable entries only when the job is idle. Workers without the same storage can render cold. No generated source receives a cache mount.

The worker records intent before upload. It commits managed input ownership with workspace receipts. After a crash the normal worker loop can reclaim expired claims and abandoned staging attempts. A live job lease delays deletion. Managed files in use and ambiguous dispatches remain protected. Resolve ambiguous submissions with the provider before changing job state. Cleanup does not resubmit generation.

Check the journal in the application database without retrieving credentials or file handles.

```sql
SELECT provider, state, count(*) AS tickets, min(due_at) AS earliest_due
FROM upload_cleanup
WHERE state <> 'deleted'
GROUP BY provider, state;
```

- `staging` and `orphan` cover uncommitted transfers. A claimed orphan can no longer be attached.
- `pending`, `claimed` and `retry` track deferred work. Claims expire after two minutes. Keep the original connection available. A changed credential fingerprint prevents deletion. No-spend mode suspends network cleanup.
- `needs_review` can mean ownership could not be established or discovery exhausted a page sequence after 48 hours. Check the ticket against the original account and provider audit trail. Never delete by an ordinary filename, size or timestamp alone. A missing listing alone does not prove deletion.
- `deleted` records successful deletion or an already absent known file. The journal covers transient AVS uploads initiated after rollout. Provider-created outputs and historical files have separate retention policies.

## Motion render crash safeguards

Use a separate persistent `STUDIO_MOTION_LEASE_DIR` for each private Docker engine. Default is `~/.local/state/avs/motion` for the supervising account. Use a private local directory owned by that account with mode 0700, never a guest mount. All supervisors sharing this engine should use the same directory. Retain it across restarts. The broker and direct worker recover unlocked attempts on startup. Cleanup failures leave the record for the next scan. Inspect broker warnings and Docker availability before retrying. Never prune by container name prefix.

Both reviewed images need GNU `/usr/bin/timeout`. The timer runs as container PID 1 and starts before untrusted project extraction. Existing supervisor timeouts and cancellation remain active. Verify both crash scenarios in [Section 6](../project/SANDBOX_AND_PRODUCTION_READINESS.md) after changing runtimes, service accounts or host storage.
