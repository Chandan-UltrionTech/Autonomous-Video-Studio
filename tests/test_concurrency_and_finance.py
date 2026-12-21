from __future__ import annotations

import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from studio.capacity import acquire_resource_lease, capacity_snapshot, reclaim_stale_leases, release_resource_lease
from studio.config import Config
from studio.contracts import CreateVideo, Error, ExecutionFeatures
from studio.db import (
    BillableEvent,
    BudgetMovement,
    BudgetReservation,
    Job,
    PriceCard,
    ProductionTarget,
    ResourceLease,
    User,
    Workspace,
    bootstrap,
    create_schema,
    db,
    lock_workspace,
)
from studio.finance import (
    authorize_budget_reservation,
    create_production_quote,
    ensure_price_cards,
    lookup_price_card,
    quote_dict,
    record_or_reconcile_billable_event,
    simulate_usage_scenario,
    usage_forecast_summary,
)
from studio.platform_profiles import ensure_platform_profiles, list_platform_profiles
from studio.worker import Worker, claim
from studio.workflow import enqueue, transition


def _make_config(tmp_path, pg_dsn: str | None = None) -> Config:
    return Config(
        database_url=pg_dsn or f"sqlite:///{tmp_path / 'finance.db'}",
        data_dir=tmp_path,
        permit_http=True,
    )


def _setup_ws(conf: Config, *, max_daily_spend: float = 5.0, max_concurrent_jobs: int = 2) -> tuple[str, str]:
    slug = f"ws-{uuid4().hex[:8]}"
    name = f"Studio {slug}"
    email = f"owner-{slug}@example.com"
    bootstrap(conf, name, email, "A very long test password")
    with db(conf, write=True) as session:
        ws = session.scalar(select(Workspace).where(Workspace.name == name))
        user = session.scalar(select(User).where(User.workspace_id == ws.id))
        ws.settings = ws.settings | {
            "max_daily_spend": max_daily_spend,
            "max_concurrent_jobs": max_concurrent_jobs,
        }
        return ws.id, user.id


