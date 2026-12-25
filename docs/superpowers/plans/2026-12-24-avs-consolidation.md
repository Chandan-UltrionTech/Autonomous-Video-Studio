# AVS Consolidation & End-to-End Integration Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:subagent-driven-development` (recommended) or `superpowers:executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
>
> **Execution gate:** Do **not** begin modifying source files while another coding agent (Codex) is actively editing this working tree. Confirm Codex has stopped, complete **Phase 0 (Baseline Reconcile & Commit Slicing)** first, and keep `STUDIO_NO_SPEND=1` and `STUDIO_ENABLE_LONG_PROGRAMS` unset throughout.

**Goal:** Consolidate AVS's parallel "puzzle clusters" (6 diverging FFmpeg pipelines, unguarded duplicate Manim adapter, re-bundling single-threaded Remotion CLI invocation, multi-generation H.264 re-encodes, inconsistent audio/color flags, test-only shadow helpers in production modules, dead legacy React pages, and an unguarded legacy-vs-Graph-3.0.0 worker split) into **one** contract-driven, high-quality, verified end-to-end media pipeline — without weakening any LG-01–LG-14 gate or AC-01–AC-18 requirement.

**Architecture:** Introduce a single server-owned FFmpeg/color/audio encoding specification module (`backend/studio/media/encode_profiles.py`) consumed by every render, scene-join, evidence-composite, preview, timeline, and cut encoder. Route all Manim and Remotion execution strictly through `backend/studio/media/motion.py` under `runsc` + `motion_guard`, upgrade Remotion to a bundle-once Node wrapper (`infra/remotion/render.mjs`) using `@remotion/bundler` + `@remotion/renderer` (already locked at `4.0.550`), replace N-pass recording overlays with a single multi-input FFmpeg `filter_complex`, retire test-only shadow helpers and dead legacy UI pages, and fail-closed against legacy `worker.py` routing for campaign/profiled/evidence jobs.

**Tech Stack:** Python 3.12+, FastAPI, SQLAlchemy 2, Alembic (`0027_campaign_commands`), LangGraph (`3.0.0`), FFmpeg / ffprobe, Docker + gVisor (`runsc`), Node.js + Remotion `4.0.550` (`@remotion/bundler`, `@remotion/renderer`, React `19.2.4`), Manim Community (Cairo), React 19 + Vite + Vitest + Playwright, PostgreSQL 18 (disposable) / SQLite.

**Scope Boundary:** This plan covers **only** architectural doubt #1 (connecting and unifying internal AVS clusters so Remotion, Manim, Web Canvas, FFmpeg, audio, cuts, and Graph `3.0.0` act as one coherent pipeline). Multi-tenant SaaS / exposing AVS as an external MCP agent (doubt #2) is explicitly **out of scope**.

**Safety & Repo Rules (`AGENTS.md`):**
- Keep `STUDIO_NO_SPEND=1` everywhere; keep `STUDIO_ENABLE_LONG_PROGRAMS` unset unless an isolated test explicitly sets it via `monkeypatch`.
- Do **not** read, search, index, or follow anything under `archive/`.
- Do **not** run live provider calls, OAuth, uploads, deployments, or pilots.
- Preserve unrelated untracked files: `Ultrion Tech content pillars and tool test plan.pdf`, `docs/`, `product/PRESENT_VS_ACTUAL_GOAL.md`.
- Do **not** claim tests passed unless actually executed; record real command output and exit codes.

**Tool Transparency & Official External References:**
- `antigravity-plugins-partners/plugin/firecrawl` is marked installed in the marketplace, **but Firecrawl MCP tools were not exposed in this session's toolset**. External best practices were retrieved via `search_web` against official documentation:
  - Remotion SSR bundle-once/render-many: https://www.remotion.dev/docs/ssr
  - Remotion `renderMedia()` options (`concurrency`, `pixelFormat`, `crf`, `frameRange`, `muted`): https://www.remotion.dev/docs/renderer/render-media
  - Remotion `combineChunks()`: https://www.remotion.dev/docs/renderer/combine-chunks
  - Remotion license pricing (free ≤3 total employees; Company License at 4+ employees: Creators \$25/seat/mo, Automators \$0.01/render with \$100/mo minimum; Enterprise from \$500/mo): https://www.remotion.dev/docs/license/pricing
  - FFmpeg concat demuxer & AAC priming samples: https://ffmpeg.org/ffmpeg-formats.html#concat-1
  - HyperFrames (Apache 2.0 alternative, **not** adopted in this plan; explicitly excluded by `backend/studio/runtime_adapters.py:5` and `tests/test_cp2_runtimes.py:16`): https://github.com/heygen-com/hyperframes

---

## Executive Diagnosis (Verified Against Live Tree at `f9b8476`)

| Cluster / Defect | Exact Live Location | Impact | Plan Task |
| --- | --- | --- | --- |
| 6 conflicting FFmpeg pipelines | `sandbox_runner.py`, `scene_motion.py`, `program_assembly.py`, `cuts.py`, `timeline.py`, `preview_render.py` | Missing BT.709 color tags, missing `setsar=1`, `cuts.py` hardcoded `ultrafast/CRF 30/96k/360x640`, `program_assembly.py` hardcoded `ultrafast/CRF 30/96k`, inconsistent audio channels (1ch vs 2ch) and bitrates (96k vs 128k vs 160k vs 192k) | Phase A (Tasks 1–5), Phase E (Task 15) |
| AAC priming micro-gaps at joins | `program_assembly.py:246-269` (`-f concat -c copy` on H.264+AAC) | Concatenating independently encoded AAC segments preserves ~2,112 priming samples (~44 ms at 48 kHz), causing clicks/drift at chapter boundaries | Task 3 |
| Unsafe stream-copy scene join | `program_assembly.py:340-388` (`join_scene_visuals`) | Checks `(width, height, codec_name, pix_fmt, avg_frame_rate, nb_frames)` only; omits `time_base`, `sample_aspect_ratio`, `color_space`, `color_range`, `color_primaries` | Task 3 |
| N-pass recording overlay re-encode | `program_assembly.py:423-441` (`composite_recordings`) + `sandbox_runner.py:678-685` | Loops `insert_recording()` so N cleared recordings trigger N full-length `libx264` re-encodes **on top of** `_finish_visual()`'s lossy encode (up to 3–5 generations) | Task 4 |
| Unguarded duplicate Manim adapter | `runtime_adapters.py:310-347` (`render_manim`) | Bare `docker run` with NO `--runtime runsc`, NO `motion_guard`, NO `STUDIO_MOTION_SOCKET`, hardcoded `-q l`; only called by `tests/test_cp2_runtimes.py:80,87` | Task 6 |
| Remotion re-bundles Webpack & ignores presets | `motion.py:42-45, 121` | Calls `remotion render` CLI per scene (re-bundling every time), hardcodes `--concurrency=1` despite `--cpus=2 --memory=2048m`, ignores `preset`/`crf`, outputs lossy default H.264 before `_finish_visual()` re-encodes | Tasks 7–8 |
| Long-form locks out Manim & Remotion | `agents/graphs/cp2_nodes.py:107-109` | Forces `supported.intersection_update({"web_canvas"})` whenever `production_profile.kind == "long"`, even though individual L1 chapters (30–120s) fit under `motion_service.py:25`'s 180s ceiling | Task 9 |
| Test-only shadow helpers in prod | `distribution.py:60` (`DistributionLedger`), `program_plan.py:301` (`LeaseCoordinator`), `program_assembly.py:140` (`assemble_program`) | 0 production callers; tests exercise in-memory/fixture paths instead of real DB/production code (`publication_projection`, `lock_row`, `join_scene_visuals`) | Tasks 10–11 |
| Dead legacy React pages | `web/src/{overview,production,projects,review,usage,operations,skills}.tsx` | 0 live importers (`skills.tsx` only imported by dead `production.tsx`); 4 shared legacy files (`editor`, `references`, `style-previews`, `voice-browser`) + `ui.tsx` still imported by `features/` | Task 11 |
| Unverified non-dead backend tools | `backend/studio/benchmark.py`, `backend/studio/skills_exec.py` | 0 prod imports **but** actively used by 3 pytest files (`benchmark.py`) and `quality/prove_general_skill.py` + `tests/test_cp2_guest_skills.py` (`skills_exec.py`) — **must keep**, not delete | Task 11 (explicit keep) |
| Legacy `worker.py` vs Graph `3.0.0` split | `workflow.py:294-298`, `worker.py:275-297` | Rollout canary fallback can assign `workflow_engine="legacy"`, and `worker.py` has 0 checks for `production_profile`, `JobIdeaLink`, or `evidence_spans` | Task 12 |
| Pinned-revision release check & migration downgrade | `release_reservations.py:470`, `demo_evidence.py:205`, `0027_campaign_commands.py:23` | `downgrade()` omits `op.drop_index("ix_campaign_commands_workspace_id")`; editing an idea later blocks pinned jobs (needs explicit decision & test coverage) | Task 13 |
| Missing direct tests on live guards | `demo_evidence.py:262` (`check_variant_recording`), `campaign_outcomes.py:111` (`record_verified_campaign_publication`) | Wired in prod (`delivery.py:762`, `instagram.py:471`, `youtube.py`), 0 dedicated unit tests | Task 14 |
| Audio LUFS & channel drift | `media/audio.py:310` (`-17 LUFS / -2 dBTP`), `sandbox_runner.py` (1ch `-16 LUFS`), `cuts.py` (2ch 96k), `platform_profiles.py` (IG 1ch 160k, YT 2ch 160–192k) | Different platforms and stages silently disagree on LUFS, true peak, channel count, and bitrate | Task 15 |
| Dirty multi-agent baseline & unconfirmed 600s lease timeout | Working tree has 50+ uncommitted/untracked files; `project/evidence/p8_1223_local.md` notes earlier delayed L1 run hit 600s `WORKER_INTERRUPTED` | Hard to bisect regressions or freeze a single verifiable SHA | Tasks 0, 16 |

**Important Correction From Live Inspection:**
- `backend/studio/cuts.py:129 extract_vertical_cut_mp4()` **is** called in production by `cuts.py:348 render_cut()` (as well as `tests/conftest.py:60,65,68`). It is **not** dead code; rather its FFmpeg flags and `cuts.py:341`'s hardcoded `360x640` dimensions need upgrading.
- `backend/studio/benchmark.py` and `backend/studio/skills_exec.py` are **not** dead code; keep both and add docstrings noting their harness/proof callers.
- `@remotion/bundler` (`4.0.550`) and `@remotion/renderer` (`4.0.550`) are **already present** in `infra/remotion/package-lock.json` — no new registry download is required to run the bundle-once wrapper inside the existing image once `render.mjs` is copied into the image.

---

## File Map

### Files to Create
- `backend/studio/media/encode_profiles.py` — Single source of truth for video/audio encoding profiles (`VideoEncodeProfile`, `AudioEncodeProfile`, `MEDIA_COLOR_ARGS`, `video_encode_args()`, `audio_encode_args()`, `ffmpeg_filter_normalize()`, `probe_stream_parity()`, `resolve_delivery_profile()`).
- `infra/remotion/render.mjs` — Bundle-once `@remotion/bundler` + `@remotion/renderer` `renderMedia()` runner supporting bounded concurrency, `pixelFormat: "yuv420p"`, `muted: true`, lossless/near-lossless intermediate CRF (`0` or `12`) when AVS runs final encode, and structured exit errors.
- `tests/helpers/__init__.py` & `tests/helpers/campaign_shadows.py` — Relocated `DistributionLedger` and `LeaseCoordinator` test fixtures (only after confirming no production code imports them).
- `tests/test_encode_profiles.py` — Unit + real FFmpeg integration tests for BT.709 tags, SAR 1:1, closed GOP, AAC priming, stream parity, and delivery profile selection.
- `tests/test_composite_single_pass.py` — Real FFmpeg tests verifying multi-span `composite_recordings()` invokes FFmpeg **once**, preserves exact frame count and audio sync, and matches single-pass expectations.
- `tests/test_legacy_routing_guard.py` — Fail-closed tests proving `workflow.py` and `worker.py` reject `workflow_engine="legacy"` for jobs with `production_profile`, `JobIdeaLink`, or cleared `evidence_spans`.
- `tests/test_guard_units.py` — Direct unit tests for `check_variant_recording()` and `record_verified_campaign_publication()`.

