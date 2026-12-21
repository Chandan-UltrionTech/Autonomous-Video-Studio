# START_HERE — Entry point for builders

> **Do NOT read `archive/`.** All superseded prompts, dated blueprints, and rotated logs live there strictly for human reference.

## Current Baseline (2026-12-21)
- **Local engineering verification:** Complete under `STUDIO_NO_SPEND=1` (407 Python tests reconciled, Alembic head `0022_multi_account_and_schedules`, Graph `3.0.0`, isolated Manim/Remotion/Three.js+GSAP renderers verified under WSL gVisor `runsc`).
- **Active phase:** Live pilot & hosted deployment (paid APIs, gVisor Linux host, real MP4 + review, real YouTube/Instagram OAuth uploads, and the 30-video blinded human benchmark).
- **Audience:** Solo owner + AI coding agents working in this repository.

## Required First Reads
1. `AGENTS.md` — binding rules (including `STUDIO_NO_SPEND=1` and `archive/` exclusion)
2. `ROLE_GLOSSARY.md` & `GOAL.md` — product vision and role separation
3. `project/CURRENT_WORK.md` & `project/CURRENT_HANDOFF.md` — live state and immediate next steps
4. `project/SANDBOX_AND_PRODUCTION_READINESS.md` & `project/FINAL_OFFLINE_AUDIT.md` — what is proven locally vs open live gates
5. `contracts/VIDEO_PROJECT_ARTIFACT_CONTRACT.md` & `contracts/RENDER_SANDBOX.md` — Stage 2 artifact and sandbox rules
6. `CLOUD_INTEGRATION_AND_LAUNCH_GATE.md` & `product/ACCEPTANCE.md` — binding LG-01..LG-14 and AC-01..AC-18 gates

## Active Architecture
- **Workflow:** LangGraph multi-agent **Graph `3.0.0`** (research, concept, script, storyboard, audio, coding, critique, bounded repair, assembly, QA).
- **Coding Agents:** OpenAI Managed Agents, Claude Managed Agents, and self-hosted Codex/Claude execution.
- **Isolated Renderers:** Remotion, Manim, and Three.js/GSAP under Docker + gVisor (`runsc`) with lease/deadline safeguards.
- **Autopilot & Publishing:** Multi-account schedules (`target_account_ids`, `per_account_daily_cap`, `format_class`, `use_global_schedule`) and exact-hash-approved YouTube/Instagram OAuth uploads.
- **Quality Benchmark:** 30-video blinded comparison with 3 independent human reviewers (`quality/CREATIVE_BENCHMARK.md`).

## Workspace Conventions
Keep existing `web/` and `backend/studio/` layout. The API is the source of truth for state; workers never write browser state directly. Check `operations/RUNBOOK.md` and `README.md` for commands and deployment.
