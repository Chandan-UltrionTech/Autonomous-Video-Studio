# AVS final offline acceptance audit

20–21 December 2026 · Base c7d7263 plus existing working tree · STUDIO_NO_SPEND=1

## Decision

Local engineering verification and live acceptance have different evidence. Review covers the original production campaign, the product acceptance register, and all 14 launch tests. Existing implementation, adapters, renderers and UI were preserved. No intentional billable request, production migration, hosted deployment or publication. The only database changes in this audit were against test data. No independent human results.

## Verification outcome

All 407 Python cases in the final collection have passing observations across the runs below. This is a reconciliation across environments and incremental fixes. The long run started before four tests were added. It was not a clean single run of the final tree. Evidence lives under .studio-data/final-audit/. The coverage.json file lists each collected ID and its passing runs. The verification.zip archive includes the mapping, a summary, source archives, sampled frames, four MP4s and checksums. Logs remain local.

| Run | Result and scope |
|---|---|
| sqlite.log | python -m pytest -v -ra --tb=short. 384 passed, 18 environment skips, one browser export failure in 1,484.79 seconds |
| rehearsal-final.log | Rebuilt client and verified the strengthened browser export assertion after fixing audio startup. Initial three retries reproduced the issue. Two intermediate retries missed the timing tolerance. Three consecutive exports then passed before the additional start-time assertion. |
| pg.log and pg3.log | 32 and 2 passed with disposable PostgreSQL 18. The earlier pg2 run failed one connection during startup. Both scenarios passed after waiting for TCP readiness. Includes migrations, concurrency, recovery and restore. |
| extra.log | 19 passed including MinIO multipart recovery, reference upload containers, voice and repair routing |
| audit20.log and replay.log | Two real isolated motion graphs passed, 10 deselected. Replayed both selected archives with four total cache hits and full decoding. |
| dev.log and socket.log | 25 runtime, guest and development tests passed, plus one Linux hard-exit socket test |
| changed.log, final-change.log and selector.log | 4, 13 and 26 passed across overlapping graph, evidence, repair, benchmark and service suites |
| confirm.log | 21 December repeat passed 47 in 49.46s. python -m pytest -q --tb=short tests/test_local_rehearsal_browser.py tests/test_source_repair_plan.py tests/test_cp2_evaluation.py tests/test_matched_benchmark.py tests/test_upload_cleanup.py tests/test_scene_motion.py |
| Web | npm run build passed with existing chunk size warning. npm run test:unit passed 24. npm run test passed 22. |
| Static and deployment | ruff check backend tests quality and git diff --check passed. Base and motion overlay Compose configuration validation passed. No hosted rollout. |

All four synthetic motion outputs contain 192 decoded frames at 24 fps. The near-static detector counted 8 of 8 seconds on both Manim clips and 1.75 versus 3.50 seconds on selected versus rejected Remotion clips. The fixtures test cache behavior, code execution and selection. Their visuals are simple and do not demonstrate creative quality. The 30-generation creative benchmark remains pending.

## Changes made in this audit

- Graph 3 binds the replay archive, render manifest, captions, thumbnail and QA reports to the reviewed candidate before restoring the winning video. Earlier records retain their original checks. See backend/studio/agents/graphs/cp2_nodes.py. Mixed repairs have a separate narration target list to avoid regenerating speech for unrelated visual edits. Older checkpoints retain their original targets.
- Evidence 1.1 records job-scoped costs with tariff and reconciliation versions. Candidate evidence includes per-scene hashes where available. Matching production runs, workspace turns and checkpoint hashes provide lineage without exporting raw provider events. See backend/studio/evidence.py and contracts/VIDEO_PROJECT_ARTIFACT_CONTRACT.md.
- The offline benchmark verifies source ZIPs and decodes video plus sound at the frozen profile. Scoring rechecks the register and blinded copies. Individual vote preference and majority per pair are separate measures. Only the latter determines the preference threshold. Missing invoices keep budget clearance open. See quality/CREATIVE_BENCHMARK.md and quality/matched_benchmark.py.
- Linux renderer brokers protect live endpoints and reclaim owned stale sockets after a crash. See backend/studio/socket_owner.py. The two brokers should use separate private runtime directories. A second instance using the same directory is refused. No new migration. Existing Alembic head 0021_upload_cleanup must be installed before updated workers start.

- Repair planning now skips confidence below 0.5. Full restructuring guidance needs a major or critical finding, full audiovisual coverage and confidence of at least 0.8. These implementation defaults have no human calibration yet. Higher overall scores cannot override unresolved serious issues targeted by the active patch. A restructuring instruction goes through the coding task. This does not establish that a live agent can successfully rewrite a screenplay or improve a cut.
- The local browser recorder waits for a functioning audio clock and recovers transient clip drift. Three consecutive exports started audio 31–40 ms after video. The browser test now checks start and end timestamps for both streams and decodes the WebM. See web/src/features/create-video/rehearsal-export.ts.

## Evidence map