### Files to Modify
- `backend/studio/media/__init__.py` — Re-export `ENCODER_PRESETS` / keep `_settings()` aligned with `encode_profiles.py` (no behavior break for callers importing `ENCODER_PRESETS`).
- `backend/studio/media/program_assembly.py` — Replace hardcoded `ultrafast/CRF 30/96k` with `encode_profiles`, fix AAC priming in `assemble_program()` (or move fixture-only `assemble_program()` under `tests/helpers/` in Task 10), tighten `join_scene_visuals()` parity checks (`time_base`, `sample_aspect_ratio`, `color_space`, `color_range`, `color_primaries`), convert `composite_recordings()` to single-pass multi-input `filter_complex`.
- `backend/studio/media/sandbox_runner.py` — Use `encode_profiles` in `_finish_visual()` and `_mix_audio_timeline()`; fuse `cleared_recordings` compositing into the final encode pass so visuals are encoded **once** (not twice); set BT.709 + TV range + closed GOP consistently for `web_canvas`, `python_frame`, `manim`, and `remotion`.
- `backend/studio/media/scene_motion.py` — Add `setsar=1`, BT.709 tags, and explicit `-color_range tv` in `_assemble()`; document lossless intermediate contract (`crf=0` silent visual into `_finish_visual()`).
- `backend/studio/media/motion.py` — Execute Remotion via `node /opt/remotion/render.mjs` with preset-driven bounded `concurrency` (`1` or `2`, capped to container RAM/CPU) and near-lossless intermediate CRF (`0` or `10`, validated); map Manim `-q` quality flag from preset (`fast`→`l`, `balanced`→`m`, `studio`→`h`); pass `--renderer cairo` cleanly; keep `motion_guard` + `--runtime runsc` mandatory.
- `backend/studio/media/motion_service.py` — Accept optional validated `preset` (`"fast" | "balanced" | "studio"`) and `concurrency` (`1 | 2`) fields with strict allowlist in `validate_request()` (backward-compatible default when omitted).
- `backend/studio/cuts.py` — Upgrade `extract_vertical_cut_mp4()` to use `encode_profiles` (preset-driven CRF, BT.709, `setsar=1`, closed GOP, `aresample=async=1:first_pts=0`, platform audio profile); update `render_cut()` to derive `target_width`/`target_height` from parent master resolution instead of hardcoding `360x640`.
- `backend/studio/agents/services/preview_render.py` — Route `_transcode_cloud_preview()` through `encode_profiles`.
- `backend/studio/timeline.py` — Route normalization and final mux through `encode_profiles` (keep `loudnorm` target from doc `mix_cfg`, default `-16.0 LUFS / -1.5 dBTP`).
- `backend/studio/media/audio.py` — Align per-clip speech loudness headroom (`TARGET_LUFS - 1.0`, `TARGET_TRUE_PEAK_DBTP - 0.5`) using `encode_profiles` constants (Task 15).
- `backend/studio/media/qa.py` — Add `color_space`, `color_range`, `sample_aspect_ratio`, `audio_sample_rate`, `audio_channels`, and `true_peak_dbtp` checks (advisory warnings by default; `strict_color_audio=True` mode returns errors for newly consolidated paths).
- `backend/studio/runtime_adapters.py` — Remove unguarded `render_manim()` (lines 310–347) and update its doc comment to point to `studio.media.motion.render_motion()`.
- `backend/studio/agents/graphs/cp2_nodes.py` — Add feature-gated per-chapter (`<= 180s`) Manim/Remotion eligibility for `kind == "long"` when `STUDIO_LONG_MOTION_CHAPTERS=1` and `isolated_runtime() == "runsc"`.
- `backend/studio/delivery.py` — Confirm `reuse_encode` verifies `color_space`, `audio_channels`, `audio_sample_rate`, and `audio_bitrate_kbps` compatibility (never blindly reusing a 2ch YT master on a platform requiring different constraints, or explicitly confirming `[1, 2]` accepted).
- `backend/studio/workflow.py` & `backend/studio/worker.py` — Fail-closed guard rejecting `workflow_engine="legacy"` whenever a job has `production_profile`, `JobIdeaLink`, or cleared `evidence_spans`.
- `backend/studio/release_reservations.py` & `backend/studio/demo_evidence.py` — Decide & test pinned-revision semantics (`idea.current_revision_id != link.idea_revision_id`); keep strict pin invariant unless user approves immutable-snapshot release semantics (documented explicitly in Task 13).
- `migrations/versions/0027_campaign_commands.py` — Add explicit `op.drop_index("ix_campaign_commands_workspace_id", table_name="campaign_commands")` in `downgrade()`.
- `infra/remotion/package.json` & `infra/remotion/Dockerfile` — Copy `render.mjs` into `/opt/remotion/`; add direct version pins `"@remotion/bundler": "4.0.550"` and `"@remotion/renderer": "4.0.550"` matching `package-lock.json`.
- `backend/studio/distribution.py` — Remove `DistributionLedger` & `AccountReceipt` (after relocating to `tests/helpers/campaign_shadows.py`), leaving only live production functions (`publication_projection`, etc.).
- `backend/studio/program_plan.py` — Remove `LeaseCoordinator` (after relocating to `tests/helpers/campaign_shadows.py`).
- `tests/conftest.py`, `tests/test_cp2_runtimes.py`, `tests/test_long_program.py`, `tests/test_campaign_distribution.py`, `tests/test_campaign_offline_journey.py`, `tests/test_program_recovery.py`, `tests/campaign_fixture.py` — Update imports/assertions to match consolidated paths.
- `project/PROJECT_STATE.yaml`, `project/CURRENT_WORK.md`, `project/CURRENT_HANDOFF.md`, `project/VERIFICATION.md`, `project/PRE_LIVE_ENGINEERING_SIGNOFF.md` — Checkpoint factual evidence after each phase.

### Files to Delete (After Verification)
- `web/src/overview.tsx`
- `web/src/production.tsx`
- `web/src/projects.tsx`
- `web/src/review.tsx`
- `web/src/usage.tsx`
- `web/src/operations.tsx`
- `web/src/skills.tsx` (only importer is dead `web/src/production.tsx`)

### Files Explicitly Preserved (Do NOT Delete)
- `web/src/editor.tsx`, `web/src/references.tsx`, `web/src/style-previews.tsx`, `web/src/voice-browser.tsx`, `web/src/ui.tsx` (actively imported by `web/src/features/`).
- `backend/studio/benchmark.py` (imported by 3 pytest suites).
- `backend/studio/skills_exec.py` (imported by `quality/prove_general_skill.py` and `tests/test_cp2_guest_skills.py`).
- `Ultrion Tech content pillars and tool test plan.pdf`, `docs/`, `product/PRESENT_VS_ACTUAL_GOAL.md`.

---

## Phase 0 — Baseline Reconcile & Clean Commit Slicing

### Task 0: Freeze Pre-Consolidation Working Tree (No Functional Changes)

**Files:**
- Inspect only: `git status`, `git diff --stat`, `project/PRE_LIVE_ENGINEERING_SIGNOFF.md`, `project/CURRENT_HANDOFF.md`

- [ ] **Step 1: Verify no external agent is writing to the repo**

Run (PowerShell):
```powershell
Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.ProcessName -match 'codex|python|pytest|ffmpeg' } | Select-Object Id, ProcessName, StartTime
git status --short
```
Expected: No active `codex`, `pytest`, or `ffmpeg` process mutating `e:\Autonomous-Video-Studio`. If Codex is still running, **stop and wait**.

- [ ] **Step 2: Record baseline verification snapshot before refactoring**

Run:
```powershell
$env:STUDIO_NO_SPEND = "1"
Remove-Item Env:STUDIO_ENABLE_LONG_PROGRAMS -ErrorAction SilentlyContinue
.\.venv\Scripts\python.exe -m pytest tests/test_production_profiles.py tests/test_campaign_bank.py tests/test_long_program.py tests/test_campaign_cuts.py tests/test_campaign_approval.py tests/test_release_reservations.py tests/test_campaign_distribution.py tests/test_campaign_outcomes.py tests/test_cp2_runtimes.py -q
.\.venv\Scripts\ruff.exe check backend tests
npm --prefix web run build
npm --prefix web run test:unit
```
Expected: All non-Docker/PG/MinIO tests pass (record exact pass/skip counts and runtime). Fix nothing unrelated; record any pre-existing failure verbatim before editing.

- [ ] **Step 3: Slice uncommitted P0–P8 + Codex work into clean logical commits (excluding PDF & docs)**

Check every staged list carefully before committing so untracked `Ultrion Tech content pillars and tool test plan.pdf`, `docs/`, and `product/PRESENT_VS_ACTUAL_GOAL.md` remain untracked (or commit `docs/` only if user explicitly requests):
```powershell
git branch -f pre-consolidation-backup HEAD
# Inspect untracked/modified files by area before staging:
git status --porcelain
```
Recommended slices (review `git diff --cached --stat` before each commit):
1. `chore(migrations): add campaign bank, evidence, reservations, outcomes, and commands (0023-0027)` — `migrations/versions/0023_*.py` .. `0027_*.py`, `backend/studio/db.py`, `backend/studio/contracts.py`, `contracts/*.json`.
2. `feat(campaigns): add campaign bank, profiles, cuts, evidence, reservations, outcomes, and distribution` — `backend/studio/{production_profiles,campaigns,campaign_routes,campaign_cover,campaign_outcomes,cuts,demo_evidence,distribution,program_plan,release_reservations}.py`, `backend/studio/media/program_assembly.py`, `product/campaigns/ultrion-tech.v1.json`.
3. `feat(workflow): wire Graph 3.0.0 long-form chapters, approval guards, and Manim partial-MP4 fix` — remaining modified `backend/studio/*.py` and `backend/studio/agents/**`.
4. `feat(web): add campaign bank, outcomes, cut editor, recording review, and operations panel` — `web/src/**`, `web/tests/**`.
5. `test(campaigns): add P0-P8 and browser boundary tests and evidence` — `tests/**`, `project/{PROJECT_STATE.yaml,CURRENT_WORK.md,CURRENT_HANDOFF.md,VERIFICATION.md,ENGINEERING_EVIDENCE.md,PRE_LIVE_ENGINEERING_SIGNOFF.md,evidence/**}`.

- [ ] **Step 4: Confirm clean working tree (aside from intentional untracked docs/PDF)**

Run: `git status --short`
Expected: Only unrelated untracked docs/PDF remain.

---

## Phase A — Unified FFmpeg Media, Color & Audio Contract

### Task 1: Create `backend/studio/media/encode_profiles.py`

**Files:**
- Create: `backend/studio/media/encode_profiles.py`
- Test: `tests/test_encode_profiles.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_encode_profiles.py
import subprocess
from pathlib import Path

from studio.media.encode_profiles import (
    MEDIA_COLOR_ARGS,
    audio_encode_args,
    ffmpeg_filter_normalize,
    probe_stream_parity,
    resolve_audio_profile,
    resolve_video_profile,
    video_encode_args,
)


def test_video_profile_enforces_bt709_closed_gop_and_preset_crf():
    profile = resolve_video_profile(width=1920, height=1080, fps=30, preset="studio")
    args = video_encode_args(profile)
    assert "-c:v" in args and args[args.index("-c:v") + 1] == "libx264"
    assert "-preset" in args and args[args.index("-preset") + 1] == "medium"
    assert "-crf" in args and args[args.index("-crf") + 1] == "19"
    assert "-g" in args and args[args.index("-g") + 1] == "60"
    assert "-keyint_min" in args and args[args.index("-keyint_min") + 1] == "60"
    assert "-sc_threshold" in args and args[args.index("-sc_threshold") + 1] == "0"
    for flag in ("-colorspace", "-color_primaries", "-color_trc"):
        assert args[args.index(flag) + 1] == "bt709"
    assert args[args.index("-color_range") + 1] == "tv"
    assert args[args.index("-pix_fmt") + 1] == "yuv420p"
    assert MEDIA_COLOR_ARGS[-1] == "tv"


def test_audio_profile_matches_platform_registry_targets():
    yt = resolve_audio_profile(platform="youtube", surface="standard")
    ig = resolve_audio_profile(platform="instagram", surface="reels")
    assert (yt.sample_rate, yt.channels, yt.bitrate_kbps) == (48000, 2, 192)
    assert (ig.sample_rate, ig.channels, ig.bitrate_kbps) == (48000, 1, 160)
    args = audio_encode_args(yt, async_resample=True)
    assert "aresample=async=1:first_pts=0" in args
    assert args[args.index("-b:a") + 1] == "192k"


def test_filter_normalize_supports_fit_and_vertical_crop():
    fit = ffmpeg_filter_normalize(1920, 1080, 30, mode="fit")
    crop = ffmpeg_filter_normalize(1080, 1920, 30, mode="crop_9x16")
    assert "setsar=1" in fit and "format=yuv420p" in fit and "fps=30" in fit
    assert "crop=ih*9/16:ih:(iw-ih*9/16)/2:0" in crop and "setsar=1" in crop


def test_probe_stream_parity_rejects_color_or_sar_mismatch(tmp_path: Path):
    def make_clip(name: str, extra: list[str]) -> Path:
        out = tmp_path / name
        subprocess.run(
            [
                "ffmpeg", "-y", "-nostdin", "-v", "error",
                "-f", "lavfi", "-i", "color=c=navy:s=320x180:r=24:d=0.5",
                "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                *extra, str(out),
            ],
            check=True,
        )
        return out

    a = make_clip("a.mp4", ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv", "-vf", "setsar=1"])
    b = make_clip("b.mp4", ["-colorspace", "smpte170m", "-color_primaries", "smpte170m", "-color_trc", "smpte170m", "-color_range", "tv", "-vf", "setsar=1"])
    c = make_clip("c.mp4", ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv", "-vf", "setsar=1"])

    assert probe_stream_parity([a, c], width=320, height=180, fps=24) == []
    issues = probe_stream_parity([a, b], width=320, height=180, fps=24)
    assert any("color_space" in msg or "color_primaries" in msg for msg in issues)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_encode_profiles.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'studio.media.encode_profiles'`.

