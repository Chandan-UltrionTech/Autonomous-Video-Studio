# Video production, animation, audio and rendering specification

## Renderer template contract
Each `template_id@version` has manifest: supported styles/genres/formats, scene input schema, character rigs, fonts, color tokens, transition library, narration/caption/audio hooks, dependencies and license. Source template immutable and copied into every isolated job. Generated assets must have rights metadata. Template must expose deterministic render command and output path.

## Styles — expected product catalogue
- **2D mascot explainer:** original characters, emotion/mouth states, pointing/props, expressive motion, kinetic text, punchy scene changes, captions synchronized to dialogue.
- **Doodle educational:** expressive hand-drawn elements, simple diagrams/icons, gentle easing, educational clarity, restrained colors and transitions.
- **Comic/story:** panels, scene reveals, character dialogue, motion comics, camera parallax, SFX aligned with action.
- **Motion graphics:** data visual explanations, shapes, animated typography, clear transitions, reusable layout components.
- **Animated documentary:** maps, timelines, archival references only if rights cleared, symbolic reconstructions with disclosure, strong audio pacing.
- **Complex 3D (capability dependent):** renderer/GPU/asset pipeline/rigs; do not claim generally ready without tested actual footage. Provider status may be experimental/unavailable until validated.

## Rendering design
Source `VideoSpec` is scene timeline truth. Validate total duration and non-overlapping intervals before codegen. Renderer composition uses 9:16 at 1080x1920/30fps default; 720x1280 fast option; supported profiles configurable. Calculate total frames = rounded duration*fps with precise rounding rule. Render can be in managed sandbox if dependencies and compute satisfy preflight; hybrid worker is fallback/default for repeatability.

## Audio design
Generate TTS sentence/scene segments, align speech timings to scene windows, enforce pronunciation lexicon, trim/re-time within reasonable fidelity (don't warp speech excessively). Duck licensed music beneath narration, normalize loudness and peaks, add SFX with explicit timestamps and audio ownership. No music playback from copyrighted tracks without licenses. Export optional transcript, SRT/VTT and audio stems.

## QA pipeline
FFprobe streams/codec/resolution/fps/duration, decode entire media where feasible, blank/black frames, abnormally silent narration, peak/clipping, text safe zones, missing assets, captions out of frame, audio-video sync, expected scenes and source consistency. Technical failure routes to repair job; factual/rights flags require human check or block policy. Retry capped and cost-guarded.

## Performance controls
Separate time/compute allocations for research, coding agent, audio generation, render and upload. Speed presets map to research depth/model effort, scene budget, max iteration count, 720/1080p, render workers/tab concurrency, encoder quality; record applied settings. Do not promise absolute generation time; benchmark and show measured p50/p95. Cache reusable safe templates/assets/TTS by content hash while respecting licenses and tenant access; never cache fresh trend evidence indefinitely.

## Reproducibility
Save template id/version, code commit, npm lockfile, renderer image digest, system fonts, asset hashes, FFmpeg version, render command/config, logs, provider model, video spec hash and final MP4 SHA256. Maintain artifact provenance downloadable by users.

## Video style acceptance
Every enabled template must create a 30/45/60s exemplar with correct aspect/audio/captions and no frame glitches, fit within safe zones, pass QA and produce a visually distinguishable style. Unsupported templates disabled with explanation; provider's arbitrary code capability does not alone make complex style reliable.
