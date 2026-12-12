# End-to-end test strategy and acceptance evidence

## Priority proof that Stage 2 actually CODES video
Execute `quality/DYNAMIC_VIDEO_E2E_PROOF.md` (DG-01..DG-10). The VIDEO CODING AGENT must produce **different executable scene implementations** for distinct prompts, and either cloud-hosted or hybrid sandbox must execute them for genuine MP4s. Cloud JSON-only composition + backend canned draw is a FAIL even if ffprobe passes.


## Test layers
- Unit: Pydantic/schema, scoring, timeline math, status transitions, cost caps, provider capability routing, filenames/URLs, approval hashes.
- Integration: provider test connection, structured research, remote managed session artifact retrieval, render command and FFprobe, OAuth callback with official sandbox/test account, object-store file access, queue worker restart and retries.
- Contract: all adapters implement `CONTRACTS.md` and conform to error/status/capability behavior. Stub results allowed **only in tests**, never production.
- E2E: Playwright operator flows, authenticated user roles, video creation, autopilot discovery, review, revision, scheduled/instant publishing, library trace.
- Security: cross-tenant IDOR, replay webhook, prompt injection in source article, SSRF URL, malicious artifact paths, untrusted code access to env/host filesystem, approval bypass, stale artifact approval, OAuth scope, double-upload race.
- Load: 10/50 pending jobs and 1/2/4 parallel renders as capacity permits, API latency, worker memory, queue fairness, rate limits; results observed not predicted.

## Critical scenarios
T001 manual OpenAI research + OpenAI managed production + MP4 + review.
T002 manual Anthropic research + Claude Managed production + MP4 + review.
T003 fully autonomous with empty topic + source-backed trend + MP4 + approval queue.
T004 choose unsupported provider or missing beta API entitlement → user-visible error, never fake execution.
T005 scene-level revision creates new asset hash and removes prior approval.
T006 attempt publish without approval / with changed target / changed caption / rejected state → 403/409, no provider call.
T007 authorized YouTube publish to connected test channel, real remote ID and result retrieval.
T008 authorized Meta reel publish to eligible test account if permission granted; else `BLOCKED_EXTERNAL` with evidence, not PASS.
T009 worker killed mid-remote task, restart resumes/reconciles and no duplicate task.
T010 network timeout during upload, reconcile target and avoid second post.
T011 source claims unverified, topic skipped/flagged; dangerous false claims never automatically asserted.
T012 720p and 1080p render, output FPS/concurrency log shows actual applied values.
T013 quota cost cap and pause autopilot prevents new requests.
T014 generated code cannot access publishing keys, metadata addresses or sibling jobs.
T015 platform account disconnect invalidates scheduling.
T016 tests for audio presence, black frame anomaly, text safe zone and captions.

## Evidence standard
For each test: exact repo SHA, command/CI link, fixture/real key permission type, timestamps, observed outputs, logs, screenshot or actual MP4, remote ID if published, PASS/FAIL/BLOCKED_EXTERNAL. Mock testing cannot substitute for actual platform smoke tests.

## Quality gates
Typecheck/lint/security scans green, migrations verified, actual MP4 media probe checked, review invariants pass, API status honest, users able to download final project+manifest, OAuth secrets safe. Do not mark completed without integrated acceptance evidence.

## Additional mandatory launch gates
Run all LG-01..LG-14 defined in `CLOUD_INTEGRATION_AND_LAUNCH_GATE.md` and store proof in `project/VERIFICATION.md`. `WORKING_END_TO_END` is forbidden without real agent execution, real MP4, valid source artifacts, autoplay-disabled human approval, verified publication, and no bypass security findings.