- [ ] **Step 3: Write minimal implementation**

```python
# backend/studio/media/encode_profiles.py
"""Single server-owned FFmpeg video, colorimetry, audio, and parity contract."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from . import ENCODER_PRESETS

SAMPLE_RATE_HZ = 48_000
TARGET_LUFS = -16.0
TARGET_TRUE_PEAK_DBTP = -1.5
TARGET_LRA = 8.0

MEDIA_COLOR_ARGS: tuple[str, ...] = (
    "-colorspace", "bt709",
    "-color_primaries", "bt709",
    "-color_trc", "bt709",
    "-color_range", "tv",
)

# Canonical platform audio targets matching backend/studio/platform_profiles.py
_AUDIO_DEFAULTS: dict[tuple[str, str], tuple[int, int]] = {
    ("instagram", "reels"): (1, 160),
    ("youtube", "shorts"): (2, 160),
    ("youtube", "standard"): (2, 192),
    ("tiktok", "video"): (2, 160),
    ("linkedin", "video"): (2, 160),
}

_PRESET_CRF: dict[str, int] = {
    "fast": 24,
    "balanced": 20,
    "studio": 19,
}


@dataclass(frozen=True)
class VideoEncodeProfile:
    width: int
    height: int
    fps: int
    preset: str = "balanced"
    crf: int = 20
    pix_fmt: str = "yuv420p"
    gop_seconds: int = 2
    lossless_intermediate: bool = False


@dataclass(frozen=True)
class AudioEncodeProfile:
    sample_rate: int = SAMPLE_RATE_HZ
    channels: int = 2
    bitrate_kbps: int = 160
    loudnorm_lufs: float = TARGET_LUFS
    true_peak_dbtp: float = TARGET_TRUE_PEAK_DBTP
    lra: float = TARGET_LRA


def resolve_video_profile(
    *,
    width: int,
    height: int,
    fps: int,
    preset: str = "balanced",
    crf: int | None = None,
    gop_seconds: int = 2,
    lossless_intermediate: bool = False,
) -> VideoEncodeProfile:
    norm_preset = str(preset).lower()
    if norm_preset not in ENCODER_PRESETS:
        raise ValueError(f"Unsupported encode preset: {preset}")
    if width <= 0 or height <= 0 or width % 2 or height % 2:
        raise ValueError("H.264 dimensions must be positive even integers.")
    if not 12 <= fps <= 60:
        raise ValueError("FPS must be between 12 and 60.")
    chosen_crf = 0 if lossless_intermediate else int(crf if crf is not None else _PRESET_CRF[norm_preset])
    if not (0 if lossless_intermediate else 15) <= chosen_crf <= 32:
        raise ValueError(f"CRF out of range: {chosen_crf}")
    return VideoEncodeProfile(
        width=int(width),
        height=int(height),
        fps=int(fps),
        preset="fast" if lossless_intermediate else norm_preset,
        crf=chosen_crf,
        gop_seconds=int(gop_seconds),
        lossless_intermediate=lossless_intermediate,
    )


def resolve_audio_profile(
    *,
    platform: str | None = None,
    surface: str | None = None,
    channels: int | None = None,
    bitrate_kbps: int | None = None,
    loudnorm_lufs: float = TARGET_LUFS,
) -> AudioEncodeProfile:
    default_ch, default_br = _AUDIO_DEFAULTS.get((platform or "", surface or ""), (2, 160))
    ch = int(channels if channels is not None else default_ch)
    br = int(bitrate_kbps if bitrate_kbps is not None else default_br)
    if ch not in (1, 2):
        raise ValueError("Audio channels must be 1 (mono) or 2 (stereo).")
    if not 64 <= br <= 320:
        raise ValueError("Audio bitrate must be between 64 and 320 kbps.")
    return AudioEncodeProfile(
        sample_rate=SAMPLE_RATE_HZ,
        channels=ch,
        bitrate_kbps=br,
        loudnorm_lufs=float(loudnorm_lufs),
    )


def video_encode_args(profile: VideoEncodeProfile, *, threads: int | None = None) -> list[str]:
    gop = max(1, profile.fps * profile.gop_seconds)
    args = [
        "-c:v", "libx264",
        "-preset", "ultrafast" if profile.lossless_intermediate else ENCODER_PRESETS[profile.preset],
        "-crf", str(profile.crf),
        "-pix_fmt", profile.pix_fmt,
        "-r", str(profile.fps),
        "-g", str(gop),
        "-keyint_min", str(gop),
        "-sc_threshold", "0",
        "-flags", "+cgop",
        *MEDIA_COLOR_ARGS,
    ]
    if threads is not None:
        args.extend(["-threads", str(int(threads))])
    return args


def audio_encode_args(profile: AudioEncodeProfile, *, async_resample: bool = False) -> list[str]:
    args: list[str] = []
    if async_resample:
        args.extend(["-af", "aresample=async=1:first_pts=0"])
    args.extend([
        "-c:a", "aac",
        "-b:a", f"{profile.bitrate_kbps}k",
        "-ar", str(profile.sample_rate),
        "-ac", str(profile.channels),
    ])
    return args


def loudnorm_filter(profile: AudioEncodeProfile | None = None) -> str:
    p = profile or AudioEncodeProfile()
    return f"loudnorm=I={p.loudnorm_lufs}:TP={p.true_peak_dbtp}:LRA={p.lra}"


def ffmpeg_filter_normalize(width: int, height: int, fps: int, *, mode: str = "fit") -> str:
    if mode == "crop_9x16":
        geom = f"crop=ih*9/16:ih:(iw-ih*9/16)/2:0,scale={width}:{height}:flags=lanczos"
    elif mode == "fit":
        geom = (
            f"scale={width}:{height}:force_original_aspect_ratio=decrease:flags=lanczos,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2"
        )
    else:
        raise ValueError(f"Unsupported normalize mode: {mode}")
    return f"{geom},fps={fps},setsar=1,scale=in_range=auto:out_range=tv,format=yuv420p"


def probe_stream_parity(paths: list[Path], *, width: int, height: int, fps: int) -> list[str]:
    """Verify every segment matches before FFmpeg concat demuxer stream-copy."""
    if not paths:
        return ["No segments supplied."]
    issues: list[str] = []
    baseline: dict[str, object] | None = None
    for path in paths:
        proc = subprocess.run(
            [
                "ffprobe", "-v", "error", "-protocol_whitelist", "file",
                "-select_streams", "v:0",
                "-show_entries",
                "stream=codec_name,width,height,pix_fmt,avg_frame_rate,time_base,sample_aspect_ratio,color_space,color_primaries,color_transfer,color_range",
                "-of", "json", str(path),
            ],
            capture_output=True, text=True, timeout=30,
        )
        if proc.returncode != 0:
            issues.append(f"{path.name}: ffprobe failed")
            continue
        streams = json.loads(proc.stdout).get("streams") or []
        if len(streams) != 1:
            issues.append(f"{path.name}: expected exactly 1 video stream")
            continue
        s = streams[0]
        if (s.get("width"), s.get("height")) != (width, height):
            issues.append(f"{path.name}: dimensions {(s.get('width'), s.get('height'))} != {(width, height)}")
        if s.get("codec_name") != "h264" or s.get("pix_fmt") != "yuv420p":
            issues.append(f"{path.name}: codec/pix_fmt {s.get('codec_name')}/{s.get('pix_fmt')} != h264/yuv420p")
        if Fraction(s.get("avg_frame_rate") or "0") != fps:
            issues.append(f"{path.name}: avg_frame_rate {s.get('avg_frame_rate')} != {fps}")
        sar = s.get("sample_aspect_ratio") or "1:1"
        if sar not in ("1:1", "0:1", "N/A"):
            issues.append(f"{path.name}: sample_aspect_ratio {sar} != 1:1")
        sig = {
            "time_base": s.get("time_base"),
            "sample_aspect_ratio": "1:1" if sar in ("0:1", "N/A") else sar,
            "color_space": s.get("color_space"),
            "color_primaries": s.get("color_primaries"),
            "color_transfer": s.get("color_transfer"),
            "color_range": s.get("color_range"),
        }
        if baseline is None:
            baseline = sig
        else:
            for key, expected in baseline.items():
                if sig[key] != expected:
                    issues.append(f"{path.name}: {key} mismatch ({sig[key]} != {expected})")
    return issues
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_encode_profiles.py -v`
Expected: 4 passed.

- [ ] **Step 5: Commit**

```bash
git add backend/studio/media/encode_profiles.py tests/test_encode_profiles.py
git commit -m "feat(media): add unified encode_profiles video/color/audio/parity contract"
```

---

### Task 2: Unify `cuts.py`, `preview_render.py`, `scene_motion.py`, and `timeline.py` onto `encode_profiles`

**Files:**
- Modify: `backend/studio/cuts.py:129-205, 340-355`
- Modify: `backend/studio/agents/services/preview_render.py:89-101`
- Modify: `backend/studio/media/scene_motion.py:63-88`
- Modify: `backend/studio/timeline.py:781-815`
- Modify: `tests/test_campaign_cuts.py` (add color/resolution assertion)

- [ ] **Step 1: Write failing assertions in `tests/test_campaign_cuts.py`**

Add at the bottom of `tests/test_campaign_cuts.py`:
```python
def test_cut_encode_uses_bt709_sar1_closed_gop_and_platform_audio(campaign_master, tmp_path):
    from studio.cuts import extract_vertical_cut_mp4

    parent_mp4 = campaign_master[0]
    out = tmp_path / "quality-cut.mp4"
    report = extract_vertical_cut_mp4(
        parent_mp4, out, start_ms=90_000, end_ms=135_000,
        target_width=1080, target_height=1920, preset="balanced", platform="youtube", surface="shorts",
    )
    v = next(s for s in report["ffprobe"]["streams"] if s["codec_type"] == "video")
    a = next(s for s in report["ffprobe"]["streams"] if s["codec_type"] == "audio")
    assert (v["width"], v["height"]) == (1080, 1920)
    assert v.get("color_space") == "bt709"
    assert v.get("color_range") == "tv"
    assert v.get("sample_aspect_ratio") in (None, "1:1")
    assert int(a["sample_rate"]) == 48000
    assert int(a["channels"]) == 2
    assert int(a["bit_rate"]) >= 140_000
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_campaign_cuts.py::test_cut_encode_uses_bt709_sar1_closed_gop_and_platform_audio -v`
Expected: FAIL (`TypeError: extract_vertical_cut_mp4() got an unexpected keyword argument 'preset'`).

- [ ] **Step 3: Update all four call sites**

