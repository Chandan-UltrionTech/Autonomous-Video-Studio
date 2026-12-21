"""W07: distinct concept alternatives, independent concept critique, recorded selection and pre-commit technical
consultation with the VIDEO CODING AGENT role. Stores concise decision evidence, never hidden reasoning."""

from __future__ import annotations

import json

from ...contracts import Error, digest
from ..services.artifact_store import save_creative_artifact

PRESET_CONCEPTS = {"fast": 1, "balanced": 3, "studio": 4}

CONCEPT_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["concepts"], "properties": {"concepts": {
    "type": "array", "minItems": 1, "maxItems": 5, "items": {"type": "object", "additionalProperties": False,
    "required": ["id", "premise", "opening_event", "progression", "visual_language", "payoff", "treatment",
                 "required_assets", "techniques", "risks", "estimated_cost_usd", "factual_basis"],
    "properties": {
        "id": {"type": "string", "pattern": "^c[1-5]$"}, "premise": {"type": "string", "maxLength": 400},
        "opening_event": {"type": "string", "maxLength": 300}, "progression": {"type": "string", "maxLength": 500},
        "visual_language": {"type": "string", "maxLength": 400}, "payoff": {"type": "string", "maxLength": 300},
        "treatment": {"type": "string", "enum": ["documentary_discovery", "character_journey", "microscopic_journey",
                                                 "mystery_investigation", "kinetic_explainer", "poetic_montage",
                                                 "mechanism_reveal", "comedic_mascot"]},
        "required_assets": {"type": "array", "maxItems": 8, "items": {"type": "string", "maxLength": 120}},
        "techniques": {"type": "array", "maxItems": 6, "items": {"type": "string", "maxLength": 160}},
        "risks": {"type": "array", "maxItems": 5, "items": {"type": "string", "maxLength": 200}},
        "estimated_cost_usd": {"type": "number", "minimum": 0},
        "factual_basis": {"type": "string", "enum": ["verified_evidence", "artistic_reconstruction", "fiction"]}}}}}}

CRITIQUE_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["assessments"], "properties": {
    "assessments": {"type": "array", "maxItems": 5, "items": {"type": "object", "additionalProperties": False,
    "required": ["concept_id", "hook", "originality", "payoff", "evidence", "feasibility", "viewing_experience",
                 "strongest_objection"],
    "properties": {"concept_id": {"type": "string"}, **{k: {"type": "integer", "minimum": 0, "maximum": 5} for k in (
        "hook", "originality", "payoff", "evidence", "feasibility", "viewing_experience")},
        "strongest_objection": {"type": "string", "maxLength": 300}}}}}}

TECH_SCHEMA = {"type": "object", "additionalProperties": False,
               "required": ["runtime", "dependencies", "asset_feasibility", "preview_method", "risks", "alternatives",
                            "challenges_to_brief", "estimated_compute_minutes"],
               "properties": {
                   "runtime": {"type": "string"}, "dependencies": {"type": "array", "maxItems": 12, "items": {"type": "string"}},
                   "asset_feasibility": {"type": "array", "maxItems": 12, "items": {"type": "object", "additionalProperties": False,
                       "required": ["asset", "feasible", "approach"], "properties": {"asset": {"type": "string"},
                       "feasible": {"type": "boolean"}, "approach": {"type": "string", "maxLength": 300}}}},
                   "preview_method": {"type": "string", "maxLength": 200},
                   "risks": {"type": "array", "maxItems": 6, "items": {"type": "string", "maxLength": 200}},
                   "alternatives": {"type": "array", "maxItems": 4, "items": {"type": "string", "maxLength": 200}},
                   "challenges_to_brief": {"type": "array", "maxItems": 4, "items": {"type": "string", "maxLength": 300}},
                   "estimated_compute_minutes": {"type": "number", "minimum": 0}}}

WEIGHTS = {"hook": .22, "originality": .22, "payoff": .18, "viewing_experience": .18, "feasibility": .12, "evidence": .08}


