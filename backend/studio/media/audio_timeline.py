"""Audio timeline contract and measured audio analysis (speech durations, onsets, tempo) for cue synchronization.

The timeline lists cues by role (speech, dialogue, music, sfx, foley, ambience, silence) on the canonical sample
clock with asset/version hashes and rights, visual anchors and mix envelopes. Analysis is deterministic DSP over the
actual PCM; it reports measurements, never subjective quality (LUFS or onsets do not establish performance quality).
"""

from __future__ import annotations

import array
import math
import wave
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..contracts import Error, digest

SAMPLE_RATE = 48_000
ROLES = ("speech", "dialogue", "music", "sfx", "foley", "ambience", "silence")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Cue(_Strict):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,63}$")
    role: Literal[ROLES]  # type: ignore[valid-type]
    scene_id: str
    start_sample: int = Field(ge=0)
    end_sample: int = Field(gt=0)
    asset_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    library_version_id: str | None = None
    rights: str | None = None
    gain_db: float = Field(default=0, ge=-60, le=12)
    pan: float = Field(default=0, ge=-1, le=1)
    fade_in_ms: int = Field(default=0, ge=0, le=10_000)
    fade_out_ms: int = Field(default=0, ge=0, le=10_000)
    speaker: str | None = None
    direction: str = Field(default="", max_length=300)
    visual_anchor: str | None = Field(default=None, max_length=120)

    @model_validator(mode="after")
    def _consistent(self):
        if self.end_sample <= self.start_sample:
            raise ValueError(f"Cue {self.id} ends before it starts.")
        if self.role != "silence" and (self.asset_sha256 is None or not self.rights):
            raise ValueError(f"Cue {self.id} needs an exact asset hash and a rights basis.")
        if self.role in {"speech", "dialogue"} and not self.speaker:
            raise ValueError(f"Speech cue {self.id} needs a speaker or voice configuration.")
        return self


class AudioTimeline(_Strict):
    schema_version: Literal["1.0.0"] = "1.0.0"
    sample_rate: Literal[48000] = SAMPLE_RATE
    total_samples: int = Field(gt=0)
    cues: list[Cue]
    beat_grid: list[int] = Field(default_factory=list)  # sample positions of measured beats, if music is used

    @model_validator(mode="after")
    def _bounds(self):
        ids = [c.id for c in self.cues]
        if len(ids) != len(set(ids)):
            raise ValueError("Cue ids must be unique.")
        for cue in self.cues:
            if cue.end_sample > self.total_samples:
                raise ValueError(f"Cue {cue.id} runs past the timeline.")
        speech = sorted((c for c in self.cues if c.role in {"speech", "dialogue"}), key=lambda c: c.start_sample)
        for a, b in zip(speech, speech[1:]):
            if b.start_sample < a.end_sample and a.speaker == b.speaker:
                raise ValueError(f"Speaker {a.speaker} overlaps between {a.id} and {b.id}.")
        return self

    def stem_fingerprints(self) -> dict[str, str]:
        """Per scene and role: an audio-only edit invalidates just its stems, not the visuals."""
        groups: dict[str, list] = {}
        for cue in self.cues:
            groups.setdefault(f"{cue.scene_id}:{cue.role}", []).append(cue.model_dump(mode="json"))
        return {key: digest(value) for key, value in sorted(groups.items())}


def parse_timeline(data: dict) -> AudioTimeline:
    try:
        return AudioTimeline.model_validate(data)
    except ValueError as exc:
        raise Error("AUDIO_TIMELINE_INVALID", f"Audio timeline failed validation: {exc}"[:600], 422) from None


