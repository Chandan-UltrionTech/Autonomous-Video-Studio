# Autonomous Video Studio — Targeted Verification & Hardening Continuation

**For: BUILDER AGENT (the Codex instance developing the website).**  
**Not for: VIDEO CODING AGENT (the cloud Codex/Claude session producing each video).**

## Mission

Continue from the **existing repository and the current v2 project state**. **Do not restart the project, re-scaffold it, or recreate the main specification.** Our target is exactly the historic workflow: CREATIVE AGENT produces a detailed director brief; the selected cloud VIDEO CODING AGENT writes unique executable audio/animation/video source for that job; cloud or isolated worker runs that authored source and returns a real MP4; the website plays it for human review; only the approved immutable version may be published.

The v2 implementation report states `43 passed, 1 skipped` backend tests, `4 passed` frontend Playwright tests, real Stage 1/TTS, cloud session creation, and local source-executing render tests. It **does not establish a complete live cloud-authored video**: all three live OpenAI agent turns failed before a valid project archive was recovered. Respect this distinction. Do not repeat already verified functionality unnecessarily.

Read `AGENTS.md`, `GOAL.md`, `ROLE_GLOSSARY.md`, `START_HERE.md`, `CLOUD_INTEGRATION_AND_LAUNCH_GATE.md`, `quality/DYNAMIC_VIDEO_E2E_PROOF.md`, `project/PROJECT_STATE.yaml`, `project/CURRENT_WORK.md`, `project/CURRENT_HANDOFF.md`, and `project/VERIFICATION.md`; inspect and verify the actual relevant source files, tests and outputs before making any changes. Treat this document as a **targeted continuation**, not a replacement for the existing product goal.

## P0 — Required actions

### 1. Establish precise external blockers and avoid wasted spend

- Confirm API credential readiness without logging secrets, and distinguish `credit_balance_exhausted`, `session_budget_exceeded`, `project_spend_limit_exceeded`, `organization_usage_limit_exceeded`, ordinary temporary rate limiting, provider inaccessibility, and actual sandbox failures. Do not assume all `usage_limit_exceeded` messages mean the same thing; inspect the turn-level error and billing evidence.
- If OpenAI credits remain exhausted, **do not repeatedly launch expensive live jobs**. Preserve and report the blocker; continue local hardening and tests. If an authorized Anthropic Managed Agents connection exists, it can be used as the alternate Stage 2 path; never fake access.
- After credentials and budgets are genuinely restored, run **one small, bounded live smoke test** first, then **one real 30–45-second creative fidelity test**. Do not start a multi-video expensive E2E suite before the first successfully downloaded, rendered and playable project is confirmed. Record actual per-stage token use, costs, durations and failures.

### 2. Prove the actual Stage 2 architecture, not just session creation

For each live provider claimed as working, demonstrate an authenticated remote session with an actual VIDEO CODING AGENT which receives the full `director_brief.md` + `video_spec.json` + job assets; writes *video-specific executable code* and any original audio/visual assets; returns `project.zip` + `production-manifest.json` with accurate hashes; and produces a real MP4 either remotely or via the isolated renderer executing **that same generated source**. Verify source provenance, artifact upload/download, manifests, hash checks, timing, audio streams, UI playback and revision semantics. A `composition.json` made from fixed motifs is a failure, even if an MP4 can be rendered from it.

Test at least one creative scene involving animated character/object behavior, coordinated narration and sound. After the first live success, test a stylistically distinct second brief to ensure the engine is not merely swapping headlines and colors. Inspect the actual video visually; H.264/AAC validity is necessary but not sufficient. The output must be distinguishable from the former six-motif renderer. Verify project re-rendering without another Stage 1 or Stage 2 request. Preserve execution logs, source archive, frames or preview, final MP4 and the specific remote session/turn IDs.

### 3. Harden untrusted code execution at the OS/process boundary

Treat **any VIDEO CODING AGENT-authored JavaScript or Python as untrusted code**, not safe just because it passes manifest scanning.

- `page.route` request blocking and a stripped environment are useful *defense in depth*, **not a process sandbox**. Audit the actual host execution path, including `src/audio_gen.py`, Python imports, Node packages, subprocesses and browser processes. Confirm service workers are disabled if relying on Playwright request interception.
- Run generated code in an ephemeral, OS-enforced isolated container or VM, with outbound network denied, non-root execution, no host credentials or browser secrets, restricted mounts, read-only input where feasible, bounded CPU/RAM/PIDs/storage/time, and cleanup after execution. Block access to host files, localhost services and cloud metadata endpoints. Ensure publishing tokens and provider API keys are absent from the child runtime.
- If such isolation is not available on the target host, **disable execution of arbitrary generated code on that host** and use a trusted isolated render environment; report the deployment blocker instead of claiming secure isolation.
- Verify that archive validation, hash checks, code-size limits and prohibited-file checks are retained, but do not describe them as a substitute for sandboxing. Add tests for Python/Node egress and filesystem access, not only browser `fetch()` blocking.

