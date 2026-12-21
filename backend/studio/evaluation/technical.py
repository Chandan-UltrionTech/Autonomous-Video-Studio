"""Supplement native or partial reviews with measured, timestamped technical evidence."""
import hashlib
import math
import subprocess

from ..media.audio import run_local
from .review import AVReview, Finding, Interval


def extract_review_audio(video, audio, duration):
    """Decode the final mux, including any timing and gain changes made at assembly."""
    if not 0 < duration <= 3600:
        return False
    try:
        result = run_local([
            "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist", "file", "-threads", "2",
            "-i", str(video), "-map", "0:a:0", "-vn", "-sn", "-dn", "-map_metadata", "-1",
            "-ac", "2", "-ar", "48000", "-c:a", "pcm_s16le", "-t", str(duration), "-f", "wav", str(audio),
        ], timeout=90)
        return result.returncode == 0 and audio.stat().st_size >= (duration - min(0.5, duration * 0.05)) * 192000
    except (OSError, subprocess.TimeoutExpired):
        return False


def measure_scenes(video, scenes, duration, audio_info):
    """Sample a validated local render. Never credit sparse samples as full video coverage."""
    evidence = [dict(scene, measured_cues=[
        item for item in audio_info.get("sfx_alignment", [])
        if item["scene_id"] == scene["id"] and item["actual"] is not None
    ]) for scene in scenes]
    rate, stride = 4, 32 * 18
    if len(scenes) < 2:
        return evidence, None
    if not 0 < duration <= 3600:
        return evidence, "Repeated scene scan exceeded the local duration limit."
    try:
        result = run_local([
            "ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file", "-threads", "2",
            "-i", str(video), "-an", "-vf", f"fps={rate},scale=32:18:flags=area,format=gray",
            "-frames:v", str(math.ceil(duration * rate)), "-f", "rawvideo", "pipe:1",
        ], timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return evidence, "Repeated scene scan unavailable."
    data = result.stdout
    if result.returncode or len(data) < math.floor(duration * rate) * stride:
        return evidence, "Repeated scene scan incomplete."
    for scene in evidence:
        start = math.ceil(scene["start_seconds"] * rate)
        end = math.floor(scene["end_seconds"] * rate)
        if start < 0 or end - start < 4 or end * stride > len(data):
            continue
        samples = data[start * stride:end * stride]
        if len({samples[i:i+stride] for i in range(0, len(samples), stride)}) >= 3:
            scene["frame_sequence_sha256"] = hashlib.sha256(samples).hexdigest()
    return evidence, None


def technical_findings(analysis, scenes, duration):
    results = []

    def add(start, end, criterion, message, repair):
        start, end = max(0, start), min(duration, end)
        if start >= end:
            return
        ids = [s["id"] for s in scenes if s["start_seconds"] < end and s["end_seconds"] > start]
        results.append(Finding(start_seconds=start, end_seconds=end, criterion=criterion, severity="major",
                               scene_ids=ids[:12], observation=message, repair_class=repair,
                               modality="technical", confidence=1))

    for item in analysis.get("black_segments", []):
        if item["start"] <= 0.05 and item["end"] >= 0.2:
            add(item["start"], item["end"], "hook", "Opening frames decode as black.", "scene_code")
    if (analysis.get("true_peak_dbtp") or 0) > 0:
        add(0, duration, "audio", "True peak exceeds 0 dBTP. Reduce mix gain.", "audio_mix")
    seen = set()
    for scene in scenes:
        first, last = scene["start_seconds"], scene["end_seconds"]
        if scene.get("frame_sequence_sha256"):
            fingerprint = scene["frame_sequence_sha256"]
            if fingerprint in seen and not scene.get("intentional_repeat"):
                add(first, last, "editing", "Sampled frames match an earlier scene at 4 fps.", "scene_code")
            seen.add(fingerprint)
        if not scene.get("intended_hold"):
            for hold in analysis.get("near_static_intervals", []):
                start, end = max(first, hold["start_seconds"]), min(last, hold["end_seconds"])
                if end - start >= 1.5:
                    add(start, end, "motion", "Near-static frames. Check narrative intent before editing.", "none")
                    results[-1].severity = "info"
        for cue in scene.get("measured_cues", []):
            offset = round(cue["actual"] - cue["expected"], 4)
            if abs(offset) > 0.12:
                add(first, last, "sync", f"Effect onset differs from its anchor by {offset * 1000:+.0f} ms.", "timing")
        if scene.get("speech_expected") and any(q["start_seconds"] <= first + 0.05 and q["end_seconds"] >= last - 0.05
                                                for q in analysis.get("quiet_intervals", [])):
            add(first, last, "intelligibility", "Speech expected but the scene is silent.", "audio_regenerate")
    return results


def supplement(review, analysis, scenes):
    findings = technical_findings(analysis, scenes, review.duration_seconds)
    if not findings:
        return review
    intervals = [Interval(start_seconds=f.start_seconds, end_seconds=f.end_seconds, modality="technical") for f in findings]
    return AVReview.model_validate(review.model_dump() | {"findings": review.findings + findings,
                                                          "effective_coverage": review.effective_coverage + intervals})
