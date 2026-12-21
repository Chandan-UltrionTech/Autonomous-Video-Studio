# Deployment, infrastructure and environment

## Local development
Docker Compose (`compose.yaml`, optional motion overlay `infra/compose.motion.yaml`): Postgres, API, orchestration worker, isolated renderer workers (Manim, Remotion, Three.js/GSAP under gVisor/`runsc`), frontend, and MinIO-compatible object storage. Use `docker compose up --build -d --wait`; env comes from `.env.example`/secret manager, never committed real keys. Keep `STUDIO_NO_SPEND=1` by default until a funded run is authorized.

Local Compose defaults to `local-ui` protected until explicit confirmation. Render images pin Node, Python, FFmpeg, Playwright/Chromium, fonts, and animation libraries. See [operations/RUNBOOK.md](file:///e:/Autonomous-Video-Studio/operations/RUNBOOK.md) and [project/SANDBOX_AND_PRODUCTION_READINESS.md](file:///e:/Autonomous-Video-Studio/project/SANDBOX_AND_PRODUCTION_READINESS.md).

## Production reference (Live Pilot Target)
- Frontend: static hosted SPA with HTTPS.
- API and orchestrator: containers with separate production and publisher worker processes; dedicated service identity.
- Durable DB: managed PostgreSQL 18 with TLS, backups, and PITR. Apply Alembic migrations through `0022_multi_account_and_schedules` before starting updated workers.
- Artifact store: S3-compatible object storage, hashed immutable objects, lifecycle/retention rules, and signed URLs.
- Render workers: isolated Linux hosts/containers running **gVisor (`runsc`)** with CPU/memory caps, private persistent broker socket/lease directories (`studio.socket_owner`, separate per engine), and guest PID 1 attempt deadlines.
- Secrets: managed secret store (never in frontend, agent prompts, or render containers); telemetry: OpenTelemetry + logs/metrics dashboard; webhooks behind TLS ingress.
- Scheduled automation: lease-protected scheduler supporting multi-account rules (`target_account_ids`, `per_account_daily_cap`, `format_class`, `use_global_schedule`).

## Environment variables (placeholders only)
`DATABASE_URL`, `OBJECT_STORE_ENDPOINT`, `OBJECT_STORE_BUCKET`, `OBJECT_STORE_REGION`, `QUEUE_URL` (if applicable), `SESSION_SIGNING_KEY_REF`, `OPENAI_API_KEY_REF`, `ANTHROPIC_API_KEY_REF`, `GEMINI_API_KEY_REF`, `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_SECRET_REF`, `META_APP_ID`, `META_APP_SECRET_REF`, `POSTIZ_API_KEY_REF`, `PUBLIC_BASE_URL`, `CORS_ALLOWED_ORIGINS`, `RENDER_IMAGE_VERSION`, `MAX_RENDER_CONCURRENCY`, `DEFAULT_ORG_TIMEZONE`, `OTEL_EXPORTER_OTLP_ENDPOINT`.

## Rollout and operations
Schema migrations before API rollout, workers backward-compatible with queued payload schema, use immutable image tags. Run provider connection smoke tests with low-cost sandbox sessions, one actual rendering fixture, one approval rejection security check, and publish to a designated test account. Use blue/green API if available; no workers consuming incompatible schema. Roll back code, never roll back applied migrations blindly.

## Network boundaries
Browser to API only. API to DB/storage/provider endpoints. Render worker to approved asset/package mirror only; production agent sandbox has no social credentials or privileged internal routing. Publisher has only publication OAuth tokens and object read of approved assets.

## Capacity/throughput
Concurrency managed separately for research LLM calls, remote agent sessions, render workers and publishing accounts. Measure actual resource utilization with benchmark jobs (30/45/60 seconds in each validated style) before setting customer-facing ETA. Backend must avoid storing large video in relational DB.
