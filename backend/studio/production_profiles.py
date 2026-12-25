"""Shared, versioned server-owned editorial production profiles and capability resolver.

Separates:
- Editorial program limits (legacy 3–180s; short 30–60s 9:16; long 300–420s 16:9; cut 30–60s 9:16)
- Platform surface capabilities (YouTube Shorts <=180s, YouTube Standard, Instagram Reels)
- Individual scene/render execution guards (remain capped at 180s in motion_service / render_service)
"""

from __future__ import annotations

import os
from typing import Any, Literal

PRODUCTION_PROFILE_VERSION = "1.0.0"
CampaignFormat = Literal["short", "long", "cut"]

EDITORIAL_PROFILES: dict[str, dict[str, Any]] = {
    "short": {
        "kind": "short",
        "label": "Campaign Short",
        "duration_min_seconds": 30,
        "duration_max_seconds": 60,
        "aspect_ratio": "9:16",
        "default_surfaces": [
            {"platform": "youtube", "surface": "shorts"},
            {"platform": "instagram", "surface": "reels"},
        ],
        "allowed_surfaces": [
            {"platform": "youtube", "surface": "shorts"},
            {"platform": "instagram", "surface": "reels"},
        ],
        "execution_path": "standard_single_program",
        "requires_parent_spans": False,
        "notes": "Vertical 9:16 short (30–60s) for YouTube Shorts and Instagram Reels.",
    },
    "long": {
        "kind": "long",
        "label": "Campaign Long Video",
        "duration_min_seconds": 300,
        "duration_max_seconds": 420,
        "aspect_ratio": "16:9",
        "default_surfaces": [
            {"platform": "youtube", "surface": "standard"},
        ],
        "allowed_surfaces": [
            {"platform": "youtube", "surface": "standard"},
        ],
        "execution_path": "bounded_chapter_assembly",
        "requires_parent_spans": False,
        "notes": "Horizontal 16:9 program (5–7 min / 300–420s) for YouTube standard. Full-length Instagram delivery is disabled in ordinary campaign flow.",
    },
    "cut": {
        "kind": "cut",
        "label": "Campaign Vertical Cut",
        "duration_min_seconds": 30,
        "duration_max_seconds": 60,
        "aspect_ratio": "9:16",
        "default_surfaces": [
            {"platform": "instagram", "surface": "reels"},
        ],
        "allowed_surfaces": [
            {"platform": "instagram", "surface": "reels"},
            {"platform": "youtube", "surface": "shorts"},
        ],
        "execution_path": "parent_span_cut",
        "requires_parent_spans": True,
        "notes": "Independent 9:16 excerpt (30–60s) derived from a parent long master. Defaults to Instagram Reels.",
    },
}

LEGACY_PROFILE: dict[str, Any] = {
    "kind": "legacy",
    "label": "General Studio",
    "duration_min_seconds": 3,
    "duration_max_seconds": 180,
    "aspect_ratios": ["9:16", "16:9", "1:1"],
    "execution_path": "standard_single_program",
    "notes": "Unprofiled studio jobs retain 3–180s across 9:16, 16:9, and 1:1.",
}

MAX_SCENE_EXECUTION_SECONDS = 180


CHAPTER_RUNTIME = "web_canvas"
CHAPTER_RUNTIMES = (CHAPTER_RUNTIME, "manim", "remotion")


def long_execution_enabled() -> bool:
    """Feature gate keeping long-program job enqueue disabled until P3 assembly is enabled."""
    return os.environ.get("STUDIO_ENABLE_LONG_PROGRAMS") == "1"


def validate_editorial_window(kind: str, seconds: int | float, aspect: str) -> None:
    """Pure validator for campaign format editorial bounds and aspect ratio.

    Platform account eligibility and renderer limits are validated separately.
    """
    profile = EDITORIAL_PROFILES.get(kind)
    if profile is None:
        raise ValueError(f"Unsupported production profile kind '{kind}'. Expected one of: short, long, cut.")
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
        raise ValueError("target_duration_seconds must be a number.")
    lo = profile["duration_min_seconds"]
    hi = profile["duration_max_seconds"]
    if seconds < lo or seconds > hi:
        raise ValueError(
            f"Profile '{kind}' requires duration between {lo} and {hi} seconds (got {seconds}s). "
            "Duration is never truncated or silently rerouted."
        )
    expected_aspect = profile["aspect_ratio"]
    if aspect != expected_aspect:
        raise ValueError(
            f"Profile '{kind}' requires aspect ratio {expected_aspect} (got {aspect})."
        )


def validate_profiled_surfaces(kind: str, targets: list[Any]) -> None:
    """Reject destination platform/surface combinations disallowed for a campaign profile."""
    profile = EDITORIAL_PROFILES.get(kind)
    if profile is None:
        raise ValueError(f"Unsupported production profile kind '{kind}'.")
    if not targets:
        return
    allowed = {(s["platform"], s["surface"]) for s in profile["allowed_surfaces"]}
    for target in targets:
        platform = target.platform if hasattr(target, "platform") else target.get("platform")
        surface = target.surface if hasattr(target, "surface") else target.get("surface")
        if (platform, surface) not in allowed:
            allowed_label = ", ".join(f"{p}/{s}" for p, s in sorted(allowed))
            raise ValueError(
                f"Surface '{platform}/{surface}' is not allowed for profile '{kind}'. "
                f"Allowed surfaces: {allowed_label}."
            )


def default_targets_for_profile(kind: str, *, export_only: bool = True) -> list[dict[str, Any]]:
    profile = EDITORIAL_PROFILES[kind]
    return [
        {"platform": s["platform"], "surface": s["surface"], "export_only": export_only}
        for s in profile["default_surfaces"]
    ]


def capability_response(workspace_id: str, *, long_enabled: bool | None = None) -> dict[str, Any]:
    """Build the server-owned capability response for Create, Autopilot, and Usage UI."""
    is_long_enabled = long_execution_enabled() if long_enabled is None else bool(long_enabled)
    profiles = []
    for kind in ("short", "long", "cut"):
        spec = EDITORIAL_PROFILES[kind]
        if kind == "long":
            available = is_long_enabled
            reason = (
                None
                if is_long_enabled
                else "Long-form chapter assembly execution is gated until P3 verification is enabled (STUDIO_ENABLE_LONG_PROGRAMS=1). Draft preparation and quoting remain available."
            )
        else:
            available = True
            reason = None
        profiles.append(
            {
                "kind": spec["kind"],
                "label": spec["label"],
                "profile_version": PRODUCTION_PROFILE_VERSION,
                "duration_min_seconds": spec["duration_min_seconds"],
                "duration_max_seconds": spec["duration_max_seconds"],
                "aspect_ratio": spec["aspect_ratio"],
                "default_surfaces": spec["default_surfaces"],
                "allowed_surfaces": spec["allowed_surfaces"],
                "execution_path": spec["execution_path"],
                **({"chapter_runtime": CHAPTER_RUNTIME, "chapter_runtimes": list(CHAPTER_RUNTIMES)} if kind == "long" else {}),
                "execution_available": available,
                "unavailable_reason": reason,
                "draft_preparation_allowed": True,
                "requires_parent_spans": spec["requires_parent_spans"],
                "max_scene_execution_seconds": MAX_SCENE_EXECUTION_SECONDS,
                "notes": spec["notes"],
            }
        )
    return {
        "workspace_id": workspace_id,
        "profile_version": PRODUCTION_PROFILE_VERSION,
        "max_scene_execution_seconds": MAX_SCENE_EXECUTION_SECONDS,
        "legacy": LEGACY_PROFILE,
        "profiles": profiles,
    }