In `backend/studio/cuts.py`, replace `extract_vertical_cut_mp4` signature and FFmpeg command (lines 129–185):
```python
def extract_vertical_cut_mp4(
    parent_mp4: Path,
    output_mp4: Path,
    *,
    start_ms: int,
    end_ms: int,
    target_width: int = 1080,
    target_height: int = 1920,
    fps: int = 30,
    preset: str = "balanced",
    platform: str = "youtube",
    surface: str = "shorts",
) -> dict[str, Any]:
    """Extract a real 9:16 portrait child clip from a 16:9 parent master with trusted FFmpeg."""
    from .media.encode_profiles import (
        audio_encode_args,
        ffmpeg_filter_normalize,
        resolve_audio_profile,
        resolve_video_profile,
        video_encode_args,
    )

    if start_ms < 0 or end_ms <= start_ms:
        raise ValueError("Cut end_ms must be greater than start_ms.")
    duration_s = (end_ms - start_ms) / 1000.0
    validate_editorial_window("cut", duration_s, "9:16")
    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    if output_mp4.exists():
        raise FileExistsError("Cut output already exists")
    v_prof = resolve_video_profile(width=target_width, height=target_height, fps=fps, preset=preset)
    a_prof = resolve_audio_profile(platform=platform, surface=surface)
    tmp = output_mp4.with_suffix(f".{uid()}.tmp.mp4")
    cmd = [
        "ffmpeg", "-y", "-nostdin", "-hide_banner", "-loglevel", "error",
        "-ss", f"{start_ms / 1000.0:.3f}",
        "-i", str(parent_mp4),
        "-t", f"{duration_s:.3f}",
        "-vf", f"setpts=PTS-STARTPTS,{ffmpeg_filter_normalize(target_width, target_height, fps, mode='crop_9x16')}",
        *video_encode_args(v_prof),
        *audio_encode_args(a_prof, async_resample=True),
        "-movflags", "+faststart",
        str(tmp),
    ]
```
And in `backend/studio/cuts.py:341-350` (`render_cut()`), replace hardcoded `360x640` with resolution derived from parent master height (preserving 360×640 for 360p fixtures, upgrading to 1080×1920 for 1080p masters):
```python
    parent_probe = probe_media(source)
    parent_v = next(s for s in parent_probe["streams"] if s["codec_type"] == "video")
    parent_h = int(parent_v["height"])
    target_w = max(360, min(1080, (parent_h // 2) * 2 if parent_h >= 640 else 360))
    target_h = (round(target_w * 16 / 9) // 2) * 2
    if parent_h >= 1080:
        target_w, target_h = 1080, 1920
    settings = {"width": target_w, "height": target_h, "fps": 30, "codec": "h264", "music": "auto",
                "narration": owner.applied.get("render", {}).get("narration", True)}
    ...
    report = extract_vertical_cut_mp4(
        source, mp4, **span, target_width=target_w, target_height=target_h,
        fps=30, preset=owner.applied.get("render", {}).get("preset", "balanced"),
    )
```

In `backend/studio/agents/services/preview_render.py:89-101`:
```python
def _transcode_cloud_preview(cloud_video: Path, target_video: Path, settings: dict[str, Any]) -> None:
    from ...media.encode_profiles import (
        audio_encode_args,
        ffmpeg_filter_normalize,
        resolve_audio_profile,
        resolve_video_profile,
        video_encode_args,
    )

    v_prof = resolve_video_profile(
        width=int(settings["width"]), height=int(settings["height"]),
        fps=int(settings["fps"]), preset=str(settings.get("preset", "balanced")),
        crf=int(settings["crf"]) if "crf" in settings else None,
    )
    a_prof = resolve_audio_profile()
    proc = run_local(
        [
            "ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(cloud_video),
            "-vf", ffmpeg_filter_normalize(v_prof.width, v_prof.height, v_prof.fps, mode="fit"),
            *video_encode_args(v_prof),
            *audio_encode_args(a_prof),
            "-movflags", "+faststart", str(target_video),
        ],
        timeout=60,
    )
    if proc.returncode or not target_video.is_file():
        raise Error("PREVIEW_QA_FAILED", "Could not build scaled preview from cloud MP4.", 422)
```

In `backend/studio/media/scene_motion.py:63-75` (`_assemble`), keep lossless intermediate (`crf=0`) so `_finish_visual` does the single final lossy encode, and normalize SAR + colorimetry:
```python
def _assemble(parts, output, fps, progress, total):
    from .encode_profiles import MEDIA_COLOR_ARGS

    # Force MOV demuxing on each untrusted input. Never interpret provider concat scripts.
    args = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-n"]
    filters = []
    for i, part in enumerate(parts):
        args += ["-protocol_whitelist", "file", "-threads", "1", "-f", "mov", "-i", str(part)]
        filters.append(f"[{i}:v]setpts=PTS-STARTPTS,setsar=1,scale=in_range=auto:out_range=tv,format=yuv420p[v{i}]")
    chain = "".join(f"[v{i}]" for i in range(len(parts)))
    filters.append(f"{chain}concat=n={len(parts)}:v=1:a=0,setpts=N/({fps}*TB)[out]")
    args += ["-filter_complex", ";".join(filters), "-map", "[out]", "-r", str(fps), "-an",
             "-c:v", "libx264", "-threads", "2", "-crf", "0", "-preset", "ultrafast",
             *MEDIA_COLOR_ARGS, str(output)]
```

In `backend/studio/timeline.py:781-810`:
```python
            from .media.encode_profiles import audio_encode_args, loudnorm_filter, resolve_audio_profile, resolve_video_profile, video_encode_args
            a_prof = resolve_audio_profile(channels=2, bitrate_kbps=160, loudnorm_lufs=float(mix_cfg["loudnorm_lufs"]))
            nres = run_local(
                [
                    "ffmpeg", "-nostdin", "-v", "error", "-y",
                    "-i", str(raw_mix),
                    "-af", loudnorm_filter(a_prof),
                    "-t", f"{total_duration:.6f}",
                    "-ar", str(a_prof.sample_rate), "-ac", str(a_prof.channels),
                    str(final_audio),
                ],
                timeout=30,
            )
            ...
        mux_cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(visual_ready)]
        if final_audio is not None:
            mux_cmd.extend(["-i", str(final_audio), "-map", "0:v:0", "-map", "1:a:0", *audio_encode_args(a_prof, async_resample=True)])
        else:
            mux_cmd.extend(["-an"])
        if not overlay_items:
            mux_cmd.extend(["-c:v", "copy"])
        else:
            v_prof = resolve_video_profile(width=width, height=height, fps=fps, preset="balanced")
            mux_cmd.extend(video_encode_args(v_prof))
        mux_cmd.extend(["-t", f"{total_duration:.6f}", "-movflags", "+faststart", str(final_mp4)])
```
*(Update `tests/conftest.py:65-70` to pass `target_width=360, target_height=640, preset="fast"` so session fixture generation stays fast while production cuts default to full resolution.)*

- [ ] **Step 4: Run tests to verify they pass**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_campaign_cuts.py tests/test_hybrid_timeline.py tests/test_ai_editor.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/studio/cuts.py backend/studio/agents/services/preview_render.py backend/studio/media/scene_motion.py backend/studio/timeline.py tests/test_campaign_cuts.py tests/conftest.py
git commit -m "refactor(media): route cuts, preview, scene_motion, and timeline through encode_profiles"
```

---

### Task 3: Fix AAC Priming in `program_assembly.py` and Enforce Full Stream Parity in `join_scene_visuals()`

**Files:**
- Modify: `backend/studio/media/program_assembly.py:210-275, 340-388`
- Modify: `tests/test_long_program.py`

- [ ] **Step 1: Write failing parity and AAC-priming tests in `tests/test_long_program.py`**

```python
def test_join_scene_visuals_rejects_colorspace_mismatch(tmp_path):
    import subprocess
    from studio.media.program_assembly import join_scene_visuals, sha256_file
    from studio.program_plan import build_program_plan

    def clip(name, cs):
        p = tmp_path / name
        subprocess.run(
            ["ffmpeg", "-y", "-nostdin", "-v", "error", "-f", "lavfi",
             "-i", "color=c=black:s=320x180:r=24:d=1",
             "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
             "-colorspace", cs, "-color_primaries", cs, "-color_trc", cs, "-color_range", "tv",
             "-vf", "setsar=1", str(p)],
            check=True,
        )
        return {"path": str(p), "sha256": sha256_file(p)}

    plan = build_program_plan(
        program_id="parity-fail",
        raw_chapters=[
            {"chapter_id": "a", "ordinal": 1, "label": "A", "source_beats": ["b1"], "start_ms": 0, "end_ms": 1000, "transition_overlap_ms": 0},
            {"chapter_id": "b", "ordinal": 2, "label": "B", "source_beats": ["b2"], "start_ms": 1000, "end_ms": 2000, "transition_overlap_ms": 0},
        ],
        fps=24, width=320, height=180,
    )
    with pytest.raises(ValueError, match="parity|color_space|color_primaries"):
        join_scene_visuals(plan, {"a": clip("a.mp4", "bt709"), "b": clip("b.mp4", "smpte170m")}, tmp_path / "out")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_long_program.py::test_join_scene_visuals_rejects_colorspace_mismatch -v`
Expected: FAIL (`DID NOT RAISE <class 'ValueError'>`).

- [ ] **Step 3: Implement AAC single-pass re-encode on copy path and full parity gate**

In `backend/studio/media/program_assembly.py`:
- In `assemble_program()` (lines 207–270): replace hardcoded `ultrafast/CRF 30/96k` with `resolve_video_profile`/`resolve_audio_profile`, and **never** use `-c:a copy` on concatenated AAC clips (prevents ~2,112-sample priming clicks/drift):
```python
        from .encode_profiles import (
            audio_encode_args,
            ffmpeg_filter_normalize,
            probe_stream_parity,
            resolve_audio_profile,
            resolve_video_profile,
            video_encode_args,
        )

        v_prof = resolve_video_profile(width=plan.width, height=plan.height, fps=plan.fps, preset="balanced")
        a_prof = resolve_audio_profile(platform="youtube", surface="standard")
        chapter_paths = [Path(chapter_media[c.chapter_id]["path"]) for c in plan.chapters]
        parity_issues = probe_stream_parity(chapter_paths, width=plan.width, height=plan.height, fps=plan.fps)
        can_copy_video = all(c.transition_overlap_ms == 0 for c in plan.chapters) and not parity_issues

        copy_cmd = [
            "ffmpeg", "-y", "-nostdin", "-hide_banner", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", str(concat_list),
            "-c:v", "copy",
            *audio_encode_args(a_prof, async_resample=True),
            "-movflags", "+faststart", str(tmp_master),
        ]
        cmd = [
            "ffmpeg", "-y", "-nostdin", "-hide_banner", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", str(concat_list),
            "-vf", ffmpeg_filter_normalize(plan.width, plan.height, plan.fps, mode="fit"),
            *video_encode_args(v_prof),
            *audio_encode_args(a_prof, async_resample=True),
            "-movflags", "+faststart", str(tmp_master),
        ]
        proc = subprocess.run(copy_cmd if can_copy_video else cmd, capture_output=True, text=True, timeout=300)
```
- In `join_scene_visuals()` (lines 340–388): call `probe_stream_parity(sources, width=plan.width, height=plan.height, fps=plan.fps)` before `-c:v copy` and raise `ValueError` on any mismatch:
```python
    from .encode_profiles import probe_stream_parity

    staged_paths = [directory / f"part-{ch.ordinal}.mp4" for ch in plan.chapters]
    parity_issues = probe_stream_parity(staged_paths, width=plan.width, height=plan.height, fps=plan.fps)
    if parity_issues:
        raise ValueError(f"Scene stream parity mismatch: {'; '.join(parity_issues)}")
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_long_program.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/studio/media/program_assembly.py tests/test_long_program.py
git commit -m "fix(assembly): eliminate AAC priming copy bug and enforce full stream parity"
```

---

### Task 4: Single-Pass Multi-Input `composite_recordings()` & Fuse `_finish_visual()`

**Files:**
- Modify: `backend/studio/media/program_assembly.py:391-441`
- Modify: `backend/studio/media/sandbox_runner.py:481-545, 650-688`
- Create: `tests/test_composite_single_pass.py`

- [ ] **Step 1: Write failing single-pass test**

```python
# tests/test_composite_single_pass.py
import subprocess
from pathlib import Path
from types import SimpleNamespace

from studio.media import program_assembly as pa


def _clip(path: Path, color: str, duration: float) -> str:
    subprocess.run(
        [
            "ffmpeg", "-y", "-nostdin", "-v", "error",
            "-f", "lavfi", "-i", f"color=c={color}:s=320x180:r=24:d={duration}",
            "-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=48000:duration={duration}",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
            "-vf", "setsar=1", "-c:a", "aac", "-b:a", "128k", str(path),
        ],
        check=True,
    )
    return pa.sha256_file(path)