### 4. Ensure the creative engine is not silently reduced by technical fallbacks

- Preserve `director_brief.md` in full through Stage 2. Verify it reaches the provider and that Stage 2 instructions do not restrict the agent to fixed motifs, generic diagrams, three sound effects or preset stock layouts.
- The TTS broker and audio mixer may remain reusable infrastructure, but ensure VIDEO CODING AGENT-authored audio code/assets and licensed stems can be used and synchronized; pre-generated narration must not force the creative result into the old simplified style.
- `web_canvas` and `python_frame` may remain supported runtime adapters, but explicitly report the frameworks/styles they can actually execute. Do not advertise unrestricted Blender/Three.js/Remotion capability without a corresponding working runner. If a brief requests an unsupported runtime, surface a clear capability error or use an approved compatible implementation rather than quietly degrading the scene.

### 5. Make the control-room's important statuses evidence-based

- The React Playwright tests currently use mocked `/api/v1/**`. Keep them, but also run an app-level test against the real FastAPI service, with an actual durable job through the worker and real downloaded MP4, once credentials permit.
- Show `Local tested`, `Live verified`, `Blocked: credentials/billing`, and `Failed` separately, per provider and feature. Do not turn HTTP mocks into 'live integration' status.
- Test Cancel/Retry/Resume and display actual stage timings/usage. For speed controls, prove which settings are passed to the provider or renderer and how render concurrency/quality changes; do not claim guaranteed generation times.

## P1 — High-value launch corrections, not unrelated expansion

### 6. Fix Autopilot topic relevance and evidence quality

The report's genre-only topic `April–June 2020 in science` and automatic topic `cm kamal yojana up` prove the pipeline retrieved *some* candidates, not that it selected timely, genre-appropriate, compelling stories. Add or verify: topical relevance to genre/audience, source publication date versus event date, recency where requested, at least one credible corroborating source for factual assertions, deduplication, narrative potential, and documented skip/abstain when sources are weak. Preserve the user's manual topic verbatim when provided. Store the reasons for topic selection and sources in the job. Do not assert 'trending now' based on stale or weak RSS data.

### 7. Verify publishing readiness without unauthorized posts

OAuth mocks and local idempotency tests are useful; live YouTube/Instagram publishing remains **unverified** until the owner provides authorized app credentials and a test destination. Validate URL delivery/access, media processing status, metadata, approved-version hash binding, publishing success or exact error, and remote post ID/URL. Never post automatically without an affirmative approval for the exact version. Do not bypass platform permissions. If credentials are missing, keep an honest external blocker, not an implementation-failed claim.

### 8. Prevent unnecessary cost and avoid rerunning successful work

Use bounded repair with a clear token/session/render budget; reattach prior project when revising instead of regenerating all content. Reconcile remote sessions after interruption; check completed artifacts before issuing duplicate turns. Watch hosted artifact limits and store projects/MP4 in application-owned storage. Preserve and re-render existing sources for encode or loudness changes without another cloud coding run.

## Reporting & deliverables

Continue integrating only what is needed to close the critical product proof. Do not rewrite stable modules or chase unrelated stylistic improvements. After every meaningful task update `project/PROJECT_STATE.yaml`, `project/CURRENT_WORK.md`, `project/CURRENT_HANDOFF.md`, `project/VERIFICATION.md` with precise evidence and the exact next unblocked action.

Report in the final handoff:
1. Current implementation status and **actual code paths** inspected or changed.
2. Local test commands/results, plus separate live-cloud test results (never combine them).
3. One real cloud session ID **and** downloadable executable project, project manifest, audio, validated MP4 and website playback evidence, if available.
4. Test of a visibly distinct second video if feasible, source fidelity findings and any runtime capability limitations.
5. Sandbox isolation proof, or an explicit safety blocker that prevents arbitrary-code execution on the current host.
6. Provider billing/permissions state and itemized authorized user action required.
7. Publishing status clearly labeled `MOCK_ONLY` or `LIVE_VERIFIED`.
8. Remaining failures ranked by whether they block the central **prompt → cloud coding → generated source → rendered MP4 → website review → approved publication** path.

**Do not declare the whole product complete merely because lint/tests/build pass or managed sessions were created.** Only state that the full path is verified when actual live coding-agent-authored source and the resulting MP4 have been observed end to end.
