# Verification ledger

## Baseline 2026-12-11

- `git status --short --branch` exited 128 because the workspace has no .git. `rg --files --hidden -g '!.git'` found documentation and JSON schemas only.
- Python 3.12.0, Node v24.11.1, npm 11.12.0, FFmpeg/FFprobe 8.1.2, Edge and Chrome present. `pg_isready` accepted connections; `psql -w -d postgres -Atc 'select current_user'` could not authenticate without a password. `docker info` failed to reach the Linux daemon pipe.
- Interactive provider key inventory verified only environment variable names. No videos or publication existed at baseline.

| ID | Owner | Planned integration evidence | Current status |
|---|---|---|---|
| AC-01 | integration | manual provider session, rendered MP4 and API preview | NOT_RUN |
| AC-02 | research/integration | zero-topic real discovery and approval-ready MP4 | NOT_RUN |
| AC-03 | providers | two real Stage 1 schema-valid outputs | NOT_RUN |
| AC-04 | providers | both eligible managed session/file tests | NOT_RUN |
| AC-05 | integration | single job trace from spec through review | NOT_RUN |
| AC-06 | media/providers | applied codec, dimensions, fps, provider payload | NOT_RUN |
| AC-07 | integration/web | restart with replayed events, attempt and usage | NOT_RUN |
| AC-08 | integration/media | targeted revision, new SHA, old approval revoked | NOT_RUN |
| AC-09 | integration | positive and negative immutable approval tests | NOT_RUN |
| AC-10 | publishing | authenticated test channel and provider terminal status | NOT_RUN |
| AC-11 | research/integration | DST, pause, quota, dedup, review invariant | NOT_RUN |
| AC-12 | integration | tenant/RBAC/SSRF/secrets and sandbox regression | NOT_RUN |
| AC-13 | integration/providers | kill worker and reconcile pending remote work | NOT_RUN |
| AC-14 | media | ffprobe, audio, decode, black frame and negative cases | NOT_RUN |
| AC-15 | web/integration | artifact history, trace and package downloads | NOT_RUN |
| AC-16 | integration | new payable stage blocked at caps | NOT_RUN |
| AC-17 | media/publishing | licenses, supported assets and platform policy | NOT_RUN |
| AC-18 | web | mobile/keyboard browser evidence | NOT_RUN |
| LG-01 | providers | real OpenAI managed session, ID and trace | NOT_RUN |
| LG-02 | providers | real Claude managed session and artifact | NOT_RUN |
| LG-03 | providers/media | downloaded agent project | NOT_RUN |
| LG-04 | integration/media | source-to-portrait playback | NOT_RUN |
| LG-05 | media | rerender retrieved saved project | NOT_RUN |
| LG-06 | media/providers | applied preset differences | NOT_RUN |
| LG-07 | research/integration | verified autopilot pipeline | NOT_RUN |
| LG-08 | integration | immutable approval and RBAC regression | NOT_RUN |
| LG-09 | publishing | real processed test publication | NOT_RUN |
| LG-10 | integration/providers | worker restart without duplicate billing | NOT_RUN |
| LG-11 | integration/media | isolation and hostile inputs | NOT_RUN |
| LG-12 | web/providers | readiness failures visible | NOT_RUN |
| LG-13 | web/integration | downloadable version evidence and costs | NOT_RUN |
| LG-14 | publishing | outbox idempotency and late authorization | NOT_RUN |
