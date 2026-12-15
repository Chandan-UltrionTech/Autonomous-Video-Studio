"""Workspace-scoped usage reporting over the existing accounting ledger."""

import csv
import io
from datetime import date
from typing import Literal

from pydantic import Field, model_validator
from sqlalchemy import and_, case, func, or_, select

from .contracts import Strict
from .db import Job, Project, ProviderOperation, Usage
from .workflow import ACTIVE, PLAN_REVIEW

PRICE_BASES = ("provider_reported", "observed", "estimated")
ATTEMPT = Usage.metrics["attempt_ref"].as_string()
OUTCOME = Usage.metrics["outcome"].as_string()
PRICE_BASIS = case(
    (and_(Usage.amount.is_not(None), Usage.basis.in_(PRICE_BASES)), Usage.basis),
    else_="unavailable",
)


class UsageQuery(Strict):
    project_id: str | None = Field(default=None, max_length=36)
    job_id: str | None = Field(default=None, max_length=36)
    provider: str | None = Field(default=None, max_length=50)
    model: str | None = Field(default=None, max_length=200)
    stage: str | None = Field(default=None, max_length=30)
    attempt_ref: str | None = Field(default=None, max_length=120)
    outcome: Literal["failed", "completed", "pending"] | None = None
    job_status: str | None = Field(default=None, max_length=40)
    basis: Literal["provider_reported", "observed", "estimated", "unavailable"] | None = None
    from_date: date | None = None
    before_date: date | None = None
    q: str | None = Field(default=None, max_length=120)
    group_by: Literal["stage", "provider", "model", "day", "outcome", "job_status"] = "stage"
    sort: Literal["newest", "oldest", "highest_cost"] = "newest"
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=200, ge=1, le=200)
    format: Literal["json", "csv"] = "json"

    @model_validator(mode="after")
    def validate_period(self):
        if self.from_date and self.before_date and self.from_date >= self.before_date:
            raise ValueError("The end date must be after the start date.")
        return self


def filtered_usage(workspace: str, filters: UsageQuery):
    effective_project = func.coalesce(Usage.project_id, Job.project_id)
    query = (
        select(Usage, effective_project.label("project_id"), Job.status.label("job_status"), Job.topic, Project.name.label("project_name"))
        .outerjoin(Job, and_(Job.id == Usage.job_id, Job.workspace_id == Usage.workspace_id))
        .outerjoin(Project, and_(Project.id == effective_project, Project.workspace_id == Usage.workspace_id))
        .where(Usage.workspace_id == workspace)
    )
    for column, value in (
        (effective_project, filters.project_id),
        (Job.id, filters.job_id),
        (Usage.provider, filters.provider),
        (Usage.stage, filters.stage),
        (Usage.model, filters.model),
        (Job.status, filters.job_status),
        (PRICE_BASIS, filters.basis),
        (ATTEMPT, filters.attempt_ref),
        (OUTCOME, filters.outcome),
    ):
        if value is not None:
            query = query.where(column == value)
    if filters.from_date:
        query = query.where(Usage.created_at >= filters.from_date.isoformat())
    if filters.before_date:
        query = query.where(Usage.created_at < filters.before_date.isoformat())
    if filters.q:
        query = query.where(
            or_(
                *(
                    column.icontains(filters.q, autoescape=True)
                    for column in (Project.name, Job.topic, Job.id, Usage.provider, Usage.model, Usage.stage)
                )
            )
        )
    return query


def ordered_usage(query, sort):
    order = {
        "newest": (Usage.created_at.desc(), Usage.id.desc()),
        "oldest": (Usage.created_at, Usage.id),
        "highest_cost": (Usage.amount.desc().nulls_last(), Usage.id.desc()),
    }[sort]
    return query.order_by(*order)


def usage_summary(session, query, group_by):
    priced_amount = case((PRICE_BASIS.in_(PRICE_BASES), Usage.amount))
    summary = {
        basis: {"amount": round(float(amount), 8) if amount is not None else None, "records": count}
        for basis, count, amount in session.execute(
            query.with_only_columns(PRICE_BASIS, func.count(Usage.id), func.sum(priced_amount)).group_by(PRICE_BASIS)
        )
    }
    group = {
        "stage": Usage.stage,
        "provider": Usage.provider,
        "model": Usage.model,
        "day": func.substr(Usage.created_at, 1, 10),
        "outcome": OUTCOME,
        "job_status": Job.status,
    }[group_by]
    rows = session.execute(
        query.with_only_columns(group, PRICE_BASIS, func.count(Usage.id), func.sum(priced_amount))
        .group_by(group, PRICE_BASIS)
        .order_by(group.desc().nulls_last() if group_by == "day" else group.asc().nulls_last())
        .limit(401)
    ).all()
    groups = {}
    visible = rows[:400]
    if len(rows) > 400:
        visible = [row for row in visible if row[0] != rows[400][0]]
    for name, basis, count, amount in visible:
        groups.setdefault(name, {})[basis] = {
            "amount": round(float(amount), 8) if amount is not None else None,
            "records": count,
        }
    return {
        "records": sum(item["records"] for item in summary.values()),
        "by_basis": summary,
        "group_by": group_by,
        "groups": [{"key": key, "by_basis": values} for key, values in groups.items()],
        "groups_truncated": len(rows) > 400,
    }