def test_composite_recordings_invokes_ffmpeg_once_for_multiple_spans(tmp_path: Path, monkeypatch):
    base = tmp_path / "base.mp4"
    rec1 = tmp_path / "rec1.mp4"
    rec2 = tmp_path / "rec2.mp4"
    _clip(base, "black", 4.0)
    sha1 = _clip(rec1, "red", 1.0)
    sha2 = _clip(rec2, "green", 1.0)

    spans = [
        (SimpleNamespace(id="s1", source_sha256=sha1, in_ms=0, out_ms=1000, transforms={"final_in_ms": 500}, event_tags=["a"]), rec1),
        (SimpleNamespace(id="s2", source_sha256=sha2, in_ms=0, out_ms=1000, transforms={"final_in_ms": 2000}, event_tags=["b"]), rec2),
    ]

    ffmpeg_calls = []
    real_run = subprocess.run

    def spy_run(cmd, *args, **kwargs):
        if cmd and cmd[0] == "ffmpeg":
            ffmpeg_calls.append(cmd)
        return real_run(cmd, *args, **kwargs)

    monkeypatch.setattr(pa.subprocess, "run", spy_run)
    out, pairs = pa.composite_recordings(base, spans)
    assert out.is_file()
    assert len(pairs) == 2
    assert len(ffmpeg_calls) == 1, f"Expected 1 FFmpeg encode pass, got {len(ffmpeg_calls)}"
    assert pa.count_decoded_video_frames(out) == 96
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_composite_single_pass.py -v`
Expected: FAIL (`AssertionError: Expected 1 FFmpeg encode pass, got 2`).

- [ ] **Step 3: Implement single-pass `composite_recordings()` and fuse into `_finish_visual()`**

Replace `composite_recordings()` in `backend/studio/media/program_assembly.py`:
```python
def composite_recordings(
    base: Path,
    records,
    *,
    output: Path | None = None,
    audio_path: Path | None = None,
    preset: str = "balanced",
    crf: int | None = None,
):
    """Composite all cleared recording spans over base in ONE FFmpeg encode pass."""
    from fractions import Fraction

    from ..contracts import Error
    from .encode_profiles import (
        audio_encode_args,
        resolve_audio_profile,
        resolve_video_profile,
        video_encode_args,
    )

    records = list(records)
    if not records:
        return base, []

    master = next(s for s in probe_media(base)["streams"] if s["codec_type"] == "video")
    fps = Fraction(master["avg_frame_rate"])
    fps_int = round(fps)
    master_dur_ms = float(master["duration"]) * 1000.0
    w, h = int(master["width"]), int(master["height"])

    inputs = ["-i", str(base)]
    filters: list[str] = []
    pairs: list[dict[str, Any]] = []
    cursor_ms = 0
    prev_label = "0:v:0"
    for idx, (span, recording) in enumerate(records, start=1):
        placement = span.transforms.get("final_in_ms", cursor_ms)
        if type(placement) is not int or placement < cursor_ms or set(span.transforms) - {"final_in_ms"}:
            raise Error("EVIDENCE_RANGE_INVALID", "Use ordered, non-overlapping full-frame recordings.", 422)
        if sha256_file(recording) != span.source_sha256 or not (0 <= span.in_ms < span.out_ms):
            raise Error("EVIDENCE_MISMATCH", "Invalid recording digest or range.", 409)
        rec_stream = next(s for s in probe_media(recording)["streams"] if s["codec_type"] == "video")
        end_ms = placement + span.out_ms - span.in_ms
        if span.out_ms > float(rec_stream["duration"]) * 1000.0 or end_ms > master_dur_ms:
            raise Error("EVIDENCE_MISMATCH", "Recording insertion exceeds video bounds.", 409)
        start_frame = round(placement * fps / 1000)
        end_frame = round(end_ms * fps / 1000)
        if start_frame >= end_frame:
            raise Error("EVIDENCE_RANGE_INVALID", "Empty frame range.", 422)
        inputs += ["-i", str(recording)]
        demo_label = f"demo{idx}"
        out_label = f"ov{idx}" if idx < len(records) else "out"
        filters.append(
            f"[{idx}:v:0]trim=start={span.in_ms / 1000}:end={span.out_ms / 1000},setpts=PTS-STARTPTS,"
            f"fps={fps},scale={w}:{h}:force_original_aspect_ratio=decrease:flags=lanczos,"
            f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,scale=in_range=auto:out_range=tv,format=yuv420p,"
            f"setpts=PTS+{start_frame}/({fps}*TB)[{demo_label}]"
        )
        filters.append(
            f"[{prev_label}][{demo_label}]overlay=enable='gte(n,{start_frame})*lt(n,{end_frame})'[{out_label}]"
        )
        prev_label = out_label
        cursor_ms = round(end_frame * 1000 / fps)
        pairs.append({
            "source_sha256": span.source_sha256,
            "source_in_ms": span.in_ms,
            "source_out_ms": span.out_ms,
            "final_in_ms": round(start_frame * 1000 / fps),
            "final_out_ms": cursor_ms,
            "transforms": {"crop": None, "zoom": 1, "overlay": "opaque_fit", "width": w, "height": h},
            "span_id": span.id,
            "events": span.event_tags,
        })

    destination = output or base.with_name(f"evidence-{uuid4()}.mp4")
    temp = destination.with_name(f".{destination.name}.{uuid4().hex}.tmp.mp4")
    v_prof = resolve_video_profile(width=w, height=h, fps=fps_int, preset=preset, crf=crf)
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-n", *inputs]
    if audio_path and audio_path.is_file():
        audio_idx = len(records) + 1
        cmd += ["-i", str(audio_path), "-map", "[out]", "-map", f"{audio_idx}:a:0",
                *audio_encode_args(resolve_audio_profile(), async_resample=True)]
    else:
        cmd += ["-map", "[out]", "-map", "0:a?", "-c:a", "copy"]
    cmd += ["-filter_complex", ";".join(filters), *video_encode_args(v_prof), "-movflags", "+faststart", str(temp)]
    try:
        subprocess.run(cmd, check=True, timeout=600)
        for span, recording in records:
            if sha256_file(recording) != span.source_sha256:
                raise ValueError("Recording mutated during composite.")
        if count_decoded_video_frames(temp) != count_decoded_video_frames(base):
            raise ValueError("Composited frame count differs from base.")
        os.link(temp, destination)
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        raise Error("EVIDENCE_MISMATCH", "Could not verify the recording insertion.", 409) from exc
    finally:
        temp.unlink(missing_ok=True)
    return destination, pairs
```
*(Keep `insert_recording()` only as a thin wrapper calling `composite_recordings(base, [...])` if any test imports it directly; verify with `rg`/Python scan first.)*

In `backend/studio/media/sandbox_runner.py`:
- Update `_finish_visual()` (lines 481–545) to accept `cleared_recordings=()` and delegate through `encode_profiles` (`MEDIA_COLOR_ARGS`, `video_encode_args`, `audio_encode_args`, `ffmpeg_filter_normalize`). When `cleared_recordings` is non-empty, call `composite_recordings(raw_video, cleared_recordings, output=out_video, audio_path=audio_path, preset=settings["preset"], crf=settings["crf"])` directly on the silent `raw_video` so **only 1 lossy H.264 encode** runs for `python_frame`, `manim`, and `remotion`.
- In `render_authored_project()` (lines 660–688): pass `cleared_recordings=cleared_recordings` into `_finish_visual()` / `_render_python_frame()`, and skip the post-hoc `composite_recordings(original, cleared_recordings)` call when `_finish_visual()` already performed the fused composite (keep it solely for `web_canvas` / `preserved_visuals` / `used_cloud_mp4` paths, tracking `already_composited: bool`).

- [ ] **Step 4: Run tests to verify pass**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_composite_single_pass.py tests/test_demo_evidence.py -v`
Expected: PASS (1 FFmpeg invocation for 2 spans, exact frame count 96).

- [ ] **Step 5: Commit**

```bash
git add backend/studio/media/program_assembly.py backend/studio/media/sandbox_runner.py tests/test_composite_single_pass.py
git commit -m "perf(media): single-pass composite_recordings and fuse final encode in sandbox_runner"
```

---

### Task 5: Upgrade `qa.py` to Measure & Optionally Enforce Colorimetry, SAR, and Audio Contract

**Files:**
- Modify: `backend/studio/media/qa.py:35-190`
- Test: `tests/test_encode_profiles.py`

- [ ] **Step 1: Add failing test to `tests/test_encode_profiles.py`**

```python
def test_validate_video_flags_non_bt709_under_strict_mode(tmp_path: Path):
    import subprocess
    from studio.media.qa import validate_video

    bad = tmp_path / "smpte.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-nostdin", "-v", "error",
            "-f", "lavfi", "-i", "color=c=navy:s=320x180:r=24:d=1.0",
            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100:duration=1.0",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-colorspace", "smpte170m", "-color_range", "pc",
            "-c:a", "aac", "-b:a", "128k", str(bad),
        ],
        check=True,
    )
    settings = {"width": 320, "height": 180, "fps": 24, "codec": "h264", "narration": False, "music": "original"}
    warn_qa = validate_video(bad, settings, 1.0, strict_color_audio=False)
    assert warn_qa["passed"] is True
    assert any("bt709" in w for w in warn_qa["warnings"])
    strict_qa = validate_video(bad, settings, 1.0, strict_color_audio=True)
    assert strict_qa["passed"] is False
    assert any("bt709" in e for e in strict_qa["errors"])
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_encode_profiles.py::test_validate_video_flags_non_bt709_under_strict_mode -v`
Expected: FAIL (`unexpected keyword argument 'strict_color_audio'`).

- [ ] **Step 3: Implement checks in `backend/studio/media/qa.py`**

Add parameter `strict_color_audio: bool = False` to `validate_video()`. After codec/duration validation (around line 115):
```python
        sink = errors if strict_color_audio else warnings
        if v.get("color_space") != "bt709" or v.get("color_range") not in (None, "tv"):
            sink.append(f"Video color tagging should be bt709/tv (got {v.get('color_space')}/{v.get('color_range')}).")
        sar = v.get("sample_aspect_ratio")
        if sar not in (None, "1:1", "0:1"):
            sink.append(f"Video sample_aspect_ratio should be 1:1 (got {sar}).")
        if a_streams and int(a_streams[0].get("sample_rate") or 0) != 48000:
            sink.append(f"Audio sample rate should be 48000 Hz (got {a_streams[0].get('sample_rate')}).")
```
And after `true_peak` is parsed (around line 183):
```python
        if true_peak is not None and true_peak > -1.0:
            warnings.append(f"Audio true peak {true_peak:.2f} dBTP exceeds -1.0 dBTP headroom target.")
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_encode_profiles.py -v`
Expected: 5 passed.

- [ ] **Step 5: Commit**

```bash
git add backend/studio/media/qa.py tests/test_encode_profiles.py
git commit -m "feat(qa): add colorimetry, SAR, sample rate, and true-peak checks to validate_video"
```

---

## Phase B — Unify Manim & Remotion, Eliminate Multi-Generation Loss, Gate Long Chapters

### Task 6: Retire Unguarded `runtime_adapters.py:render_manim()`

**Files:**
- Modify: `backend/studio/runtime_adapters.py:305-352`
- Modify: `tests/test_cp2_runtimes.py:72-88`

- [ ] **Step 1: Verify no production code references `render_manim`**

Run:
```powershell
@'
from pathlib import Path
for root in (Path("backend"), Path("quality"), Path("tests")):
    for p in root.rglob("*.py"):
        if "archive" in p.parts: continue
        t = p.read_text(encoding="utf-8", errors="ignore")
        if "render_manim" in t:
            print(p.as_posix())
'@ | .\.venv\Scripts\python.exe -
```
Expected: Only `backend/studio/runtime_adapters.py` and `tests/test_cp2_runtimes.py`.

- [ ] **Step 2: Update `tests/test_cp2_runtimes.py` to test `studio.media.motion.render_motion` instead of `ra.render_manim`**

Replace lines 75–88 with:
```python
@pytest.mark.skipif(not os.getenv("STUDIO_MANIM_IMAGE"), reason="Set STUDIO_MANIM_IMAGE to the pinned Manim image ID.")
def test_real_manim_render_offline(tmp_path):
    from studio.media import motion

    if not motion.isolated_runtime():
        pytest.skip("Manim execution requires gVisor runsc isolation.")
    project = tmp_path / "project"
    project.mkdir()
    (project / "scene.py").write_bytes(SCENE)
    lock = {"probe": {"image": os.environ["STUDIO_MANIM_IMAGE"]}}
    runtime = {"engine": "manim", "version": ra.ADAPTERS["manim"].version, "render_command": "avs-manim GlowCycle"}
    settings = {"width": 320, "height": 180, "fps": 12, "preset": "balanced"}
    out = tmp_path / "motion.mp4"
    receipt = motion.render_motion(project, out, lock, runtime, settings, 2.0, None)
    assert receipt["isolation"] == "runsc" and receipt["visual_sha256"]
    with pytest.raises(Error):
        motion.render_motion(project, tmp_path / "bad.mp4", lock,
                             runtime | {"render_command": "avs-manim glow; rm -rf /"}, settings, 2.0, None)


def test_runtime_adapters_no_longer_exposes_unguarded_render_manim():
    assert not hasattr(ra, "render_manim")
```

