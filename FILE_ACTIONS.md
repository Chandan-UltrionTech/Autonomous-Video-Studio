# FILE_ACTIONS — Exact add / replace / delete instructions

**For current repository:** apply this document-only correction before resuming the BUILDER AGENT. Do **not** replace your application code with the original specification ZIP; do **not** overwrite the live `project/*` progress files.

## A. ADD these files (new, authoritative)
```text
ROLE_GLOSSARY.md
FILE_ACTIONS.md
product/USER_JOURNEYS_AND_BOUNDARIES.md
contracts/VIDEO_PROJECT_ARTIFACT_CONTRACT.md
contracts/VIDEO_PROJECT_MANIFEST.schema.json
contracts/RUNTIME_CONTRACT.md
engineering/VIDEO_CODING_AGENT_EXECUTION.md
engineering/AUDIO_OWNERSHIP.md
quality/DYNAMIC_VIDEO_E2E_PROOF.md
reference/SPEC_CORRECTION_REPORT.md
```

## B. REPLACE existing spec files with corrected versions (do not merge contradictory text)
```text
AGENTS.md
GOAL.md
README.md
START_HERE.md
CLOUD_INTEGRATION_AND_LAUNCH_GATE.md
FILE_MANIFEST.md
agents/MASTER_BUILD_PROMPT.md
agents/PARALLEL_WORK.md
product/PRD.md
product/UX_SPEC.md
product/ACCEPTANCE.md
contracts/CONTRACTS.md
architecture/SYSTEM_ARCHITECTURE.md
architecture/SECURITY.md
architecture/DATA_MODEL.md
engineering/TECH_STACK.md
engineering/PROVIDER_PLAYBOOK.md
engineering/RENDERING.md
engineering/IMPLEMENTATION_PLAN.md
quality/TEST_PLAN.md
reference/SOURCES.md
```

Other documents from the previous pack (`engineering/AUTOPILOT.md`, `engineering/PUBLISHING.md`, `architecture/DEPLOYMENT.md`, `contracts/OPENAPI_ENDPOINTS.md`, `operations/*`, etc.) remain applicable; overlay will include their unchanged versions for convenience. If those have acquired useful local changes since the snapshot, **keep the newer current-repo files** rather than overwriting blindly.

## C. DELETE / RETIRE these obsolete DOCUMENTS after applying the overlay
```text
contracts/IMPLEMENTATION_V1.md        # if present in current BUILDER AGENT repo
MASTER_BUILD_PROMPT_ENHANCED.md        # root-level duplicate, if present
```

Why: `IMPLEMENTATION_V1.md` explicitly instructs cloud-generated source to be kept opaque while a fixed declarative/motif renderer creates the video. `contracts/RUNTIME_CONTRACT.md` now preserves the useful API/auth details without that architectural error. The root duplicate prompt competes with `agents/MASTER_BUILD_PROMPT.md`; keep exactly ONE canonical master prompt.

**Do not add** prior standalone `BUILDER_AGENT_CORRECTIVE_HANDOFF.md` / `AVS_CODE_AUDIT_AND_DECISION.md` as active specs; their correct findings are incorporated in this package. If they were already added, optionally move them to historical notes, but they do not take precedence over this update.

## D. DO NOT DELETE ANY APPLICATION CODE YET
In particular **do not immediately delete**:
```text
backend/studio/providers/production.py
backend/studio/media/composition.py
backend/studio/media/audio.py
backend/studio/media/*
backend/studio/workflow.py
web/*
existing databases and project output files
```

Those Python modules contain useful real connection/session/media infrastructure and existing call sites. The BUILDER AGENT should modify/replace the inappropriate **behavior**, add a sandbox source-project renderer, migrate callers/tests, and retire obsolete fixed-motif code only **after** a true VIDEO CODING AGENT project successfully builds/renders and legacy media remains accessible. `audio.py` can be retained as a labeled fallback utility. Old output MP4s remain historical evidence; not proof of corrected Stage 2.

## E. Preserve CURRENT project state
These files may be newer and MUST NOT be overwritten by templates from the spec pack:
```text
project/PROJECT_STATE.yaml
project/CURRENT_WORK.md
project/CURRENT_HANDOFF.md
project/VERIFICATION.md
```

If missing, initialize them using the actual repository and test results, **not** the outdated not-started status.

## F. Recommended safe installation
1. Save/commit the current repository and review any uncommitted changes.
2. Extract **`AVS-DOCS-OVERLAY.zip`** into the **root of the current repo** (the same directory as `AGENTS.md`), overwriting docs from Section B and adding Section A. This overlay intentionally excludes runtime source files, `.env*`, `.studio-data`, and all `project/*` checkpoints.
3. Verify `agents/MASTER_BUILD_PROMPT.md` begins `MASTER BUILD PROMPT v2.0` and `ROLE_GLOSSARY.md` exists.
4. Remove only obsolete docs from Section C if they exist. Do not run wildcard cleanup.
5. Review `git diff` to confirm the change set is documentation/schemas only; no application code or live checkpoints lost.
6. Resume your current BUILDER AGENT session using the full contents of `agents/MASTER_BUILD_PROMPT.md` **once**. No second startup or corrective prompt is needed.

PowerShell example (run from your existing repository root; use correct downloaded ZIP location):
```powershell
# Back up/commit your current work before changes.
Expand-Archive -Path 'C:\path\to\AVS-DOCS-OVERLAY.zip' -DestinationPath '.' -Force
Remove-Item 'contracts/IMPLEMENTATION_V1.md' -ErrorAction SilentlyContinue
Remove-Item 'MASTER_BUILD_PROMPT_ENHANCED.md' -ErrorAction SilentlyContinue
Get-Content 'agents/MASTER_BUILD_PROMPT.md' -TotalCount 3
git status --short
```

Bash equivalent:
```bash
unzip -o /path/to/AVS-DOCS-OVERLAY.zip -d .
rm -f contracts/IMPLEMENTATION_V1.md MASTER_BUILD_PROMPT_ENHANCED.md
git status --short
```

If the repository contains custom documentation edits newer than the uploaded snapshot, review the diff and preserve them while removing conflicting Stage 2 requirements. The supplied overlay is the authoritative *architecture correction*, not permission to discard unrelated work.

## G. What BUILDER AGENT must check immediately after install
- All docs refer to **BUILDER AGENT** and **VIDEO CODING AGENT** separately.
- Runtime contract no longer references `composition.json` as sufficient Stage 2 output.
- Stage 1 passes FULL director prompt to runtime Stage 2 coding agent.
- Cloud agent writes real source, not just metadata; isolated renderer executes source.
- Backend audio and motif renderer are non-mandatory fallbacks/legacy, not the main path.
- Tests DG-01..DG-10 plus AC/LG gates prevent fake completeness.
- State checkpoints are current and unchanged by documentation overlay.

**No manual prompts have been sent to the BUILDER AGENT yet for this fix.** This package is the corrected starting point.
