from __future__ import annotations

import hashlib
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from studio.agents.graphs import production as lg_prod
from studio.agents.runtime import AgentRuntime
from studio.agents.services.run_manager import ensure_production_run
from studio.contracts import Error
from studio.db import (
    AgentRun,
    BillableEvent,
    BudgetReservation,
    Job,
    ProductionRun,
    ProviderOperation,
    db,
)
from studio.delivery import process_pending_delivery
from studio.providers import ProviderError
from studio.worker import Worker

from tests.test_langgraph_multi_agent import _install_fixture_providers
from tests.test_langgraph_recovery_and_scenarios import _setup_client


def test_fact_check_contract_upgrade_can_retry_only_a_known_invalid_result(tmp_path, monkeypatch):
    conf, client, project_id = _setup_client(tmp_path, monkeypatch, "Fact Check Recovery")
    queued = client.post("/api/v1/videos", headers={"X-Studio-Request": "1", "Idempotency-Key": uuid4().hex}, json={
        "topic": "Evidence recovery", "project_id": project_id, "generation": {"max_cost": 4.0},
    })
    assert queued.status_code == 202, queued.text
    job_id = queued.json()["data"]["job_id"]
    with db(conf) as session:
        job = session.get(Job, job_id)
    run = ensure_production_run(conf, job=job)
    runtime = AgentRuntime(conf, workspace_id=job.workspace_id, project_id=project_id, job_id=job_id, production_run_id=run.id)
    arguments = {
        "role": "fact_checker", "node_name": "fact_check", "tool_name": "validate_claim_citations",
        "policy": {"fact_checker": {"provider": "openai", "model": "gpt-4o-mini"}},
        "prompt": "Check the evidence.",
        "output_schema": {"type": "object"},
    }
    outcomes = [
        ProviderError("Historical invalid result", "SPEC_INVALID"),
        {"model": "gpt-4o-mini", "spec": {"claim_checks": []}, "usage": {}, "request_id": "fixture-v2"},
    ]

    def generate(*_args):
        outcome = outcomes.pop(0)
        if isinstance(outcome, ProviderError):
            raise outcome
        return outcome

    monkeypatch.setattr("studio.agents.runtime.generate_spec", generate)
    with pytest.raises(ProviderError, match="Historical invalid result"):
        runtime.invoke_structured_specialist(**arguments)
    upgraded = arguments | {"request_contract_versions": {"openai": 2}}
    with db(conf, write=True) as session:
        old = session.scalar(select(ProviderOperation).where(ProviderOperation.job_id == job_id))
        old_id = old.id
        old.state = "unknown"
    with pytest.raises(Error) as blocked:
        runtime.invoke_structured_specialist(**upgraded)
    assert blocked.value.code == "REMOTE_SUBMISSION_UNKNOWN"
    assert len(outcomes) == 1
    with db(conf, write=True) as session:
        session.get(ProviderOperation, old_id).state = "failed"
    result = runtime.invoke_structured_specialist(**upgraded)
    assert runtime.invoke_structured_specialist(**upgraded) == result
    assert not outcomes
    with db(conf) as session:
        old = session.get(ProviderOperation, old_id)
        assert old.state == "failed"
        operations = list(session.scalars(select(ProviderOperation).where(ProviderOperation.job_id == job_id)))
        assert len(operations) == 2
        assert len({operation.idempotency_key for operation in operations}) == 2


