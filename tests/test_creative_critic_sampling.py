import base64
import shutil
import subprocess
from types import SimpleNamespace

import pytest
from studio.agents.contracts import ContinuityBible, CreativeBible, ShotPlan, ShotSpec
from studio.agents.specialists.critic import _extract_sample_frames, run_film_critic
from studio.contracts import Error
from studio.creative_qa import evaluate_creative_qa
from studio.media.qa import validate_video
from studio.storage import file_hash


def test_critic_samples_opening_middle_and_closing_shots(tmp_path, monkeypatch):
    video = tmp_path / "render.mp4"
    video.touch()
    shots = [
        ShotSpec(
            shot_id=f"shot-{index}", scene_id="scene-1", start_frame=index * 48, duration_frames=48,
            visual_direction="action", camera="wide", composition="center", animation="turn",
            transition="cut", caption_text="caption",
        )
        for index in range(10)
    ]
    plan = ShotPlan(fps=24, width=720, height=1280, total_frames=480, shots=shots)
    seeks = []

    def decode_fixture(command, **kwargs):
        seeks.append(float(command[command.index("-ss") + 1]))
        return SimpleNamespace(returncode=0, stdout=b"test frame bytes")

    monkeypatch.setattr("studio.agents.specialists.critic.subprocess.run", decode_fixture)
    frames = _extract_sample_frames(video, plan)
    assert seeks == [1, 5, 9, 11, 15, 19]
    assert [float(frame["description"].split()[1][:-2]) for frame in frames] == seeks
    assert "shot-9" in frames[-1]["description"]


def test_hard_cuts_are_an_observation_without_an_automatic_repair():
    timeline = {"tracks": [{"kind": "video", "clips": [{}, {}]}], "transitions": [{"kind": "cut"}]}
    result = evaluate_creative_qa(technical_qa={"passed": True}, timeline=timeline)
    assert any(row["dimension"] == "editing_observation" and row["status"] == "info"
               for row in result["measured_findings"])
    assert all(row["op"] != "change_transition" for row in result["repair_suggestions"])


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="FFmpeg required")
@pytest.mark.parametrize("budget_limited", [False, True])
def test_ordered_critic_decodes_opening_and_cut_and_reports_partial_coverage(tmp_path, monkeypatch, budget_limited):
    video = tmp_path / "cut.mp4"
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=red:s=320x320:r=24:d=1",
        "-f", "lavfi", "-i", "color=blue:s=320x320:r=24:d=1",
        "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0", "-c:v", "libx264", "-threads", "1", str(video),
    ], check=True, timeout=30)
    plan = ShotPlan(fps=24, width=320, height=320, total_frames=48, shots=[
        ShotSpec(shot_id=f"shot-{i}", scene_id=f"scene-{i}", start_frame=(i - 1) * 24, duration_frames=24,
                 visual_direction="action", camera="wide", composition="center", animation="turn",
                 transition="cut", caption_text="") for i in (1, 2)
    ])
    job = SimpleNamespace(id="job", workspace_id="ws", project_id="project", attempt=1, config={}, spec={},
                          applied={"critique_evidence_version": "1.2.0"})
    bible = CreativeBible(job_id="job", title="T", audience="A", purpose="P", main_message="M",
                          tone="T", visual_language="V", narrative_approach="N", animation_style="mascot")
    monkeypatch.setattr("studio.agents.specialists.critic.save_creative_artifact", lambda *_, **__: SimpleNamespace(id="artifact"))
    monkeypatch.setattr("studio.agents.specialists.critic.emit_graph_event", lambda *_, **__: None)

    def invoke(**kwargs):
        images = {item["asset_id"]: base64.b64decode(item["image_url"].split(",", 1)[1])
                  for item in kwargs["vision_images"]}
        assert list(images) == ["render_frame_0", "render_frame_3", "render_frame_23", "render_frame_24",
                                "render_frame_27", "render_frame_47"]
        assert all(pixels.startswith(b"\x89PNG") for pixels in images.values())
        assert images["render_frame_0"] == images["render_frame_23"] != images["render_frame_24"]
        assert kwargs["input_hashes"]["reviewed_video"] == file_hash(video)
        if budget_limited:
            raise Error("QUOTA_EXCEEDED", "The job budget cannot cover this specialist request.", 402)
        return "run", {"overall_verdict": "revise", "subjective_judgments": [{
            "issue_id": "cut", "severity": "warning", "summary": "The cut needs a match on action.",
            "criterion": "editing", "confidence": 0.8,
            "evidence": "The focal point shifts at the cut.", "proposed_repair": "Align both focal points.",
            "repair_route": "source_code", "affected_scene_ids": [], "sample_ids": ["render_frame_23", "render_frame_24"],
        }]}, {"model": "fixture"}

    runtime = SimpleNamespace(production_run_id="production", invoke_structured_specialist=invoke,
                              start_agent_run=lambda *_, **__: "local-run", finish_agent_run=lambda *_, **__: None)
    _, report = run_film_critic(
        None, runtime=runtime, job=job, technical_qa={"passed": True, "ffprobe": {"streams": [{"codec_type": "video"}]}},
        video_path=video, creative_bible=bible, continuity=ContinuityBible(), shot_plan=plan,
        model_policy={"critic": {"capabilities": {"vision": True}}}, enable_multimodal=True, repair_cycle=1,
    )
    assert report.overall_verdict == "human_review_required"
    assert report.coverage.audio == "absent"
    assert report.coverage.full_av_review is False
    assert report.coverage.video_sha256 == file_hash(video)
    if budget_limited:
        assert report.analysis_basis == "deterministic_metrics_only"
        assert report.coverage.budget_limited and report.coverage.samples == []
        assert report.subjective_judgments == []
    else:
        assert report.analysis_basis == "ordered_frame_samples"
        assert report.subjective_judgments[0].affected_scene_ids == ["scene-1", "scene-2"]
        assert report.subjective_judgments[0].criterion == "editing"
        assert report.subjective_judgments[0].confidence == 0.8


