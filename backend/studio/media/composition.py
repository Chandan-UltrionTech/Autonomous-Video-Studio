from __future__ import annotations

import math
import re

TEMPLATE_ID = "studio-vector"
TEMPLATE_VERSION = "1.0.0"
STYLE_IDS = ("motion_graphics", "mascot", "doodle", "comics")
MOTIFS = ("orbit", "network", "signal", "comparison", "timeline", "focus")
ACCENTS = {
    "amber": "#ffba62",
    "sky": "#86d7ff",
    "mint": "#99ecc1",
    "rose": "#ff9eb0",
    "violet": "#d5afff",
}
COMPOSITION_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["schema_version", "template_id", "template_version", "scenes"],
    "properties": {
        "schema_version": {"type": "string", "const": "1.0.0"},
        "template_id": {"type": "string", "const": TEMPLATE_ID},
        "template_version": {"type": "string", "const": TEMPLATE_VERSION},
        "scenes": {
            "type": "array",
            "minItems": 1,
            "maxItems": 36,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["scene_id", "motif", "accent", "headline"],
                "properties": {
                    "scene_id": {"type": "string", "minLength": 1, "maxLength": 64},
                    "motif": {"type": "string", "enum": list(MOTIFS)},
                    "accent": {"type": "string", "enum": list(ACCENTS)},
                    "headline": {"type": "string", "minLength": 1, "maxLength": 72},
                },
            },
        },
    },
}


def text_value(value: str, limit: int) -> str:
    plain = "".join(
        c
        for c in str(value)[:limit]
        if c.isprintable() or c.isspace() or c in "\u200c\u200d"
    )
    return " ".join(plain.split())


def validate_plan(spec: dict, plan: dict | None) -> dict:
    ids = [scene["id"] for scene in spec["scenes"]]
    if plan is None:
        scenes = []
        for index, scene in enumerate(spec["scenes"]):
            headline = spec["hook"] if index == 0 else scene["purpose"]
            scenes.append(
                {
                    "scene_id": scene["id"],
                    "motif": MOTIFS[index % len(MOTIFS)],
                    "accent": tuple(ACCENTS)[index % len(ACCENTS)],
                    "headline": text_value(headline, 72) or spec["title"][:72],
                }
            )
        return {
            "schema_version": "1.0.0",
            "template_id": TEMPLATE_ID,
            "template_version": TEMPLATE_VERSION,
            "scenes": scenes,
        }

    if not isinstance(plan, dict) or set(plan) != set(COMPOSITION_SCHEMA["required"]):
        raise ValueError("Invalid composition fields")
    expected = ("1.0.0", TEMPLATE_ID, TEMPLATE_VERSION)
    if (
        tuple(
            plan[key] for key in ("schema_version", "template_id", "template_version")
        )
        != expected
    ):
        raise ValueError("Unsupported composition version")
    scenes = plan["scenes"]
    if not isinstance(scenes, list) or len(scenes) != len(ids):
        raise ValueError("A composition must cover every scene")
    for scene in scenes:
        if not isinstance(scene, dict) or set(scene) != {
            "scene_id",
            "motif",
            "accent",
            "headline",
        }:
            raise ValueError("Invalid scene composition fields")
        if not all(isinstance(value, str) for value in scene.values()):
            raise ValueError("Scene composition values must be text")
        if scene["motif"] not in MOTIFS or scene["accent"] not in ACCENTS:
            raise ValueError("Unsupported scene motif or accent")
        if len(scene["headline"]) > 72 or not scene["headline"].strip():
            raise ValueError("Scene headlines must be between 1 and 72 characters")
    if sorted(scene["scene_id"] for scene in scenes) != sorted(ids):
        raise ValueError("Composition scene IDs must match the video timeline")
    return plan


def validate_timeline(spec: dict, fps: int) -> list[tuple[int, int]]:
    scenes = spec["scenes"]
    duration = spec["duration_target_seconds"]
    if (
        not isinstance(duration, (int, float))
        or not math.isfinite(duration)
        or not 1 <= duration <= 600
    ):
        raise ValueError("Render duration must be between 1 and 600 seconds")
    if not 1 <= len(scenes) <= 36:
        raise ValueError("Render requires 1 to 36 scenes")
    ids = [scene["id"] for scene in scenes]
    if len(ids) != len(set(ids)) or any(
        not re.fullmatch(r"[^\x00-\x1f]{1,64}", scene_id) for scene_id in ids
    ):
        raise ValueError(
            "Render requires unique nonempty scene IDs up to 64 characters"
        )
    ranges = []
    previous_end = 0.0
    for scene in scenes:
        start, end = scene["start_seconds"], scene["end_seconds"]
        if not all(
            isinstance(t, (int, float)) and math.isfinite(t) for t in (start, end)
        ):
            raise ValueError("Scene boundaries must be finite numbers")
        if abs(start - previous_end) > 1e-5 or end <= start:
            raise ValueError(
                "Timeline must be contiguous with positive scene durations"
            )
        first, past_last = frame_index(start, fps), frame_index(end, fps)
        if first >= past_last:
            raise ValueError("Every scene must span at least one frame")
        ranges.append((first, past_last))
        previous_end = end
    if abs(previous_end - duration) > 1e-5:
        raise ValueError("Scene timeline does not end at the requested duration")
    return ranges


def frame_index(seconds: float, fps: int) -> int:
    return math.floor(seconds * fps + 0.5)


def caption_cues(
    scenes: list[dict], speech_durations: list[float | None]
) -> list[tuple[float, float, str]]:
    cues = []
    for scene, speech_duration in zip(scenes, speech_durations, strict=True):
        start = scene["start_seconds"]
        slot = scene["end_seconds"] - start
        spoken_span = min(slot, speech_duration) if speech_duration else slot
        words = text_value(
            scene.get("caption_text") or scene.get("narration", ""), 1800
        ).split()
        chunks: list[str] = []
        line = ""
        for word in words:
            if line and len(line) + len(word) + 1 > 48:
                chunks.append(line)
                line = ""
            line = f"{line} {word}" if line else word
        if line:
            chunks.append(line)
        total = max(1, sum(map(len, chunks)))
        elapsed = 0
        for chunk in chunks:
            end = elapsed + len(chunk)
            cues.append(
                (
                    start + spoken_span * elapsed / total,
                    start + spoken_span * end / total,
                    chunk,
                )
            )
            elapsed = end
    return cues


def vtt_time(seconds: float) -> str:
    millis = round(seconds * 1_000)
    minutes, millis = divmod(millis, 60_000)
    hours, minutes = divmod(minutes, 60)
    secs, millis = divmod(millis, 1000)
    return f"{hours:02}:{minutes:02}:{secs:02}.{millis:03}"
