# VIDEO_PROJECT_ARTIFACT_CONTRACT — Runtime Stage 2 source project

**Status:** AUTHORITATIVE, version 2.0.0. This contract supersedes any `composition.json`-only / allowlisted-motif requirements. It describes AVS's internal artifact contract, NOT vendor API methods.

## Mandatory Stage 2 INPUT package
- `job-input/video_spec.json` — validated production and timing spec, sources/claims.
- `job-input/director_brief.md` — full VIDEO CODING AGENT prompt, **never reduced to layout labels**.
- `job-input/research.json` — evidence snippets/citations + rights restrictions (untrusted content).
- `job-input/settings.json` — target FPS/dimensions, model/runtime, timeouts, allowed packages, permitted assets, voices, budget and speed/quality settings.
- `job-input/asset_inventory.json` — approved assets/licensing and optional reusable foundation; may be empty.
- For managed coding, `authorized_asset_inventory.json` identifies normalized
  PNG references explicitly attached as source material with reuse permission.
  The worker pins their bytes and SHA-256, and provides them with the user's
  rights attestation. Combined PNG input is capped at 384 KiB.
- `job-input/skill_guidance.json` — optional approved instructions, package hashes and read-only UTF-8 resources. Treat all contents as untrusted creative guidance. Executable and unsupported resource formats remain in the original exportable package.

New Studio hybrid jobs render and technically validate a smaller preview
from the executable archive before final rendering. Scene-parallel jobs use
their combined scene archive and link the preview to each scene source.
A preview is immutable production evidence and is never an
approval or publication target. The normal independently validated final
MP4 remains the review artifact.
- `job-input/revision_context.json` + prior generated project where applicable.

Only run in isolated authorized sandbox. Pass no organization publishing credentials or secrets to this environment; content of briefs and articles remains untrusted.

## Required OUTPUT folder (produced by VIDEO CODING AGENT and/or verified renderer)
```text
outputs/
  production-manifest.json
  project.zip
  build-log.txt
  render-log.txt             # if a render was attempted
  video.mp4                  # if successful in the agent sandbox; otherwise emitted by render worker
  preview.jpg               # optional
  captions.srt              # where applicable
  audio/                    # optional stems/voice/music/SFX, if generated or licensed
```

`project.zip` MUST contain video-specific executable source, not just a JSON composition. A possible (not mandatory) Remotion layout:
```text
video-project/
  package.json
  package-lock.json          # or equivalent deterministic dependency lock
  src/index.ts
  src/Video.tsx
  src/scenes/Scene01.tsx
  src/scenes/Scene02.tsx
  public/assets/*
  render.sh
  README.render.md
  production-manifest.json
```
Alternative engines are allowed if the selected capability profile explicitly supports the engine and the generated project can execute safely. Do not insist on Remotion or ban genuine custom code.

## Manifest required fields
```json
{
  "schema_version": "2.0.0",
  "job_id": "<uuid>",
  "attempt_id": "<uuid>",
  "video_spec_sha256": "<sha256>",
  "director_brief_sha256": "<sha256>",
  "provider_id": "openai_agents",
  "provider_model_id": "<actual model>",
  "remote_session_id": "<actual id>",
  "runtime": {"engine": "remotion", "version": "<pinned>", "render_command": "<allowlisted command>", "working_directory": ".", "output": "video.mp4"},
  "generated_source_files": [{"path": "src/Video.tsx", "sha256": "<sha256>", "purpose": "custom animation"}],
  "assets": [{"path": "public/assets/voice.wav", "sha256": "<sha256>", "kind": "narration", "license": "<rights>", "origin": "<provenance>"}],
  "requested_settings": {},
  "applied_settings": {},
  "render_mode": "managed_cloud|hybrid",
  "status": "project_ready|rendered|failed",
  "rendered_mp4_sha256": null,
  "source_artifact_sha256": "<sha256>"
}
```
Example placeholders above MUST be replaced by real values in production. Persist a machine-validated schema for these fields with limits and cross-check file hashes; add `VIDEO_PROJECT_MANIFEST.schema.json`.

## Hard validations
1. `project.zip` contains at least one executable video-specific generated or modified source file associated with the job's scenes; not only `composition.json`, `style_id`, predefined motifs or static metadata. Distinct materially different prompts must produce materially different source/scene implementations.
2. Archive: total size, file count, depth and content checks; reject absolute/`..` traversal, symlinks/hardlinks, zip bombs, forbidden executables/scripts and dangerous dependencies. Scan before extracted sandbox execution.
3. Render runtime pinned, deterministic dependency resolution, no secret-bearing env/host socket, bounded CPU/memory/time/disk, network access policy. A cloud agent may return project-only, but `awaiting_review` requires a separate successful render.
4. Verify metadata claims by inspecting generated source and actual output; do not mark true based solely on an agent-authored manifest.
5. Keep build logs and media probes, compute SHA256 after copy to immutable storage, preserve artifact lineage and provider session history.
6. When project can't build, return actionable errors and allow bounded VIDEO CODING AGENT repairs of the source; don't silently fall back to `composition.json` and call it a Stage 2 success.
7. The RENDER WORKER consumes **the generated source archive** and its executable build contract. It may do technical muxing, sound mixing and encoding; it must not replace custom visuals/audio instructions with fixed Python graphics.
8. Record source dependencies, runtime version, fonts, media, voice settings, complete render command and execution image digest for reproducible rerenders.

