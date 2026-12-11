# Logs, progress, metrics, spend and alerts

## Instrumentation
Trace one `job_id` across `request_id`, `step_id`, `attempt_id`, external agent `session_id`, render `render_id`, publication `upload_id`. OpenTelemetry traces with redacted attributes; structured JSON logs. SSE event replay from `job_events` sequence, not ephemeral memory.

## Stage metrics
Queue delay, research latency, source count/confidence, spec validation repairs, remote session provisioning, codegen time, artifact retrieval bytes/time, render frames/s, TTS generation and cost, QA outcomes, reviewer turnaround, API upload time/status, external processing latency, published final. Histograms p50/p95 by provider/style/duration/resolution; provider errors by category; costs estimated vs observed.

## Honest progress
- Deterministic stages with finite units: rendering `frames_done/total_frames`, asset downloads bytes and planned asset count.
- Nondeterministic coding/research agent: status label, current event, elapsed time, tool calls and last activity; no fabricated `73%`.
- Overall ETA optional only when backed by historical distributions and shown as range/estimate, never guarantee.

## Costs and quotas
Track Stage 1 input/output tokens and retrieval fees, Stage 2 model+container charge, TTS/audio, render compute, object storage, publishing provider charges. Provider estimates may be delayed/incomplete; flag estimate vs actual. Reserve budgets before expensive tasks, stop new tasks above hard daily cap, enforce per-job cap and retry allowance; alert before crossing configurable threshold.

## Alerts
Agent session stalled, worker heartbeat missing, high consecutive failures, cloud permission revoked, upload 401/403, storage nearing capacity, media QA failure surge, overspend, queue age threshold, duplicate publishing anomaly. Notification destinations configurable (in-app, email/webhook if connected). Never flood repeated alerts; deduplicate by incident.
