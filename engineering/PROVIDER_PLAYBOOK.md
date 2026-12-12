# Provider integration playbook

## Mandatory Stage 2 output ownership
Each selected VIDEO CODING AGENT must author/modify executable **video-specific animation and audio code**, save full runnable project and manifest, and optionally render it. Read `engineering/VIDEO_CODING_AGENT_EXECUTION.md` and `contracts/VIDEO_PROJECT_ARTIFACT_CONTRACT.md`. `composition.json`-only work is not accepted; provider adapters cannot silently route to fixed backend templates.


## Stage 1 LLMs
OpenAI Responses API, Anthropic Messages API, Google Gemini API. Each adapter handles authentication, retry/backoff, structured output/schema repair, model ID, citations/tool source attribution, token/usage and service tier mapping. Tool retrieval goes through our verified-source layer so an AI cannot invent URLs and declare them verified. Auto selection uses policy: connection readiness → schema support → model performance/quality target → cost cap → selected fallback precedence. Record resolved choice.

## Stage 2 OpenAI managed Agents
Official documentation: https://developers.openai.com/api/docs/guides/agents-api/overview ; quickstart https://developers.openai.com/api/docs/guides/agents-api/quickstart ; sessions https://developers.openai.com/api/docs/guides/agents-api/sessions ; OpenAI-hosted sandbox https://developers.openai.com/api/docs/guides/agents-api/environments/openai-hosted . Provision/reuse prepared environment where supported, create session with correlation metadata, submit **full CREATIVE AGENT director brief, immutable VideoSpec, research context and optional starter**; require executable source files and project archive, not composition metadata, stream/poll status, download artifacts from sandbox output path and verify. Credentials must have API permissions; Codex consumer cloud subscription does not automatically mean access to this API. Do not rely on SDK method signatures from these notes—validate installed version and official quickstart.

## Stage 2 Claude Managed Agents
Official documentation: https://platform.claude.com/docs/en/managed-agents/overview and quickstart https://platform.claude.com/docs/en/managed-agents/quickstart . Validate provider account access to beta and required headers/region, prepare environment/files, start managed session, process events, retrieve files from documented output location/files access. Claude Code on the web UI is distinct from Managed Agents API; do not automate browser clicking as primary connector. Record limitations such as max session lifetime, file sizes and artifact lifecycle after verifying docs.

## Self-hosted options
Claude Agent SDK and Codex SDK/headless exec may use local/owned workers. Run in restricted per-job container; persistent logs, permissions policy, timeouts, locked dependencies. Do not use broad bypass permissions or host credentials for convenience.

## Connectivity matrix UI
For each connection, show: stage, provider, endpoint/API entitlement, account/secret validity, allowed model IDs, supported service tiers and reasoning levels, structured outputs, streaming events, remote sessions, shell/file tools, artifact export, cancellation, revision, render support, rate/quota status, tested timestamp, docs, disable reason.

## Adapter conformance test suite
1. Invalid token -> `AUTH_REQUIRED`, no queued expensive job.
2. Missing beta permission -> `API_PERMISSION_DENIED` with remediation.
3. Create small agent job with identifiable correlation ID.
4. Retrieve status/event stream, preserve remote ID.
5. Download expected file and verify SHA256/MIME.
6. Retry after dropped connection without duplicate remote job where supported.
7. Request cancellation/revision only if capability; otherwise typed limitation.
8. Switch provider and pass same canonical VideoSpec unchanged.
9. Record usage and bounded costs, test preflight max-spend rejection.

## Source APIs
Google Trends RSS if publicly accessible, Google Trends API only with eligible alpha access, YouTube Data API for category/video popularity, licensed news sources and authorized Reddit/API feeds. Check rate limits and rights. Firecrawl can be optional search/extraction connector, not mandatory paid dependency.

## Mandatory integration smoke testing and artifact proof
Implement all provider-specific session lifecycle and artifact transfer operations from root `CLOUD_INTEGRATION_AND_LAUNCH_GATE.md` (LG-01..LG-05). Test that OpenAI `/workspace/outputs` and Anthropic `/mnt/session/outputs/` yield **actual agent-authored animation/audio project source and (cloud/hybrid) rendered MP4**; plain JSON files are not enough. Persist provider session IDs, detect idle-vs-complete correctly, and prefer isolated hybrid rendering when cloud toolchains fail. Consumer web sessions and API managed sessions are distinct.