def test_platform_profiles_and_quote_permutations(tmp_path):
    conf = _make_config(tmp_path)
    create_schema(conf)
    ws_id, user_id = _setup_ws(conf, max_daily_spend=25.0)

    with db(conf, write=True) as session:
        ensure_platform_profiles(session)
        ensure_price_cards(session)

        profiles = list_platform_profiles(session, ws_id)
        by_key = {(p["platform"], p["surface"]): p for p in profiles}
        assert ("instagram", "reels") in by_key
        assert ("youtube", "shorts") in by_key
        assert ("youtube", "standard") in by_key
        assert ("tiktok", "video") in by_key
        assert ("linkedin", "video") in by_key

        # Shorts support up to 180s (3 min)
        assert by_key[("youtube", "shorts")]["accepted_constraints"]["duration_max_seconds"] == 180.0
        assert by_key[("tiktok", "video")]["status"] == "export_only"
        assert by_key[("linkedin", "video")]["status"] == "export_only"

        # 1. Portrait shared encode: Instagram Reels + YouTube Shorts -> 1 unique render
        req_reuse = CreateVideo(
            topic="How bees communicate",
            target_duration_seconds=45,
            targets=[
                {"platform": "instagram", "surface": "reels", "export_only": True},
                {"platform": "youtube", "surface": "shorts", "export_only": True},
            ],
            stage1={"provider": "openai", "model": "gpt-5.4-mini", "reasoning_effort": "low"},
            stage2={"provider": "openai_agents", "model": "gpt-6-sol", "reasoning_effort": "medium"},
        )
        q_reuse = create_production_quote(session, workspace_id=ws_id, user_id=user_id, project_id=None, request=req_reuse)
        d_reuse = quote_dict(q_reuse)

        # 2. Mixed 9:16 + 16:9 -> requires source_reflow for 16:9, higher incremental cost
        req_mixed = CreateVideo(
            topic="How bees communicate",
            target_duration_seconds=45,
            targets=[
                {"platform": "instagram", "surface": "reels", "export_only": True},
                {"platform": "youtube", "surface": "standard", "export_only": True},
            ],
            stage1={"provider": "openai", "model": "gpt-5.4-mini", "reasoning_effort": "low"},
            stage2={"provider": "openai_agents", "model": "gpt-6-sol", "reasoning_effort": "medium"},
        )
        q_mixed = create_production_quote(session, workspace_id=ws_id, user_id=user_id, project_id=None, request=req_mixed)
        d_mixed = quote_dict(q_mixed)

        assert d_reuse["low_usd"] <= d_reuse["expected_usd"] <= d_reuse["conservative_usd"]
        assert d_mixed["incremental_expected_usd"] > d_reuse["incremental_expected_usd"]
        assert d_reuse["shared_expected_usd"] == pytest.approx(d_mixed["shared_expected_usd"], rel=1e-6)
        assert len({t["render_fingerprint"] for t in d_reuse["targets"]}) == 1
        assert len({t["render_fingerprint"] for t in d_mixed["targets"]}) == 2
        assert any(t["adaptation_strategy"] == "source_reflow" for t in d_mixed["targets"])

        req_critic = req_reuse.model_copy(update={"execution": ExecutionFeatures(workflow_engine="langgraph_v1", creative_critic=True)})
        q_critic = create_production_quote(session, workspace_id=ws_id, user_id=user_id, project_id=None, request=req_critic)
        critic_line = next(item for item in q_critic.assumptions["line_items"] if item["category"] == "creative_critique")
        assert critic_line["known"] and critic_line["expected_micro_usd"] > 0
        assert q_critic.expected_micro_usd == q_reuse.expected_micro_usd + critic_line["expected_micro_usd"]

        req_script = req_reuse.model_copy(update={"execution": ExecutionFeatures(script_review=True)})
        q_script = create_production_quote(session, workspace_id=ws_id, user_id=user_id, project_id=None, request=req_script)
        script_line = next(item for item in q_script.assumptions["line_items"] if item["category"] == "script_review")
        assert script_line["known"] and script_line["expected_micro_usd"] > 0
        assert q_script.expected_micro_usd == q_reuse.expected_micro_usd + script_line["expected_micro_usd"]

        # 3. High-cost / high-reasoning model increases quote without mutating selected cheap models
        req_heavy = CreateVideo(
            topic="How bees communicate",
            target_duration_seconds=90,
            targets=[
                {"platform": "instagram", "surface": "reels", "export_only": True},
                {"platform": "youtube", "surface": "standard", "export_only": True},
            ],
            stage1={"provider": "anthropic", "model": "claude-sonnet-5-5", "reasoning_effort": "high"},
            stage2={"provider": "claude_managed", "model": "claude-sonnet-5-5", "reasoning_effort": "high"},
        )
        q_heavy = create_production_quote(session, workspace_id=ws_id, user_id=user_id, project_id=None, request=req_heavy)
        d_heavy = quote_dict(q_heavy)
        assert d_heavy["expected_usd"] > d_mixed["expected_usd"]
        assert d_heavy["model_policy"]["stage1"]["model"] == "claude-sonnet-5-5"
        assert d_heavy["model_policy"]["stage2"]["model"] == "claude-sonnet-5-5"
        assert d_heavy["unknown_components"], "Estimated session container surcharge should be disclosed"

        # 4. Date-effective tariff + explicit unknown pricing != $0
        session.add(
            PriceCard(
                id="openai:gpt-5.4-mini:2026-12-01",
                provider="openai",
                model="gpt-5.4-mini",
                capability="llm",
                effective_from="2026-12-01",
                tariff_unit="per_1m_tokens",
                input_micro_usd=500_000,
                output_micro_usd=2_000_000,
                source_url="https://developers.openai.com/api/docs/pricing",
                verified_at="2026-12-01",
                verified_status="official_verified",
            )
        )
        session.flush()
        june_card = lookup_price_card(session, provider="openai", model="gpt-5.4-mini", capability="llm", as_of="2026-06-01")
        dec_card = lookup_price_card(session, provider="openai", model="gpt-5.4-mini", capability="llm", as_of="2026-12-13")
        assert june_card.id == "openai:gpt-5.4-mini:2026-03-17"
        assert dec_card.id == "openai:gpt-5.4-mini:2026-12-01"

        req_unknown = CreateVideo(
            topic="Future model tariff check",
            stage1={"provider": "openai", "model": "gpt-99-unreleased"},
            stage2={"provider": "openai_agents", "model": "gpt-6-sol"},
        )
        q_unknown = create_production_quote(session, workspace_id=ws_id, user_id=user_id, project_id=None, request=req_unknown)
        d_unknown = quote_dict(q_unknown)
        assert d_unknown["confidence"] == "contains_unknowns"
        assert any(u["model"] == "gpt-99-unreleased" for u in d_unknown["unknown_components"])


