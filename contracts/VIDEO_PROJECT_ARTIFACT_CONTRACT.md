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
