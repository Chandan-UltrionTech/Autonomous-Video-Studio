from __future__ import annotations

import base64
import math
import os
import re
import shutil
import subprocess
import wave
from array import array
from pathlib import Path

from .composition import text_value

SAMPLE_RATE = 48_000
VOICE_IDS = ("system", "system-female", "system-male")
SFX_LENGTHS = {"chime": 0.34, "swoosh": 0.28, "click": 0.10}
LANGUAGE_ALIASES = {
    "english": "en",
    "hindi": "hi",
    "spanish": "es",
    "french": "fr",
    "japanese": "ja",
    "german": "de",
    "mandarin": "cmn",
    "portuguese": "pt",
}
SPEECH_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$tts = [System.Speech.Synthesis.SpeechSynthesizer]::new()
try {
    $locale = $env:AVS_VOICE_LANGUAGE
    $short = $locale.Split('-')[0]
    [string] $gender = $env:AVS_VOICE_GENDER
    $available = @($tts.GetInstalledVoices() | Where-Object {
        $_.Enabled -and $_.VoiceInfo.Culture.TwoLetterISOLanguageName -eq $short -and
        ($gender -eq '' -or $_.VoiceInfo.Gender.ToString() -eq $gender)
    })
    if ($available.Count -eq 0) { exit 12 }
    $exact = @($available | Where-Object {$_.VoiceInfo.Culture.Name -eq $locale})
    $voice = if ($exact.Count -gt 0) { $exact[0].VoiceInfo.Name } else { $available[0].VoiceInfo.Name }
    $tts.SelectVoice($voice)
    $tts.SetOutputToWaveFile($env:AVS_VOICE_OUTPUT)
    $tts.Speak([System.IO.File]::ReadAllText($env:AVS_VOICE_TEXT))
    $tts.SetOutputToNull()
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
    [Console]::Write($voice)
} finally { $tts.Dispose() }
"""


def child_env(**variables: str) -> dict[str, str]:
    allowed = {
        "path",
        "systemroot",
        "windir",
        "temp",
        "tmp",
        "tmpdir",
        "pathext",
        "lang",
        "lc_all",
    }
    env = {key: value for key, value in os.environ.items() if key.lower() in allowed}
    env.update(variables)
    return env


def run_local(
    argv: list[str], *, timeout: int = 45, **kwargs
) -> subprocess.CompletedProcess:
    return subprocess.run(
        argv,
        check=False,
        capture_output=True,
        timeout=timeout,
        env=child_env(),
        **kwargs,
    )


def speech_engine() -> str | None:
    if shutil.which("espeak-ng"):
        return "espeak-ng"
    if os.name == "nt" and shutil.which("powershell.exe"):
        return "windows-sapi"
    return None


def speak(
    text: str, work: Path, path: Path, language: str, voice_id: str, engine: str
) -> str:
    if engine == "espeak-ng":
        variant = {"system": "", "system-female": "+f3", "system-male": "+m3"}[voice_id]
        voice = f"{language}{variant}"
        result = run_local(
            ["espeak-ng", "-v", voice, "-w", str(path), "--stdin"],
            input=text.encode("utf-8"),
        )
    else:
        text_path = work / "speech_input.txt"
        text_path.write_text(text, encoding="utf-8")
        encoded = base64.b64encode(SPEECH_SCRIPT.encode("utf-16-le")).decode("ascii")
        gender = {"system": "", "system-female": "Female", "system-male": "Male"}[
            voice_id
        ]
        env = child_env(
            AVS_VOICE_LANGUAGE=language,
            AVS_VOICE_GENDER=gender,
            AVS_VOICE_TEXT=str(text_path),
            AVS_VOICE_OUTPUT=str(path),
        )
        result = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-EncodedCommand",
                encoded,
            ],
            check=False,
            capture_output=True,
            timeout=45,
            env=env,
        )
        voice = result.stdout.decode("utf-8", errors="replace").strip()
    if result.returncode or not path.is_file() or path.stat().st_size <= 44:
        raise ValueError(
            f"Narration unavailable for {language} with {voice_id} using {engine}"
        )
    return voice


def pronounce(text: str, replacements: dict[str, str]) -> str:
    filtered = {
        key.casefold(): text_value(value, 100)
        for key, value in replacements.items()
        if isinstance(key, str) and isinstance(value, str) and 0 < len(key) <= 100
    }
    if not filtered:
        return text
    patterns = "|".join(
        re.escape(word) for word in sorted(filtered, key=len, reverse=True)
    )
    return re.sub(
        rf"(?<!\w)(?:{patterns})(?!\w)",
        lambda match: filtered.get(match[0].casefold(), match[0]),
        text,
        flags=re.IGNORECASE,
    )


def _effects(values: list[str], frame_count: int) -> tuple[list[tuple[str, int]], int]:
    cues = []
    for value in values[:16]:
        match = re.fullmatch(
            r"(chime|swoosh|click)(?:@(\d{1,3}(?:\.\d{1,3})?))?", value.strip().lower()
        )
        if match:
            kind, seconds = match.groups()
            frame = round(float(seconds or "0") * SAMPLE_RATE)
            if frame + round(SFX_LENGTHS[kind] * SAMPLE_RATE) <= frame_count:
                cues.append((kind, frame))
    return cues, len(values) - len(cues)


def _effect_samples(cues: list[tuple[str, int]]) -> dict[int, float]:
    samples = {}
    for kind, frame in cues:
        length = SFX_LENGTHS[kind]
        for offset in range(round(length * SAMPLE_RATE)):
            now = offset / SAMPLE_RATE
            remaining = (1 - now / length) ** 2
            fade = min(1.0, now / 0.018) * remaining
            if kind == "chime":
                sound = (
                    math.sin(math.tau * 880 * now)
                    + 0.30 * math.sin(math.tau * 1320 * now)
                ) * 3100
            elif kind == "swoosh":
                sound = math.sin(math.tau * (560 * now - 540 * now**2)) * 2600
            else:
                sound = math.sin(math.tau * 1520 * now) * 2550
            absolute = frame + offset
            samples[absolute] = samples.get(absolute, 0.0) + sound * fade
    return samples


def _write_mix(
    output: wave.Wave_write,
    speech: bytes,
    frame_count: int,
    start: int,
    music: bool,
    effects: list[tuple[str, int]],
) -> None:
    theme = (130.81, 146.83, 110.00, 98.00)
    available = array("h", speech)
    samples = _effect_samples(effects)
    for offset in range(0, frame_count, 8192):
        chunk = array("h")
        for frame in range(offset, min(frame_count, offset + 8192)):
            speaking = frame < len(available)
            voice = available[frame] if speaking else 0
            tone = 0.0
            if music:
                seconds = (start + frame) / SAMPLE_RATE
                note = theme[int(seconds / 2.4) % len(theme)]
                beat = seconds % 2.4
                motion = min(1, beat / 0.20, (2.4 - beat) / 0.20)
                wave_value = math.sin(seconds * math.tau * note) + 0.36 * math.sin(
                    seconds * math.tau * note * 1.5
                )
                gain = 340 if speaking else 560
                tone = motion * gain * wave_value
            cue = samples.get(frame, 0.0) * (0.40 if speaking else 1.0)
            mixed = max(-32_767, min(32_767, round(voice + tone + cue)))
            chunk.append(mixed)
        output.writeframesraw(chunk.tobytes())


def make_audio(
    spec: dict, options: dict, work: Path, output_path: Path
) -> tuple[list[float | None], dict, list[str]]:
    scenes = spec["scenes"]
    audio_plan = spec["audio_plan"]
    narration = options["narration"]
    music = options["music"]
    timeline_effects = [
        _effects(
            scene.get("sfx", []),
            round((scene["end_seconds"] - scene["start_seconds"]) * SAMPLE_RATE),
        )
        for scene in scenes
    ]
    effect_count = sum(len(cues) for cues, _ in timeline_effects)
    missed_effects = sum(missed for _, missed in timeline_effects)
    warnings: list[str] = []
    if missed_effects:
        warnings.append(
            f"Omitted {missed_effects} unsupported or out-of-scene cues. Supported original cues are chime, swoosh and click with optional @seconds."
        )
    if music == "off" and any(scene.get("music_cue") for scene in scenes):
        warnings.append(
            "The brief contains music cues. This render used the requested music-off setting."
        )
    if not narration and music == "off" and not effect_count:
        return (
            [None] * len(scenes),
            {"engine": None, "voice": None, "music": "off", "sound_effects": 0},
            warnings,
        )

    raw_language = str(spec["language"]).lower()
    language = LANGUAGE_ALIASES.get(raw_language, raw_language)
    engine = speech_engine() if narration else None
    if narration and (
        not engine or not re.fullmatch(r"[a-z]{2,3}(?:-[a-z0-9]{2,8}){0,2}", language)
    ):
        raise ValueError(
            "No approved speech engine or language mapping for this request"
        )
    speech_path = work / "speech.wav"
    durations: list[float | None] = []
    voice = None
    total_frames = 0
    with wave.open(str(output_path), "wb") as output:
        output.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
        for scene, (effects, _) in zip(scenes, timeline_effects, strict=True):
            end_frame = round(float(scene["end_seconds"]) * SAMPLE_RATE)
            scene_frames = end_frame - total_frames
            narration_text = (
                text_value(scene.get("narration", ""), 2400) if narration else ""
            )
            speech = b""
            if narration_text:
                speech_path.unlink(missing_ok=True)
                voice_text = pronounce(
                    narration_text, audio_plan.get("pronunciations", {})
                )
                voice = speak(
                    voice_text, work, speech_path, language, options["voice_id"], engine
                )
                with wave.open(str(speech_path), "rb") as source:
                    length = source.getnframes() / source.getframerate()
                slot = scene_frames / SAMPLE_RATE
                if length > slot * 1.55:
                    raise ValueError(
                        f"Narration for scene {len(durations) + 1} exceeds its timing budget"
                    )
                tempo = max(1.0, length / (slot * 0.97))
                if tempo > 1.20:
                    warnings.append(
                        f"Scene {len(durations) + 1} speech was accelerated by {round((tempo - 1) * 100)}% to fit."
                    )
                ffmpeg = run_local(
                    [
                        "ffmpeg",
                        "-nostdin",
                        "-v",
                        "error",
                        "-protocol_whitelist",
                        "file,pipe",
                        "-f",
                        "wav",
                        "-i",
                        str(speech_path),
                        "-af",
                        f"atempo={tempo:.5f},loudnorm=I=-17:TP=-2:LRA=8",
                        "-t",
                        f"{slot:.6f}",
                        "-ar",
                        str(SAMPLE_RATE),
                        "-ac",
                        "1",
                        "-f",
                        "s16le",
                        "pipe:1",
                    ]
                )
                if ffmpeg.returncode or not ffmpeg.stdout:
                    raise RuntimeError("Narration normalization failed")
                speech = ffmpeg.stdout[: scene_frames * 2]
            if music == "original" or effects:
                _write_mix(
                    output,
                    speech,
                    scene_frames,
                    total_frames,
                    music == "original",
                    effects,
                )
            else:
                output.writeframesraw(speech)
                padded_bytes = scene_frames * 2 - len(speech)
                while padded_bytes:
                    chunk_size = min(padded_bytes, 65_536)
                    output.writeframesraw(b"\0" * chunk_size)
                    padded_bytes -= chunk_size
            durations.append(len(speech) / (SAMPLE_RATE * 2) if speech else None)
            total_frames = end_frame
    return (
        durations,
        {
            "engine": engine,
            "voice": voice,
            "language_requested": language,
            "music": music,
            "sound_effects": effect_count,
        },
        warnings,
    )
