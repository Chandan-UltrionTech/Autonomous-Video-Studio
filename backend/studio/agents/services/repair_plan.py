"""Choose scene-local repair only when the available evidence supports it."""


def plan_source_repair(report, scene_ids, *, scene_parallel):
    findings = [
        finding for finding in report.objective_failures + report.subjective_judgments
        if finding.repair_route in {"source_code", "scene_regenerate", "audio"}
    ]
    permitted = set(scene_ids)
    focused = {identifier for finding in findings for identifier in finding.affected_scene_ids if identifier in permitted}
    whole_project = any(not (set(finding.affected_scene_ids) & permitted) for finding in findings)
    targets = sorted(focused) if scene_parallel and focused and not whole_project else []
    summary = " ".join(
        f"{finding.summary} "
        + (f"Observed at {', '.join(f'{value:.3f}s' for value in finding.evidence_timestamps_seconds)}. "
           if finding.evidence_timestamps_seconds else "")
        + (finding.proposed_repair or "")
        for finding in findings[:3]
    ).strip()
    return {
        "target_scene_ids": targets,
        "reuse_unaffected_scenes": bool(targets and len(targets) < len(permitted)),
        "repair_audio": any(finding.repair_route == "audio" for finding in findings),
        "guidance": summary,
    }


def narration_targets(plan, scene_ids):
    """Keep visual-only and mix-only findings outside the speech broker's paid work."""
    affected = {sid for item in plan if item["repair_class"] == "audio_regenerate"
                for sid in item["scene_ids"]}
    return [sid for sid in scene_ids if sid in affected]