def test_reservation_no_double_counting_and_reconciliation(tmp_path):
    conf = _make_config(tmp_path)
    create_schema(conf)
    ws_id, user_id = _setup_ws(conf, max_daily_spend=3.0)

    with db(conf, write=True) as session:
        ensure_price_cards(session)
        req = CreateVideo(
            topic="Reconciliation ledger verification",
            generation={"max_cost": 2.0},
            targets=[
                {"platform": "instagram", "surface": "reels", "export_only": True},
                {"platform": "youtube", "surface": "shorts", "export_only": True},
            ],
        )
        quote = create_production_quote(session, workspace_id=ws_id, user_id=user_id, project_id=None, request=req)
        stale_req = CreateVideo(
            topic="Reconciliation ledger verification",
            generation={"max_cost": 2.0},
            quote_id=quote.id,
            quote_hash="0" * 64,
        )
        with pytest.raises(Error) as exc:
            enqueue(session, ws_id, user_id, stale_req, f"k-{uuid4()}")
        assert exc.value.code == "QUOTE_STALE"

        valid_req = CreateVideo(
            topic="Reconciliation ledger verification",
            generation={"max_cost": 2.0},
            quote_id=quote.id,
            quote_hash=quote.quote_hash,
            targets=[
                {"platform": "instagram", "surface": "reels", "export_only": True},
                {"platform": "youtube", "surface": "shorts", "export_only": True},
            ],
        )
        job = enqueue(session, ws_id, user_id, valid_req, f"k-{uuid4()}")
        targets = list(session.scalars(select(ProductionTarget).where(ProductionTarget.job_id == job.id)))
        assert len(targets) == 2

        # Record estimated event $0.50 -> reconcile same key to actual $0.65 (idempotent, no double charge)
        ev1 = record_or_reconcile_billable_event(
            session,
            workspace_id=ws_id,
            project_id=job.project_id,
            job_id=job.id,
            operation_id=None,
            target_id=None,
            provider="openai_agents",
            model="gpt-6-sol",
            stage="stage2_coding",
            event_key="op:scene_1",
            cost_micro_usd=500_000,
            cost_basis="observed_estimate",
        )
        ev2 = record_or_reconcile_billable_event(
            session,
            workspace_id=ws_id,
            project_id=job.project_id,
            job_id=job.id,
            operation_id=None,
            target_id=None,
            provider="openai_agents",
            model="gpt-6-sol",
            stage="stage2_coding",
            event_key="op:scene_1",
            cost_micro_usd=650_000,
            cost_basis="settled_actual",
        )
        assert ev1.id == ev2.id
        assert session.scalar(select(func.count(BillableEvent.id)).where(BillableEvent.job_id == job.id)) == 1

        res = session.scalar(select(BudgetReservation).where(BudgetReservation.job_id == job.id))
        assert res.reserved_micro_usd == 2_000_000
        assert res.settled_micro_usd == 650_000

        # While reserved=$2.00 and settled=$0.65, trying to reserve another $1.50 against $3.00 cap MUST fail
        # (exposure is max($2.00, $0.65) = $2.00, NOT $2.65 and NOT just $0.65).
        with pytest.raises(Error) as cap_exc:
            authorize_budget_reservation(
                session,
                workspace_id=ws_id,
                project_id=job.project_id,
                job_id=None,
                quote_id=None,
                amount_micro_usd=1_500_000,
                idempotency_key=f"res-{uuid4()}",
                actor_id=user_id,
            )
        assert cap_exc.value.code == "QUOTA_EXCEEDED"

        # Canceling releases unused $1.35 atomically -> now $2.00 fits inside $3.00 remaining ($3.00 - $0.65 = $2.35)
        transition(session, job, "canceled", "User canceled after partial coding")
        res = session.scalar(select(BudgetReservation).where(BudgetReservation.job_id == job.id))
        assert res.released_micro_usd == 1_350_000
        assert res.status == "settled"
        movements = list(session.scalars(select(BudgetMovement).where(BudgetMovement.reservation_id == res.id)))
        assert sorted(m.movement_type for m in movements) == ["adjust", "release", "reserve", "settle"]

        res_next = authorize_budget_reservation(
            session,
            workspace_id=ws_id,
            project_id=job.project_id,
            job_id=None,
            quote_id=None,
            amount_micro_usd=2_000_000,
            idempotency_key=f"res-{uuid4()}",
            actor_id=user_id,
        )
        assert res_next.reserved_micro_usd == 2_000_000

        summary = usage_forecast_summary(session, workspace_id=ws_id, tz_name="America/New_York")
        assert summary["kpis"]["spent_today_usd"] == pytest.approx(0.65, abs=1e-4)
        assert summary["kpis"]["failed_chargeable_waste_usd"] == pytest.approx(0.65, abs=1e-4)
        assert summary["kpis"]["committed_active_reservations_usd"] == pytest.approx(2.0, abs=1e-4)

        sim = simulate_usage_scenario(
            session,
            workspace_id=ws_id,
            videos_per_day=3,
            duration_seconds=45,
            targets=[
                {"platform": "instagram", "surface": "reels", "export_only": True},
                {"platform": "youtube", "surface": "shorts", "export_only": True},
            ],
            stage1_provider="openai",
            stage1_model="gpt-5-nano",
            stage2_provider="openai_agents",
            stage2_model="gpt-6-sol",
        )
        assert sim["periods"]["rolling_30d_expected_usd"] == pytest.approx(sim["periods"]["daily_expected_usd"] * 30, abs=0.02)
        assert sim["per_video"]["reuse_savings_usd"] > 0