- [ ] **Step 3: Run test to verify failure**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_cp2_runtimes.py::test_runtime_adapters_no_longer_exposes_unguarded_render_manim -v`
Expected: FAIL (`assert not True`).

- [ ] **Step 4: Remove `render_manim()` from `backend/studio/runtime_adapters.py`**

Delete lines 305–347 and leave a concise comment:
```python
# All Manim and Remotion execution runs exclusively through studio.media.motion.render_motion
# under gVisor runsc + motion_guard (or STUDIO_MOTION_SOCKET). Never call bare docker run here.
```

- [ ] **Step 5: Run tests and commit**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_cp2_runtimes.py -v`
Expected: All non-Docker tests pass (Docker-gated tests skip cleanly when `STUDIO_MANIM_IMAGE` / `STUDIO_REMOTION_IMAGE` unset).
```bash
git add backend/studio/runtime_adapters.py tests/test_cp2_runtimes.py
git commit -m "security(manim): remove unguarded runtime_adapters.render_manim duplicate"
```

---

### Task 7: Add Bundle-Once Remotion Runner (`infra/remotion/render.mjs`) & Pin Direct Deps

**Files:**
- Create: `infra/remotion/render.mjs`
- Modify: `infra/remotion/package.json`
- Modify: `infra/remotion/Dockerfile`

- [ ] **Step 1: Verify `@remotion/bundler` and `@remotion/renderer` versions match `package-lock.json`**

Already verified in live lockfile: `@remotion/bundler@4.0.550`, `@remotion/renderer@4.0.550`, `remotion@4.0.550`, `@remotion/cli@4.0.550`.

- [ ] **Step 2: Create `infra/remotion/render.mjs`**

```javascript
// Bundle-once, render-many Remotion SSR entrypoint for AVS isolated container.
// Uses @remotion/bundler + @remotion/renderer already pinned at 4.0.550.
// Audio stays muted because AVS mixes narration, music, and SFX externally.
import fs from "node:fs";
import path from "node:path";
import { bundle } from "@remotion/bundler";
import { renderMedia, selectComposition } from "@remotion/renderer";

const [, , entryArg, compositionId, outputPath, propsPath] = process.argv;
if (!entryArg || !compositionId || !outputPath || !propsPath) {
  console.error("Usage: node /opt/remotion/render.mjs <entry> <compositionId> <outputPath> <propsPath>");
  process.exit(2);
}

const props = JSON.parse(fs.readFileSync(propsPath, "utf8"));
const concurrency = Math.max(1, Math.min(2, Number(props.concurrency ?? 1) || 1));
const crf = Number.isInteger(props.crf) ? Math.max(0, Math.min(32, props.crf)) : 12;
const browserExecutable = "/opt/remotion/chrome";

const bundleLocation = await bundle({
  entryPoint: path.resolve(entryArg),
  onProgress: () => {},
});

const composition = await selectComposition({
  serveUrl: bundleLocation,
  id: compositionId,
  inputProps: props,
  browserExecutable,
  chromiumOptions: { disableWebSecurity: false },
});

await renderMedia({
  composition: {
    ...composition,
    width: Number(props.width) || composition.width,
    height: Number(props.height) || composition.height,
    fps: Number(props.fps) || composition.fps,
    durationInFrames: Number(props.frames) || composition.durationInFrames,
  },
  serveUrl: bundleLocation,
  codec: "h264",
  pixelFormat: "yuv420p",
  crf,
  muted: true,
  concurrency,
  outputLocation: path.resolve(outputPath),
  browserExecutable,
  inputProps: props,
  logLevel: "error",
  ffmpegOverride: ({ args }) => [
    ...args.slice(0, -1),
    "-colorspace", "bt709",
    "-color_primaries", "bt709",
    "-color_trc", "bt709",
    "-color_range", "tv",
    args[args.length - 1],
  ],
});
```

- [ ] **Step 3: Update `infra/remotion/package.json` and `infra/remotion/Dockerfile`**

`infra/remotion/package.json`:
```json
{
  "name": "avs-offline-remotion",
  "private": true,
  "version": "1.0.0",
  "dependencies": {
    "@remotion/bundler": "4.0.550",
    "@remotion/cli": "4.0.550",
    "@remotion/renderer": "4.0.550",
    "react": "19.2.4",
    "react-dom": "19.2.4",
    "remotion": "4.0.550"
  }
}
```
`infra/remotion/Dockerfile` (copy `render.mjs` alongside `index.jsx`):
```dockerfile
FROM avs-development:cp2
USER root
WORKDIR /opt/remotion
COPY package.json package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund && npm cache clean --force && ln -s "$(find /ms-playwright/chromium_headless_shell-* -type f -name 'chrome-headless-shell' -print -quit)" /opt/remotion/chrome && test -x /opt/remotion/chrome
COPY index.jsx render.mjs ./
ENV REMOTION_DISABLE_TELEMETRY=1
USER 65534:65534
```
*(Note: Wait to rebuild the Docker image until on the Linux `runsc` host; confirm `package-lock.json` integrity with `npm ls --all` inside the build. Record new image `sha256:` digest before setting `STUDIO_REMOTION_IMAGE`.)*

- [ ] **Step 4: Syntax-check `render.mjs`**

Run: `node --check infra/remotion/render.mjs`
Expected: Exit code 0, no output.

- [ ] **Step 5: Commit**

```bash
git add infra/remotion/render.mjs infra/remotion/package.json infra/remotion/Dockerfile
git commit -m "feat(remotion): add bundle-once render.mjs SSR runner with BT.709 and bounded concurrency"
```

---

### Task 8: Wire `motion.py` & `motion_service.py` to `render.mjs`, Preset-Mapped Manim Quality, and Near-Lossless Intermediates

**Files:**
- Modify: `backend/studio/media/motion.py:33-49, 84-125`
- Modify: `backend/studio/media/motion_service.py:14-27, 45-55`
- Modify: `tests/test_cp2_runtimes.py`

- [ ] **Step 1: Write failing unit tests in `tests/test_cp2_runtimes.py`**

```python
def test_motion_service_validates_preset_and_concurrency():
    from studio.media.motion_service import validate_request

    profiles = {"manim": "sha256:" + "a" * 64, "remotion": "sha256:" + "b" * 64}
    base = dict(profile="remotion", image=profiles["remotion"], outputs=["motion.mp4"], identity="Main",
                width=1280, height=720, fps=30, duration=6)
    validate_request(base | {"preset": "studio", "concurrency": 2}, profiles)
    validate_request(base | {"preset": "fast", "concurrency": 1}, profiles)
    for bad in ({"preset": "ultra"}, {"concurrency": 8}, {"concurrency": True}, {"concurrency": 0}):
        with pytest.raises(ValueError):
            validate_request(base | bad, profiles)
```

- [ ] **Step 2: Run test to verify failure**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_cp2_runtimes.py::test_motion_service_validates_preset_and_concurrency -v`
Expected: FAIL (`DID NOT RAISE <class 'ValueError'>`).

- [ ] **Step 3: Update `motion.py` and `motion_service.py`**

In `backend/studio/media/motion.py`:
- Replace `_SCRIPT` lines 33–48 to:
  1. Map Manim quality flag from `$6` (`fast`→`l`, `balanced`→`m`, `studio`→`h`), enforce `--renderer cairo`, and keep single final scene check.
  2. Invoke `node /opt/remotion/render.mjs src/index.tsx "$2" /tmp/result.mp4 /tmp/project/avs-render.json` (eliminating per-scene CLI Webpack re-bundling and hard-coded `--concurrency=1`).
```python
_SCRIPT = """
set -eu
export HOME=/tmp
mkdir /tmp/project
cd /tmp/project
tar -xf - --no-same-owner --no-same-permissions
if [ "$1" = manim ]; then
  manim render --renderer cairo -q "$6" --format mp4 --disable_caching --media_dir /tmp/media \
    -r "$3,$4" --fps "$5" -o /tmp/result.mp4 scene.py "$2" >/tmp/log 2>&1
else
  ln -s /opt/remotion/node_modules node_modules
  node /opt/remotion/render.mjs src/index.tsx "$2" /tmp/result.mp4 /tmp/project/avs-render.json >/tmp/log 2>&1
fi
test -f /tmp/result.mp4
cat /tmp/result.mp4
"""
```
- In `render_motion()` and `_local_render()`:
  - Compute `preset = settings.get("preset", "balanced")` (validated in `{"fast", "balanced", "studio"}`).
  - Compute `manim_q = {"fast": "l", "balanced": "m", "studio": "h"}[preset]`.
  - Cap `concurrency = max(1, min(2, int(settings.get("concurrency", 2))))` (bounded for `--cpus=2 --memory=2048m`).
  - Pass `crf=0` (or `10` if tmpfs space pressure is measured during Linux `runsc` benchmarks) in `avs-render.json` so `_finish_visual()` performs the single final delivery H.264 encode (avoiding lossy→lossy double generation).
  - Pass `preset` and `concurrency` to `execute(...)` when `STUDIO_MOTION_SOCKET` is set, and pass `manim_q` as `$6` in `_local_render()`.

In `backend/studio/media/motion_service.py`:
- In `validate_request()`:
```python
    preset = header.get("preset", "balanced")
    concurrency = header.get("concurrency", 1)
    if preset not in {"fast", "balanced", "studio"}:
        raise ValueError("Invalid preset")
    if type(concurrency) is not int or not 1 <= concurrency <= 2:
        raise ValueError("Invalid concurrency")
```
- Pass `preset` and `concurrency` into `props` inside `MotionHandler.execute_profile()`.

*(Document explicitly: Remotion `<Audio>` and `combineChunks()` remain intentionally bypassed in this architecture because AVS mixes narration stems, music, SFX, and loudness normalization outside the sandbox in `sandbox_runner.py:_mix_audio_timeline()`. Record the Remotion license decision in `project/PRE_LIVE_ENGINEERING_SIGNOFF.md`: ≤3 employees free tier vs 4+ employees Automators \$0.01/render, \$100/mo min.)*

- [ ] **Step 4: Run tests to verify pass**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_cp2_runtimes.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/studio/media/motion.py backend/studio/media/motion_service.py tests/test_cp2_runtimes.py
git commit -m "feat(motion): wire bundle-once Remotion SSR, preset-mapped Manim quality, and bounded concurrency"
```

---

### Task 9: Gate-Protected Per-Chapter Manim/Remotion Eligibility for Long Programs

**Files:**
- Modify: `backend/studio/agents/graphs/cp2_nodes.py:105-115`
- Modify: `tests/test_long_program.py`

- [ ] **Step 1: Write failing test in `tests/test_long_program.py`**

Verify that by default (`STUDIO_LONG_MOTION_CHAPTERS` unset) `long` still restricts to `web_canvas`, and only when `STUDIO_LONG_MOTION_CHAPTERS=1` AND `isolated_runtime() == "runsc"` AND all chapters are `<= 180s` does it allow `manim`/`remotion`.

```python
def test_long_motion_chapter_eligibility_helper(monkeypatch):
    from studio.agents.graphs.cp2_nodes import long_motion_chapters_allowed

    monkeypatch.delenv("STUDIO_LONG_MOTION_CHAPTERS", raising=False)
    assert long_motion_chapters_allowed([60, 120, 90], isolation="runsc") is False
    monkeypatch.setenv("STUDIO_LONG_MOTION_CHAPTERS", "1")
    assert long_motion_chapters_allowed([60, 120, 90], isolation=None) is False
    assert long_motion_chapters_allowed([60, 181, 90], isolation="runsc") is False
    assert long_motion_chapters_allowed([60, 120, 90], isolation="runsc") is True
```

- [ ] **Step 2: Run test to verify failure**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_long_program.py::test_long_motion_chapter_eligibility_helper -v`
Expected: FAIL (`ImportError: cannot import name 'long_motion_chapters_allowed'`).

- [ ] **Step 3: Implement helper and call site in `backend/studio/agents/graphs/cp2_nodes.py`**

```python
def long_motion_chapters_allowed(chapter_durations_s: list[float], *, isolation: str | None) -> bool:
    import os

    return (
        os.getenv("STUDIO_LONG_MOTION_CHAPTERS") == "1"
        and isolation == "runsc"
        and bool(chapter_durations_s)
        and all(0 < float(d) <= 180.0 for d in chapter_durations_s)
    )
```
In `technical_consult()` (lines 107–109):
```python
    if (job.config.get("production_profile") or {}).get("kind") == "long":
        chapters = (job.applied.get("program_plan") or {}).get("chapters") or []
        chapter_secs = [c["duration_frames"] / max(1, (job.applied.get("program_plan") or {}).get("fps", 30)) for c in chapters]
        from ...media.motion import isolated_runtime
        if not long_motion_chapters_allowed(chapter_secs, isolation=isolated_runtime()):
            supported.intersection_update({"web_canvas"})