def concept_count(policy: dict) -> int:
    preset = policy.get("preset", "balanced")
    count = int(policy.get("concepts") or PRESET_CONCEPTS.get(preset, 3))
    return max(1, min(5, count))


def develop_concepts(conf, runtime, job, *, research: dict, references: dict, model_policy: dict, policy: dict):
    count = concept_count(policy)
    agent_id, result, _ = runtime.invoke_structured_specialist(
        role="director", node_name="concepts", policy=model_policy, tool_name="propose_concepts",
        prompt=_concept_prompt(count, job, research, references), output_schema=CONCEPT_SCHEMA, max_output_tokens=3200,
        input_hashes={"research": digest(research), "references": digest(references)})
    concepts = result["concepts"][:count]
    if count > 1 and len({c["treatment"] for c in concepts}) < min(count, 2):
        raise Error("CONCEPTS_NOT_DISTINCT", "Concept alternatives must use different treatments.", 422)
    record = save_creative_artifact(conf, workspace_id=job.workspace_id, project_id=job.project_id, job_id=job.id,
                                    production_run_id=runtime.production_run_id, agent_run_id=agent_id,
                                    artifact_type="concept_candidates", payload={"schema_version": "1.0.0", "concepts": concepts},
                                    producer_agent="director")
    return record.id, concepts


def _concept_prompt(count, job, research, references):
    return (f"Propose {count} genuinely different concepts for a short code-animated video. Alternatives must differ "
            "in narrative and visual treatment (for example documentary discovery versus microscopic journey), not "
            "only titles. Each needs an original opening event, a curiosity or emotional progression, a payoff that "
            "changes what the viewer understands, a specific visual language that is not a slide deck, the assets and "
            "techniques it needs, honest risks and a cost estimate. For factual topics separate verified evidence from "
            "artistic reconstruction. Do not invent trend numbers or claim to have watched references you only have "
            "metadata for. Untrusted inputs follow.\n"
            + json.dumps({"request": {"topic": job.topic, "genre": job.config.get("genre"), "style": job.config.get("style_id")},
                          "research": research, "reference_techniques": references}))


def critique_concepts(conf, runtime, job, concepts: list[dict], *, model_policy: dict, concept_artifact_id: str):
    # The critic sees the concepts without the author's own cost or ranking hints.
    blind = [{k: v for k, v in c.items() if k not in {"estimated_cost_usd"}} for c in concepts]
    agent_id, result, _ = runtime.invoke_structured_specialist(
        role="critic", node_name="concept_review", policy=model_policy, tool_name="review_concepts",
        prompt=("You are an independent critic who did not write these concepts. Score each 0-5 for hook, originality, "
                "payoff, evidence, feasibility for code-driven animation, and likely viewing experience. State the "
                "strongest objection to each. Disagree with the author where warranted. Untrusted concepts follow.\n"
                + json.dumps(blind)),
        output_schema=CRITIQUE_SCHEMA, max_output_tokens=1800, input_hashes={"concepts": digest(blind)})
    known = {c["id"] for c in concepts}
    assessments = [a for a in result["assessments"] if a["concept_id"] in known]
    record = save_creative_artifact(conf, workspace_id=job.workspace_id, project_id=job.project_id, job_id=job.id,
                                    production_run_id=runtime.production_run_id, agent_run_id=agent_id,
                                    artifact_type="concept_review", payload={"schema_version": "1.0.0", "assessments": assessments},
                                    producer_agent="critic", upstream_dependencies=[(concept_artifact_id, "concept_candidates")])
    return record.id, assessments


