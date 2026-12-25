"""Independent vertical cuts derived from a parent master version with lineage cycle protection."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

from sqlalchemy import select

from .contracts import Error
from .db import CutSource, now, uid
from .media.program_assembly import count_decoded_video_frames, probe_media, sha256_file
from .production_profiles import validate_editorial_window


def _detect_cycle(session, workspace_id: str, parent_version_id: str, child_version_id: str) -> None:
    if parent_version_id == child_version_id:
        raise Error("CUT_LINEAGE_CYCLE", "A cut cannot reference itself as its parent version.", 409)
    visited = {child_version_id}
    cursor: str | None = parent_version_id
    while cursor is not None:
        if cursor in visited:
            raise Error("CUT_LINEAGE_CYCLE", "Circular cut lineage detected.", 409)
        visited.add(cursor)
        parent_cut = session.scalar(
            select(CutSource).where(
                CutSource.workspace_id == workspace_id,
                CutSource.child_version_id == cursor,
            )
        )
        cursor = parent_cut.parent_version_id if parent_cut else None


def create_cut_source(
    session,
    *,
    workspace_id: str,
    child_version_id: str,
    parent_version_id: str,
    parent_sha256: str,
    source_ranges: list[dict[str, int]],
    crop_spec: dict[str, Any] | None = None,
    caption_decisions: dict[str, Any] | None = None,
    narration_decisions: dict[str, Any] | None = None,
    cta_text: str | None = None,
    created_by: str | None = None,
) -> CutSource:
    if len(parent_sha256) != 64:
        raise Error("CUT_PARENT_HASH_INVALID", "parent_sha256 must be a 64-character hex digest.", 422)
    if not source_ranges:
        raise Error("CUT_RANGES_EMPTY", "Provide at least one ordered [start_ms, end_ms] range.", 422)
    total_ms = 0
    prev_end = -1
    for rng in source_ranges:
        s = int(rng["start_ms"])
        e = int(rng["end_ms"])
        if s < 0 or e <= s:
            raise Error("CUT_RANGE_INVALID", f"Invalid source range [{s}, {e}].", 422)
        if s < prev_end:
            raise Error("CUT_RANGES_UNORDERED", "Source ranges must be strictly ordered and non-overlapping.", 422)
        prev_end = e
        total_ms += e - s
    try:
        validate_editorial_window("cut", total_ms / 1000.0, "9:16")
    except ValueError as exc:
        raise Error("CUT_DURATION_INVALID", str(exc), 422) from None
    _detect_cycle(session, workspace_id, parent_version_id, child_version_id)

    row = CutSource(
        id=uid(),
        workspace_id=workspace_id,
        child_version_id=child_version_id,
        parent_version_id=parent_version_id,
        parent_sha256=parent_sha256,
        source_ranges=source_ranges,
        crop_spec=dict(crop_spec or {"mode": "center_crop", "target_aspect": "9:16"}),
        caption_decisions=dict(caption_decisions or {}),
        narration_decisions=dict(narration_decisions or {}),
        cta_text=cta_text,
        status="draft",
        needs_fresh_review=False,
        created_by=created_by,
        created_at=now(),
        updated_at=now(),
    )
    session.add(row)
    session.flush()
    return row


def flag_descendants_for_review(session, workspace_id: str, parent_version_id: str) -> list[str]:
    """When a parent master is revised, mark dependent unpublished cuts for fresh review."""
    from .db import Job, Publication, Version
    from .delivery import revoke_variant_approvals
    from .workflow import revoke_reviews

    flagged: list[str] = []
    rows = list(
        session.scalars(
            select(CutSource).where(
                CutSource.workspace_id == workspace_id,
                CutSource.parent_version_id == parent_version_id,
            )
        )
    )
    for row in rows:
        published = session.scalar(select(Publication.id).where(
            Publication.workspace_id == workspace_id, Publication.version_id == row.child_version_id,
            Publication.status == "published",
        ))
        if row.status != "published" and not published:
            version = session.get(Version, row.child_version_id)
            if version and version.provenance.get("cut_id") == row.id:
                child = session.get(Job, version.job_id)
                if child.workspace_id == workspace_id and child.active_version_id == version.id:
                    revoke_reviews(session, child)
                    revoke_variant_approvals(session, job_id=child.id)
                    if child.status == "approved":
                        child.status = "awaiting_review"
            row.needs_fresh_review = True
            row.updated_at = now()
            flagged.append(row.child_version_id)
    session.flush()
    return flagged


def extract_vertical_cut_mp4(
    parent_mp4: Path,
    output_mp4: Path,
    *,
    start_ms: int,
    end_ms: int,
    target_width: int = 360,
    target_height: int = 640,
    fps: int = 30,
    mode="center_crop", cues=(), cta="", logo=None,
) -> dict[str, Any]:
    """Extract a real 9:16 portrait child clip from a 16:9 parent master with trusted FFmpeg."""
    if start_ms < 0 or end_ms <= start_ms:
        raise ValueError("Cut end_ms must be greater than start_ms.")
    duration_s = (end_ms - start_ms) / 1000.0
    validate_editorial_window("cut", duration_s, "9:16")
    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    if output_mp4.exists():
        raise FileExistsError("Cut output already exists")
    tmp = output_mp4.with_suffix(f".{uid()}.tmp.mp4")
    from tempfile import TemporaryDirectory

    from .portrait import portrait_filters

    with TemporaryDirectory() as folder:
        inputs, graph = portrait_filters(Path(folder), target_width, target_height, fps,
                                         mode, cues, cta, duration_s, logo)
        return _encode(parent_mp4, output_mp4, start_ms, duration_s, target_width, target_height,
                       fps, tmp, inputs, graph)


def _encode(parent_mp4, output_mp4, start_ms, duration_s, target_width, target_height, fps, tmp, inputs, graph):
    cmd = [
        "ffmpeg",
        "-y",
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        f"{start_ms / 1000.0:.3f}",
        "-i",
        str(parent_mp4),
        *inputs, "-filter_complex", graph, "-map", "[out]", "-map", "0:a:0",
        "-t", f"{duration_s:.3f}",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-crf",
        "30",
        "-c:a",
        "aac",
        "-b:a",
        "96k",
        "-ar",
        "48000",
        "-ac",
        "2",
        "-movflags",
        "+faststart",
        str(tmp),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        if proc.returncode != 0:
            raise RuntimeError(f"Vertical cut extraction failed: {proc.stderr.strip()}")
        report = probe_media(tmp)
        video = [s for s in report["streams"] if s["codec_type"] == "video"]
        audio = [s for s in report["streams"] if s["codec_type"] == "audio"]
        frames = count_decoded_video_frames(tmp)
        if (len(video) != 1 or len(audio) != 1 or frames != round(duration_s * fps)
                or (video[0]["width"], video[0]["height"]) != (target_width, target_height)
                or abs(float(audio[0]["duration"]) - duration_s) > 1 / fps):
            raise ValueError("Cut timing, audio or geometry differs from the approved range")
        # Publish only validated bytes and never replace another writer's result.
        os.link(tmp, output_mp4)
    finally:
        tmp.unlink(missing_ok=True)
    return {
        "output_path": str(output_mp4),
        "output_sha256": sha256_file(output_mp4),
        "bytes": output_mp4.stat().st_size,
        "duration_seconds": round(float(report["format"]["duration"]), 4),
        "width": target_width,
        "height": target_height,
        "decoded_frames": frames,
        "ffprobe": report,
    }


def cut_dict(row: CutSource) -> dict[str, Any]:
    return {
        "id": row.id,
        "workspace_id": row.workspace_id,
        "child_version_id": row.child_version_id,
        "parent_version_id": row.parent_version_id,
        "parent_sha256": row.parent_sha256,
        "source_ranges": list(row.source_ranges),
        "crop_spec": dict(row.crop_spec or {}),
        "caption_decisions": dict(row.caption_decisions or {}),
        "narration_decisions": dict(row.narration_decisions or {}),
        "cta_text": row.cta_text,
        "status": row.status,
        "needs_fresh_review": row.needs_fresh_review,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def cut_evidence(pairs, start_ms, end_ms):
    result = []
    for pair in pairs:
        left, right = pair["final_in_ms"], pair["final_out_ms"]
        a, b = max(start_ms, left), min(end_ms, right)
        if a < b:
            result.append(pair | {
                "source_in_ms": pair["source_in_ms"] + a - left,
                "source_out_ms": pair["source_out_ms"] - (right - b),
                "final_in_ms": a - start_ms, "final_out_ms": b - start_ms,
                "partial": a != left or b != right,
            })
    return result


def parse_cut_vtt(body):
    import re
    from html import unescape

    def timestamp(value):
        if not re.fullmatch(r"\d{2,}:[0-5][0-9]:[0-5][0-9]\.\d{3}", value):
            raise Error("CUT_CAPTION_INVALID", "Invalid master subtitle timestamp.", 422)
        h, m, s, ms = map(int, re.split(r"[:.]", value))
        return ((h*60+m)*60+s)*1000+ms

    blocks = re.split(r"\n{2,}", body.replace("\r", "").strip())
    if blocks[0] != "WEBVTT":
        raise Error("CUT_CAPTION_INVALID", "Expected WebVTT captions.", 422)
    cues = []
    for block in blocks[1:]:
        times, _, text = block.partition("\n")
        a, _, b = times.partition(" --> ")
        cues.append((timestamp(a), timestamp(b), unescape(" ".join(text.split()))))
    return cues


def cut_cues(scenes, start_ms, end_ms, edits, *, source=None):
    from .media.composition import caption_cues

    cues = []
    if source is None:
        source = [(round(a*1000), round(b*1000), t) for a, b, t in caption_cues(scenes, [None]*len(scenes))]
    for start, end, text in source:
        a, b = max(start_ms, start), min(end_ms, end)
        if a < b:
            cues.append((a - start_ms, b - start_ms, text))
    if not isinstance(edits, list) or len(edits) > 120:
        raise Error("CUT_CAPTION_INVALID", "Supply up to 120 subtitle edits.", 422)
    previous = 0
    for edit in edits:
        if not isinstance(edit, dict):
            raise Error("CUT_CAPTION_INVALID", "Invalid subtitle.", 422)
        a, b, text = (edit.get(k) for k in ("start_ms", "end_ms", "text"))
        if (type(a) is not int or type(b) is not int or not previous <= a < b <= end_ms-start_ms
                or not isinstance(text, str) or not text.strip() or len(text) > 500):
            raise Error("CUT_CAPTION_INVALID", "Check subtitle times and text.", 422)
        previous = b
        cues = [(s, min(e, a), t) for s, e, t in cues if s < a] + [
            (a, b, " ".join(text.split()))
        ] + [(max(s, b), e, t) for s, e, t in cues if e > b]
    return cues


def render_cut(conf, session, row, parent, owner, actor_id):
    from html import escape
    from tempfile import TemporaryDirectory
    from uuid import UUID

    from .contracts import digest
    from .db import Artifact, Job, JobIdeaLink, Version
    from .delivery import materialize_delivery_set
    from .media.composition import vtt_time
    from .media.qa import validate_video
    from .storage import artifact_path, store_file

    if (owner.workspace_id != row.workspace_id or owner.id != parent.job_id or parent.id != row.parent_version_id
            or parent.sha256 != row.parent_sha256 or owner.active_version_id != parent.id or row.needs_fresh_review):
        raise Error("CUT_PARENT_CHANGED", "Refresh the current master before rendering.", 409)
    existing = session.get(Version, row.child_version_id)
    if existing:
        child = session.get(Job, existing.job_id)
        if child.workspace_id != row.workspace_id or existing.provenance.get("cut_id") != row.id:
            raise Error("CUT_CHILD_EXISTS", "Child identifier is in use.", 409)
        return child
    try:
        UUID(row.child_version_id)
    except ValueError:
        raise Error("CUT_ID_INVALID", "Use a UUID for the child version.", 422) from None
    if (row.status != "draft" or len(row.source_ranges) != 1 or row.crop_spec.get("mode") not in ("center_crop", "reflow_table")
            or row.caption_decisions.get("mode", "srt_only") not in ("srt_only", "burn_in") or row.narration_decisions):
        raise Error("CUT_MODE_UNSUPPORTED", "Select one supported range with subtitles and original audio.", 422)
    video = session.scalar(select(Artifact).where(Artifact.version_id == parent.id, Artifact.kind == "video"))
    if not video or video.sha256 != parent.sha256 or not video.storage_key.startswith(row.workspace_id + "/"):
        raise Error("CUT_PARENT_CHANGED", "Master artifact unavailable.", 409)
    source = artifact_path(conf, video.storage_key)
    if not source.is_file() or sha256_file(source) != parent.sha256:
        raise Error("CUT_PARENT_CHANGED", "Master digest mismatch.", 409)
    span = row.source_ranges[0]
    duration = (span["end_ms"] - span["start_ms"]) / 1000
    captions_art = session.scalar(select(Artifact).where(Artifact.version_id == parent.id, Artifact.kind == "captions"))
    original = None
    if captions_art:
        if not captions_art.storage_key.startswith(row.workspace_id + "/"):
            raise Error("CUT_PARENT_CHANGED", "Invalid caption scope.", 409)
        path = artifact_path(conf, captions_art.storage_key)
        if not path.is_file() or sha256_file(path) != captions_art.sha256:
            raise Error("CUT_PARENT_CHANGED", "Subtitle digest mismatch.", 409)
        original = parse_cut_vtt(path.read_text(encoding="utf-8-sig"))
    cues = cut_cues(parent.spec.get("scenes", []), **span, edits=row.caption_decisions.get("cues", []), source=original)
    lineage = cut_evidence(parent.provenance.get("evidence_pairs", []), **span)
    link = session.scalar(select(JobIdeaLink).where(JobIdeaLink.workspace_id == row.workspace_id,
                                                   JobIdeaLink.job_id == owner.id))
    settings = {"width": 360, "height": 640, "fps": 30, "codec": "h264", "music": "auto",
                "narration": owner.applied.get("render", {}).get("narration", True)}
    spec = {"duration_target_seconds": duration, "scenes": [
        {"id": f"cue-{i}", "start_seconds": a/1000, "end_seconds": b/1000, "caption_text": text}
        for i, (a, b, text) in enumerate(cues)]}
    with TemporaryDirectory() as directory:
        mp4, captions = Path(directory)/"video.mp4", Path(directory)/"captions.vtt"
        burn = row.caption_decisions.get("mode") == "burn_in"
        if burn and not cues:
            raise Error("CUT_CAPTION_INVALID", "Add subtitles before burning captions.", 422)
        report = extract_vertical_cut_mp4(source, mp4, **span, mode=row.crop_spec["mode"],
                                          logo=row.crop_spec.get("logo_png"), cues=cues if burn else (), cta=row.cta_text or "")
        qa = validate_video(mp4, settings, duration, speech_expected=settings["narration"])
        if row.crop_spec.get("logo_png"):
            from .portrait import canonical_logo

            qa["campaign_logo_sha256"] = canonical_logo("Ultrion Tech", row.crop_spec["logo_png"])["sha256"]
        qa["publication_blockers"] = list(parent.qa.get("publication_blockers") or [])
        if parent.provenance.get("evidence_pairs"):
            qa["publication_blockers"].append("Recheck evidence visibility in the portrait crop.")
        captions.write_text("WEBVTT\n\n" + "".join(
            f"{vtt_time(a/1000)} --> {vtt_time(b/1000)}\n{escape(text)}\n\n" for a, b, text in cues), encoding="utf8")
        child = Job(id=uid(), workspace_id=row.workspace_id, project_id=owner.project_id, user_id=actor_id,
                    idempotency_key="cut-"+row.id, request_hash=digest(cut_dict(row)), topic=owner.topic,
                    display_title=f"Cut · {owner.display_title or owner.topic or 'Master'}"[:200],
                    status="awaiting_review", active_version_id=row.child_version_id,
                    config={"entry_mode": "manual", "aspect_ratio": "9:16", "target_duration_seconds": duration,
                            "production_profile": {"kind": "cut"}, "stage3": {"destination_account_ids": []}},
                    applied={"render": settings, "aspect_ratio": "9:16"}, spec=spec, research=parent.research)
        session.add(child)
        session.flush()
        if link:
            session.add(JobIdeaLink(workspace_id=row.workspace_id, job_id=child.id, campaign_id=link.campaign_id,
                                    idea_id=link.idea_id, idea_revision_id=link.idea_revision_id))
        version = Version(id=row.child_version_id, job_id=child.id, number=1, sha256=report["output_sha256"],
                          spec=spec, research=parent.research, qa=qa, metadata_={"title": child.display_title},
                          provenance={"cut_id": row.id, "parent_version_id": parent.id, "parent_sha256": parent.sha256,
                                      "source_ranges": row.source_ranges, "crop": row.crop_spec,
                                      "evidence_lineage": lineage, "cta_text": row.cta_text})
        session.add(version)
        session.flush()
        for kind, path, mime in [("video", mp4, "video/mp4"), ("captions", captions, "text/vtt")]:
            key = f"{row.workspace_id}/{uid()}"
            sha, size = store_file(conf, key, path)
            session.add(Artifact(version_id=version.id, kind=kind, storage_key=key, sha256=sha, size=size,
                                 mime=mime, filename=path.name))
        session.flush()
        materialize_delivery_set(conf, session, job=child, version=version, allow_rerender=False)
        row.status, row.updated_at = "rendered", now()
        return child
