"""Candidate registration and selection with a fenced best-candidate pointer.

Rule (initial, calibration required): mandatory technical/rights/security gates first; compare only candidates with
compatible rubric version and full native coverage; prefer the challenger only when it improves the comparable
weighted score by at least ``min_improvement`` without new critical/major regressions. Ambiguity keeps the incumbent
(director mode may ask the user). Never overwrite candidates; the pointer moves with compare-and-set on its fence.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func, select

from ..contracts import Error
from ..db import BestCandidatePointer, ProductionCandidate, lock_row, now, uid
from .review import RUBRIC_VERSION, AVReview

MIN_IMPROVEMENT = 0.2


@dataclass(frozen=True)
class Decision:
    selected_id: str
    changed: bool
    reason: str
    detail: dict


def register_candidate(session, *, workspace_id: str, production_run_id: str, job_id: str, video_sha256: str,
                       source_manifest_sha256: str, runtime: str, technical_qa: dict, parent_id: str | None = None,
                       stem_hashes: dict | None = None, scene_hashes: dict | None = None, costs: dict | None = None,
                       video_storage_key: str | None = None) -> ProductionCandidate:
    iteration = 1 + (session.scalar(select(func.max(ProductionCandidate.iteration)).where(
        ProductionCandidate.production_run_id == production_run_id)) or 0)
    valid = bool(technical_qa.get("passed")) and not technical_qa.get("rights_blockers") and not technical_qa.get("security_blockers")
    row = ProductionCandidate(id=uid(), workspace_id=workspace_id, production_run_id=production_run_id, job_id=job_id,
                              iteration=iteration, parent_candidate_id=parent_id, source_manifest_sha256=source_manifest_sha256,
                              video_sha256=video_sha256, video_storage_key=video_storage_key, stem_hashes=stem_hashes or {},
                              scene_hashes=scene_hashes or {}, runtime=runtime, technical_qa=technical_qa, evaluations=[],
                              costs=costs or {}, disposition="valid" if valid else "invalid", created_at=now())
    session.add(row)
    session.flush()
    return row


def attach_review(session, candidate: ProductionCandidate, review: AVReview) -> None:
    if review.candidate_sha256 != candidate.video_sha256:
        raise Error("ARTIFACT_INVALID", "The review was produced for a different video digest.", 409)
    candidate.evaluations = [*candidate.evaluations, review.model_dump(mode="json")]
    session.flush()


def _comparable(review: dict | None) -> float | None:
    if not review or review.get("rubric_version") != RUBRIC_VERSION or not review.get("full_av_review"):
        return None
    return AVReview.model_validate(review).weighted_score()


def _serious(review: dict | None) -> int:
    return sum(1 for f in (review or {}).get("findings", []) if f["severity"] in {"critical", "major"})


def compare(incumbent: ProductionCandidate | None, challenger: ProductionCandidate, *,
            min_improvement: float = MIN_IMPROVEMENT, requested_defect: str | None = None) -> tuple[bool, str, dict]:
    if challenger.disposition != "valid":
        return False, "challenger_failed_mandatory_gates", {}
    if incumbent is None or incumbent.disposition not in {"valid", "selected"}:
        return True, "first_valid_candidate", {}
    a, b = (incumbent.evaluations or [None])[-1], (challenger.evaluations or [None])[-1]
    sa, sb = _comparable(a), _comparable(b)
    detail = {"incumbent_score": sa, "challenger_score": sb, "incumbent_serious": _serious(a), "challenger_serious": _serious(b)}
    if sa is None or sb is None:
        return False, "evaluations_not_comparable", detail
    if requested_defect and b and any(f["criterion"] == requested_defect and f["severity"] in {"critical", "major"}
                                      for f in b["findings"]):
        return False, "requested_defect_not_fixed", detail
    # A new critical audio defect cannot be offset by removing an unrelated visual defect.
    remaining = [f for f in a["findings"] if f["severity"] in {"critical", "major"}]
    for defect in sorted(b["findings"], key=lambda f: f["severity"] != "critical"):
        if defect["severity"] not in {"critical", "major"}:
            continue
        previous = next((f for f in remaining if f["criterion"] == defect["criterion"]
                         and (defect["severity"] == "major" or f["severity"] == "critical")
                         and set(defect["scene_ids"]) == set(f["scene_ids"])
                         and f["start_seconds"] < defect["end_seconds"]
                         and defect["start_seconds"] < f["end_seconds"]), None)
        if not previous:
            return False, "new_serious_regressions", detail
        remaining.remove(previous)
    if sb - sa >= min_improvement:
        for target in (getattr(challenger, "technical_qa", None) or {}).get("repair_targets", []):
            if target["candidate_sha256"] != a["candidate_sha256"]:
                return False, "repair_parent_changed", detail
            start, end = target["window"]
            for finding in b["findings"]:
                if (finding["severity"] in {"critical", "major"} and finding["criterion"] == target["criterion"]
                        and finding["start_seconds"] < end and start < finding["end_seconds"]
                        and (not finding["scene_ids"] or set(target["scene_ids"]).intersection(finding["scene_ids"]))):
                    return False, "requested_defect_not_fixed", detail
        return True, "independent_evidence_of_improvement", detail
    return False, "improvement_below_threshold", detail


def select_best(session, *, production_run_id: str, challenger_id: str, expected_fence: int | None,
                requested_defect: str | None = None) -> Decision:
    """Compare-and-set the best pointer. A stale worker (wrong fence) cannot replace the best candidate."""
    challenger = session.get(ProductionCandidate, challenger_id)
    if challenger is None or challenger.production_run_id != production_run_id:
        raise Error("NOT_FOUND", "Candidate not found for this run.", 404)
    pointer = lock_row(session, BestCandidatePointer, production_run_id) if session.get(
        BestCandidatePointer, production_run_id) else None
    if pointer is not None and expected_fence is not None and pointer.fence != expected_fence:
        raise Error("LEASE_LOST", "The best-candidate pointer changed; reconcile before selecting.", 409)
    incumbent = session.get(ProductionCandidate, pointer.candidate_id) if pointer else None
    adopt, reason, detail = compare(incumbent, challenger, requested_defect=requested_defect)
    if adopt:
        if pointer is None:
            pointer = BestCandidatePointer(production_run_id=production_run_id, workspace_id=challenger.workspace_id,
                                           candidate_id=challenger.id, fence=1, reason={"reason": reason, **detail},
                                           updated_at=now())
            session.add(pointer)
        else:
            pointer.candidate_id, pointer.fence = challenger.id, pointer.fence + 1
            pointer.reason, pointer.updated_at = {"reason": reason, **detail}, now()
        if incumbent is not None:
            incumbent.disposition = "superseded"
        challenger.disposition = "selected"
    elif challenger.disposition == "valid":
        challenger.disposition = "rejected"  # retained, never deleted
    session.flush()
    return Decision(pointer.candidate_id if pointer else challenger.id, adopt, reason, detail)


def best(session, production_run_id: str) -> ProductionCandidate | None:
    pointer = session.get(BestCandidatePointer, production_run_id)
    return session.get(ProductionCandidate, pointer.candidate_id) if pointer else None


def plan_repairs(review: AVReview, *, remaining_budget_usd: float, reserve_usd: float, cost_per_class: dict[str, float],
                 rounds_used: int, max_rounds: int) -> list[dict]:
    """Rank repairable findings by expected impact per cost within budget, honoring the final-render reserve."""
    if rounds_used >= max_rounds:
        return []
    weight = {"critical": 4, "major": 3, "minor": 1, "info": 0}
    available = remaining_budget_usd - reserve_usd
    ranked = sorted((f for f in review.findings if f.repair_class != "none" and weight[f.severity] > 0
                     and f.confidence >= 0.5 and f.end_seconds > f.start_seconds
                     and (f.repair_class != "full_restructure" or
                          (review.full_av_review and f.confidence >= 0.8 and f.severity in {"major", "critical"}))),
                    key=lambda f: -(weight[f.severity] * f.confidence) / max(0.01, cost_per_class.get(f.repair_class, 1.0)))
    plan = []
    for finding in ranked:
        cost = cost_per_class.get(finding.repair_class, 1.0)
        if cost > available:
            continue
        available -= cost
        plan.append({"schema_version": "1.0.0", "candidate_sha256": review.candidate_sha256,
                     "modality": finding.modality, "confidence": finding.confidence,
                     "priority": len(plan) + 1, "severity": finding.severity, "observation": finding.observation,
                     "constraints": "Keep unaffected scenes, assets, timing and approved direction.",
                     "verification": f"Reinspect {finding.criterion} in this window and compare full timeline and audio.",
                     "criterion": finding.criterion, "scene_ids": finding.scene_ids, "repair_class": finding.repair_class,
                     "window": [finding.start_seconds, finding.end_seconds], "estimated_cost_usd": cost,
                     "instruction": finding.suggested_repair or finding.observation})
    return plan