def test_critic_binds_repair_evidence_to_rendered_sample_metadata(tmp_path, monkeypatch):
    shot = ShotSpec(shot_id="shot-1", scene_id="scene-1", start_frame=0, duration_frames=48,
                    visual_direction="action", camera="wide", composition="center", animation="turn",
                    transition="cut", caption_text="caption")
    plan = ShotPlan(fps=24, width=720, height=1280, total_frames=48, shots=[shot])
    frame = {"asset_id": "sample-1", "scene_id": "scene-1", "shot_id": "shot-1", "sample_seconds": "1.0000",
             "description": "At 1 second.", "image_url": "data:image/png;base64,fixture"}
    monkeypatch.setattr("studio.agents.specialists.critic._extract_sample_frames", lambda *_: [frame])
    monkeypatch.setattr("studio.agents.specialists.critic.save_creative_artifact", lambda *_, **__: SimpleNamespace(id="artifact"))
    monkeypatch.setattr("studio.agents.specialists.critic.emit_graph_event", lambda *_, **__: None)
    job = SimpleNamespace(id="job", workspace_id="ws", project_id="project", attempt=1, config={}, spec={},
                          applied={"storyboard_wire_version": "2.0"})
    bible = CreativeBible(job_id="job", title="T", audience="A", purpose="P", main_message="M",
                          tone="T", visual_language="V", narrative_approach="N", animation_style="mascot")

    def invoke(**kwargs):
        items = kwargs["output_schema"]["properties"]["subjective_judgments"]["items"]
        assert items["properties"]["sample_ids"]["items"]["enum"] == ["sample-1"]
        return "run", {"overall_verdict": "revise", "subjective_judgments": [{
            "issue_id": "caption", "severity": "warning", "summary": "Caption overlaps the subject.",
            "evidence": "Overlap at the supplied sample.", "proposed_repair": "Move title to safe zone.",
            "repair_route": "source_code", "affected_scene_ids": ["unobserved-scene"], "sample_ids": ["sample-1"],
        }]}, {"model": "fixture"}

    runtime = SimpleNamespace(production_run_id="production", invoke_structured_specialist=invoke)
    _, report = run_film_critic(
        None, runtime=runtime, job=job, technical_qa={"passed": True}, video_path=tmp_path / "unused.mp4",
        creative_bible=bible, continuity=ContinuityBible(), shot_plan=plan,
        model_policy={"critic": {"capabilities": {"vision": True}}}, enable_multimodal=True,
    )
    finding = report.subjective_judgments[0]
    assert report.schema_version == "1.1.0"
    assert report.affected_scene_ids == ["scene-1"]
    assert finding.affected_shot_ids == ["shot-1"]
    assert finding.evidence_timestamps_seconds == [1.0]


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="FFmpeg required")
def test_technical_qa_measures_loudness_and_timestamps_a_quiet_beat(tmp_path):
    video = tmp_path / "quiet-beat.mp4"
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=red:s=320x320:r=24:d=2",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=2",
        "-af", "volume=0:enable='between(t,0.5,1.25)'", "-c:v", "libx264", "-threads", "1",
        "-c:a", "aac", str(video),
    ], check=True, timeout=30)
    report = validate_video(video, {"width": 320, "height": 320, "fps": 24, "codec": "h264",
                                    "narration": False, "music": "auto"}, 2)
    assert report["passed"], report["errors"]
    analysis = report["analysis"]
    assert analysis["full_decode"]
    assert -45 < analysis["integrated_loudness_lufs"] < 0
    assert -30 < analysis["true_peak_dbtp"] < 0
    interval, = analysis["quiet_intervals"]
    assert interval["start_seconds"] == pytest.approx(0.5, abs=0.05)
    assert interval["end_seconds"] == pytest.approx(1.25, abs=0.05)


def test_near_static_and_quiet_intervals_are_measured_without_rejecting_holds(tmp_path):
    import shutil
    import subprocess

    import pytest
    from studio.media.qa import validate_video

    if not shutil.which("ffmpeg"):
        pytest.skip("Requires FFmpeg")
    path = tmp_path / "hold.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=blue:s=360x640:r=24:d=2",
                    "-f", "lavfi", "-i", "anullsrc=r=48000:d=2", "-c:v", "libx264", "-c:a", "aac",
                    str(path)], check=True, timeout=20)
    qa = validate_video(path, {"codec": "h264", "width": 360, "height": 640, "fps": 24, "narration": False, "music": "off"}, 2)
    assert qa["passed"], qa["errors"]
    hold, = qa["analysis"]["near_static_intervals"]
    assert hold["start_seconds"] == 0 and hold["end_seconds"] == 2
    assert hold["quiet_overlap_seconds"] > 1.95