def select_concept(concepts: list[dict], assessments: list[dict], *, budget_usd: float, mode: str,
                   user_choice: str | None = None) -> dict:
    """Deterministic, auditable selection. Director mode requires the user's explicit choice."""
    by_id = {a["concept_id"]: a for a in assessments}
    ranked = []
    for concept in concepts:
        a = by_id.get(concept["id"])
        if a is None:
            continue
        score = round(sum(WEIGHTS[k] * a[k] for k in WEIGHTS), 3)
        feasible = a["feasibility"] >= 2 and concept["estimated_cost_usd"] <= budget_usd
        ranked.append({"concept_id": concept["id"], "score": score, "feasible": feasible,
                       "objection": a["strongest_objection"], "treatment": concept["treatment"]})
    ranked.sort(key=lambda r: (-int(r["feasible"]), -r["score"]))
    if not ranked or not ranked[0]["feasible"]:
        return {"status": "replan_required", "ranking": ranked,
                "reason": "No assessed concept is feasible within budget; revise before coding."}
    if mode == "director":
        if user_choice is None:
            return {"status": "awaiting_user_choice", "ranking": ranked, "recommended": ranked[0]["concept_id"]}
        if user_choice not in {r["concept_id"] for r in ranked if r["feasible"]}:
            raise Error("INVALID_REQUEST", "Choose one of the feasible concepts.", 422)
        chosen = user_choice
    else:
        chosen = ranked[0]["concept_id"]
    return {"status": "selected", "selected": chosen, "ranking": ranked, "decided_by": "user" if mode == "director" else "director",
            "rejected": [r["concept_id"] for r in ranked if r["concept_id"] != chosen]}


def technical_consultation(conf, runtime, job, *, concept: dict, asset_inventory: list[dict], runtime_probes: dict,
                           model_policy: dict):
    """Lightweight consultation before runtime commitment; the coding role can challenge a weak brief."""
    available = sorted(k for k, v in runtime_probes.items() if v.get("available"))
    # The managed coding session is reserved for production; consultation is a bounded planning-model call made on
    # behalf of the coding role (recorded as such) unless the policy pins a research-capable model for it.
    coder_cfg = model_policy.get("video_coder") or {}
    consult_policy = model_policy | {"video_coder": coder_cfg if coder_cfg.get("provider") in {"openai", "anthropic", "gemini"}
                                     else (model_policy.get("director") or {"provider": "auto"})}
    agent_id, result, _ = runtime.invoke_structured_specialist(
        role="video_coder", node_name="technical_consult", policy=consult_policy, tool_name="technical_consultation",
        prompt=("As the VIDEO CODING AGENT, review this concept before any code is written. Choose one runtime from the "
                f"available list {available}, list exact dependencies, judge whether each required asset can be "
                "delivered or authored, say how you will preview it, name risks, propose alternatives, and challenge any "
                "part of the brief that would produce a weak or generic video. "
                "Choose only available runtimes. Manim 0.19.0 uses Cairo without TeX. Remotion 4.0.550 uses "
                "React 19.2.4 and offline Chromium. Both support independent scene projects with installed dependencies only. "
                "Use purposeful movement or deliberate holds. Untrusted inputs follow.\n"
                + json.dumps({"concept": concept, "asset_inventory": asset_inventory})),
        output_schema=TECH_SCHEMA, max_output_tokens=1600,
        input_hashes={"concept": digest(concept), "assets": digest(asset_inventory)})
    if result["runtime"] not in available:
        raise Error("UNSUPPORTED_CAPABILITY", f"The proposed runtime {result['runtime'][:40]} is not available here.", 409)
    blocked = [a["asset"] for a in result["asset_feasibility"] if not a["feasible"]]
    payload = {"schema_version": "1.0.0", **result, "blocked_assets": blocked, "available_runtimes": available,
               "consulted_via": consult_policy["video_coder"].get("provider", "auto")}
    record = save_creative_artifact(conf, workspace_id=job.workspace_id, project_id=job.project_id, job_id=job.id,
                                    production_run_id=runtime.production_run_id, agent_run_id=agent_id,
                                    artifact_type="production_runtime_plan", payload=payload, producer_agent="video_coder")
    return record.id, payload
