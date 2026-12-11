# Autonomous Video Studio — Complete Build Specification
**Baseline:** 2026-12-11  | **Status:** implementation-ready product blueprint | **Product scope:** entire system, not a staged MVP

> Read in order: `GOAL.md` → `AGENTS.md` → `START_HERE.md` → `product/PRD.md` → `architecture/SYSTEM_ARCHITECTURE.md` → `contracts/CONTRACTS.md` → `engineering/IMPLEMENTATION_PLAN.md`.

This repository specification describes a provider-agnostic, autonomous video creation, human review, and post-approval publishing platform. A user can submit a brief or enable unattended trend discovery. Each production stage exposes selectable providers and controls. Generated code and rendered artifacts are safely handled, auditable, and reproducible.

## Non-negotiable product contract
1. Both manual and autonomous inputs converge into **one** production pipeline.
2. Stage 1 provider selection: OpenAI, Anthropic, Gemini (supported/connected), or Auto.
3. Stage 2 provider selection: OpenAI managed Agents, Claude Managed Agents, self-hosted Codex/Claude agent, or Auto. Treat consumer cloud UI subscriptions separately from programmable API entitlements.
4. Render execution: in managed agent sandbox **or** isolated hybrid render worker, with fallback when capabilities permit.
5. Stage 3: automated QA plus **mandatory human approval of exact artifact version**, then selected publishing connector.
6. Expose speed, quality, concurrent jobs, budgets, deadlines, job events, costs, and true provider capability/connection states.
7. Real integrations only: explicit unavailable statuses instead of deceptive mock success; test with genuine MP4 and upload where credentials allow.
8. Failure recovery, safety controls, provenance, no duplicate posting, content rights, source verification, and provider policy compliance are first-class.

## File index
- `GOAL.md` enduring product vision, visual/UX target, user journeys, finish line.
- `AGENTS.md`, `START_HERE.md`, `agents/*` developer-agent operational rules, parallel ownership, handoffs, execution prompt.
- `product/PRD.md`, `product/UX_SPEC.md`, `product/ACCEPTANCE.md` full requirements, UX and definition of done.
- `architecture/SYSTEM_ARCHITECTURE.md`, `architecture/DATA_MODEL.md`, `architecture/SECURITY.md`, `architecture/DEPLOYMENT.md` system decisions.
- `contracts/CONTRACTS.md`, `contracts/OPENAPI_ENDPOINTS.md`, `contracts/VIDEO_SPEC.schema.json`, `contracts/PROVIDER_CAPABILITIES.schema.json` integration contracts.
- `engineering/TECH_STACK.md`, `engineering/IMPLEMENTATION_PLAN.md`, `engineering/PROVIDER_PLAYBOOK.md`, `engineering/RENDERING.md`, `engineering/AUTOPILOT.md`, `engineering/PUBLISHING.md` implementation blueprint.
- `quality/TEST_PLAN.md`, `operations/RUNBOOK.md`, `operations/OBSERVABILITY.md`, `reference/SOURCES.md` verification and reference links.

## Reality check
A complete product is the target; the requirement is not permission to fabricate a completed integration. Remote API access, account permissions, provider beta eligibility, OAuth review, rendering licenses, external quotas and elapsed development time may constrain demonstrated functionality. Maintain honest feature status and never bypass the human publication gate. Deliver all product capabilities in the backlog and work continuously to complete them; log any external blocker explicitly.