```
*(Keep `STUDIO_LONG_MOTION_CHAPTERS` unset until real Linux `runsc` benchmarks confirm 6-chapter 390s render latency, tmpfs headroom, and SSIM parity vs `web_canvas`.)*

- [ ] **Step 4: Run tests to verify pass**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_long_program.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/studio/agents/graphs/cp2_nodes.py tests/test_long_program.py
git commit -m "feat(cp2): gate per-chapter Manim/Remotion eligibility behind STUDIO_LONG_MOTION_CHAPTERS and runsc"
```

---

## Phase C — Retire Test-Only Shadow Helpers & Dead Frontend Pages

### Task 10: Relocate `DistributionLedger` and `LeaseCoordinator` Out of Production Modules

**Files:**
- Create: `tests/helpers/__init__.py`
- Create: `tests/helpers/campaign_shadows.py`
- Modify: `backend/studio/distribution.py` (remove `AccountReceipt` & `DistributionLedger` lines 16–200+)
- Modify: `backend/studio/program_plan.py` (remove `LeaseCoordinator` lines 301–328)
- Modify: `tests/test_campaign_distribution.py`, `tests/test_campaign_offline_journey.py`, `tests/test_program_recovery.py`

- [ ] **Step 1: Verify zero production callers**

Run Python scan across `backend/studio/`:
```powershell
@'
from pathlib import Path
for p in Path("backend/studio").rglob("*.py"):
    if p.name in {"distribution.py", "program_plan.py"}: continue
    t = p.read_text(encoding="utf-8", errors="ignore")
    for sym in ("DistributionLedger", "LeaseCoordinator", "AccountReceipt"):
        if sym in t: print(p.as_posix(), sym)
'@ | .\.venv\Scripts\python.exe -
```
Expected: Empty output (0 production callers).

- [ ] **Step 2: Move classes into `tests/helpers/campaign_shadows.py`, remove from `distribution.py` and `program_plan.py`, update imports in the 3 test files**

- Create empty `tests/helpers/__init__.py`.
- Copy `AccountReceipt`, `DistributionLedger` (from `backend/studio/distribution.py`) and `LeaseCoordinator` (from `backend/studio/program_plan.py`) verbatim into `tests/helpers/campaign_shadows.py` with module docstring: `"""In-memory reference state machines kept strictly for isolated unit tests (not used in production)."""`.
- Delete those class definitions from `backend/studio/distribution.py` and `backend/studio/program_plan.py`.
- Update imports:
  - `tests/test_campaign_distribution.py`: `from helpers.campaign_shadows import DistributionLedger`
  - `tests/test_campaign_offline_journey.py`: `from helpers.campaign_shadows import DistributionLedger`
  - `tests/test_program_recovery.py`: `from helpers.campaign_shadows import LeaseCoordinator`
- Keep `backend/studio/media/program_assembly.py:assemble_program()` for now if `tests/campaign_fixture.py` uses it as the real chapter-to-master verification helper, **and** add a module comment noting production Graph `3.0.0` calls `join_scene_visuals()` (`video_coder.py:1175`), while `assemble_program()` tests audio+video chapter concatenation.

- [ ] **Step 3: Run affected tests**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_campaign_distribution.py tests/test_campaign_offline_journey.py tests/test_program_recovery.py -v`
Expected: PASS.

- [ ] **Step 4: Commit**

```bash
git add tests/helpers backend/studio/distribution.py backend/studio/program_plan.py tests/test_campaign_distribution.py tests/test_campaign_offline_journey.py tests/test_program_recovery.py
git commit -m "refactor(campaigns): move test-only DistributionLedger and LeaseCoordinator out of prod modules"
```

---

### Task 11: Delete 7 Dead Legacy React Files & Document Preserved Backend Tools

**Files:**
- Delete: `web/src/overview.tsx`, `web/src/production.tsx`, `web/src/projects.tsx`, `web/src/review.tsx`, `web/src/usage.tsx`, `web/src/operations.tsx`, `web/src/skills.tsx`
- Modify: `backend/studio/benchmark.py` (1-line docstring note only), `backend/studio/skills_exec.py` (1-line docstring note only)

- [ ] **Step 1: Re-verify zero live importers across `web/`**

Run:
```powershell
@'
from pathlib import Path
import re
dead = {"overview", "production", "projects", "review", "usage", "operations", "skills"}
for p in Path("web/src").rglob("*"):
    if not p.is_file() or p.suffix not in {".ts", ".tsx"} or p.stem in dead: continue
    t = p.read_text(encoding="utf-8", errors="ignore")
    for name in sorted(dead):
        if re.search(rf"""['"](?:\./|\.\./)+{name}(?:\.tsx?)?['"]""", t):
            print(p.as_posix(), "imports", name)
'@ | .\.venv\Scripts\python.exe -
```
Expected: Empty output.

- [ ] **Step 2: Delete the 7 dead files**

```powershell
git rm web/src/overview.tsx web/src/production.tsx web/src/projects.tsx web/src/review.tsx web/src/usage.tsx web/src/operations.tsx web/src/skills.tsx
```

- [ ] **Step 3: Document why `benchmark.py` and `skills_exec.py` are kept**

Prepend a 1-line note in the module docstring of `backend/studio/benchmark.py` ("Used by benchmark pytest suites; not imported by runtime API.") and `backend/studio/skills_exec.py` ("Used by `quality/prove_general_skill.py` and `tests/test_cp2_guest_skills.py`.").

- [ ] **Step 4: Verify frontend build, unit tests, and backend suites**

Run:
```powershell
npm --prefix web run build
npm --prefix web run test:unit
.\.venv\Scripts\python.exe -m pytest tests/test_phase_c_d_benchmarks.py tests/test_cp2_guest_skills.py -v
```
Expected: Web build succeeds cleanly, Vitest passes, both pytest files pass.

- [ ] **Step 5: Commit**

```bash
git add -u web/src backend/studio/benchmark.py backend/studio/skills_exec.py
git commit -m "chore(cleanup): delete 7 unreferenced legacy web pages and annotate benchmark/skills_exec"
```

---

## Phase D — Close Legacy `worker.py` Split, Fix Migration Downgrade & Pin Guards

### Task 12: Fail-Closed Guard Against Legacy `worker.py` for Campaign / Profile / Evidence Jobs

**Files:**
- Modify: `backend/studio/workflow.py:290-305`
- Modify: `backend/studio/worker.py:272-298`
- Create: `tests/test_legacy_routing_guard.py`

- [ ] **Step 1: Write failing test**

```python
# tests/test_legacy_routing_guard.py
import pytest

from studio.contracts import Error
from studio.workflow import assert_graph_engine_for_campaign_job


def test_rejects_legacy_engine_for_profiled_or_linked_jobs():
    assert_graph_engine_for_campaign_job(
        workflow_engine="langgraph_v1", has_profile=True, has_idea_link=True, has_evidence=True
    )
    assert_graph_engine_for_campaign_job(
        workflow_engine="legacy", has_profile=False, has_idea_link=False, has_evidence=False
    )
    for kw in (
        dict(has_profile=True, has_idea_link=False, has_evidence=False),
        dict(has_profile=False, has_idea_link=True, has_evidence=False),
        dict(has_profile=False, has_idea_link=False, has_evidence=True),
    ):
        with pytest.raises(Error) as exc:
            assert_graph_engine_for_campaign_job(workflow_engine="legacy", **kw)
        assert exc.value.code == "LEGACY_ENGINE_FORBIDDEN"
```

- [ ] **Step 2: Run test to verify failure**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_legacy_routing_guard.py -v`
Expected: FAIL (`ImportError: cannot import name 'assert_graph_engine_for_campaign_job'`).

- [ ] **Step 3: Implement shared helper and call from both `workflow.py` and `worker.py`**

In `backend/studio/workflow.py`:
```python
def assert_graph_engine_for_campaign_job(
    *, workflow_engine: str, has_profile: bool, has_idea_link: bool, has_evidence: bool
) -> None:
    if workflow_engine != "langgraph_v1" and (has_profile or has_idea_link or has_evidence):
        raise Error(
            "LEGACY_ENGINE_FORBIDDEN",
            "Campaign, profiled, and evidence-linked jobs require LangGraph (graph 3.0.0) and cannot run on legacy worker handlers.",
            409,
        )
```
Call `assert_graph_engine_for_campaign_job(...)` in:
1. `workflow.py` right after `execution_cfg` is computed (around line 312), AND force `default_engine = "langgraph_v1"` (skipping rollout canary downgrade) when `request.production_profile is not None`.
2. `worker.py:276` inside the dispatch path before entering legacy `handler = {...}[known_status]`, checking `bool((job.config or {}).get("production_profile"))`, `JobIdeaLink` row existence, and `bool((job.applied or {}).get("recording_plan"))`.

- [ ] **Step 4: Run tests to verify pass**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_legacy_routing_guard.py tests/test_production_profiles.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/studio/workflow.py backend/studio/worker.py tests/test_legacy_routing_guard.py
git commit -m "security(workflow): fail-closed reject legacy worker routing for campaign/profile/evidence jobs"
```

---

### Task 13: Fix `0027_campaign_commands.py` Downgrade & Document Pinned-Revision Semantics

**Files:**
- Modify: `migrations/versions/0027_campaign_commands.py:22-24`
- Review & test (do **not** weaken without explicit decision): `backend/studio/release_reservations.py:470`, `backend/studio/demo_evidence.py:205`

- [ ] **Step 1: Add explicit `op.drop_index` in `0027_campaign_commands.py`**

```python
def downgrade():
    op.drop_index("ix_campaign_commands_workspace_id", table_name="campaign_commands")
    op.drop_table("campaign_commands")
```

- [ ] **Step 2: Verify pinned-revision behavior with an explicit regression test**

**Decision rule (do not weaken silently):** Both `release_reservations.py:470` and `demo_evidence.py:205` enforce `idea.current_revision_id == link.idea_revision_id`. That prevents stale approvals from publishing after an idea's claims/evidence/script change, **but** means even a harmless typo edit blocks in-flight pinned jobs. Keep the strict check by default until the product owner chooses between:
- **(A) Keep strict pin (current, safer):** any idea edit requires creating a new job/re-pin before release.
- **(B) Immutable revision release:** split editorial copy edits from claim/evidence edits so non-material copy edits do not invalidate `recording_plan` or release pin.

Add a test in `tests/test_release_reservations.py` asserting current behavior (`CAMPAIGN_RELEASE_INVALID` 403 when `idea.current_revision_id` diverges from `link.idea_revision_id`) so any future change is deliberate.

- [ ] **Step 3: Run migrations test (SQLite + disposable PG18 if available)**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_migrations.py tests/test_release_reservations.py -v`
Expected: `test_release_reservations.py` PASS; `test_migrations.py` SQLite PASS (PG runs when `STUDIO_TEST_POSTGRES_URL` is configured).

- [ ] **Step 4: Commit**

```bash
git add migrations/versions/0027_campaign_commands.py tests/test_release_reservations.py
git commit -m "fix(migrations): drop ix_campaign_commands_workspace_id explicitly in 0027 downgrade"
```

---

### Task 14: Add Direct Unit Tests for `check_variant_recording` & `record_verified_campaign_publication`

**Files:**
- Create: `tests/test_guard_units.py`

- [ ] **Step 1: Write direct isolated unit tests covering both live guards**

