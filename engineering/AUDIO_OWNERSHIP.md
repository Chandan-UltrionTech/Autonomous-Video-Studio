# AUDIO_OWNERSHIP — Voice, music and SFX belong to the video production

## Correct ownership
- CREATIVE AGENT writes the **creative audio direction**: narrated script, speaking style, beats, pronunciations, music mood, silence, ambient sound, time-stamped SFX and transitions.
- VIDEO CODING AGENT writes/updates **code and asset integration** implementing that audio direction as part of this video's unique project, including timeline alignment and mixing hooks.
- Audio provider APIs and RENDER WORKER may *synthesize, retrieve, process and mux* assets under a validated configuration. They are utilities under the VIDEO CODING AGENT's project instructions, not an alternative canned creative director.

## What is wrong with mandatory fixed audio
The in-progress project's `backend/studio/media/audio.py` supports only locally installed Windows SAPI/eSpeak, preprogrammed `chime`, `swoosh`, `click`, and short synthesized note sequence. This is permissible as an offline fallback, test fixture or accessibility option, but **must not define the product's complete audio capabilities or silently discard the agent's detailed sound design**.

## Supported audio contract
- Variable-length narration/dialogue with timing, voice ID/provider, language and pronunciation mapping.
- Multiple character voices/roles when provider capabilities permit.
- User-supplied or properly licensed music and SFX; agent-generated original sounds where properly licensed and technically supported.
- Exact source/version/license/provenance for every media file, and confirmation of voice/likeness consent when applicable.
- Per-scene cue tracks, fades, mixing/ducking and loudness normalization; export audio stems and caption transcript when possible.
- Timing validation and feedback to authoring agent when speech does not fit, rather than destroying quality with aggressive speed-up.
- Graceful failure or explicit approved fallback when premium speech/audio API inaccessible; never claim a three-tone procedural soundtrack satisfies a cinematic audio brief.
- Backend keeps audio processing and QA infrastructure; VIDEO CODING AGENT's project controls *what* audio and when it occurs.

## Validation
Generate at least one video with distinct narration and two different scene-specific SFX plus music mood transitions. Inspect actual WAV/MP3/media stem list and MP4 audio track; verify they correspond to the scene plan. System fallback audio alone is not proof of requested audio-design capability.