def test_fault_injection_ambiguous_dispatch_idempotent_billable_and_midjob_skill_pinning(tmp_path, monkeypatch):
    conf, client, project_id = _setup_client(tmp_path, monkeypatch, "Recovery Matrix")
    _install_fixture_providers(monkeypatch)
    h = {"X-Studio-Request": "1"}

    # 1. Create a user skill v1 and launch a LangGraph production job pinned to it
    sk1 = client.post(
        "/api/v1/skills",
        headers=h,
        json={
            "slug": "recovery-style",
            "description": "Initial recovery skill guidance",
            "instructions": "Keep scene titles centered cleanly.",
            "scope": "personal",
            "supported_roles": ["director", "video_coder"],
            "compatible_providers": ["openai", "self_managed_openai"],
        },
    )
    assert sk1.status_code == 201, sk1.text
    pkg_id = sk1.json()["data"]["id"]
    version = sk1.json()["data"]["active_version"]
    v1_sha = version["package_sha256"]
    reviewed = client.post(f"/api/v1/skills/{pkg_id}/versions/{version['id']}/security-review", headers=h, json={
        "decision": "approved", "package_sha256": v1_sha, "reason": "Reviewed creative guidance",
    })
    assert reviewed.status_code == 200, reviewed.text

    queued = client.post(
        "/api/v1/videos",
        headers=h | {"Idempotency-Key": uuid4().hex},
        json={
            "topic": "Resilient ocean telemetry",
            "project_id": project_id,
            "skill_ids": [pkg_id],
            "generation": {"max_cost": 4.0},
            "execution": {"workflow_engine": "langgraph_v1", "max_repair_cycles": 1},
            "targets": [
                {"platform": "instagram", "surface": "reels", "export_only": True},
                {"platform": "youtube", "surface": "shorts", "export_only": True},
            ],
        },
    )
    assert queued.status_code == 202, queued.text
    job_id = queued.json()["data"]["job_id"]

    with db(conf) as session:
        job = session.get(Job, job_id)
    run = ensure_production_run(conf, job=job, workflow_engine="langgraph_v1")
    with db(conf) as session:
        pr = session.get(ProductionRun, run.id)
        assert pr.checkpoint_meta["skills_manifest"]["skills"][0]["sha256"] == v1_sha
        assert pr.checkpoint_meta["output_plan_id"] is not None

    # 2. Update the skill mid-job to v2. Running jobs keep their approved v1 pin.
    sk2 = client.post(
        "/api/v1/skills",
        headers=h,
        json={
            "slug": "recovery-style",
            "description": "Updated v2 guidance",
            "instructions": "Version 2 guidance should NOT mutate in-flight job.",
            "scope": "personal",
            "target_package_id": pkg_id,
        },
    )
    assert sk2.status_code == 201
    v2_sha = sk2.json()["data"]["active_version"]["package_sha256"]
    assert v2_sha != v1_sha

    # 3. Crash injection: simulate an in-flight specialist call left in "dispatching" state
    rt = AgentRuntime(conf, workspace_id=job.workspace_id, project_id=project_id, job_id=job_id, production_run_id=run.id)
    calls: list[str] = []

    def fake_generate_spec(provider, creds, model, prompt, schema, settings):
        calls.append(model)
        return {
            "model": model,
            "request_id": f"req-{len(calls)}",
            "spec": {"visual_language": "Crisp telemetry lines", "color_palette": ["#0b1021", "#38bdf8"]},
            "usage": {"input_tokens": 500, "output_tokens": 250},
        }

    monkeypatch.setattr("studio.agents.runtime.generate_spec", fake_generate_spec)
    policy = {"director": {"provider": "openai", "model": "gpt-4o-mini"}}
    schema = {"type": "object", "properties": {"visual_language": {"type": "string"}, "color_palette": {"type": "array"}}}

    from studio import shutdown

    with monkeypatch.context() as patch:
        patch.setattr(shutdown, "draining", False)
        shutdown.request_shutdown(15, None)
        with pytest.raises(shutdown.WorkerDraining):
            rt.invoke_structured_specialist(
                role="director", node_name="creative_director", policy=policy,
                prompt="Create direction for ocean telemetry.", output_schema=schema,
                tool_name="write_creative_bible",
            )
        assert not calls

    # First run completes cleanly and writes 1 ProviderOperation + 1 BillableEvent + AgentRun with pinned skill SHA-256
    ar_id, spec1, _ = rt.invoke_structured_specialist(
        role="director",
        node_name="creative_director",
        policy=policy,
        prompt="Create direction for ocean telemetry.",
        output_schema=schema,
        tool_name="write_creative_bible",
        input_hashes={"brief": hashlib.sha256(b"ocean").hexdigest()},
    )
    assert len(calls) == 1
    with db(conf) as session:
        ar = session.get(AgentRun, ar_id)
        assert any(sv.get("sha256") == v1_sha for sv in ar.skill_versions)
        assert session.scalar(select(func.count(BillableEvent.id)).where(BillableEvent.job_id == job_id)) == 1
        res = session.scalar(select(BudgetReservation).where(BudgetReservation.job_id == job_id))
        assert res.settled_micro_usd > 0

    # Replay exact same invocation -> reuses completed operation, zero second LLM call, zero duplicate BillableEvent!
    ar_id_replay, spec_replay, _ = rt.invoke_structured_specialist(
        role="director",
        node_name="creative_director",
        policy=policy,
        prompt="Create direction for ocean telemetry.",
        output_schema=schema,
        tool_name="write_creative_bible",
        input_hashes={"brief": hashlib.sha256(b"ocean").hexdigest()},
    )
    assert ar_id_replay == ar_id
    assert spec_replay == spec1
    assert len(calls) == 1
    with db(conf) as session:
        assert session.scalar(select(func.count(BillableEvent.id)).where(BillableEvent.job_id == job_id)) == 1

    # Ambiguous dispatching state blocks blind retry before network dispatch
    with db(conf, write=True) as session:
        op = session.scalar(select(ProviderOperation).where(ProviderOperation.job_id == job_id))
        op.state = "dispatching"
    with pytest.raises(Error) as exc:
        rt.invoke_structured_specialist(
            role="director",
            node_name="creative_director",
            policy=policy,
            prompt="Create direction for ocean telemetry.",
            output_schema=schema,
            tool_name="write_creative_bible",
            input_hashes={"brief": hashlib.sha256(b"ocean").hexdigest()},
        )
    assert exc.value.code == "REMOTE_SUBMISSION_UNKNOWN"
    assert len(calls) == 1