The test names below refer to tests/test_<name>.py. Web cases are in web/tests. A transport fixture exercises local logic only. Where an external check is listed, the corresponding end-to-end gate stays open. Local media samples use scripted author and reviewer responses.

| Product requirement | Local evidence | Remaining acceptance |
|---|---|---|
| AC-01 Manual video | e2e_workflow, cp2_graph, v2_dynamic | Real authored project and delivered MP4 |
| AC-02 Autonomous discovery | phase_e_autopilot, langgraph_recovery_and_scenarios | Live blank-topic research through approval queue |
| AC-03 Research provider switch | providers, research_evidence_gate, research_policy | Two authorized research providers |
| AC-04 Coding provider switch | cp2_workspace_managed, phase_b_coding_lifecycle | Real OpenAI and Claude session and file entitlements |
| AC-05 Continuity | cp2_graph, hybrid_timeline, scene_motion | Funded generation through preview and delivery |
| AC-06 Controls | concurrency_and_finance, cp2_runtimes, video_generation | Match applied production payloads and costs |
| AC-07 Observability | workspace_process_recovery, usage_analytics, web control-room | Remote traces during disconnect |
| AC-08 Revision | e2e_workflow, source_repair_plan, cp2_graph, voice_platform | Timestamped live repair and best-candidate comparison |
| AC-09 Approval | phase_f_publishing, multiplatform_delivery | Recheck hosted roles and immutable version binding |
| AC-10 Publication | youtube, instagram, phase_f_publishing | Approved test destination, processing and post ID |
| AC-11 Scheduling | phase_e_autopilot, studio | Hosted scheduler across restart |
| AC-12 Security | cp2_guest_skills, render_service, references, no_spend | Hosted tenant and secret isolation |
| AC-13 Recovery | phase_a_reliability, phase_h_i_j_ops, upload_cleanup, workspace_process_recovery | Real provider interruption and cleanup |
| AC-14 QA | media, cp2_evaluation, creative_critic_sampling | Independent evaluation of real productions |
| AC-15 Library | cp2_graph, e2e_workflow, source_export | Live archive reconciliation |
| AC-16 Budget | concurrency_and_finance, phase_h_i_j_ops | Authorized caps and delayed metering |
| AC-17 Licensing | licensed_coding_assets, release_policy, cp2_runtimes | Production rights, Remotion eligibility and account approvals |
| AC-18 Usability | Web unit, control-room and UX browser suites | Hosted browser smoke check |

| Launch gate | Offline evidence | External evidence still required |
|---|---|---|
| LG-01 | OpenAI adapter and session tests | Authenticated session ID and events |
| LG-02 | Claude adapter and entitlement failure tests | Authorized session, events and file |
| LG-03 | Source and manifest ingestion in cp2_graph | Original cloud-authored source download |
| LG-04 | Actual local MP4, QA, player tests | Single live portrait job with playback |
| LG-05 | Isolated motion graphs and saved archive replay | Real managed sandbox fallback |
| LG-06 | Quote, applied settings and renderer tests | Applied provider payloads in live runs |
| LG-07 | Scheduled blank-topic graph to review | Real discovery and production |
| LG-08 | Version, metadata, account and role checks | Hosted approval exercise |
| LG-09 | Platform transport and reconciliation tests | Explicit approval, real post URL and ID |
| LG-10 | Worker hard exits, claims, no blind retries | Live remote interruption and billing reconciliation |
| LG-11 | gVisor, credential separation and tenant tests | Hosted broker, egress and IAM verification |
| LG-12 | Provider readiness, no-spend UI and control validation | Current account capabilities |
| LG-13 | Version-bound archive, hashes and cost events | Verify actual provider artifacts and invoices |
| LG-14 | Idempotency and ambiguous upload tests | Approved remote reconciliation |

## Live campaign handoff

1. Keep spending locked until a provider, model, credentials, allowed tools, per-job ceiling, combined campaign ceiling, concurrency and repair limits are authorized. Use one dedicated capped project and the workspace daily limit. Obtain current quotes first. Actual invoice timing and totals are unknown. No estimate can substitute for that authorization.
2. Start with one authorized cloud production. Preserve session, manifest, source, runtime pin, MP4, QA, critique, turns, costs and exact version. Expand to mathematical Manim, cinematic Remotion, Three.js, character narrative, blank Autopilot, a timestamped revision, deliberate first-cut defect and worker interruption. Include both orientations, parallel jobs, cancellation and budget exhaustion. Run both provider entitlements separately. A live incompatibility can require further code changes.
3. Freeze the two benchmark revisions and matching budgets. Use all 30 runs across five categories, 15 pairs and at least three independent ratings per pair. Obtain real reviewers, keep the private key separate and preserve failures. No promotion based on synthetic ratings.
4. Deploy to an authorized host, verify backup recovery, broker isolation, secrets, storage and worker continuity with the client disconnected. Confirm the intended account, media digest, targets and metadata with an authorized reviewer before any real post. Verify processing and post identity independently.