def read_mono(path: Path) -> tuple[array.array, int]:
    with wave.open(str(path), "rb") as wav:
        if wav.getsampwidth() != 2:
            raise Error("AUDIO_INVALID", "Analysis expects 16-bit PCM WAV.", 422)
        channels, rate, frames = wav.getnchannels(), wav.getframerate(), wav.readframes(wav.getnframes())
    pcm = array.array("h", frames)
    if channels > 1:
        pcm = array.array("h", (sum(pcm[i:i + channels]) // channels for i in range(0, len(pcm), channels)))
    return pcm, rate


def envelope(pcm: array.array, hop: int) -> list[float]:
    return [math.sqrt(sum(x * x for x in pcm[i:i + hop]) / max(1, len(pcm[i:i + hop]))) / 32768.0
            for i in range(0, len(pcm), hop)]


def onsets(path: Path, *, hop: int = 480, threshold: float = 1.6) -> dict:
    """Energy-flux onset detection with adaptive threshold. Returns onset times in seconds."""
    pcm, rate = read_mono(path)
    env = envelope(pcm, hop)
    flux = [max(0.0, env[i] - env[i - 1]) for i in range(1, len(env))]
    window = 10
    found = []
    for i, value in enumerate(flux):
        local = flux[max(0, i - window): i + window + 1]
        mean = sum(local) / len(local)
        if value > threshold * mean and value > 0.01 and value == max(local):
            t = (i + 1) * hop / rate
            if not found or t - found[-1] > 0.05:
                found.append(round(t, 4))
    return {"onsets_seconds": found, "hop_seconds": hop / rate, "duration_seconds": len(pcm) / rate}


def tempo(path: Path, *, hop: int = 480, min_bpm: float = 60, max_bpm: float = 180) -> dict:
    """Autocorrelation tempo estimate over the onset-strength envelope."""
    pcm, rate = read_mono(path)
    env = envelope(pcm, hop)
    strength = [max(0.0, env[i] - env[i - 1]) for i in range(1, len(env))]
    fps = rate / hop
    best, best_lag = 0.0, None
    for lag in range(int(fps * 60 / max_bpm), int(fps * 60 / min_bpm) + 1):
        score = sum(strength[i] * strength[i - lag] for i in range(lag, len(strength)))
        if score > best:
            best, best_lag = score, lag
    if best_lag is None or best <= 0:
        return {"bpm": None, "confidence": 0.0}
    energy = sum(s * s for s in strength) or 1.0
    return {"bpm": round(60 * fps / best_lag, 1), "confidence": round(min(1.0, best / energy), 3)}


def speech_span(path: Path, *, hop: int = 480, floor_db: float = -40) -> dict:
    """Measured voiced span (first/last frame above floor) used to fit narration before locking animation timing."""
    pcm, rate = read_mono(path)
    env = envelope(pcm, hop)
    limit = 10 ** (floor_db / 20)
    voiced = [i for i, v in enumerate(env) if v > limit]
    if not voiced:
        return {"voiced": False, "start_seconds": None, "end_seconds": None, "duration_seconds": len(pcm) / rate}
    return {"voiced": True, "start_seconds": voiced[0] * hop / rate, "end_seconds": (voiced[-1] + 1) * hop / rate,
            "duration_seconds": len(pcm) / rate}


def match_sfx(anchors, events):
    """Only attribute an isolated transient to one unambiguous shot anchor."""
    from bisect import bisect_left, bisect_right

    times = sorted(a["expected"] for a in anchors)
    events = sorted(events)

    def nearby(values, center):
        return bisect_left(values, center - 0.5), bisect_right(values, center + 0.5)

    result = []
    for anchor in anchors:
        left, right = nearby(events, anchor["expected"])
        actual = None
        if right - left == 1:
            low, high = nearby(times, events[left])
            if high - low == 1:
                actual = events[left]
        result.append({**anchor, "actual": actual})
    return result


def align_to_beats(times: list[float], beats: list[float], tolerance: float = 0.12) -> list[dict]:
    """Report how visual event anchors line up with measured beats (for edit/cut synchronization QA)."""
    report = []
    for t in times:
        nearest = min(beats, key=lambda b: abs(b - t)) if beats else None
        report.append({"event_seconds": t, "nearest_beat": nearest,
                       "offset_seconds": None if nearest is None else round(t - nearest, 4),
                       "aligned": nearest is not None and abs(t - nearest) <= tolerance})
    return report