def test_postgres_concurrent_reservations_leases_and_nonblocking_workspaces(tmp_path):
    pg_dsn = os.getenv("STUDIO_TEST_POSTGRES_DSN")
    if not pg_dsn:
        pytest.skip("STUDIO_TEST_POSTGRES_DSN is not set")

    from sqlalchemy import text
    conf = _make_config(tmp_path, pg_dsn=pg_dsn)
    create_schema(conf)
    with db(conf, write=True) as session:
        session.execute(text("DELETE FROM resource_leases"))
        session.execute(text("UPDATE jobs SET status = 'canceled', lease_owner = NULL, lease_until = NULL WHERE status IN ('queued', 'discovering', 'researching', 'scripting', 'generating', 'rendering', 'qa', 'revision_requested', 'cancellation_requested', 'awaiting_plan_review')"))
    ws_a, user_a = _setup_ws(conf, max_daily_spend=2.50, max_concurrent_jobs=2)
    ws_b, user_b = _setup_ws(conf, max_daily_spend=10.0, max_concurrent_jobs=2)

    # 1. 16 concurrent threads racing on workspace_a ($2.50 cap, $1.00/job -> max 2 succeed, zero overspend)
    barrier = threading.Barrier(16)
    results: list[str] = []
    lock = threading.Lock()

    def race_enqueue(idx: int) -> None:
        barrier.wait()
        try:
            with db(conf, write=True) as session:
                enqueue(
                    session,
                    ws_a,
                    user_a,
                    CreateVideo(topic=f"Race video {idx}", generation={"max_cost": 1.0}),
                    f"race-{idx}-{uuid4()}",
                )
            with lock:
                results.append("ok")
        except Error as err:
            with lock:
                results.append(err.code)

    with ThreadPoolExecutor(max_workers=16) as pool:
        list(pool.map(race_enqueue, range(16)))

    assert results.count("ok") == 2, results
    assert results.count("QUOTA_EXCEEDED") == 14, results
    with db(conf) as session:
        reserved_sum = session.scalar(
            select(func.coalesce(func.sum(BudgetReservation.reserved_micro_usd), 0)).where(
                BudgetReservation.workspace_id == ws_a
            )
        )
        job_count = session.scalar(select(func.count(Job.id)).where(Job.workspace_id == ws_a))
        assert reserved_sum == 2_000_000
        assert job_count == 2

    # 2. Prove removing global pg_advisory_xact_lock lets ws_b commit while ws_a holds its workspace lock!
    ws_a_locked = threading.Event()
    ws_b_committed = threading.Event()
    timings: dict[str, float] = {}

    def hold_ws_a():
        with db(conf, write=True) as session:
            lock_workspace(session, ws_a)
            ws_a_locked.set()
            assert ws_b_committed.wait(timeout=3.0), "Workspace B was blocked by Workspace A lock!"
            timings["ws_a_done"] = time.monotonic()

    def write_ws_b():
        assert ws_a_locked.wait(timeout=3.0)
        with db(conf, write=True) as session:
            lock_workspace(session, ws_b)
            enqueue(session, ws_b, user_b, CreateVideo(topic="Independent WS B", generation={"max_cost": 1.0}), f"wsb-{uuid4()}")
        timings["ws_b_done"] = time.monotonic()
        ws_b_committed.set()

    t_a = threading.Thread(target=hold_ws_a)
    t_b = threading.Thread(target=write_ws_b)
    t_a.start()
    t_b.start()
    t_a.join(timeout=5.0)
    t_b.join(timeout=5.0)
    assert ws_b_committed.is_set()
    assert timings["ws_b_done"] <= timings["ws_a_done"]

    # 3. 8 worker threads racing to claim 3 queued jobs across ws_a + ws_b -> no duplicate job claims, cap respected
    claim_barrier = threading.Barrier(8)
    claimed_pairs: list[tuple[str, str]] = []

    def race_claim(worker_idx: int):
        w = Worker(conf)
        claim_barrier.wait()
        job_id = claim(conf, w.owner)
        if job_id is not None:
            with lock:
                claimed_pairs.append((w.owner, job_id))

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(race_claim, range(8)))

    claimed_job_ids = [jid for _, jid in claimed_pairs]
    assert len(claimed_job_ids) == len(set(claimed_job_ids)) == 3
    with db(conf) as session:
        snap = capacity_snapshot(session, ws_a)
        assert snap["workspace_active_jobs"] == 2
        assert snap["global_active_jobs"] >= 3

        # Simulate stale lease cleanup
        for lease in session.scalars(select(ResourceLease)):
            lease.lease_until = "2020-01-01T00:00:00+00:00"
        session.commit()

    with db(conf, write=True) as session:
        reclaimed = reclaim_stale_leases(session)
        assert reclaimed["deleted_resource_leases"] >= 3
        lease = acquire_resource_lease(
            session,
            workspace_id=ws_a,
            resource_kind="render_slot",
            resource_key="render_0",
            holder_id="tester",
            ttl_seconds=30,
        )
        assert lease is not None
        assert release_resource_lease(session, resource_kind="render_slot", resource_key="render_0", holder_id="tester") == 1

