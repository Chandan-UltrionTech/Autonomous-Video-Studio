# REST and stream endpoint blueprint
Base `/api/v1`; JWT or secure session + RBAC for all. Return envelope `{data, request_id}` or `{error:{code,message,retriable,details},request_id}`. Pagination cursor or offset+limit, stable sort. **Generate an actual OpenAPI document from FastAPI models**, then export typed TS client; this markdown is semantic contract.

| Verb | Endpoint | Permission | Meaning |
|---|---|---|---|
| POST | `/auth/login` | public/SSO | authenticate |
| GET | `/me` | logged-in | identity/workspace/roles |
| GET | `/providers` | viewer | capabilities and availability by stage |
| GET/PUT | `/model-preferences` | viewer/admin | read or replace the workspace's separate Stage 1 and Stage 2 defaults |
| GET/POST | `/production-presets` | producer | retrieve or save named production setup for manual and Autopilot forms |
| POST | `/connections` | admin | store encrypted provider connector |
| POST | `/connections/{id}/test` | admin | real health/permissions smoke test |
| GET | `/connections` | admin | masked connection list |
| DELETE | `/connections/{id}` | admin | revoke/disconnect |
| POST | `/videos` | producer | durable creation request; returns `202 {job_id}` |
| POST | `/videos/preflight` | producer | check workspace policy, selected provider model visibility, and destinations without creating a job or session |
| GET | `/videos` | viewer | paginated jobs |
| GET | `/videos/{id}` | viewer | job, stages, applied config, artifacts |
| GET | `/videos/{id}/events` | viewer | SSE authorized event stream with resume sequence |
| GET | `/stage-artifacts/{id}` | viewer | stream a checkpointed WAV from the caller's workspace |
| GET | `/artifacts/{id}/text` | viewer | read a bounded text artifact or a validated source archive member as plain text |
| GET | `/notifications` | viewer | newest workspace job milestones and the caller's read state |
| PUT | `/notifications/{id}/read` | viewer | idempotently mark a milestone read for the caller |
| PUT | `/notifications/{id}/dismiss` | viewer | dismiss a milestone for the caller |
| PUT | `/notifications/read-all` | viewer | mark the workspace milestones read for the caller |
| GET/PUT | `/notification-preferences` | viewer | read or replace personal milestone categories and toast settings |
| POST | `/videos/{id}/cancel` | producer | request cancellation |
| POST | `/videos/{id}/retry` | producer | safe stage retry with version/attempt semantics |
| POST | `/videos/{id}/continue` | producer | authorize additional cents from the remaining budget for the existing paused OpenAI session |
| GET | `/videos/{id}/specs` | viewer | source/spec version history |
| PATCH | `/videos/{id}/draft` | producer | edit unapproved draft, new version |
| GET | `/videos/{id}/artifacts` | viewer | signed URLs for authorized artifacts |
| GET | `/videos/{id}/qa` | viewer | QA results, sources and flags |
| POST | `/videos/{id}/reviews` | reviewer | approval/reject/revision request |
| GET | `/reviews/queue` | reviewer | awaiting-review items |
| POST | `/publications` | publisher | request approved target/account publication |
| GET | `/publications` | viewer | paginated outcomes |
| POST | `/publications/{id}/retry` | publisher | reconcile then retry |
| GET/POST/PATCH | `/autopilot/rules[/{id}]` | admin/producer | configure rules |
| POST | `/autopilot/rules/{id}/dry-run` | producer | rank topics, do not submit render |
| POST | `/autopilot/rules/{id}/trigger` | producer | create autonomous job |
| POST | `/autopilot/rules/{id}/pause` | producer | pause schedule |
| GET | `/library` | viewer | search videos and versions |
| GET | `/usage` | admin | provider/stage costs and caps |
| GET | `/audit` | admin | audit events |
| POST | `/webhooks/{provider}` | signed provider | remote events, verified signature/replay defense |
| GET | `/health/live` | probe | process alive |
| GET | `/health/ready` | probe | DB, storage, queue, basic dependencies |

All mutating create/approve/publish requests use `Idempotency-Key` and actor trace; enforce org isolation. Webhook handlers verify signatures where vendor supports them and never trust arbitrary payload job IDs. OAuth begin/callback endpoints require `state` nonce + PKCE where applicable; exact paths implementation-defined and in OpenAPI.

## Additive v1 Stage 2 model controls (2026-12-12)

`stage2.reasoning_effort` is optional. Select a managed provider and model explicitly to override it per job. The supported values for a known model appear in `GET /providers` under `limits.model_reasoning_efforts`. Omission delegates reasoning to the provider and keeps existing v1 request fingerprints compatible.

OpenAI Agents selects the per-job model, then a model configured on the connection, then the published application default (`gpt-6-sol`). There is no model substitution on rejection. `config.stage2` contains the request, `stage2_model` contains the effective model, and `applied.managed_reasoning_effort` records provider-reported effort or the submitted effort when the response omits it.

Workspace defaults are snapshotted into `applied.model_selection` at enqueue for manual and Autopilot jobs. A per-job provider or model takes precedence. A workspace effort applies only to the matching model. Explicit credential pins retain their existing selection semantics. The encrypted connection's legacy model and the adapter default are used when no job or workspace model applies.

Stage 1 also advertises per-model effort choices. OpenAI Responses receives `reasoning.effort`, Claude Messages receives `output_config.effort`, and Gemini uses `thinkingLevel` for supported Gemini 3 models or a token budget for Gemini 2.5 Flash. For Gemini 2.5 Flash, Studio maps none/low/medium/high to 0/1024/4096/8192 thinking tokens. Unknown model capabilities leave the provider default available.

Stage 2 failures distinguish `REMOTE_SESSION_BUDGET_EXCEEDED`, `PROVIDER_SPEND_LIMIT_EXCEEDED`, `PROVIDER_USAGE_LIMIT_EXCEEDED`, and `PAYMENT_REQUIRED`. The job retains its remote session reference and available provider-reported usage under `applied.managed_terminal_usage`. No budget is raised automatically.