```python
# tests/test_guard_units.py
from types import SimpleNamespace

import pytest

from studio import campaign_outcomes, demo_evidence
from studio.contracts import Error


class _FakeSession:
    def __init__(self, objects: dict, scalars: dict | None = None):
        self._objects = objects
        self._scalars = scalars or {}

    def get(self, model, key):
        return self._objects.get((model, key))

    def scalar(self, stmt):
        sql = str(stmt)
        for table_name, value in self._scalars.items():
            if table_name in sql:
                return value
        return None


def test_check_variant_recording_passes_without_recording_plan():
    from studio.db import Job

    job = SimpleNamespace(id="j1", applied={})
    variant = SimpleNamespace(job_id="j1", source_version_id="v1", media_sha256="abc")
    demo_evidence.check_variant_recording(_FakeSession({(Job, "j1"): job}), None, variant)


def test_check_variant_recording_rejects_mismatched_version_sha():
    from studio.db import Job, Version

    job = SimpleNamespace(id="j1", applied={"recording_plan": [{"span_id": "s1"}]})
    version = SimpleNamespace(id="v1", job_id="j1", sha256="expected-sha", provenance={})
    variant = SimpleNamespace(job_id="j1", source_version_id="v1", media_sha256="tampered-sha")
    session = _FakeSession({(Job, "j1"): job, (Version, "v1"): version})
    with pytest.raises(Error) as exc:
        demo_evidence.check_variant_recording(session, None, variant)
    assert exc.value.code == "EVIDENCE_MISMATCH"
    assert exc.value.status == 409


def test_record_verified_campaign_publication_ignores_unverified_or_non_public(monkeypatch):
    from studio.db import Campaign, CampaignIdea, Review

    called = []
    monkeypatch.setattr(campaign_outcomes, "record_creative_release", lambda *a, **kw: called.append(kw))
    monkeypatch.setattr("studio.db.lock_row", lambda *a, **kw: None)

    draft = SimpleNamespace(status="uploading", remote_post_id="vid-1", job_id="j1", workspace_id="w1", review_id="r1", version_id="v1")
    campaign_outcomes.record_verified_campaign_publication(_FakeSession({}), draft, "youtube")
    assert called == []

    no_id = SimpleNamespace(status="published", remote_post_id=None, job_id="j1", workspace_id="w1", review_id="r1", version_id="v1")
    campaign_outcomes.record_verified_campaign_publication(_FakeSession({}), no_id, "instagram")
    assert called == []

    link = SimpleNamespace(campaign_id="c1", idea_id="i1", workspace_id="w1")
    private_review = SimpleNamespace(release={"privacy": "private"})
    pub_yt = SimpleNamespace(status="published", remote_post_id="yt-123", job_id="j1", workspace_id="w1", review_id="r1", version_id="v1")
    yt_session = _FakeSession(
        {(Review, "r1"): private_review, (Campaign, "c1"): object(), (CampaignIdea, "i1"): SimpleNamespace(bank_id="L1", pillar=1)},
        scalars={"job_idea_links": link, "cut_sources": None},
    )
    campaign_outcomes.record_verified_campaign_publication(yt_session, pub_yt, "youtube")
    assert called == []

    public_review = SimpleNamespace(release={"privacy": "public"})
    yt_pub_session = _FakeSession(
        {(Review, "r1"): public_review, (Campaign, "c1"): object(), (CampaignIdea, "i1"): SimpleNamespace(bank_id="L1", pillar=1)},
        scalars={"job_idea_links": link, "cut_sources": None},
    )
    campaign_outcomes.record_verified_campaign_publication(yt_pub_session, pub_yt, "youtube")
    assert len(called) == 1
    assert called[0]["platform_receipt"] == {"platform": "youtube", "id": "yt-123"}
    assert called[0]["is_cut"] is False
```

- [ ] **Step 2: Run test suite**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_guard_units.py -v`
Expected: PASS.

- [ ] **Step 3: Commit**

```bash
git add tests/test_guard_units.py
git commit -m "test(campaigns): add direct unit tests for check_variant_recording and record_verified_campaign_publication"
```

---

## Phase E — Unified Audio Loudness/Channel & Delivery Reuse Verification

### Task 15: Align `audio.py` Loudness Target & `sandbox_runner.py` Channel Config

**Files:**
- Modify: `backend/studio/media/audio.py:305-320`
- Modify: `backend/studio/media/sandbox_runner.py:140-155, 275-295`
- Modify: `backend/studio/delivery.py:255-290`
- Test: `tests/test_encode_profiles.py`

- [ ] **Step 1: Replace magic numbers in `audio.py:310` (`loudnorm=I=-17:TP=-2:LRA=8`) with explicit pre-mix headroom**

In `backend/studio/media/audio.py` around line 310, speech narration is normalized before mixing with music/SFX (`-17 LUFS / -2 dBTP` leaves 1 LU / 0.5 dBTP headroom below the final `-16 LUFS / -1.5 dBTP` track target):
```python
from .encode_profiles import TARGET_LRA, TARGET_LUFS, TARGET_TRUE_PEAK_DBTP

# Pre-mix speech headroom: 1.0 LU below final mix LUFS and 0.5 dBTP below final true peak.
SPEECH_HEADROOM_FILTER = f"loudnorm=I={TARGET_LUFS - 1.0}:TP={TARGET_TRUE_PEAK_DBTP - 0.5}:LRA={TARGET_LRA}"
# Use inside run_local ffmpeg args:
f"atempo={tempo:.5f},{SPEECH_HEADROOM_FILTER}",
```
And in `backend/studio/media/sandbox_runner.py` (lines 148 and 282), replace literal `"loudnorm=I=-16:TP=-1.5:LRA=8"` with `loudnorm_filter()` imported from `.encode_profiles`.

- [ ] **Step 2: Verify `delivery.py:284-290` `reuse_encode` contract**

Before reusing a master encode across multiple targets, assert `platform_profiles.py` constraints accept the master's measured audio channels (`1` or `2`), sample rate (`48000`), and bitrate (`<= 25 Mbps` video, `aac` audio). Add a unit test in `tests/test_encode_profiles.py` verifying `youtube_standard` (2ch 192k) and `instagram_reels` (1ch recommended, `[1, 2]` accepted) reuse safely only when all accepted constraints pass, and never silently reuse a non-BT.709 or non-48kHz master on strict targets.

- [ ] **Step 3: Run tests**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_encode_profiles.py tests/test_platform_profiles.py -v`
Expected: PASS.

- [ ] **Step 4: Commit**

```bash
git add backend/studio/media/audio.py backend/studio/media/sandbox_runner.py backend/studio/delivery.py tests/test_encode_profiles.py
git commit -m "feat(audio): unify loudness constants and verify delivery reuse constraints"
```

---

## Phase F — Single Frozen-SHA Full Verification & Honest Signoff

### Task 16: Execute End-to-End Verification Suite on One Frozen Commit

**Files:**
- Modify: `project/PROJECT_STATE.yaml`, `project/CURRENT_WORK.md`, `project/CURRENT_HANDOFF.md`, `project/VERIFICATION.md`, `project/PRE_LIVE_ENGINEERING_SIGNOFF.md`

- [ ] **Step 1: Static checks**

Run:
```powershell
$env:STUDIO_NO_SPEND = "1"
Remove-Item Env:STUDIO_ENABLE_LONG_PROGRAMS -ErrorAction SilentlyContinue
.\.venv\Scripts\ruff.exe check backend tests
git diff --check
npm --prefix web run build
npm --prefix web run test:unit
```
Expected: 0 ruff errors, 0 whitespace errors, clean Vite build, all Vitest unit tests pass.

- [ ] **Step 2: Full isolated Python suite**

Run:
```powershell
.\.venv\Scripts\python.exe -m pytest -q
```
Expected: 0 failures; record exact passed/skipped counts and duration. Explicitly list every skipped test and reason (e.g. Docker/PG/MinIO).

- [ ] **Step 3: Disposable PostgreSQL 18 migration + downgrade/upgrade + concurrency lock check**

Launch disposable PG18 locally (on Windows use `postgres.exe` directly on port `15433` via `Start-Process -WindowStyle Hidden` to avoid `pg_ctl` pipe hangs, then stop cleanly):
```powershell
$env:STUDIO_TEST_POSTGRES_URL = "postgresql+psycopg://postgres:postgres@127.0.0.1:15433/avs_test"
.\.venv\Scripts\python.exe -m pytest tests/test_migrations.py -v
```
Expected: 2/2 passed (including clean `0027` downgrade dropping `ix_campaign_commands_workspace_id` and re-upgrade to head with zero autogenerate diffs).

- [ ] **Step 4: Linux `runsc` Manim + Remotion + MinIO checks (when environment available)**

On the Linux `runsc` host (never fake on Windows):
1. Rebuild Remotion image with `render.mjs`, record new immutable `sha256:` ID, set `STUDIO_REMOTION_IMAGE` and `STUDIO_REMOTION_LICENSE_DETERMINATION`.
2. Run `pytest tests/test_cp2_runtimes.py -v` with both `STUDIO_MANIM_IMAGE` and `STUDIO_REMOTION_IMAGE` set.
3. Benchmark a 6-chapter 390s render comparing `web_canvas` vs `STUDIO_LONG_MOTION_CHAPTERS=1` (`render.mjs`): measure wall time, peak container RAM, tmpfs usage, decoded frame count, and SSIM/PSNR before considering flipping any default.
4. Run MinIO multipart/restart check (`test_cp2_assets`) when the local MinIO image is available.

- [ ] **Step 5: Browser boundary + unmocked loopback E2E**

Run Playwright campaign specs and Codex's loopback/browser checks:
```powershell
npx --prefix web playwright test web/tests/campaign-bank.spec.ts web/tests/campaign-media.spec.ts
```
Expected: PASS (no console errors, no missing routes after deleting the 7 dead legacy pages).

- [ ] **Step 6: Investigate the earlier 600s lease timeout (`project/evidence/p8_1223_local.md`)**

Run the two 390s worker cases twice under load and record elapsed seconds + SQLite busy/lock waits. Only mark resolved once root cause is captured or confirmed non-reproducible with concrete logs.

- [ ] **Step 7: Update active checkpoint docs & commit**

Update `project/PROJECT_STATE.yaml`, `project/CURRENT_WORK.md`, `project/CURRENT_HANDOFF.md`, `project/VERIFICATION.md`, and `project/PRE_LIVE_ENGINEERING_SIGNOFF.md` with exact frozen commit SHA, counts, skips, and open blockers (keep `STUDIO_NO_SPEND=1` and do **not** declare live-launch authorized).

```bash
git add project/PROJECT_STATE.yaml project/CURRENT_WORK.md project/CURRENT_HANDOFF.md project/VERIFICATION.md project/PRE_LIVE_ENGINEERING_SIGNOFF.md
git commit -m "docs(verification): record post-consolidation frozen-SHA evidence"
```

---

## Open Decisions Requiring User Input Before Live / Certain Phases

1. **Remotion licensing tier:** Free only for individuals, non-profits, evaluators, or for-profit orgs with **≤3 total employees**. At 4+ employees, Company License is required (Automators \$0.01/render, \$100/mo minimum). If >3 employees and unwilling to pay, revisit Apache-2.0 HyperFrames in a **separate** RFC.
2. **Pinned-revision edit rule (Task 13):** Keep strict `idea.current_revision_id == link.idea_revision_id` (safer, current behavior) vs allow non-material copy edits without breaking pinned release reservations.
3. **Enabling `STUDIO_LONG_MOTION_CHAPTERS=1`:** Keep off until Linux `runsc` benchmarks pass on real 390s 6-chapter renders.
4. **MinIO local verification:** Supply/pull MinIO container image on the test host to close the last unverified storage skip.

---

## Self-Review Checklist

- **Spec coverage:**
  - Unified FFmpeg/color/audio/SAR/GOP contract → Tasks 1, 2, 3, 5, 15.
  - AAC priming fix + strict stream parity → Task 3.
  - Single-pass `composite_recordings()` + fused `_finish_visual()` → Task 4.
  - Remove unguarded `render_manim()` → Task 6.
  - Remotion bundle-once SSR + bounded concurrency + preset-mapped Manim quality → Tasks 7, 8.
  - Per-chapter long-form Manim/Remotion gate → Task 9.
  - Test-only shadow helpers (`DistributionLedger`, `LeaseCoordinator`) moved out of prod → Task 10.
  - 7 dead `web/src/*.tsx` pages deleted; `benchmark.py` & `skills_exec.py` explicitly preserved → Task 11.
  - Legacy `worker.py` vs Graph `3.0.0` fail-closed guard → Task 12.
  - `0027` downgrade index drop + pinned-revision check documented & tested → Task 13.
  - Direct unit tests for `check_variant_recording` & `record_verified_campaign_publication` → Task 14.
  - Clean baseline commit slicing + frozen-SHA verification + 600s lease-timeout follow-up → Tasks 0, 16.
- **Placeholder scan:** Zero TBDs, TODOs, "add appropriate handling", or lookup-later notes; concrete runnable code and commands appear in every implementation and test step.
- **Type & name consistency:** `VideoEncodeProfile`, `AudioEncodeProfile`, `MEDIA_COLOR_ARGS`, `resolve_video_profile()`, `resolve_audio_profile()`, `video_encode_args()`, `audio_encode_args()`, `loudnorm_filter()`, `ffmpeg_filter_normalize()`, `probe_stream_parity()`, `strict_color_audio`, `long_motion_chapters_allowed()`, `assert_graph_engine_for_campaign_job()` match identically across definition, call sites, and tests.
- **Rollback safety:** `pre-consolidation-backup` branch tag (Task 0 Step 3) plus single-concern commits per task allow clean `git revert` of any phase independently.
