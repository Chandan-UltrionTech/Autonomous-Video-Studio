# REST and stream endpoint blueprint
Base `/api/v1`; JWT or secure session + RBAC for all. Return envelope `{data, request_id}` or `{error:{code,message,retriable,details},request_id}`. Pagination cursor or offset+limit, stable sort. **Generate an actual OpenAPI document from FastAPI models**, then export typed TS client; this markdown is semantic contract.

| Verb | Endpoint | Permission | Meaning |
|---|---|---|---|
| POST | `/auth/login` | public/SSO | authenticate |
| GET | `/me` | logged-in | identity/workspace/roles |
| GET | `/providers` | viewer | capabilities and availability by stage |
| POST | `/connections` | admin | store encrypted provider connector |
| POST | `/connections/{id}/test` | admin | real health/permissions smoke test |
| GET | `/connections` | admin | masked connection list |
| DELETE | `/connections/{id}` | admin | revoke/disconnect |
| POST | `/videos` | producer | durable creation request; returns `202 {job_id}` |
| GET | `/videos` | viewer | paginated jobs |
| GET | `/videos/{id}` | viewer | job, stages, applied config, artifacts |
| GET | `/videos/{id}/events` | viewer | SSE authorized event stream with resume sequence |
| POST | `/videos/{id}/cancel` | producer | request cancellation |
| POST | `/videos/{id}/retry` | producer | safe stage retry with version/attempt semantics |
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
