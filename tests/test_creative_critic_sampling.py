from types import SimpleNamespace

from studio.agents.contracts import ContinuityBible, CreativeBible, ShotPlan, ShotSpec
from studio.agents.specialists.critic import _extract_sample_frames, run_film_critic
from studio.creative_qa import evaluate_creative_qa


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