def test_quote_admission_binds_effective_plan_and_consumes_hold(tmp_path):
    conf = _make_config(tmp_path)
    create_schema(conf)
    workspace, owner = _setup_ws(conf, max_daily_spend=8.0)
    other_workspace, outsider = _setup_ws(conf)
    base = CreateVideo(
        topic="Measure the speed of sound",
        target_duration_seconds=30,
        generation={"max_cost": 0.5},
        stage1={"provider": "openai", "model": "gpt-5.4-mini", "reasoning_effort": "low"},
        stage2={"provider": "openai_agents", "model": "gpt-6-sol", "reasoning_effort": "medium"},
        targets=[{"platform": "instagram", "surface": "reels", "export_only": True}],
    )
    with db(conf, write=True) as session:
        teammate = User(
            workspace_id=workspace, email="teammate@example.test", password_hash="unused", roles=["producer"]
        )
        session.add(teammate)
        session.flush()
        quote = create_production_quote(session, workspace_id=workspace, user_id=owner, project_id=None, request=base)
        hold = authorize_budget_reservation(
            session, workspace_id=workspace, project_id=None, job_id=None, quote_id=quote.id,
            amount_micro_usd=500_000, idempotency_key="hold", actor_id=owner,
        )
        valid = base.model_dump(mode="json", exclude_unset=True) | {"quote_id": quote.id, "quote_hash": quote.quote_hash}
        def submit(changes, *, actor=owner, scope=workspace, key="quote-job"):
            return enqueue(session, scope, actor, CreateVideo.model_validate(valid | changes), key)

        for changes in (
            {"topic": "A different lesson"},
            {"target_duration_seconds": 45},
            {"generation": {"max_cost": 5}},
            {"stage1": {"provider": "openai", "model": "gpt-5.4", "reasoning_effort": "low"}},
            {"stage2": {"provider": "openai_agents", "model": "gpt-6-sol", "reasoning_effort": "high"}},
            {"targets": [{"platform": "youtube", "surface": "standard", "export_only": True}]},
            {"voice_id": "alloy"},
        ):
            with pytest.raises(Error, match="settings changed"):
                submit(changes)
        for actor, scope in ((teammate.id, workspace), (outsider, other_workspace)):
            with pytest.raises(Error) as rejected:
                submit({}, actor=actor, scope=scope)
            assert rejected.value.status == 404
        assert hold.job_id is None
        assert session.scalar(select(func.count(Job.id))) == 0
        job = submit({})
        assert job.applied["production_plan"] == quote.request_snapshot
        assert hold.job_id == job.id
        assert hold.reserved_micro_usd == 500_000
        assert quote.authorization_status == "consumed"
        assert submit({}).id == job.id
        with pytest.raises(Error) as different:
            submit({"topic": "Another lesson"})
        assert different.value.code == "IDEMPOTENCY_CONFLICT"
        with pytest.raises(Error) as consumed:
            submit({}, key="another-job")
        assert consumed.value.code == "QUOTE_CONSUMED"
        assert session.scalar(select(func.count(Job.id))) == 1

