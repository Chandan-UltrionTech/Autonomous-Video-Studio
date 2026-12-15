# Production Readiness Architecture Decision Record & Gap Matrix

**Date:** 2026-12-13  
**Baseline:** `main` (`0010_multi_agent_langgraph`), 100 baseline backend passes + 5 fixed `test_source_export.py` passes (105 total), 19 Playwright passes, `ruff check` clean, `vite build` clean.

## Gap Matrix (Checkpoint 0)

| Domain | Baseline State | Target Production State |
|---|---|---|
| **Source Export** | `compress.py` overwritten with 0-arg `os.walk` script (5 failures in `test_source_export.py`) | Fail-closed tracked-source exporter with credential/link checks (**Fixed in Checkpoint 0**) |
| **Platform Targets** | `CreateVideo.aspect_ratio` hard-restricted to `"9:16"`; `CreateProject.output_formats` single `"9:16"`; manual pixel controls | Versioned `PlatformProfile` registry (IG Reels, YT Shorts, YT Standard 16:9, TikTok/LinkedIn export-only); multi-destination UX without manual pixels |
| **Multi-Output & Aspect Reflow** | Single `Version`/`Artifact` per job; portrait-only `720x1280` / `1080x1920` | `OutputPlan`, `DeliverySet`, `DeliveryVariant` with `render_fingerprint` media deduplication, source-authored 16:9 reflow, per-target FFprobe QA, covers & captions |
| **Approvals & Publishing** | Single `Review` on `Version.sha256`; direct `Publication` poll | Scoped `DeliveryApproval` per `(variant, account, metadata, schedule)` + durable `OutboxMessage` preventing duplicate posts on partial failure |
| **Financial Intelligence** | `Usage` float rows without pre-run quote or scenario projections | Integer `micro_usd` `PriceCard` catalog (effective-dated + source URLs), immutable `ProductionQuote` (low/expected/conservative), row-locked `BudgetReservation` & `BudgetMovement`, deduplicated `BillableEvent`, interactive forecast dashboard |
| **Concurrency & DB Locks** | Global `pg_advisory_xact_lock(738132700)` serializing all PostgreSQL writes; opaque `max_concurrent_jobs` | Scoped row locks (`FOR UPDATE` / `SKIP LOCKED`), `ResourceLease` capacity slots, fair multi-workspace scheduling, renamed "Maximum videos processed at once" + Advanced capacity view |
| **Agent Skills** | Single curated `motion-hierarchy` `SKILL.md`; external upload unavailable | Workspace-scoped `SkillPackage` / `SkillVersion` / `SkillRoleAssignment` supporting ZIP/`SKILL.md` import, security scanning (traversal/symlink/zip-bomb), instruction-only default, byte-identical export, dry-run test, job hash pinning |
| **LangGraph Hardening** | Monolithic production graph with `legacy` default; partial recovery | Bounded subgraph responsibilities (`IntakeQuote`, `Creative`, `Source`, `Delivery`, `Review`, `PublishOutbox`), idempotent external operation intents, startup orphan lease recovery |

## Key Architecture Decisions

1. **Preserve VIDEO CODING AGENT authorship**: Continue invoking `CodingAgentDriver` (`openai_agents`, `claude_managed`, `self_managed_openai`) to generate real executable source (`project.zip` + `production-manifest.json`). Support both `9:16` and `16:9` in `video_spec.json`, `web_render_runner.mjs`, and `sandbox_runner.py`.
2. **Scoped PostgreSQL Locking over Global Advisory Lock**: Replace `pg_advisory_xact_lock(738132700)` with `lock_workspace(session, workspace_id)` (`SELECT ... FOR UPDATE` on `workspaces` / `workspace_budgets`) and `FOR UPDATE SKIP LOCKED` on queue claims (`jobs`, `publications`, `outbox_messages`). Keep SQLite `BEGIN IMMEDIATE` for local dev/tests.
3. **Micro-USD Integer Accounting**: Store authoritative financial amounts in integer `micro_usd` (1 USD = 1,000,000 micro-USD) alongside backward-compatible `Usage` reads. Unknown tariffs are explicitly represented as `null` / `"unavailable"`, never `$0.00`.
4. **Instruction-Only Skills Trust Boundary**: Imported `SKILL.md` / ZIP packages default to `instruction_only`. Uploaded `scripts/` are flagged, retained in content-addressed private storage for byte-identical export, and never mounted or executed in API or render workers.
5. **Additive Migrations (`0011_production_readiness`)**: All existing `Project`, `Job`, `Version`, `Artifact`, `Review`, `Publication`, `Usage`, `ProductionRun` rows remain valid and readable without retroactive forged approvals.
