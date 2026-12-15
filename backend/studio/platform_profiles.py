"""Versioned, server-owned Platform Profile Registry and multi-target OutputPlan resolver."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from .contracts import Error, digest
from .db import Account, OutputPlan, PlatformProfile, ProductionTarget, now, uid

VERIFIED_DATE = "2026-12-13"

BUILTIN_PLATFORM_PROFILES: list[dict[str, Any]] = [
    {
        "id": "instagram_reels@2026-09-28",
        "platform": "instagram",
        "surface": "reels",
        "spec_version": "2026-09-28",
        "effective_date": "2026-09-28",
        "last_verified_at": VERIFIED_DATE,
        "source_urls": [
            "https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-user/media",
        ],
        "accepted_constraints": {
            "containers": ["mp4", "mov"],
            "require_faststart": True,
            "no_edit_lists": True,
            "codecs": ["h264", "hevc"],
            "pixel_formats": ["yuv420p"],
            "progressive_scan": True,
            "closed_gop": True,
            "fps_min": 23.0,
            "fps_max": 60.0,
            "width_min": 320,
            "width_max": 1920,
            "aspect_ratio_min": 0.01,
            "aspect_ratio_max": 10.0,
            "video_bitrate_max_mbps": 25.0,
            "audio_codecs": ["aac"],
            "audio_sample_rate_max": 48000,
            "audio_channels": [1, 2],
            "audio_bitrate_recommended_kbps": 128,
            "duration_min_seconds": 3.0,
            "duration_max_seconds": 900.0,
            "max_file_bytes": 300 * 1024 * 1024,
        },
        "recommended_output": {
            "aspect_ratio": "9:16",
            "width": 1080,
            "height": 1920,
            "fps": 30,
            "codec": "h264",
            "crf": 20,
            "pixel_format": "yuv420p",
            "audio_codec": "aac",
            "audio_sample_rate": 48000,
            "audio_channels": 1,
            "audio_bitrate_kbps": 160,
            "label": "1080x1920 (9:16 vertical)",
        },
        "cover_rules": {
            "format": "jpeg",
            "max_file_bytes": 8 * 1024 * 1024,
            "color_space": "srgb",
            "recommended_aspect": "9:16",
            "feed_crop_aspect": "1:1",
        },
        "safe_zone_rules": {
            "top_pct": 14,
            "bottom_pct": 20,
            "left_pct": 6,
            "right_pct": 14,
            "guidance": "Keep titles, faces, and captions clear of the bottom 20% caption drawer and right 14% action icons.",
        },
        "account_requirements": {
            "oauth_required": True,
            "publish_adapter_available": True,
            "required_scopes": ["instagram_business_basic", "instagram_business_content_publish"],
            "eligible_account_types": ["BUSINESS", "MEDIA_CREATOR"],
            "privacy_options": ["public"],
            "caption_max_chars": 2200,
            "title_supported": False,
            "notes": "Instagram Reels must be published publicly; private visibility is rejected by Meta.",
        },
        "status": "active",
    },
    {
        "id": "youtube_shorts@2026-12-13",
        "platform": "youtube",
        "surface": "shorts",
        "spec_version": "2026-12-13",
        "effective_date": "2024-10-15",
        "last_verified_at": VERIFIED_DATE,
        "source_urls": [
            "https://support.google.com/youtube/answer/15424877",
            "https://support.google.com/youtube/answer/1722171",
        ],
        "accepted_constraints": {
            "containers": ["mp4", "mov"],
            "require_faststart": True,
            "no_edit_lists": True,
            "codecs": ["h264", "hevc", "vp9"],
            "pixel_formats": ["yuv420p"],
            "progressive_scan": True,
            "closed_gop": True,
            "fps_min": 24.0,
            "fps_max": 60.0,
            "width_min": 360,
            "width_max": 2160,
            "height_min": 360,
            "height_max": 3840,
            "aspect_ratios_eligible": ["9:16", "1:1"],
            "requires_square_or_vertical": True,
            "audio_codecs": ["aac", "opus"],
            "audio_sample_rate_recommended": 48000,
            "audio_channels": [1, 2],
            "duration_min_seconds": 1.0,
            "duration_max_seconds": 180.0,
            "max_file_bytes": 128 * 1024 * 1024,
        },
        "recommended_output": {
            "aspect_ratio": "9:16",
            "width": 1080,
            "height": 1920,
            "fps": 30,
            "codec": "h264",
            "crf": 20,
            "video_bitrate_mbps": 8.0,
            "pixel_format": "yuv420p",
            "audio_codec": "aac",
            "audio_sample_rate": 48000,
            "audio_channels": 2,
            "audio_bitrate_kbps": 160,
            "label": "1080x1920 (9:16 vertical, up to 3 min)",
        },
        "cover_rules": {
            "format": "jpeg",
            "recommended_aspect": "9:16",
            "notes": "Custom Shorts thumbnails are selected via YouTube Studio or frame offset.",
        },
        "safe_zone_rules": {
            "top_pct": 12,
            "bottom_pct": 22,
            "left_pct": 6,
            "right_pct": 14,
            "guidance": "Keep captions and subjects above the bottom 22% Shorts metadata shelf and left of the right 14% action buttons.",
        },
        "account_requirements": {
            "oauth_required": True,
            "publish_adapter_available": True,
            "required_scopes": [
                "https://www.googleapis.com/auth/youtube.upload",
                "https://www.googleapis.com/auth/youtube.readonly",
            ],
            "privacy_options": ["private", "unlisted", "public"],
            "title_max_chars": 100,
            "caption_max_chars": 5000,
            "notes": "Eligible square or vertical videos up to 3 minutes are classified as YouTube Shorts.",
        },
        "status": "active",
    },
    {
        "id": "youtube_standard@2026-12-13",
        "platform": "youtube",
        "surface": "standard",
        "spec_version": "2026-12-13",
        "effective_date": "2026-01-01",
        "last_verified_at": VERIFIED_DATE,
        "source_urls": [
            "https://support.google.com/youtube/answer/1722171",
            "https://support.google.com/youtube/answer/15424877",
        ],
        "accepted_constraints": {
            "containers": ["mp4"],
            "require_faststart": True,
            "no_edit_lists": True,
            "codecs": ["h264", "hevc", "vp9"],
            "pixel_formats": ["yuv420p"],
            "progressive_scan": True,
            "closed_gop": True,
            "fps_min": 24.0,
            "fps_max": 60.0,
            "width_min": 640,
            "width_max": 3840,
            "height_min": 360,
            "height_max": 2160,
            "aspect_ratios_eligible": ["16:9"],
            "requires_landscape": True,
            "audio_codecs": ["aac", "opus"],
            "audio_sample_rate_recommended": 48000,
            "audio_channels": [1, 2],
            "duration_min_seconds": 1.0,
            "duration_max_seconds": 43200.0,
            "max_file_bytes": 128 * 1024 * 1024,
        },
        "recommended_output": {
            "aspect_ratio": "16:9",
            "width": 1920,
            "height": 1080,
            "fps": 30,
            "codec": "h264",
            "crf": 19,
            "video_bitrate_mbps": 8.0,
            "pixel_format": "yuv420p",
            "audio_codec": "aac",
            "audio_sample_rate": 48000,
            "audio_channels": 2,
            "audio_bitrate_kbps": 192,
            "label": "1920x1080 (16:9 widescreen)",
        },
        "cover_rules": {
            "format": "jpeg",
            "recommended_aspect": "16:9",
            "width": 1280,
            "height": 720,
        },
        "safe_zone_rules": {
            "top_pct": 5,
            "bottom_pct": 12,
            "left_pct": 5,
            "right_pct": 5,
            "guidance": "Keep lower-third titles and subtitles above the bottom 12% player scrub bar.",
        },
        "account_requirements": {
            "oauth_required": True,
            "publish_adapter_available": True,
            "required_scopes": [
                "https://www.googleapis.com/auth/youtube.upload",
                "https://www.googleapis.com/auth/youtube.readonly",
            ],
            "privacy_options": ["private", "unlisted", "public"],
            "title_max_chars": 100,
            "caption_max_chars": 5000,
            "notes": "Standard 16:9 widescreen YouTube upload.",
        },
        "status": "active",
    },
    {
        "id": "tiktok_video@2026-12-13",
        "platform": "tiktok",
        "surface": "video",
        "spec_version": "2026-12-13",
        "effective_date": "2026-01-01",
        "last_verified_at": VERIFIED_DATE,
        "source_urls": [
            "https://developers.tiktok.com/docs/en/content-posting-api-media-transfer-guide",
            "https://developers.tiktok.com/docs/en/content-posting-api-get-started",
        ],
        "accepted_constraints": {
            "containers": ["mp4", "mov", "webm"],
            "codecs": ["h264", "hevc"],
            "pixel_formats": ["yuv420p"],
            "fps_min": 23.0,
            "fps_max": 60.0,
            "width_min": 360,
            "width_max": 4096,
            "height_min": 360,
            "height_max": 4096,
            "audio_codecs": ["aac"],
            "duration_min_seconds": 3.0,
            "duration_max_seconds": 600.0,
            "max_file_bytes": 4 * 1024 * 1024 * 1024,
        },
        "recommended_output": {
            "aspect_ratio": "9:16",
            "width": 1080,
            "height": 1920,
            "fps": 30,
            "codec": "h264",
            "crf": 20,
            "pixel_format": "yuv420p",
            "audio_codec": "aac",
            "audio_sample_rate": 48000,
            "audio_channels": 2,
            "audio_bitrate_kbps": 160,
            "label": "1080x1920 (9:16 vertical, export-only)",
        },
        "cover_rules": {"format": "jpeg", "recommended_aspect": "9:16"},
        "safe_zone_rules": {
            "top_pct": 12,
            "bottom_pct": 22,
            "left_pct": 6,
            "right_pct": 15,
            "guidance": "Reserve bottom 22% and right 15% for TikTok UI chrome.",
        },
        "account_requirements": {
            "oauth_required": True,
            "publish_adapter_available": False,
            "notes": "TikTok Content Posting API publisher is not connected in this release; export-only MP4 supported.",
        },
        "status": "export_only",
    },
    {
        "id": "linkedin_video@2026-12-13",
        "platform": "linkedin",
        "surface": "video",
        "spec_version": "2026-12-13",
        "effective_date": "2026-01-01",
        "last_verified_at": VERIFIED_DATE,
        "source_urls": [
            "https://www.linkedin.com/help/linkedin/answer/a1311816",
            "https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/videos-api?view=li-lms-2026-06",
        ],
        "accepted_constraints": {
            "containers": ["mp4", "mov"],
            "codecs": ["h264"],
            "pixel_formats": ["yuv420p"],
            "fps_min": 10.0,
            "fps_max": 60.0,
            "width_min": 256,
            "width_max": 4096,
            "height_min": 144,
            "height_max": 2304,
            "aspect_ratio_min": 0.416,
            "aspect_ratio_max": 2.4,
            "audio_codecs": ["aac"],
            "duration_min_seconds": 3.0,
            "duration_max_seconds": 900.0,
            "max_file_bytes": 5 * 1024 * 1024 * 1024,
        },
        "recommended_output": {
            "aspect_ratio": "16:9",
            "width": 1920,
            "height": 1080,
            "fps": 30,
            "codec": "h264",
            "crf": 20,
            "pixel_format": "yuv420p",
            "audio_codec": "aac",
            "audio_sample_rate": 48000,
            "audio_channels": 2,
            "audio_bitrate_kbps": 160,
            "label": "1920x1080 (16:9 widescreen, export-only)",
        },
        "cover_rules": {"format": "jpeg", "recommended_aspect": "16:9"},
        "safe_zone_rules": {
            "top_pct": 6,
            "bottom_pct": 10,
            "left_pct": 6,
            "right_pct": 6,
            "guidance": "Keep headlines and lower-thirds within 6% margins and above the 10% bottom player bar.",
        },
        "account_requirements": {
            "oauth_required": True,
            "publish_adapter_available": False,
            "notes": "LinkedIn Videos API publisher is not connected in this release; export-only MP4 supported.",
        },
        "status": "export_only",
    },
    {
        "id": "legacy_9x16@1.0.0",
        "platform": "legacy",
        "surface": "legacy_9x16",
        "spec_version": "1.0.0",
        "effective_date": "2026-12-11",
        "last_verified_at": "2026-12-11",
        "source_urls": [],
        "accepted_constraints": {
            "containers": ["mp4"],
            "codecs": ["h264"],
            "pixel_formats": ["yuv420p"],
            "fps_min": 24.0,
            "fps_max": 30.0,
            "width_min": 720,
            "width_max": 1080,
            "height_min": 1280,
            "height_max": 1920,
            "duration_min_seconds": 6.0,
            "duration_max_seconds": 90.0,
        },
        "recommended_output": {
            "aspect_ratio": "9:16",
            "width": 1080,
            "height": 1920,
            "fps": 30,
            "codec": "h264",
            "label": "Legacy 9:16 portrait",
        },
        "cover_rules": {"format": "jpeg"},
        "safe_zone_rules": {"top_pct": 10, "bottom_pct": 18, "left_pct": 6, "right_pct": 12},
        "account_requirements": {"oauth_required": False, "publish_adapter_available": False},
        "status": "legacy",
    },
]


def _profile_hash(row_dict: dict[str, Any]) -> str:
    payload = {
        k: row_dict[k]
        for k in (
            "id",
            "platform",
            "surface",
            "spec_version",
            "effective_date",
            "accepted_constraints",
            "recommended_output",
            "cover_rules",
            "safe_zone_rules",
            "account_requirements",
        )
    }
    return digest(payload)


def ensure_platform_profiles(session) -> dict[str, PlatformProfile]:
    """Idempotently seed versioned server-owned platform profiles."""
    existing = {row.id: row for row in session.scalars(select(PlatformProfile))}
    for entry in BUILTIN_PLATFORM_PROFILES:
        if entry["id"] in existing:
            continue
        row = PlatformProfile(
            id=entry["id"],
            platform=entry["platform"],
            surface=entry["surface"],
            spec_version=entry["spec_version"],
            effective_date=entry["effective_date"],
            last_verified_at=entry["last_verified_at"],
            source_urls=entry["source_urls"],
            accepted_constraints=entry["accepted_constraints"],
            recommended_output=entry["recommended_output"],
            cover_rules=entry["cover_rules"],
            safe_zone_rules=entry["safe_zone_rules"],
            account_requirements=entry["account_requirements"],
            status=entry["status"],
            profile_hash=_profile_hash(entry),
        )
        session.add(row)
        existing[row.id] = row
    session.flush()
    return existing


def profile_dict(row: PlatformProfile) -> dict[str, Any]:
    return {
        "id": row.id,
        "platform": row.platform,
        "surface": row.surface,
        "spec_version": row.spec_version,
        "effective_date": row.effective_date,
        "last_verified_at": row.last_verified_at,
        "source_urls": row.source_urls,
        "accepted_constraints": row.accepted_constraints,
        "recommended_output": row.recommended_output,
        "cover_rules": row.cover_rules,
        "safe_zone_rules": row.safe_zone_rules,
        "account_requirements": row.account_requirements,
        "status": row.status,
        "profile_hash": row.profile_hash,
    }


def list_platform_profiles(session, workspace_id: str, *, include_legacy: bool = False) -> list[dict[str, Any]]:
    profiles = ensure_platform_profiles(session)
    accounts = list(session.scalars(select(Account).where(Account.workspace_id == workspace_id)))
    by_platform: dict[str, list[dict[str, Any]]] = {}
    for acc in accounts:
        by_platform.setdefault(acc.platform, []).append(
            {
                "id": acc.id,
                "name": acc.name,
                "platform": acc.platform,
                "status": acc.status,
                "remote_account_id": acc.remote_account_id,
            }
        )
    items = []
    for row in profiles.values():
        if row.status == "legacy" and not include_legacy:
            continue
        p_accounts = by_platform.get(row.platform, [])
        ready_accounts = [a for a in p_accounts if a["status"] == "ready"]
        adapter_ok = bool(row.account_requirements.get("publish_adapter_available"))
        readiness = (
            "ready"
            if adapter_ok and ready_accounts
            else ("export_only" if not adapter_ok else "requires_connection")
        )
        items.append(
            profile_dict(row)
            | {
                "accounts": p_accounts,
                "ready_account_count": len(ready_accounts),
                "connection_readiness": readiness,
            }
        )
    order = {"instagram": 0, "youtube": 1, "tiktok": 2, "linkedin": 3, "legacy": 9}
    items.sort(key=lambda item: (order.get(item["platform"], 5), item["surface"]))
    return items


def resolve_profile(session, *, platform: str, surface: str, profile_id: str | None = None) -> PlatformProfile:
    profiles = ensure_platform_profiles(session)
    if profile_id:
        row = profiles.get(profile_id)
        if row is None or row.platform != platform or row.surface != surface:
            raise Error("PLATFORM_PROFILE_NOT_FOUND", f"Unsupported platform profile {profile_id}.", 422)
        return row
    candidates = [
        row
        for row in profiles.values()
        if row.platform == platform and row.surface == surface and row.status in {"active", "export_only", "legacy"}
    ]
    if not candidates:
        raise Error("PLATFORM_PROFILE_NOT_FOUND", f"No platform profile exists for {platform}/{surface}.", 422)
    candidates.sort(key=lambda r: r.effective_date, reverse=True)
    return candidates[0]


def validate_duration_for_profile(duration_seconds: float, profile: PlatformProfile) -> None:
    c = profile.accepted_constraints or {}
    min_s = c.get("duration_min_seconds")
    max_s = c.get("duration_max_seconds")
    if min_s is not None and duration_seconds < float(min_s):
        raise Error(
            "PLATFORM_CONSTRAINT_VIOLATION",
            f"{profile.platform}/{profile.surface} requires at least {min_s}s duration (requested {duration_seconds}s).",
            422,
        )
    if max_s is not None and duration_seconds > float(max_s):
        raise Error(
            "PLATFORM_CONSTRAINT_VIOLATION",
            f"{profile.platform}/{profile.surface} allows at most {max_s}s duration (requested {duration_seconds}s).",
            422,
        )


def resolve_target_dimensions(profile: PlatformProfile, primary_render: dict[str, Any]) -> tuple[int, int, str]:
    rec = profile.recommended_output or {}
    aspect = str(rec.get("aspect_ratio") or "9:16")
    base_w, base_h = int(primary_render["width"]), int(primary_render["height"])
    # Respect user quality tier (720p vs 1080p) while honoring target aspect ratio
    high_res = max(base_w, base_h) >= 1920
    if aspect == "16:9":
        return (1920, 1080, "16:9") if high_res else (1280, 720, "16:9")
    if aspect == "1:1":
        return (1080, 1080, "1:1") if high_res else (720, 720, "1:1")
    return (1080, 1920, "9:16") if high_res else (720, 1280, "9:16")


def build_render_fingerprint(
    *,
    source_version_sha: str,
    width: int,
    height: int,
    fps: int,
    codec: str,
    crf: int,
    narration: bool,
    caption: bool,
    music: str,
    aspect_ratio: str,
    safe_zone_burn_in: bool = False,
    safe_zone_rules: dict[str, Any] | None = None,
) -> str:
    """Content-addressed render fingerprint: identical bytes only when ALL render-affecting properties match."""
    payload = {
        "source_sha": source_version_sha,
        "width": int(width),
        "height": int(height),
        "fps": int(fps),
        "codec": codec,
        "crf": int(crf),
        "narration": bool(narration),
        "caption": bool(caption),
        "music": music,
        "aspect_ratio": aspect_ratio,
        "safe_zone_burn_in": bool(safe_zone_burn_in),
        "safe_zone_rules": safe_zone_rules if safe_zone_burn_in else None,
    }
    return digest(payload)


def determine_adaptation_strategy(
    *,
    canonical_width: int,
    canonical_height: int,
    target_width: int,
    target_height: int,
    needs_safe_zone_reflow: bool = False,
) -> str:
    if (canonical_width, canonical_height) == (target_width, target_height) and not needs_safe_zone_reflow:
        return "reuse_encode"
    canon_ratio = canonical_width / max(1, canonical_height)
    target_ratio = target_width / max(1, target_height)
    if abs(canon_ratio - target_ratio) < 0.05:
        return "transcode"
    # Aspect ratio genuinely diverges (e.g. 9:16 <-> 16:9): require source-level reflow!
    return "source_reflow"


def materialize_job_targets_and_plan(
    session,
    *,
    workspace_id: str,
    job_id: str,
    targets_input: list[dict[str, Any]],
    primary_render: dict[str, Any],
    duration_seconds: float,
    source_contract_hash: str,
    creative_plan_hash: str | None = None,
) -> tuple[list[ProductionTarget], OutputPlan]:
    """Create immutable ProductionTarget snapshots and deterministic OutputPlan for a job."""
    resolved_targets: list[ProductionTarget] = []
    plan_targets: list[dict[str, Any]] = []
    render_groups: dict[str, dict[str, Any]] = {}

    canon_w, canon_h = int(primary_render["width"]), int(primary_render["height"])
    fps = int(primary_render.get("fps", 30))
    codec = str(primary_render.get("codec", "h264"))
    crf = int(primary_render.get("crf", 22))
    narration = bool(primary_render.get("narration", True))
    caption = bool(primary_render.get("caption", True))
    music = str(primary_render.get("music", "auto"))

    for idx, item in enumerate(targets_input):
        profile = resolve_profile(
            session,
            platform=item["platform"],
            surface=item["surface"],
            profile_id=item.get("profile_id"),
        )
        validate_duration_for_profile(duration_seconds, profile)
        account_id = item.get("account_id")
        export_only = bool(item.get("export_only", False))
        if not profile.account_requirements.get("publish_adapter_available"):
            export_only = True
            account_id = None
        if account_id:
            account = session.get(Account, account_id)
            if account is None or account.workspace_id != workspace_id or account.platform != profile.platform:
                raise Error("PUBLISH_ACCOUNT_INVALID", "Selected publishing account does not match target platform.", 422)
        snap = profile_dict(profile)
        snap_hash = profile.profile_hash
        t_w, t_h, t_aspect = resolve_target_dimensions(profile, primary_render)
        strategy = determine_adaptation_strategy(
            canonical_width=canon_w,
            canonical_height=canon_h,
            target_width=t_w,
            target_height=t_h,
        )
        fp = build_render_fingerprint(
            source_version_sha=source_contract_hash,
            width=t_w,
            height=t_h,
            fps=fps,
            codec=codec,
            crf=crf,
            narration=narration,
            caption=caption,
            music=music,
            aspect_ratio=t_aspect,
        )
        target_row = ProductionTarget(
            id=uid(),
            workspace_id=workspace_id,
            job_id=job_id,
            platform_profile_id=profile.id,
            profile_snapshot=snap,
            profile_snapshot_hash=snap_hash,
            publish_account_id=account_id,
            export_only=export_only,
            desired_metadata=item.get("desired_metadata") or {},
            selection_order=idx,
            status="planned",
            created_at=now(),
            updated_at=now(),
        )
        session.add(target_row)
        resolved_targets.append(target_row)

        plan_entry = {
            "target_id": target_row.id,
            "platform": profile.platform,
            "surface": profile.surface,
            "profile_id": profile.id,
            "profile_snapshot_hash": snap_hash,
            "account_id": account_id,
            "export_only": export_only,
            "width": t_w,
            "height": t_h,
            "aspect_ratio": t_aspect,
            "fps": fps,
            "codec": codec,
            "crf": crf,
            "adaptation_strategy": strategy,
            "render_fingerprint": fp,
        }
        plan_targets.append(plan_entry)
        group = render_groups.setdefault(
            fp,
            {
                "render_fingerprint": fp,
                "width": t_w,
                "height": t_h,
                "aspect_ratio": t_aspect,
                "fps": fps,
                "codec": codec,
                "crf": crf,
                "adaptation_strategy": strategy,
                "target_ids": [],
            },
        )
        group["target_ids"].append(target_row.id)

    targets_hash = digest(
        [
            {
                "platform": t["platform"],
                "surface": t["surface"],
                "profile_snapshot_hash": t["profile_snapshot_hash"],
                "account_id": t["account_id"],
                "export_only": t["export_only"],
            }
            for t in plan_targets
        ]
    )
    plan_payload = {
        "schema_version": "1.0.0",
        "canonical_master": {"width": canon_w, "height": canon_h, "fps": fps, "codec": codec, "crf": crf},
        "targets": plan_targets,
        "render_groups": list(render_groups.values()),
        "unique_render_count": len(render_groups),
        "target_count": len(plan_targets),
        "reused_renders_count": max(0, len(plan_targets) - len(render_groups)),
    }
    plan_row = OutputPlan(
        id=uid(),
        workspace_id=workspace_id,
        job_id=job_id,
        source_contract_hash=source_contract_hash,
        creative_plan_hash=creative_plan_hash,
        targets_hash=targets_hash,
        plan_json=plan_payload,
        immutable_digest=digest({"source": source_contract_hash, "targets": targets_hash, "plan": plan_payload}),
        created_at=now(),
    )
    session.add(plan_row)
    session.flush()
    return resolved_targets, plan_row
