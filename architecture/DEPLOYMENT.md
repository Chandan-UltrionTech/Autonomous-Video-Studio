# Deployment, infrastructure and environment

## Local development
Docker Compose: Postgres, API, orchestration worker, renderer worker, frontend, MinIO-compatible object storage, queue service only if chosen, optional mock webhook receiver in tests. Use `docker compose up --build`; env comes from `.env.example`/secret manager, not committed real keys. Render image pins Node, FFmpeg, browser, fonts and animation dependencies.

## Production reference
- Frontend: static hosted SPA (Azure Static Web Apps or equivalent) with HTTPS.
- API and orchestrator: containers (Azure Container Apps/App Service containers or equivalent), separate worker processes; dedicated service identity.
- Durable DB: managed PostgreSQL with TLS/backups and PITR.
- Job broker: durable Redis queue with persistence or Postgres queue + leases/outbox. Confirm reliability against load profile.
- Artifact store: Azure Blob/S3-compatible, hashed immutable objects, lifecycle/retention rules and signed URLs.
- Render workers: isolated container apps/jobs or Kubernetes jobs with CPU/memory caps; GPU only when necessary; remote agent sandbox output may offload code stage.
- Secrets: Azure Key Vault/equivalent; telemetry: OpenTelemetry and logs/metrics dashboard; webhooks behind TLS ingress.
- Scheduled automation: a single lease-protected scheduler service; avoid duplicate runs across replicas.

## Environment variables (placeholders only)
`DATABASE_URL`, `OBJECT_STORE_ENDPOINT`, `OBJECT_STORE_BUCKET`, `OBJECT_STORE_REGION`, `QUEUE_URL` (if applicable), `SESSION_SIGNING_KEY_REF`, `OPENAI_API_KEY_REF`, `ANTHROPIC_API_KEY_REF`, `GEMINI_API_KEY_REF`, `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_SECRET_REF`, `META_APP_ID`, `META_APP_SECRET_REF`, `POSTIZ_API_KEY_REF`, `PUBLIC_BASE_URL`, `CORS_ALLOWED_ORIGINS`, `RENDER_IMAGE_VERSION`, `MAX_RENDER_CONCURRENCY`, `DEFAULT_ORG_TIMEZONE`, `OTEL_EXPORTER_OTLP_ENDPOINT`.

## Rollout and operations
Schema migrations before API rollout, workers backward-compatible with queued payload schema, use immutable image tags. Run provider connection smoke tests with low-cost sandbox sessions, one actual rendering fixture, one approval rejection security check, and publish to a designated test account. Use blue/green API if available; no workers consuming incompatible schema. Roll back code, never roll back applied migrations blindly.

## Network boundaries
Browser to API only. API to DB/storage/provider endpoints. Render worker to approved asset/package mirror only; production agent sandbox has no social credentials or privileged internal routing. Publisher has only publication OAuth tokens and object read of approved assets.

## Capacity/throughput
Concurrency managed separately for research LLM calls, remote agent sessions, render workers and publishing accounts. Measure actual resource utilization with benchmark jobs (30/45/60 seconds in each validated style) before setting customer-facing ETA. Backend must avoid storing large video in relational DB.
