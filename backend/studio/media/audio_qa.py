"""Deterministic automated quality assurance for speech stems and mixed audio."""

from __future__ import annotations

import math
import wave
from array import array
from pathlib import Path
from typing import Any


def analyze_audio_stem(
    wav_path: Path,
    *,
    expected_rate: int = 48_000,
    expected_channels: int = 1,
    slot_seconds: float | None = None,
    transcript: str = "",
    word_timings: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run deterministic PCM checks on a normalized WAV stem."""
    errors: list[str] = []
    warnings: list[str] = []

    if not wav_path.is_file() or wav_path.stat().st_size <= 44:
        return {
            "passed": False,
            "errors": ["Audio stem file is missing or empty."],
            "warnings": [],
            "metrics": {},
        }

    try:
        with wave.open(str(wav_path), "rb") as wav:
            channels = wav.getnchannels()
            sampwidth = wav.getsampwidth()
            rate = wav.getframerate()
            nframes = wav.getnframes()
            raw = wav.readframes(nframes)
    except (wave.Error, EOFError, OSError):
        return {
            "passed": False,
            "errors": ["Audio stem is not a readable PCM WAV file."],
            "warnings": [],
            "metrics": {},
        }

    if nframes <= 0 or rate <= 0:
        return {
            "passed": False,
            "errors": ["Audio stem has zero frames."],
            "warnings": [],
            "metrics": {},
        }

    duration = round(nframes / float(rate), 4)
    if rate != expected_rate:
        errors.append(f"Sample rate {rate} Hz does not match required {expected_rate} Hz.")
    if channels != expected_channels:
        errors.append(f"Channel count {channels} does not match required {expected_channels}.")
    if sampwidth != 2:
        errors.append(f"Sample width {sampwidth * 8}-bit is not 16-bit PCM.")

    peak_abs = 0
    clipped_samples = 0
    silent_samples = 0
    sum_sq = 0.0
    discontinuities = 0
    sample_count = 0

    if sampwidth == 2 and len(raw) >= 2:
        samples = array("h")
        samples.frombytes(raw[: len(raw) - (len(raw) % 2)])
        sample_count = len(samples)
        prev = samples[0]
        for idx, val in enumerate(samples):
            av = abs(val)
            if av > peak_abs:
                peak_abs = av
            if av >= 32_760:
                clipped_samples += 1
            if av < 90:
                silent_samples += 1
            sum_sq += float(val) * float(val)
            if idx > 0 and abs(val - prev) > 26_000:
                discontinuities += 1
            prev = val

    peak_dbfs = round(20.0 * math.log10(peak_abs / 32_767.0), 2) if peak_abs > 0 else -96.0
    rms = math.sqrt(sum_sq / max(1, sample_count))
    rms_dbfs = round(20.0 * math.log10(rms / 32_767.0), 2) if rms > 0 else -96.0
    silence_ratio = round(silent_samples / max(1, sample_count), 4)

    if peak_dbfs < -45.0:
        errors.append("Audio stem is unexpectedly silent or inaudible.")
    elif silence_ratio > 0.72:
        warnings.append(f"High silence ratio ({round(silence_ratio * 100)}%) in narration stem.")

    if clipped_samples > max(8, round(sample_count * 0.0005)) or peak_dbfs > -0.1:
        warnings.append(f"Audio stem peaks near clipping ({peak_dbfs} dBFS, {clipped_samples} clipped samples).")

    if discontinuities > max(12, round(duration * 6)):
        warnings.append("Potential segmentation clicks or abrupt waveform jumps detected.")

    if slot_seconds and slot_seconds > 0:
        if duration > slot_seconds * 1.15:
            warnings.append(
                f"Narration ({duration:.2f}s) exceeds scene slot ({slot_seconds:.2f}s); review pacing."
            )
        elif duration < slot_seconds * 0.25 and len(transcript.split()) >= 4:
            warnings.append(
                f"Narration ({duration:.2f}s) is unusually short for scene slot ({slot_seconds:.2f}s)."
            )

    word_count = len(transcript.split()) if transcript else 0
    # Preserve interior pauses but exclude leading/trailing padding from the pace.
    span = None
    if word_count and sampwidth == 2 and channels == 1 and sample_count:
        from .audio_timeline import envelope

        hop = max(1, rate // 100)
        voiced = [i for i, level in enumerate(envelope(samples, hop)) if level > 0.01]
        if voiced:
            start = voiced[0] * hop / rate
            end = min(nframes, (voiced[-1] + 1) * hop) / rate
            span = {"start_seconds": round(start, 4), "end_seconds": round(end, 4),
                    "active_seconds": round(end - start, 4)}
    wps = round(word_count / span["active_seconds"], 2) if span and span["active_seconds"] else None
    if wps is not None and wps > 4.5:
        warnings.append(f"Speech pace ({wps} words/sec) may sound rushed.")
    elif wps is not None and word_count >= 5 and wps < 0.8:
        warnings.append(f"Speech pace ({wps} words/sec) is unusually slow.")

    alignment_coverage = None
    if word_timings and duration > 0:
        covered = sum(
            max(0.0, float(item.get("end_seconds", 0)) - float(item.get("start_seconds", 0)))
            for item in word_timings
        )
        alignment_coverage = round(min(1.0, covered / duration), 3)

    return {
        "passed": not errors,
        "errors": errors,
        "warnings": warnings,
        "metrics": {
            "duration_seconds": duration,
            "sample_rate": rate,
            "channels": channels,
            "peak_dbfs": peak_dbfs,
            "rms_dbfs": rms_dbfs,
            "clipped_samples": clipped_samples,
            "silence_ratio": silence_ratio,
            "discontinuities": discontinuities,
            "words_per_second": wps,
            "speech_span": span,
            "alignment_coverage": alignment_coverage,
        },
    }


def validate_narration_inventory(inventory: dict[str, Any], spec: dict[str, Any], stems_root: Path) -> dict[str, Any]:
    """Validate completeness, consistency, and audio QA across all scenes in an inventory."""
    errors: list[str] = []
    warnings: list[str] = []
    if not inventory.get("narration_enabled", True):
        return {"passed": True, "errors": [], "warnings": [], "scene_reports": {}}

    assets_by_scene = {
        asset["scene_id"]: asset
        for asset in inventory.get("assets", [])
        if asset.get("kind") == "narration" and asset.get("scene_id")
    }
    rates: set[int] = set()
    channels_set: set[int] = set()
    scene_reports: dict[str, Any] = {}

    for scene in spec.get("scenes", []):
        sid = scene["id"]
        narration = str(scene.get("narration") or "").strip()
        if not narration:
            continue
        asset = assets_by_scene.get(sid)
        if asset is None:
            errors.append(f"Missing narration audio segment for scene '{sid}'.")
            continue
        wav_path = stems_root / asset["path"]
        slot = max(0.5, float(scene["end_seconds"]) - float(scene["start_seconds"]))
        report = analyze_audio_stem(
            wav_path,
            slot_seconds=slot,
            transcript=narration,
            word_timings=asset.get("word_timings"),
        )
        scene_reports[sid] = report
        if report["metrics"].get("sample_rate"):
            rates.add(int(report["metrics"]["sample_rate"]))
        if report["metrics"].get("channels"):
            channels_set.add(int(report["metrics"]["channels"]))
        for err in report["errors"]:
            errors.append(f"{sid}: {err}")
        for warn in report["warnings"]:
            warnings.append(f"{sid}: {warn}")

    if len(rates) > 1:
        errors.append(f"Inconsistent narration stem sample rates detected: {sorted(rates)}.")
    if len(channels_set) > 1:
        errors.append(f"Inconsistent narration stem channel counts detected: {sorted(channels_set)}.")

    return {
        "passed": not errors,
        "errors": errors,
        "warnings": warnings,
        "scene_reports": scene_reports,
    }
