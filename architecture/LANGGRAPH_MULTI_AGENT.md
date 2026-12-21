# LangGraph Multi-Agent Production Architecture

## Overview

Autonomous Video Studio preserves its FastAPI control plane, SQLAlchemy/Alembic persistence, atomic worker lease coordinator, Stage 2 `CodingAgentDriver` / `SelfManagedCodingDriver` source-authorship contract, canonical hybrid `TimelineRevision` editor, and immutable `Version`/`Artifact` human-approval boundary while introducing **LangGraph** as an opt-in, feature-flagged creative orchestration layer (`execution.workflow_engine = "langgraph_v1"`).

Legacy jobs (`workflow_engine = "legacy"`) continue using the existing sequential worker stages (`Worker.begin -> discover -> research -> script -> generate -> render -> qa`), while LangGraph jobs execute `execute_production_graph()` under the same `Worker.process_one()` lease and atomic `workflow.transition()` guarantees.

## Three Separated State Layers

1. **Application State (`studio.db`)**: `Workspace`, `User`, `Project`, `Job`, `JobEvent`, `Version`, `Artifact`, `Review`, `Publication`, `TimelineRevision`, `EditSession`, `Usage`, `ProviderOperation`, `Notification`. Authoritative for permissions, billing, approvals, and immutable outputs.
2. **Graph Execution State (`LangGraph Checkpointer + production_runs + agent_runs + scene_tasks`)**: Active node, thread identity (`ws:{workspace_id}:job:{job_id}:run:{run_number}`), durable checkpoints (`SqliteSaver` at `<data_dir>/langgraph_checkpoints.sqlite` or `PostgresSaver` on PostgreSQL), interrupts/resumes, per-agent attempts, latencies, and cost accounting.
3. **Creative Production State (`creative_artifacts + artifact_dependencies`)**: Versioned, content-hashed JSON artifacts produced and consumed by specialists (`creative_bible`, `evidence_ledger`, `reference_bundle`, `continuity_bible`, `screenplay`, `shot_plan`, `audio_plan`, `critique_report`, `scene_contract`, `video_spec`). Binary media stays in blob `storage` and is referenced by immutable ID/SHA-256, never embedded in checkpoints.

Graph 1.2 adds an evidence gate before screenwriting. Evidence ledger 1.2 retains
the research intent and the fact checker's independent topic-coverage judgment.
The gate admits only verified claims that answer the requested question, with
freshness required for time-sensitive evidence. A failed gate can route through
one bounded follow-up using existing research sources and otherwise stops production with
`EVIDENCE_REQUIRED`. Existing ledger versions remain readable. Ranked retrieval
keeps the original publisher, date, exact excerpt and URL for verification.

## Specialist Roster (`backend/studio/agents/`)

| Specialist (`agent_id`) | Role | Key Output Artifact(s) | Tool Scope / Guardrails |
| --- | --- | --- | --- |
| `director` | Creative interpretation, tone/visual direction, consistency review | `creative_bible` | Structured output only; cannot override budgets or approvals |
| `researcher` | Topic discovery & evidence retrieval reusing `studio.research` | `evidence_ledger` | Research/search tools only; no publishing or billing tools |
| `fact_checker` | Independent support and topic-coverage review with deterministic quote and publisher checks | `evidence_ledger` 1.2.0 child revision | Sensitive claims require supporting excerpts from two distinct publishers. |
| `reference_continuity` | Multimodal/metadata reference binding & `ContinuityBible` invariants via `reference_delivery.py` | `reference_bundle`, `continuity_bible` | Vision/media inspection only |
| `screenwriter` | Structured narrative, beats, dialogue/narration & claim mapping | `screenplay` | Text structuring only |
| `storyboard` | Frame-accurate `ShotPlan`, transitions, camera directions + canonical `VideoSpec` & `director_brief.md` | `shot_plan`, `video_spec` | Timeline/storyboard structuring |
| `audio_director` | Narration synthesis, pronunciation/delivery plan, speaker casting & audio QA via `speech_service` | `audio_plan` | Speech synthesis & audio QA only |
| `video_coder` | Source-authored whole projects and Web Canvas scenes via `CodingAgentDriver` and the existing renderer | Verified scene archives, `project.zip` and `production-manifest.json` (2.0.0) | The app composes independently authored modules inside the renderer boundary. |
| `critic` | Evidence-backed technical + creative inspection (`critique_report`) with bounded repair routing (`max_repair_cycles`) | `critique_report` | Evaluation only; bounded repair count prevents loops |
| `revision_coordinator` | Routes editing requests across deterministic timeline edits, narration regeneration, source repair, or scene regen via `EditingGraph` | `edit_session` / `TimelineRevision` | Optimistic concurrency (`expected_base_revision_id`) |

## Workflows & Interrupts

### Production Graph (`backend/studio/agents/graphs/production.py`)

```text
START
  -> intake_preflight (budget, pause check, AgentModelPolicy resolution)
  -> creative_director (CreativeBible & strategy)
  -> research (EvidenceLedger)
  -> fact_check (claim corroboration, sensitivity and topic coverage)
  -> evidence_gate (one follow-up through research if needed, or stop)
  -> reference_continuity (ReferenceBundle + ContinuityBible)
  -> screenwriting (Screenplay)
  -> storyboard (ShotPlan + canonical VideoSpec + director_brief_md)
  -> creative_consistency (Director review)
  -> plan_approval_gate (interrupt() if generation.review_creative_plan == True; conditional loop back to screenwriting on 'regenerate')
  -> production_execution (AudioDirector + VideoCoder full-project OR bounded-parallel scene_tasks + FFmpeg compilation + qa.validate_video)
  -> creative_critic (technical + multimodal/frame QA -> conditional targeted_repair up to max_repair_cycles)
  -> final_assembly (immutable Version + Artifacts -> Job status = 'awaiting_review')
  -> END
```

