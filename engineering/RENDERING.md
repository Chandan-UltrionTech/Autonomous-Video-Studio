# Video source rendering — execute the coding agent's project

**Authoritative:** `ROLE_GLOSSARY.md`, `contracts/VIDEO_PROJECT_ARTIFACT_CONTRACT.md`, and `engineering/VIDEO_CODING_AGENT_EXECUTION.md`. This document supersedes any idea that backend fixed compositions are the normal Stage 2 renderer.

## Ownership and code path
1. CREATIVE AGENT produces verified `VideoSpec` and complete `director_brief.md`, including unique scene implementation instructions, timing, dialogue, camera, motion, music/SFX, voice and captions.
2. VIDEO CODING AGENT (Codex/Claude remote) **writes or materially modifies actual executable animation and audio code specific to that video**, using supported library/framework. It packages source/assets, manifest, logs and optionally a cloud-rendered MP4.
3. Hosted render is valid only if it actually executes that code and produces valid media.
4. If hosted rendering unavailable, RENDER WORKER obtains the generated ZIP, validates/extracts it inside isolated compute, builds and executes the saved source using a pinned runtime. FFmpeg/Remotion/other supported renderer acts as executor, not an independent creative animator.
5. Store source ZIP, lockfiles, all audio/images/fonts, source hashes, actual build/render logs, applied resolution/FPS/concurrency/codec, final MP4, captions and QA report. Reviewer watches the result in AVS.

## Optional starter templates and style presets
Permitted boilerplates: Remotion/React setup, reusable character rigs, transitions, waveform rendering, safe fonts, audio mix routines, captions and licensed assets; also documented alternative 2D/3D animation runtimes. The VIDEO CODING AGENT may use or extend them but MUST generate video-specific executable scene code. A `composition.json` or `motif=orbit` selection **cannot** be the only creative output. Styles: mascot explainer, doodle, comics, motion graphics, animated documentary, and advanced 3D only when the corresponding agent-code + render environment has been proven. Disable unsupported styles truthfully.

## Correct rendering choices
- Managed cloud full render: agent codes and renders with available Node/browser/FFmpeg/etc; files downloaded through documented provider artifact API.
- Hybrid: agent codes; isolated worker executes **the same code** under pinned dependencies and network/secret restrictions; expected output file validated.
- Re-render without re-prompting: worker executes preserved source/assets with new technical settings; fresh render version and QA, no unnecessary new coding-agent token cost.

## Audio
Stage 1 tells the creative story and audio direction; Stage 2 creates code/assets implementing timing, narration/SFX/music and character voice. TTS provider adapters/FFmpeg mixers are utilities. The legacy local `backend/studio/media/audio.py` may remain as an explicitly selected/fallback audio provider, not the mandated ceiling on creative sound (no arbitrary `chime/swoosh/click` restriction). See `engineering/AUDIO_OWNERSHIP.md`.

## Technical and creative QA
Check mp4 with ffprobe, full decode as feasible, expected size/orientation/fps, durations, streams and loudness, black/silent frames, caption safe zones and rights/source flags. Additionally check source bundle contains executed, scene-specific code; inspect representative rendered frames against requested visuals and audio beats. A video that renders generic fixed graphics when a firefly mascot was requested FAILS creative acceptance even if technically valid.

## Speed, quality and resource controls
Presets map to supported provider native options (model/reasoning/service tier) and rendering (worker count, CPU/memory, dimensions, FPS, encoder options, deadline, code revisions and spend). Report actually applied settings and per-stage observed times/cost; no invented progress. Render concurrency and agent inference speed are separate. No privileged host execution: all generated code is untrusted.

## Repeatability record
Project source bundle hash, full dependency lockfile, runtime/tool versions, licensed media/voice assets, original prompt and spec hash, remote provider model/session, render command + image digest, output MP4 hash. Re-render must remain possible (within documented external asset limitations) without making Stage 1/2 calls.

## Retirement policy for fixed renderer
Preserve historical videos and call sites. Keep fixed Python/Pillow/FFmpeg renderer only as an optional explicitly labeled legacy/demo mode; not as automatic fallback that the UI represents as Stage 2 success. Replace dependent tests and only remove obsolete code after new dynamic pipeline has verified outputs and migrations.