def test_utc_usage_period_carries_open_commitments_and_late_charges(tmp_path, monkeypatch):
    from datetime import datetime, timezone

    from studio import db as database
    from studio import finance
    from studio.db import ProviderOperation

    conf = _make_config(tmp_path)
    create_schema(conf)
    workspace, owner = _setup_ws(conf, max_daily_spend=3.0)
    clock = [datetime(2026, 12, 12, 23, 59, tzinfo=timezone.utc)]
    monkeypatch.setattr(database, "utcnow", lambda: clock[0])
    monkeypatch.setattr(finance, "utcnow", lambda: clock[0])

    with db(conf, write=True) as session:
        job = enqueue(session, workspace, owner, CreateVideo(topic="Midnight production"), "midnight")
        operation = ProviderOperation(
            workspace_id=workspace, job_id=job.id, project_id=job.project_id, domain="structured_specialist",
            operation_type="research", provider_id="openai", model_id="gpt-5.4-mini", idempotency_key="unknown", attempt_ref="midnight",
            dispatch_attempted=True, state="unknown",
        )
        session.add(operation)
        session.flush()
        clock[0] = datetime(2026, 12, 13, 0, 1, tzinfo=timezone.utc)
        transition(session, job, "canceled", "Canceled with an unresolved response.")
        reservation = session.scalar(select(BudgetReservation).where(BudgetReservation.job_id == job.id))
        assert reservation.status == "active"
        assert finance.workspace_budget_exposure(session, workspace) == 2_000_000

        event_args = dict(
            workspace_id=workspace, project_id=job.project_id, job_id=job.id, operation_id=operation.id,
            target_id=None, provider="openai", model="gpt-5.4-mini", stage="stage1_creative",
            event_key="midnight-invoice", cost_micro_usd=650_000, cost_basis="settled_actual",
        )
        cost = record_or_reconcile_billable_event(session, **event_args)
        with_same_cost = record_or_reconcile_billable_event(session, **event_args)
        assert with_same_cost.reconciliation_version == 1
        assert cost.created_at.startswith("2026-12-13")
        assert finance.workspace_budget_exposure(session, workspace) == 2_000_000

        operation.state = "completed"
        finance.release_unused_reservation(session, workspace_id=workspace, job_id=job.id, reason="fixture_reconciled")
        assert reservation.status == "settled"
        assert finance.workspace_budget_exposure(session, workspace) == 650_000
        assert usage_forecast_summary(session, workspace_id=workspace)["kpis"]["spent_today_usd"] == 0.65

        finance.authorize_job_budget_change(session, job, actor_id=owner, reason="fixture_top_up", additional_micro=250_000)
        assert job.reserved == 2.25
        assert finance.production_headroom_usd(session, job) == 1.60
        assert finance.workspace_budget_exposure(session, workspace) == 2_250_000

