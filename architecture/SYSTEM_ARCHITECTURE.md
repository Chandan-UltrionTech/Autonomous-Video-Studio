# System Architecture and Core ADRs

## Architecture correction: runtime cloud source authoring
Every Stage 2 job calls a distinct VIDEO CODING AGENT cloud session, which authors **executable, per-video animation/audio source**. Render worker executes the exact source project, not a fixed declarative motif renderer. The BUILDER AGENT's responsibility ends at implementing this platform. Refer to `ROLE_GLOSSARY.md`, `contracts/VIDEO_PROJECT_ARTIFACT_CONTRACT.md` and `engineering/VIDEO_CODING_AGENT_EXECUTION.md`.


## Logical components
```mermaid
flowchart TB
  WEB[React UI] --> API[FastAPI BFF and Auth]
  SCHED[Autopilot scheduler] --> ORCH[Workflow orchestrator]
  API --> ORCH
  ORCH --> DB[(PostgreSQL state and outbox)]
  ORCH --> QUEUE[Durable queue]
  QUEUE --> ST1[Research/screenplay worker]
  ST1 --> LLMS[OpenAI / Anthropic / Gemini adapters]
  ST1 --> SEARCH[Trend/source connectors]
  ST1 --> BLOB[(Artifact storage)]
  QUEUE --> ST2[Production worker]
  ST2 --> CLOUD[OpenAI Agents / Claude Managed / Local SDK]
  CLOUD --> BLOB
  QUEUE --> RENDER[Isolated render workers]
  RENDER --> BLOB
  QUEUE --> QA[Media and factual QA]
  QA --> REVIEW[Review service]
  REVIEW --> API
  REVIEW -->|only explicit current-version approval| PUB[Publishing worker]
  PUB --> SOCIAL[YouTube / Instagram / Postiz]
  PUB --> DB
```

## Core architectural decisions
**ADR-001 Modular monolith + durable workers:** one FastAPI codebase for auth/config/API/orchestration, separate worker processes for asynchronous tasks and distinct sandbox/render resource pools. Avoid many microservices. PostgreSQL is source of truth; queue is delivery mechanism; outbox provides durable event publication. A Redis-backed Dramatiq/RQ/Celery queue is acceptable if available; use Postgres-backed task queue if adding Redis would delay or complicate infra. Must use lease/idempotency/recovery semantics either way.

**ADR-002 Provider adapters:** separate ResearchProvider, ProductionProvider, RenderProvider, PublishProvider. Business logic deals only in common schemas, never vendor SDK return objects. Capability discovery and connection health are required before job dispatch.

**ADR-003 Immutable artifacts:** Store `research_dossier`, `video_spec`, `director_brief`, `project_bundle`, `rendered_video`, `qa_report`, `thumbnail`, `subtitle`, `publication_manifest`. Each has SHA-256 hash, generation attempt, provenance, storage URI, content type, bytes, creator/provider, retention and project version.

**ADR-004 Explicit state machine:** state changes transactional, validated, event-sourced timeline. Retry creates attempt record; revision creates new immutable render version; no transient progress percentages invented. Separate production and publication state machines.

**ADR-005 Hybrid cloud and render:** Managed agents are suitable for code generation and sometimes rendering. Render workers maintain reproducible dependencies, apply real concurrency/codec controls. Cloud output retrieval works via artifacts/download APIs, not screenshots or conversational responses. Avoid arbitrary cloud sandbox internet access unless allowlisted.

**ADR-006 Approval gates:** Stage 3 automated QA is not authorization. Authorized human approval binds to exact video and publish metadata with expiration/revocation rules. Publishing is separate queue, least-privilege secrets, idempotent per target.

**ADR-007 Fault isolation:** Each provider remote job maps to local job ID and attempt ID. On crash, reconcile remote status before restarting. Bounded provider retries; distinguish transient throttling, persistent auth failure, policy refusal, invalid outputs and manual intervention.

**ADR-008 Capability mapping:** The provider registry describes supported models/features, live health, status, costs, native speed tiers, artifact retrieval, cancellation, resumability, sandbox availability, video rendering ability, network access and limits. UI displays constraints; disabled options aren't fake.

**ADR-009 Quality & style architecture:** styles are **creative direction and optional code libraries** supplied to the VIDEO CODING AGENT, which must author/modify executable custom scenes for each job. A versioned code foundation may offer characters/voices/transitions, but can't replace code generation with fixed motifs. Validate agent-written source, project reproducibility and actual rendered output for every enabled style.

**ADR-010 Data governance:** namespaced storage per tenant and job; secrets protected, retention/deletion supported, source and licensing provenance immutable, policy restrictions integrated.

## Full pipeline
1. `VideoRequested` from manual brief or `AutopilotCandidateSelected` with provenance.
2. Validate auth/quota/provider access, reserve budget and create durable job.
3. Trend gather (auto only), research and factual claim ledger, draft narrative/storyboard and schema-validated VideoSpec; sign spec version.
4. Resolve production provider and capability settings, allocate remote sandbox/project template, submit agent session, collect events, retrieve **agent-authored executable source bundle, audio/assets and optional cloud-rendered MP4** artifacts.
5. If cloud-rendered MP4 is valid, use; else hybrid render by **building and executing the agent-generated source project** in isolated worker; never accept arbitrary code on API host.
6. Media QA and content/legal QA; automatic repair only bounded and auditable; move to review queue with warnings.
7. Human reviews actual MP4 and evidence, approves exact artifact/metadata/targets, requests revision or rejects.
8. Authorized publish request creates outbox event and idempotent publication records; connector validates media/metadata, uploads, polls processing, stores remote URL/status.
9. Retain complete lineaged artifacts, costs, audit trail; analytics and notifications update.

## Concurrency and fairness
Per-tenant queue limits, global worker limits, provider-specific RPM/TPM/session caps, maximum render memory and browser tabs. Scheduler locks per rule/time window. Short job priority must not starve long jobs. Cancel requests propagate provider API when supported and terminate local worker otherwise; database finalizes only after observed result.

## External API confidence
OpenAI Agents API (managed sessions/artifacts) and Claude Managed Agents (beta sessions/files) have official docs current as of 2026-12-11. API limits and SDK method names evolve: consult `reference/SOURCES.md` before committing bindings. Cloud UI access != API key and entitlement. Meta/YouTube account and OAuth restrictions vary by app/account review.

## Deployment profiles
Local dev: single Postgres, MinIO, queue/worker, API, React UI, isolated Docker renderer. Production: managed Postgres, object storage, queue, web/API separately deployed, isolated autoscaled render workers, cloud agent connectors, OIDC/SSO, managed secrets, HTTPS, alerting. See DEPLOYMENT.md.
