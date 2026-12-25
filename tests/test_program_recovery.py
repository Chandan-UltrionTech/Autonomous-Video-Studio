"""P3 recovery tests: chapter reuse after interrupt, narration invalidation, and stale worker fencing."""

from __future__ import annotations

import pytest
from studio.contracts import Error
from studio.program_plan import LeaseCoordinator, build_program_plan, reusable_chapters


def _plan_with_narrations(narrations: dict[str, str]):
    bounds = [
        ("ch1", 0, 30_000),
        ("ch2", 30_000, 90_000),
        ("ch3", 90_000, 210_000),
        ("ch4", 210_000, 300_000),
        ("ch5", 300_000, 360_000),
        ("ch6", 360_000, 390_000),
    ]
    return build_program_plan(
        program_id="l1-recovery",
        fps=30,
        width=640,
        height=360,
        raw_chapters=[
            {
                "chapter_id": cid,
                "ordinal": idx,
                "label": cid,
                "source_beats": [f"beat-{idx}"],
                "start_ms": s,
                "end_ms": e,
                "narration_text": narrations[cid],
            }
            for idx, (cid, s, e) in enumerate(bounds, start=1)
        ],
    )


def test_interrupt_after_chapter_3_reuses_completed_outputs_and_narration_edit_invalidates_only_changed():
    base_narrations = {f"ch{i}": f"Original narration for chapter {i}" for i in range(1, 7)}
    plan1 = _plan_with_narrations(base_narrations)

    # Simulate worker crash after completing chapters 1, 2, 3
    completed = {"ch1": "sha-ch1", "ch2": "sha-ch2", "ch3": "sha-ch3"}
    reused, dirty = reusable_chapters(plan1, plan1, completed)
    assert reused == ["ch1", "ch2", "ch3"]
    assert dirty == ["ch4", "ch5", "ch6"]

    # After all 6 complete, edit narration on chapter 2 only
    all_done = {f"ch{i}": f"sha-ch{i}" for i in range(1, 7)}
    edited_narrations = dict(base_narrations)
    edited_narrations["ch2"] = "Updated narration for chapter 2"
    plan2 = _plan_with_narrations(edited_narrations)
    reused2, dirty2 = reusable_chapters(plan1, plan2, all_done)
    assert reused2 == ["ch1", "ch3", "ch4", "ch5", "ch6"]
    assert dirty2 == ["ch2"]


def test_expired_lease_recovery_fences_superseded_worker_from_double_master_commit():
    coord = LeaseCoordinator(operation_id="op-l1-001")
    epoch1 = coord.acquire("worker-1")
    # Worker 1 stalls; lease expires and worker 2 recovers the same operation ID
    epoch2 = coord.acquire("worker-2")
    assert epoch2 > epoch1

    # Superseded worker 1 attempts to commit its master and is fenced
    with pytest.raises(Error) as exc_info:
        coord.commit_master("worker-1", epoch1, {"sha256": "a" * 64})
    assert exc_info.value.code == "STALE_WORKER_FENCED"
    assert coord.master_committed is None

    # Active worker 2 promotes the single immutable master
    promoted = coord.commit_master("worker-2", epoch2, {"sha256": "b" * 64})
    assert promoted["sha256"] == "b" * 64
    assert promoted["operation_id"] == "op-l1-001"

    # Second commit attempt fails closed
    with pytest.raises(Error) as exc_info2:
        coord.commit_master("worker-2", epoch2, {"sha256": "c" * 64})
    assert exc_info2.value.code == "MASTER_ALREADY_COMMITTED"

def test_long_chapter_requests_are_local_and_bounded():
    from studio.agents.specialists.video_coder import chapter_spec

    spec = {"duration_target_seconds": 390, "scenes": [
        {"id": c.chapter_id, "start_seconds": c.start_ms / 1000, "end_seconds": c.end_ms / 1000}
        for c in _plan_with_narrations({f"ch{i}": "text" for i in range(1, 7)}).chapters
    ]}
    requests = [chapter_spec(spec, scene) for scene in spec["scenes"]]
    assert [r["duration_target_seconds"] for r in requests] == [30, 60, 120, 90, 60, 30]
    assert all(len(r["scenes"]) == 1 and r["scenes"][0]["start_seconds"] == 0 for r in requests)
    with pytest.raises(Error, match="180"):
        chapter_spec(spec, {"start_seconds": 0, "end_seconds": 390})


def test_managed_long_runtime_lock(monkeypatch):
    from studio.agents.specialists.video_coder import require_chapter_runtime

    monkeypatch.delenv("STUDIO_ENABLE_LONG_PROGRAMS", raising=False)
    with pytest.raises(Error):
        require_chapter_runtime({"runtime": "web_canvas"}, True)
    monkeypatch.setenv("STUDIO_ENABLE_LONG_PROGRAMS", "1")
    require_chapter_runtime({"runtime": "web_canvas"}, True)
    for lock, ready in [({}, True), ({"runtime": "remotion"}, True), ({"runtime": "web_canvas"}, False)]:
        with pytest.raises(Error):
            require_chapter_runtime(lock, ready)


@pytest.mark.parametrize("engine", ["manim", "remotion"])
def test_long_motion_requires_matching_isolated_runtime_and_chapters(monkeypatch, engine):
    import json
    from types import SimpleNamespace

    from studio import runtime_adapters
    from studio.agents.specialists.video_coder import chapter_plan, require_chapter_runtime, validate_motion_chapters
    from studio.media import motion

    monkeypatch.setenv("STUDIO_ENABLE_LONG_PROGRAMS", "1")
    image = "sha256:"+"a"*64
    probe = SimpleNamespace(available=True, evidence={"image": image})
    monkeypatch.setattr(runtime_adapters, "available_runtimes", lambda: {engine: probe})
    lock = {"runtime": engine, "probe": {"image": image}}
    monkeypatch.setattr(motion, "isolated_runtime", lambda: None)
    with pytest.raises(Error, match="runsc"):
        require_chapter_runtime(lock, False)
    monkeypatch.setattr(motion, "isolated_runtime", lambda: "runsc")
    assert require_chapter_runtime(lock, False) == engine
    with pytest.raises(Error, match="changed"):
        require_chapter_runtime({"runtime": engine, "probe": {"image": "other"}}, True)
    spec = {"duration_target_seconds": 390, "scenes": [
        {"id": c.chapter_id, "start_seconds": c.start_ms / 1000, "end_seconds": c.end_ms / 1000}
        for c in _plan_with_narrations({f"ch{i}": "text" for i in range(1, 7)}).chapters
    ]}
    plan = chapter_plan(SimpleNamespace(id="l1", config={"target_duration_seconds": 390}), spec,
                        {"width": 640, "height": 360, "fps": 30}, {})
    assert len(plan.chapters) == 6
    with pytest.raises(Error, match="ordered"):
        validate_motion_chapters(spec, {})
    ids = [s["id"] for s in spec["scenes"]]
    validate_motion_chapters(spec, {"avs-scenes.json": json.dumps({"schema_version": "1.0.0", "scene_ids": ids})})
    with pytest.raises(Error, match="ordered"):
        validate_motion_chapters(spec, {"avs-scenes.json": json.dumps({"schema_version": "1.0.0", "scene_ids": ids[::-1]})})
