from types import SimpleNamespace

from studio.agents.contracts import ContinuityBible, CreativeBible, EvidenceLedger, ShotPlan, ShotSpec
from studio.agents.specialists.screenwriter import run_screenwriter
from studio.agents.specialists.storyboard import translate_to_video_spec_and_brief


def test_configured_dialogue_survives_screenwriting_and_coding_handoff(monkeypatch):
    job = SimpleNamespace(
        id="job", project_id="project", workspace_id="workspace", topic="Moonlight shop", revision=None,
        config={"genre": "fictional_comedy", "target_duration_seconds": 6},
        applied={
            "storyboard_wire_version": "2.0", "evidence_policy": "fiction",
            "render": {"width": 720, "height": 1280, "fps": 24},
            "voice_selection": {"speaker_cast": {"lumi": {}, "clerk": {}}},
        },
    )
    bible = CreativeBible(
        job_id=job.id, title="Moonlight shop", audience="General", purpose="Comic reveal", main_message="Moonlight is borrowed",
        tone="playful", visual_language="twilight", narrative_approach="setup and payoff", animation_style="mascot",
    )
    ledger = EvidenceLedger(topic=job.topic)
    expected_dialogue = [
        {"speaker_id": "lumi", "text": "One moon, please.", "direction": "Bright request."},
        {"speaker_id": "clerk", "text": "Do you have a bag?", "direction": "Deadpan."},
    ]

    def invoke(**kwargs):
        scene_schema = kwargs["output_schema"]["properties"]["scenes"]["items"]
        assert scene_schema["properties"]["dialogue"]["items"]["properties"]["speaker_id"]["enum"] == ["clerk", "lumi"]
        return "agent-run", {
            "title": "Moonlight shop", "hook": "One moon, please.", "story_beats": ["Request", "Payoff"],
            "scenes": [{
                "id": "scene-1", "start_seconds": 0, "end_seconds": 6, "purpose": "Comic reveal",
                "narration": "This placeholder is not spoken.", "emotional_tone": "playful",
                "source_claim_ids": [], "dialogue": expected_dialogue,
            }],
        }, {}

    monkeypatch.setattr("studio.agents.specialists.screenwriter.save_creative_artifact", lambda *_, **__: SimpleNamespace(id="screenplay"))
    monkeypatch.setattr("studio.agents.specialists.screenwriter.emit_graph_event", lambda *_, **__: None)
    runtime = SimpleNamespace(production_run_id="production", invoke_structured_specialist=invoke)
    _, screenplay = run_screenwriter(
        None, runtime=runtime, job=job, creative_bible=bible, creative_bible_id="director",
        ledger=ledger, evidence_ledger_id="ledger", model_policy={},
    )
    shot = ShotSpec(
        shot_id="shot-1", scene_id="scene-1", start_frame=0, duration_frames=144,
        visual_direction="Two figures at the counter", camera="wide", composition="balanced",
        animation="raise a hand", transition="cut", caption_text="Placeholder",
    )
    spec, brief = translate_to_video_spec_and_brief(
        job=job, creative_bible=bible, ledger=ledger, continuity=ContinuityBible(), screenplay=screenplay,
        shot_plan=ShotPlan(fps=24, width=720, height=1280, total_frames=144, shots=[shot]),
        suggested_title="Moonlight shop", suggested_caption="A fictional scene.",
    )
    assert spec["scenes"][0]["dialogue"] == expected_dialogue
    assert spec["scenes"][0]["narration"] == "One moon, please. Do you have a bag?"
    assert spec["scenes"][0]["caption_text"] == spec["scenes"][0]["narration"]
    assert "Dialogue (clerk): Do you have a bag? | Performance: Deadpan." in brief
