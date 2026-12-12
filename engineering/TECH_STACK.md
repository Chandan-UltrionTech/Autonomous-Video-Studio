# Tech stack and rationale

## Chosen stack
- **Frontend:** React + TypeScript + Vite, React Router, TanStack Query for server state, accessible UI components, lightweight CSS/theming, native video preview; optional Remotion Player subject to license.
- **Backend:** Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy 2 async or sync consistently, Alembic, PostgreSQL 16+, httpx, structured logging, OpenTelemetry.
- **Orchestration:** durable DB state machine and outbox, separate worker with lease/reconciliation and APScheduler for triggers; broker via Redis-backed worker framework if provisioned, else Postgres-backed durable queue. Avoid fragile FastAPI BackgroundTasks for hours-long workflows.
- **Stage 1:** OpenAI Responses API, Anthropic Messages API, Gemini API adapters; Pydantic JSON-schema validation, search/RSS/YouTube source connectors with rate limiting and citations.
- **Stage 2:** OpenAI Agents API managed harness, Claude Managed Agents API (beta capability check), optional self-hosted Codex/Claude SDK. Adapters isolate vendor specifics.
- **Rendering:** a VIDEO CODING AGENT writes/modifies executable per-video source in a supported runtime (e.g. Remotion/React with validated license, or another tested animation engine). Managed sandbox may execute it; isolated RENDER WORKER runs agent-authored source when needed. FFmpeg/ffprobe handle mux/QA, TTS/audio APIs provide assets. Templates are optional accelerators and cannot replace code generation.
- **Assets:** Blob/S3-compatible object store + signed URLs, Postgres metadata; optional voice provider Azure Speech or ElevenLabs; licensed asset library.
- **Publishing:** YouTube Data API OAuth resumable upload, Meta Instagram content publishing for eligible accounts, optional Postiz REST connector.
- **Dev tooling:** pnpm, uv/pip, Docker Compose, pytest, Vitest, Playwright, Ruff, mypy/pyright, ESLint, Prettier, CI, Sentry/OpenTelemetry.

## Alternatives and decisions
Cloud managed agents lower operational burden for coding agent loop but depend on beta/account permissions and container capabilities. A hybrid render worker is required to guarantee control over codecs and render concurrency. Keep budget/cost estimates provider-agnostic and reconcile from actual usage responses.

## License warning
Check current Remotion licensing specifically for automated video generation/commercial companies and selected version. Don't assume a generic open-source license grants all hosted automation rights; obtain commercial authorization where required.

## Versioning rule
Pin provider SDK major/minor versions, FFmpeg and Remotion, record tested API date and model IDs. Reconcile documentation and smoke-test at integration time; do not hardcode undocumented/unstable endpoints based on example guesses.