def reservation_summary(session, workspace, project):
    held = case((Job.status.in_(ACTIVE | {PLAN_REVIEW, "failed", "blocked_external"}), Job.reserved), else_=0)
    query = select(func.sum(Job.reserved), func.sum(held)).where(Job.workspace_id == workspace)
    if project is not None:
        query = query.where(Job.project_id == project.id)
    lifetime, open_or_recoverable = session.execute(query).one()
    return {
        "authorized_usd": round(lifetime or 0, 8),
        "open_or_recoverable_usd": round(open_or_recoverable or 0, 8),
        "project_limit_cents": project.settings.get("budget_cents") if project is not None else None,
    }


def project_settlement_summary(session, workspace: str, project) -> dict:
    """Reconcile pending operations, failed chargeable attempts, known spend, and cost per video."""
    op_query = select(ProviderOperation).where(
        ProviderOperation.workspace_id == workspace, ProviderOperation.domain != "edit_execution",
    )
    usage_query = select(Usage).where(Usage.workspace_id == workspace)
    job_query = select(Job).where(Job.workspace_id == workspace)
    if project is not None:
        op_query = op_query.where(ProviderOperation.project_id == project.id)
        usage_query = usage_query.where(
            or_(
                Usage.project_id == project.id,
                Usage.job_id.in_(select(Job.id).where(Job.project_id == project.id, Job.workspace_id == workspace)),
            )
        )
        job_query = job_query.where(Job.project_id == project.id)

    ops = list(session.scalars(op_query))
    pending_ops = [op for op in ops if op.state in {"prepared", "awaiting_budget_authorization", "dispatching", "submitted", "queued_externally", "running", "completed_externally", "downloading", "validating", "reconciliation_required", "unknown"}]
    pending_est = sum(float(op.estimated_cost_usd) for op in pending_ops if op.estimated_cost_usd is not None)

    records = list(session.scalars(usage_query))
    reported = round(sum(float(r.amount) for r in records if r.basis == "provider_reported" and r.amount is not None), 6)
    observed = round(sum(float(r.amount) for r in records if r.basis == "observed" and r.amount is not None), 6)
    estimated = round(sum(float(r.amount) for r in records if r.basis == "estimated" and r.amount is not None), 6)
    unpriced = sum(1 for r in records if r.amount is None or r.basis == "unavailable")
    failed_records = [r for r in records if (r.metrics or {}).get("outcome") == "failed"]
    failed_chargeable = round(sum(float(r.amount) for r in failed_records if r.amount is not None), 6)

    completed_jobs = [j for j in session.scalars(job_query) if j.active_version_id is not None]
    completed_clips = [op for op in ops if op.state == "artifact_ready"]
    completed_count = len(completed_jobs) + len(completed_clips)

    known_spend = round(reported + observed + estimated, 6)
    if completed_count > 0 and unpriced == 0 and not pending_ops:
        cost_per_video = round(known_spend / completed_count, 6)
        cpv_status = "settled"
    else:
        cost_per_video = None
        cpv_status = "incomplete_pricing" if unpriced > 0 or pending_ops else "no_completed_videos"

    settlement_state = (
        "pending_operations"
        if pending_ops
        else ("unresolved_pricing" if unpriced > 0 else "settled")
    )
    return {
        "settlement_state": settlement_state,
        "pending_operations_count": len(pending_ops),
        "pending_estimated_usd": round(pending_est, 6),
        "provider_reported_usd": reported,
        "observed_usd": observed,
        "estimated_usd": estimated,
        "unpriced_records": unpriced,
        "failed_records_count": len(failed_records),
        "failed_chargeable_usd": failed_chargeable,
        "completed_videos_count": completed_count,
        "cost_per_completed_video_usd": cost_per_video,
        "cost_per_video_status": cpv_status,
    }


def usage_csv(rows):
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        (
            "id",
            "project_id",
            "project",
            "job_id",
            "topic",
            "job_status",
            "attempt_ref",
            "outcome",
            "stage",
            "provider",
            "model",
            "basis",
            "amount_usd",
            "created_at",
        )
    )
    yield buffer.getvalue()
    for item, project_id, status, topic, project_name in rows:
        fields = (
            item.id,
            project_id,
            project_name,
            item.job_id,
            topic,
            status,
            item.metrics.get("attempt_ref"),
            item.metrics.get("outcome"),
            item.stage,
            item.provider,
            item.model,
            item.basis,
            item.amount,
            item.created_at,
        )
        buffer.seek(0)
        buffer.truncate()
        writer.writerow(
            [
                "'" + value if isinstance(value, str) and value.lstrip()[:1] in ("=", "+", "-", "@") else value
                for value in fields
            ]
        )
        yield buffer.getvalue()
