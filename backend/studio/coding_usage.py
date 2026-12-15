"""Usage reconciliation shared by whole-project coding workflows."""

from .db import Usage, now


def checkpoint_session_usage(session, job, metrics, completed):
    record_id = job.applied.get("managed_usage_id")
    item = session.get(Usage, record_id) if record_id else None
    if item is None:
        item = Usage(
            workspace_id=job.workspace_id, project_id=job.project_id, job_id=job.id, provider=job.stage2_provider,
            model=job.stage2_model, stage="production",
        )
        session.add(item)
    prior = item.metrics or {}
    item.metrics = prior | metrics | {
        "remote_session_id": job.remote_id, "attempt_ref": job.attempt_ref,
        "attempt_number": job.attempt, "outcome": "completed" if completed else "failed",
    }
    amount, basis = metrics.get("provider_cost_usd"), metrics.get("cost_status")
    if amount is not None and basis in {"observed", "estimated"}:
        if basis == "observed" and job.stage2_provider == "openai_agents":
            basis = "provider_reported"
        previous_amount = item.amount
        if previous_amount is None or (
            not (item.basis in {"observed", "provider_reported"} and basis == "estimated")
            and (amount >= previous_amount or (item.basis == "estimated" and basis != "estimated"))
        ):
            if (amount, basis) != (previous_amount, item.basis):
                history = list(prior.get("charge_observations") or [])
                if not history and previous_amount is not None:
                    history.append({"amount_usd": previous_amount, "basis": item.basis})
                history.append({"amount_usd": amount, "basis": basis, "recorded_at": now()})
                item.metrics = item.metrics | {"charge_observations": history}
            item.amount, item.basis = amount, basis
    if item.amount is None:
        item.basis = "unavailable"
    else:
        # Keep public accounting fields consistent when a recheck lacks cost data.
        item.metrics = item.metrics | {"provider_cost_usd": item.amount, "cost_status": item.basis}
    session.flush()
    applied = {"managed_usage_id": item.id, "managed_terminal_usage": item.metrics}
    if item.amount is not None:
        budget = job.applied.get("managed_budget_cents", 0)
        committed = job.applied.get("managed_attempt_committed_cents", budget)
        observed = round(item.amount * 100)
        updated = observed if completed and item.basis in {"observed", "provider_reported"} else max(observed, committed)
        applied |= {
            "managed_reserved_cents": max(0, job.applied.get("managed_reserved_cents", 0) - committed) + updated,
            "managed_attempt_committed_cents": updated,
        }
    job.applied = job.applied | applied