def test_critic_loop_stops_before_exceeding_job_budget(tmp_path, monkeypatch):
    conf, client, project_id = _setup_client(tmp_path, monkeypatch, "Critic Budget Bound")
    _install_fixture_providers(monkeypatch)
    h = {"X-Studio-Request": "1"}

    queued = client.post(
        "/api/v1/videos",
        headers=h | {"Idempotency-Key": uuid4().hex},
        json={
            "topic": "Why fireflies glow at night",
            "project_id": project_id,
            "generation": {"max_cost": 3.0, "review_creative_plan": False},
            "execution": {"workflow_engine": "langgraph_v1", "creative_critic": True, "max_repair_cycles": 3},
        },
    )
    assert queued.status_code == 202, queued.text
    job_id = queued.json()["data"]["job_id"]

    worker = Worker(conf)
    # Advance until awaiting_review cleanly while checking critic cannot overflow budget
    for _ in range(12):
        worker.process_one()
        with db(conf) as session:
            row = session.get(Job, job_id)
            if row.status in {"awaiting_review", "failed", "blocked_external"}:
                break

    with db(conf) as session:
        row = session.get(Job, job_id)
        assert row.status == "awaiting_review", row.error
        # Unused budget released on transition to awaiting_review, and settled never exceeded reservation
        res = session.scalar(select(BudgetReservation).where(BudgetReservation.job_id == job_id))
        assert res.settled_micro_usd <= res.reserved_micro_usd
        assert res.status in {"released", "settled"}
        # DeliverySet auto-materialized by final_assembly_node!
        d_resp = client.get(f"/api/v1/jobs/{job_id}/deliveries")
        assert d_resp.status_code == 200
        assert d_resp.json()["data"]["variants"] == []
    assert d_resp.json()["data"]["materialization"]["status"] == "pending"
    assert process_pending_delivery(conf)
    d_resp = client.get(f"/api/v1/jobs/{job_id}/deliveries")
    assert len(d_resp.json()["data"]["variants"]) >= 1
    assert lg_prod is not None