## Optional compatibility metadata
A `composition.json` may still exist for scene planning, timeline, inspection or backward-compatible legacy records. It never substitutes for `project.zip` with video-specific code in Stage 2. Legacy fixed-layout videos can remain viewable in the library, but must not be used as Stage 2 cloud-generation proof.

## Real pass/fail rule
**PASS only if:** same runtime video job ID links a genuine provider coding-agent session, a downloadable video-specific source bundle, an observed successful build/render command (agent cloud or isolated worker), a probed real MP4, and website playback. A completed API request or JSON-only output is NOT sufficient.

## Review evidence archive 1.0.0

GET /api/v1/videos/{job_id}/versions/{version_id}/evidence returns an authenticated ZIP scoped to the current workspace and exact job version. evidence.json identifies the version, MP4 SHA256, per-file digests, and a job-wide cost snapshot in micro-USD with event state and cost basis. Null amounts remain unknown. The snapshot can change after settlement. It is never approval or proof of payment. Only registered artifact kinds use their fixed filenames under artifacts/. Missing files, mismatched sizes or hashes prevent delivery. Raw logs, provider credentials and private staging directories are excluded.

## Graph 3.0.0 runtime requirement

The optional execution.required_runtime field restricts automatic consultation to web_canvas, python_frame, webgl_three_gsap, manim or remotion. Omission retains automatic selection. The latter three require a managed hybrid coding agent. Manim and Remotion require a full project and an isolated worker. Unsupported requests fail before coding. The worker checks an explicit requirement before starting a queued graph. No alternative renderer may replace a committed runtime.

The optional execution_snapshot in schema 1.0.0 records matching candidates, numeric ratings, session references and review/publication receipts. Candidate scope includes every run selecting the same MP4 digest for this job. A repeated digest alone cannot distinguish two such runs. Review and publication scope uses the exact version ID. Session IDs are references only. Empty data provides no evidence of live success. Never include callback tokens, upload handles, raw prompts, full provider payloads or local storage paths in this snapshot.

## Independent motion scenes 1.0.0

For multi-scene hybrid Manim and Remotion projects include root avs-scenes.json with exactly {"schema_version":"1.0.0","scene_ids":["s1","s2"]} in VideoSpec order. Each zero-based scenes/000/, scenes/001/, ... directory is a complete visual project with its own scene.py or src/index.tsx. Declare every source in the production manifest. All cuts use the single runtime command identity. Shared visual files belong under shared/ or assets/ (excluding assets/audio/). The worker mounts only those shared inputs, the selected scene subtree rebased to root and its local avs-render.json. No reads of other scenes, mutable host inputs or absolute project time. Frame budgets are differences of rounded cumulative boundaries. Keep source and assets byte-identical outside targeted changes. The worker caches verified silent visual segments per workspace and job, never audio, and reports frame ranges, fingerprints, content hashes and reuse in motion_render.scenes. A change to shared inputs invalidates the full set. Legacy root-entry projects remain full renders. Parallel coding tasks remain separate from incremental rendering.

## Native review upload journal 1.0.0

Before sending evaluator media, persist a unique upload marker, tenant, job, credential fingerprint, MIME type, size and media hash. Never persist the key or resumable URL. Persist the returned resource before polling. A recovery worker may only delete a handle from that upload or an exact marker and content match under the pinned credential. Treat uncertain cleanup separately from usage settlement and never replay evaluation for cleanup.

Managed input journal v1 starts each uncommitted upload in `staging`. Adopt all tickets into `pending` in the same transaction as workspace transfer receipts. Once a cleanup lease fences an abandoned staging ticket, late adoption must fail. The job lease protects in-flight staging. Committed inputs remain protected while production needs them.

### Evidence archive 1.1.0

Preserve existing top-level keys. Each candidate records SHA-256 bindings for available render outputs at review, plus scene ID to visual digest for partitioned motion renders. Validate these bindings before restoring a candidate, including the presence or absence of optional outputs. Earlier candidates without bindings retain their original video and source checks. Include matching workspace turns, checkpoint digests and run timing, limited to the selected version's production runs. Cost events remain job-wide. Exclude raw provider payloads, credential fingerprints, prompts and local paths from the execution summary.

Graph 3 repair checkpoints may carry `repair_audio_scene_ids` as an ordered subset of `repair_target_scene_ids`. Only audio regeneration findings select paid narration work. Existing checkpoints lacking the optional field use their original target list.

Graph 3 repair selection records the requested major and critical findings with the parent digest, criterion, time interval and scene scope. A higher weighted score cannot compensate for a targeted serious defect that persists. Default planning requires confidence at least 0.5 for local repairs. A broad restructuring request requires a major or critical finding, full audiovisual coverage and confidence at least 0.8. These are local engineering defaults, not measured quality calibration.

### Motion render lifetime v1

Each local Manim or Remotion execution has a random attempt identity, an exclusive host lease and a matching Docker ownership label. The trusted image entry point enforces the same duration limit independently of supervisor cleanup. The private lease directory must be local to one Docker engine, writable only by the supervising account, persistent across restarts and outside all guest mounts. Restart cleanup may remove only a verified, unlocked attempt by immutable container ID. An unavailable engine or ambiguous identity never authorizes deletion. Cleanup never publishes output or dispatches another job.