def test_quote_binds_project_defaults_reference_content_and_account(tmp_path):
    from studio.db import Account, MediaAsset, Project

    conf = _make_config(tmp_path)
    create_schema(conf)
    workspace, owner = _setup_ws(conf, max_daily_spend=8.0)
    with db(conf, write=True) as session:
        project = Project(
            workspace_id=workspace, user_id=owner, name="Acoustic measurement", settings={"brief": "Lab demonstration"},
        )
        account = Account(
            workspace_id=workspace, platform="youtube", remote_account_id="fixture-channel",
            name="Review channel", status="ready", encrypted="fixture",
        )
        session.add_all([project, account])
        session.flush()
        reference = MediaAsset(
            id=str(uuid4()), project_id=project.id, user_id=owner, label="Fixture diagram", source_type="upload", role="visual",
            rights="authorized_reuse", source_sha256="1" * 64, sha256="1" * 64, size=42, mime="image/png", details={},
        )
        session.add(reference)
        session.flush()
        values = {
            "project_id": project.id, "topic": "Sound", "reference_asset_ids": [reference.id],
            "targets": [{"platform": "youtube", "surface": "standard", "account_id": account.id}],
        }
        quote = create_production_quote(
            session, workspace_id=workspace, user_id=owner, project_id=project.id, request=CreateVideo(**values),
        )
        request = CreateVideo(**values, quote_id=quote.id, quote_hash=quote.quote_hash)
        for row, field, changed in (
            (project, "settings", {"brief": "Outdoor demonstration"}),
            (reference, "sha256", "2" * 64),
            (account, "remote_account_id", "changed-channel"),
        ):
            original = getattr(row, field)
            setattr(row, field, changed)
            with pytest.raises(Error) as rejected:
                enqueue(session, workspace, owner, request, "changed-material")
            assert rejected.value.code == "QUOTE_PLAN_MISMATCH"
            setattr(row, field, original)
        job = enqueue(session, workspace, owner, request, "changed-material")
        assert job.config["aspect_ratio"] == "16:9"
        assert job.applied["production_plan"] == quote.request_snapshot
        other_aspect = CreateVideo(**values, aspect_ratio="9:16", quote_id=quote.id, quote_hash=quote.quote_hash)
        with pytest.raises(Error) as replay:
            enqueue(session, workspace, owner, other_aspect, "changed-material")
        assert replay.value.code == "IDEMPOTENCY_CONFLICT"


def test_native_critic_quote_includes_repair_passes_and_respects_limit(tmp_path):
    from studio.finance import build_quote_breakdown

    conf = _make_config(tmp_path)
    create_schema(conf)
    ws, _ = _setup_ws(conf)
    with db(conf, write=True) as session:
        ensure_platform_profiles(session)
        native = {"authorized": True, "model": "gemini-3.5-flash-lite", "provider": "gemini"}
        execution = {"graph_version": "3.0.0", "max_repair_cycles": 2, "av_evaluator": native}
        request = CreateVideo(topic="How bees communicate", execution=execution)
        quote = build_quote_breakdown(session, workspace_id=ws, request=request)
        item, = [line for line in quote["line_items"] if line["category"] == "av_evaluation"]
        assert item["conservative_micro_usd"] == 3 * item["expected_micro_usd"] > 0
        native["max_cost_usd"] = 0.001
        with pytest.raises(Error) as error:
            build_quote_breakdown(session, workspace_id=ws,
                                  request=CreateVideo(topic="How bees communicate", execution=execution))
        assert error.value.code == "QUOTA_EXCEEDED"
