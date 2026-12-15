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
### Narration adapter and inventory compatibility

The broker accepts a speech adapter that writes a PCM WAV and declares its provider, model, and effective voice. OpenAI's documented replacement for its retiring Speech models is `gpt-realtime-2.1-mini`. The adapter uses a server-authenticated Realtime WebSocket, a tool-free response for each scene, and completed PCM output. FFmpeg normalizes the resulting stem to the existing 48 kHz mono WAV format.

The asset inventory remains at schema `1.0.0`. New OpenAI stems use `openai_realtime:gpt-realtime-2.1-mini` as their origin. Legacy `openai_tts:gpt-4o-mini-tts` stems remain readable and are attributed to their original model. Legacy voice choices Nova, Fable, and Onyx resolve to Marin, Ballad, and Cedar for newly generated audio. The inventory records the effective voice. Local speech remains available through the existing system voice path.

### Multi-provider speech & casting architecture

- The speech platform separates **Speech Provider** (`provider_id`), **Speech Model** (`model_id`), **Voice Identity** (`voice_id`), and **Voice Configuration** (`VoiceConfiguration` + `SpeakerCastEntry`).
- Supported cloud adapters: `openai_realtime`, `elevenlabs`, `gemini_tts`, `azure_speech`, `cartesia`, `deepgram`.
- Supported self-hosted/local adapters: `self_hosted_kokoro` (Kokoro-FastAPI Apache-2.0 behind `STUDIO_SELF_HOSTED_TTS_ALLOWLIST` SSRF protection) and `local_system` (Windows SAPI / eSpeak NG).
- Multi-speaker scenes use provider-native multi-speaker synthesis when compatible (`gemini_tts` `multiSpeakerVoiceConfig` up to 2 speakers) or deterministic per-segment synthesis and 48 kHz mono PCM WAV assembly.
- Custom voices (`custom_voices` table) enforce workspace isolation, explicit consent verification for cloning, and safe failure (`CUSTOM_VOICE_UNAVAILABLE`) without silent substitution when revoked or deleted.
- Automated deterministic audio QA (`backend/studio/media/audio_qa.py`) validates sample rate, channels, peak/clipping, silence ratio, waveform discontinuities, pacing, and missing segments.

[OpenAI Speech migration notice](https://developers.openai.com/api/docs/guides/text-to-speech) · [Realtime audio response contract](https://developers.openai.com/api/reference/resources/realtime/client-events)
