"""P3 tests: validated 390s L1 program plan, real 11,700-frame fixture MP4 assembly, and negative cases."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from campaign_fixture import L1_CHAPTERS, _l1_raw_chapters
from studio.media.program_assembly import (
    assemble_program,
    cleanup_abandoned_temps,
    generate_fixture_chapter_mp4,
    sha256_file,
)
from studio.program_plan import build_program_plan, quantize_ms_to_frame


def test_l1_reference_clock_and_boundaries():
    bounds_ms = [0, 30000, 90000, 210000, 300000, 360000, 390000]
    frames = [quantize_ms_to_frame(t, 30) for t in bounds_ms]
    assert frames == [0, 900, 2700, 6300, 9000, 10800, 11700]
    assert sum(b - a for a, b in zip(frames, frames[1:])) == 11700

    plan = build_program_plan(program_id="l1-ref", raw_chapters=_l1_raw_chapters(), fps=30, width=640, height=360)
    assert plan.total_duration_ms == 390_000
    assert plan.total_frames == 11_700
    assert [c.end_frame for c in plan.chapters] == [900, 2700, 6300, 9000, 10800, 11700]

    # 300s and 420s valid boundaries
    p300 = build_program_plan(
        program_id="b-300",
        raw_chapters=[
            {"chapter_id": "a", "start_ms": 0, "end_ms": 150_000},
            {"chapter_id": "b", "start_ms": 150_000, "end_ms": 300_000},
        ],
    )
    assert p300.total_frames == 9000
    p420 = build_program_plan(
        program_id="b-420",
        raw_chapters=[
            {"chapter_id": "a", "start_ms": 0, "end_ms": 140_000},
            {"chapter_id": "b", "start_ms": 140_000, "end_ms": 280_000},
            {"chapter_id": "c", "start_ms": 280_000, "end_ms": 420_000},
        ],
    )
    assert p420.total_frames == 12_600

    # Reject unplanned hole
    with pytest.raises(ValueError, match="Unplanned gap"):
        build_program_plan(
            program_id="gap",
            raw_chapters=[
                {"chapter_id": "a", "start_ms": 0, "end_ms": 150_000},
                {"chapter_id": "b", "start_ms": 151_000, "end_ms": 300_000},
            ],
        )

    # Reject oversized single chapter (>180s bounded renderer guard)
    with pytest.raises(ValueError, match="bounded per-chapter"):
        build_program_plan(
            program_id="huge",
            raw_chapters=[
                {"chapter_id": "a", "start_ms": 0, "end_ms": 200_000},
                {"chapter_id": "b", "start_ms": 200_000, "end_ms": 300_000},
            ],
        )

    # Reject double-counted overlap
    with pytest.raises(ValueError, match="Double-counted overlap"):
        build_program_plan(
            program_id="overlap",
            raw_chapters=[
                {"chapter_id": "a", "start_ms": 0, "end_ms": 150_000},
                {"chapter_id": "b", "start_ms": 148_000, "end_ms": 300_000, "transition_overlap_ms": 1000},
            ],
        )

    # Reject over-budget plan
    with pytest.raises(ValueError, match="exceeds max budget"):
        build_program_plan(
            program_id="budget",
            raw_chapters=_l1_raw_chapters(),
            estimated_cost_usd=15.0,
            max_budget_usd=5.0,
        )


def test_real_l1_390s_fixture_assembly_and_negative_cases(tmp_path, campaign_master):
    master_path, plan, chapter_media, report = campaign_master
    work_dir = tmp_path / "negative"
    assert master_path.is_file()
    assert report["total_frames"] == 11700
    assert report["av_delta_seconds"] <= 1 / plan.fps

    unsigned = dict(chapter_media)
    unsigned["ch1"] = dict(unsigned["ch1"])
    del unsigned["ch1"]["sha256"]
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        assemble_program(plan, unsigned, tmp_path / "unsigned.mp4", work_dir=work_dir)
    assert not (tmp_path / "unsigned.mp4").exists()

    # Negative case 1: missing audio stream rejected
    no_audio_path = tmp_path / "ch1-silent.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-nostdin", "-hide_banner", "-loglevel", "error",
            "-i", chapter_media["ch1"]["path"], "-an", "-c:v", "copy", str(no_audio_path),
        ],
        check=True,
    )
    bad_media = dict(chapter_media)
    bad_media["ch1"] = {"ordinal": 1, "path": str(no_audio_path), "sha256": sha256_file(no_audio_path)}
    with pytest.raises(ValueError, match="missing required audio stream"):
        assemble_program(plan, bad_media, tmp_path / "bad1.mp4", work_dir=work_dir)

    # Negative case 2: out-of-order chapters rejected
    ooo_media = dict(chapter_media)
    ooo_media["ch2"] = dict(ooo_media["ch2"], ordinal=3)
    with pytest.raises(ValueError, match="Out-of-order"):
        assemble_program(plan, ooo_media, tmp_path / "bad2.mp4", work_dir=work_dir)

    # Negative case 3: corrupt file rejected
    corrupt = tmp_path / "corrupt.mp4"
    corrupt.write_bytes(b"not a real mp4 file" * 10)
    corrupt_media = dict(chapter_media)
    corrupt_media["ch3"] = {"ordinal": 3, "path": str(corrupt), "sha256": sha256_file(corrupt)}
    with pytest.raises(ValueError, match="ffprobe failed"):
        assemble_program(plan, corrupt_media, tmp_path / "bad3.mp4", work_dir=work_dir)

    # Abandoned temp cleanup removes only .tmp.mp4 files, leaves chapters untouched
    stale_tmp = work_dir / "abandoned.tmp.mp4"
    stale_tmp.write_bytes(b"partial")
    removed = cleanup_abandoned_temps(work_dir)
    assert removed == ["abandoned.tmp.mp4"]
    assert not stale_tmp.exists()
    assert Path(chapter_media["ch1"]["path"]).is_file()


def test_verified_scene_join(tmp_path):
    from studio.media.program_assembly import join_scene_visuals

    plan = build_program_plan(program_id="ordered", raw_chapters=_l1_raw_chapters(), fps=30, width=640, height=360)
    media = {}
    for cid, _, start, end, color, tone in reversed(L1_CHAPTERS):
        media[cid] = generate_fixture_chapter_mp4(tmp_path / f"{cid}.mp4", width=640, height=360,
                                                fps=30, duration_seconds=(end-start)/1000, color=color, tone_hz=tone)
    video, thumb = join_scene_visuals(plan, media, tmp_path / "joined")
    assert video.is_file() and thumb.stat().st_size
    media["ch2"]["sha256"] = "0"*64
    with pytest.raises(ValueError, match="digest"):
        join_scene_visuals(plan, media, tmp_path / "tampered")
