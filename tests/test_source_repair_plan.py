from studio.agents.contracts import CritiqueFinding, CritiqueReport
from studio.agents.services.repair_plan import plan_source_repair


def test_repair_fences_invalid_scenes_and_preserves_unaffected_sources():
    issue = CritiqueFinding(
        issue_id="caption", category="subjective_creative", severity="warning",
        summary="Caption overlap.", evidence="Sample evidence.", repair_route="source_code",
        affected_scene_ids=["intro", "foreign"], evidence_timestamps_seconds=[1.25],
    )
    report = CritiqueReport(overall_verdict="revise", subjective_judgments=[issue])
    plan = plan_source_repair(report, ["intro", "outro"], scene_parallel=True)
    assert plan["target_scene_ids"] == ["intro"]
    assert plan["reuse_unaffected_scenes"]
    assert "1.250s" in plan["guidance"]
    assert plan_source_repair(report, ["intro", "outro"], scene_parallel=False)["target_scene_ids"] == []
    report.objective_failures.append(issue.model_copy(update={"affected_scene_ids": []}))
    assert plan_source_repair(report, ["intro", "outro"], scene_parallel=True)["target_scene_ids"] == []