### Editing Graph (`backend/studio/agents/graphs/editing.py`)

The timeline editor can use `POST /api/v1/timelines/{identifier}/edit/graph` in preview mode. The graph classifies and validates the edit and exposes affected scenes and dependencies. The saved plan is applied through `studio.editor_service`, which checks `expected_base_revision_id` and requires explicit approval for paid execution. Rendered plans produce immutable parent/child `TimelineRevision` lineage and revoke stale approvals.

## Model Policy, Skills & Tool Permissions

- `AgentModelPolicy` (`backend/studio/agents/model_policy.py`) inherits existing `stage1` and `stage2` user selections and allows optional per-agent overrides (`director`, `researcher`, `screenwriter`, `storyboard`, `reference_continuity`, `audio_director`, `video_coder`, `critic`, `revision_coordinator`) validated by `capabilities.py`. Unsupported models or reasoning-effort levels are rejected explicitly before spending budget.
- `ROLE_SKILLS_CATALOG` (`backend/studio/agents/registry.py`) registers 14 filmmaking skills with progressive disclosure (`registered` -> `activated` -> `delivered` only to matching agent roles).
- `enforce_tool_permission(agent_id, tool_name)` enforces strict least-privilege role boundaries at runtime (`TOOL_PERMISSION_DENIED`).
- `AgentRuntime` (`backend/studio/agents/runtime.py`) enforces workspace pause, remaining budget headroom, redacted inputs/outputs, and records every invocation in `agent_runs` and `usage`.

## Database & Migrations

Alembic revision `0010_multi_agent_langgraph` (`migrations/versions/0010_multi_agent_langgraph.py`, chained after `0009_studio_completion`) adds five strictly additive tables:
- `production_runs`
- `agent_runs`
- `creative_artifacts`
- `scene_tasks`
- `artifact_dependencies`

No historical `jobs`, `versions`, `artifacts`, `reviews`, or approval SHA-256 hashes are modified.

## Recovery, Feature Flags & Rollback

- Creative review is exposed after the graph durably records the interrupt. The graph reads the approved or regeneration decision from the job record. Restarts reconcile the pending interrupt against that record before moving on.
- Whole-project coding pins the attempt, model, connection and budget before dispatch. An ambiguous submission is reconciled by its attempt reference. If the provider cannot yet confirm it, the job waits for reconciliation instead of launching a second operation.
- Scene coding records provider operations under the existing operation ledger with the `scene_coding` domain. A verified source archive is immutable. A rerun can rejoin its remote session or reuse its verified archive and matching dependency fingerprint.
- Structured specialist calls persist a request fingerprint and validated response. A checkpoint replay reuses the stored response and usage record. A transport failure with no known outcome remains blocked for reconciliation because the synchronous adapters return no durable remote execution ID in that case.
- The worker lease and current job status fence graph nodes. The final version, its job transition, and the production run completion share one database transaction. Creative repair uses the configured limit, including zero.

- **Snapshotted execution config.** `workflow.enqueue()` copies the execution options and model policy to `job.applied`. The production graph uses the recorded policy, and a completed run records the artifact IDs it used. The engine selection controls specialist Stage 1. The editing graph remains available through its timeline endpoint.
- **Crash Recovery**: If a worker crashes mid-graph, `ProductionRun` marks `status="failed"` while `SqliteSaver`/`PostgresSaver` retains every finished node checkpoint under `run.thread_id`. Retrying the job (`POST /api/v1/videos/{id}/retry`) reuses the failed `ProductionRun`'s `thread_id` via `ensure_production_run(..., reuse_failed=True)` and invokes `compiled.invoke(None, config)` so already-completed upstream specialists do **not** re-execute or double-charge.
- **Rollback**: Setting workspace `default_workflow_engine = "legacy"` (via `PATCH /api/v1/settings`) immediately routes all newly queued jobs through the legacy pipeline. Existing `langgraph_v1` jobs finish cleanly under their snapshotted engine configuration, and all historical immutable `Version`/`Artifact` records remain intact.

## Operations

- Start from the locked dependencies and migrate to the current Alembic head (`0022_multi_account_and_schedules`). Deploy graph-aware workers together before admitting graph jobs. API, generation workers and publisher still use the same deployment entry points. See the [README](../README.md) and the [runbook](../operations/RUNBOOK.md).
- When a run reports an unknown submission, inspect the operation ledger and the provider dashboard using the attempt reference. Retrying a graph run checks for the same result before any new dispatch. Synchronous Stage 1 calls with unknown outcomes require operator investigation because the current adapters lack remote reconciliation IDs.
- Targeted scene regeneration is available for the current graph-produced version. It retains the base creative plan and stored narration, reuses unchanged source and rendered scenes, and creates a new immutable version. Use the canonical timeline editor for a version produced by timeline edits.
- Current source reuse covers verified Web Canvas scene archives. Older runs without individually retained archives can require recoding. Binary image inputs are supported on compatible creative reference paths. Scene coding receives text observations and assignment context. Video interpretation and live reference adherence still require proof.
