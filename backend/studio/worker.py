import argparse
import hashlib
import json
import logging
import os
import signal
import sqlite3
import threading
from datetime import datetime, timedelta
from pathlib import Path
from shutil import copyfile
from time import monotonic, sleep

from sqlalchemy import func, inspect, or_, select, text
from sqlalchemy.exc import OperationalError, SQLAlchemyError

from studio import spending

from . import providers, shutdown
from .autopilot import ranked_topics, schedule
from .capacity import (
    GLOBAL_MAX_CONCURRENT_JOBS,
    acquire_resource_lease,
    heartbeat_resource_lease,
    release_resource_lease,
)
from .coding_usage import checkpoint_session_usage
from .config import Config
from .connections import resolve
from .contracts import AutopilotInput, Error, canonical, digest, utcnow
from .creative_qa import build_scene_provenance, evaluate_creative_qa
from .db import (
    Artifact,
    Connection,
    Job,
    ProviderOperation,
    Rule,
    Topic,
    Usage,
    Version,
    Workspace,
    db,
    lock_row,
    lock_workspace,
    now,
    uid,
    with_skip_locked,
)
from .finance import production_headroom_usd
from .manifest import read_prior_text_sources, validate_project_bundle
from .media.sandbox_runner import dynamic_renderer_status, render_authored_project
from .media.tts_broker import synthesize_narration_stems
from .providers.http import ProviderError
from .providers.speech_base import VoiceConfiguration
from .providers.speech_registry import get_speech_adapter, resolve_speech_credentials, safe_speech_error_status
from .reference_delivery import load_vision_images, reference_delivery_plan
from .research import dossier, genre_topic_candidates
from .skills_registry import coding_resource_summary, coding_skill_manifest, skill_provenance
from .skills_service import coding_skill_resources, require_pinned_skill_access
from .speech_service import checkpoint_narration_inventory, narration_base_artifacts, validate_custom_voice_access
from .storage import artifact_path, file_hash, store_file
from .story import prepare, publication_blockers
from .workflow import ACTIVE, PLAN_REVIEW, job_event, transition

LOGGER = logging.getLogger("studio.worker")
EXTERNAL = {
    "AUTH_REQUIRED",
    "UNSUPPORTED_CAPABILITY",
    "API_PERMISSION_DENIED",
    "PAYMENT_REQUIRED",
    "PROVIDER_SPEND_LIMIT_EXCEEDED",
    "PROVIDER_USAGE_LIMIT_EXCEEDED",
    "RUNTIME_NOT_READY",
    "UNSAFE_PROVIDER_CONFIGURATION",
    "PRICING_UNVERIFIED",
    "SECRET_STORE_REQUIRED",
    "REMOTE_SUBMISSION_UNKNOWN",
}
ARTIFACTS = {
    "video": ("video.mp4", "video/mp4"),
    "thumbnail": ("thumbnail.jpg", "image/jpeg"),
    "captions": ("captions.vtt", "text/vtt"),
    "qa": ("qa.json", "application/json"),
    "manifest": ("render_manifest.json", "application/json"),
    "project": ("project.zip", "application/zip"),
    "spec": ("video_spec.json", "application/json"),
    "research": ("research.json", "application/json"),
    "brief": ("director_brief.md", "text/markdown"),
    "review_qa": ("review_qa.json", "application/json"),
    "agent_project": ("agent_project.zip", "application/zip"),
    "agent_manifest": ("production-manifest.json", "application/json"),
    "build_log": ("build-log.txt", "text/plain"),
    "render_log": ("render-log.txt", "text/plain"),
    "asset_inventory": ("asset_inventory.json", "application/json"),
    "composition": ("composition.json", "application/json"),
}
VENDOR_FILES = {
    "project.zip": "agent_project.zip",
    "production-manifest.json": "production-manifest.json",
    "build-log.txt": "build-log.txt",
    "render-log.txt": "cloud-render-log.txt",
    "video.mp4": "cloud_video.mp4",
    "captions.vtt": "cloud_captions.vtt",
    "preview.jpg": "cloud_preview.jpg",
    "composition.json": "composition.json",
}

def later(seconds):
    return (utcnow() + timedelta(seconds=seconds)).isoformat()


def _current_alembic_revisions(conf) -> tuple[str, ...] | None:
    try:
        with db(conf) as session:
            if not inspect(session.bind).has_table("alembic_version"):
                return None
            rows = session.execute(text("SELECT version_num FROM alembic_version")).scalars().all()
            return tuple(sorted(str(row) for row in rows)) if rows else None
    except SQLAlchemyError:
        return None


def _is_transient_db_lock(problem: Exception) -> bool:
    if not isinstance(problem, (OperationalError, sqlite3.OperationalError)):
        return False
    text_msg = str(problem).lower()
    return any(
        token in text_msg
        for token in ("database is locked", "database table is locked", "busy", "deadlock", "could not obtain lock")
    )


def _safe_checkpoint_diagnostics(
    problem: Exception,
    stage: str | None,
    *,
    schema_revisions: tuple[str, ...] | None = None,
) -> dict[str, object]:
    info: dict[str, object] = {
        "exception_type": type(problem).__name__,
        "stage": stage or "unknown",
        "worker_pid": os.getpid(),
    }
    if schema_revisions:
        info["schema_revision"] = ",".join(schema_revisions)
    return info


def _studio_source_fingerprint() -> dict[str, tuple[int, int]]:
    root = Path(__file__).resolve().parent
    snapshot: dict[str, tuple[int, int]] = {}
    for path in root.rglob("*.py"):
        try:
            stat = path.stat()
        except OSError:
            continue
        snapshot[str(path)] = (stat.st_mtime_ns, stat.st_size)
    return snapshot


def claim(conf, owner):
    if spending.no_spend():
        return None
    with db(conf, write=True) as session:
        global_active = int(
            session.scalar(
                select(func.count(Job.id)).where(Job.status.in_(ACTIVE), Job.lease_until > now())
            )
            or 0
        )
        if global_active >= GLOBAL_MAX_CONCURRENT_JOBS:
            return None
        query = select(Job.id, Job.workspace_id).where(
            Job.status.in_(ACTIVE), Job.next_at <= now(), or_(Job.lease_until.is_(None), Job.lease_until <= now())
        )
        candidates = list(session.execute(query.order_by(Job.priority.desc(), Job.next_at, Job.created_at).limit(80)))
        for job_id, workspace_id in candidates:
            ws = lock_workspace(session, workspace_id)
            if ws is None:
                continue
            job = session.scalar(
                with_skip_locked(
                    select(Job).where(
                        Job.id == job_id,
                        Job.status.in_(ACTIVE),
                        Job.next_at <= now(),
                        or_(Job.lease_until.is_(None), Job.lease_until <= now()),
                    ),
                    session,
                )
            )
            if job is None:
                continue
            settings = ws.settings
            if job.status not in {"cancellation_requested", "generating"} and settings.get("paused"):
                continue
            if job.status == "generating" and not job.dispatch_attempted and settings.get("paused"):
                continue
            count = session.scalar(
                select(func.count(Job.id)).where(
                    Job.workspace_id == job.workspace_id, Job.lease_until > now(), Job.id != job.id
                )
            )
            if count >= settings.get("max_concurrent_jobs", 2) and job.status != "cancellation_requested":
                continue
            job.lease_owner, job.lease_until = owner, later(conf.lease_seconds)
            acquire_resource_lease(
                session,
                workspace_id=job.workspace_id,
                resource_kind="job",
                resource_key=f"job:{job.id}",
                holder_id=owner,
                ttl_seconds=conf.lease_seconds,
                metadata={"status": job.status},
            )
            return job.id
    return None


class Worker:
    def __init__(self, conf):
        self.conf = conf
        self.owner = uid()
        self.startup_schema = _current_alembic_revisions(conf)

    def schema_drifted(self) -> bool:
        if self.startup_schema is None:
            return False
        current = _current_alembic_revisions(self.conf)
        return current is not None and current != self.startup_schema

    def current(self, session, identifier):
        item = session.get(Job, identifier)
        if item is None or item.lease_owner != self.owner or not item.lease_until or item.lease_until <= now():
            raise Error("LEASE_LOST", "Another worker owns this checkpoint.")
        return item

    def heartbeat(self, identifier, stop):
        while not stop.wait(max(1, self.conf.lease_seconds / 3)):
            with db(self.conf, write=True) as session:
                row = session.get(Job, identifier)
                if row is None or row.lease_owner != self.owner:
                    return
                row.lease_until = later(self.conf.lease_seconds)
                heartbeat_resource_lease(
                    session,
                    resource_kind="job",
                    resource_key=f"job:{identifier}",
                    holder_id=self.owner,
                    ttl_seconds=self.conf.lease_seconds,
                )

    def process_one(self):
        if spending.no_spend():
            return False
        if self.schema_drifted():
            LOGGER.error(
                "Worker %s detected database schema drift from %s; refusing to claim jobs.",
                self.owner,
                self.startup_schema,
            )
            return False
        job_id = claim(self.conf, self.owner)
        if not job_id:
            return False
        stop = threading.Event()
        heartbeat = threading.Thread(target=self.heartbeat, args=(job_id, stop), daemon=True)
        heartbeat.start()
        started = monotonic()
        known_status = None
        try:
            with db(self.conf) as session:
                job = self.current(session, job_id)
                known_status = job.status
            applied = job.applied or {}
            execution_engine = (applied.get("execution") or {}).get("workflow_engine", "legacy")
            if applied.get("graph_narration_revision") and known_status in {"rendering", "qa"}:
                if known_status == "rendering":
                    self.render_graph_narration(job)
                else:
                    self.qa(job)
            elif execution_engine == "langgraph_v1" and known_status != "cancellation_requested":
                self.run_langgraph(job)
            else:
                handler = {
                    "queued": self.begin,
                    "discovering": self.discover,
                    "researching": self.research,
                    "scripting": self.script,
                    "generating": self.generate,
                    "rendering": self.render,
                    "qa": self.qa,
                    "revision_requested": self.begin,
                    "cancellation_requested": self.cancel,
                }[known_status]
                handler(job)
        except shutdown.WorkerDraining:
            LOGGER.info("Leaving job %s at its last durable checkpoint for restart.", job_id)
        except (Error, providers.ProviderError) as problem:
            self.fail(job_id, self._effective_known_status(job_id, known_status), problem)
        except (ValueError, OSError, RuntimeError) as problem:
            LOGGER.exception("Job %s encountered %s during %s", job_id, type(problem).__name__, known_status)
            eff = self._effective_known_status(job_id, known_status)
            self.fail(
                job_id,
                eff,
                Error("STAGE_OUTPUT_INVALID", f"The {eff} checkpoint did not return valid output."),
                diagnostics=_safe_checkpoint_diagnostics(problem, eff, schema_revisions=self.startup_schema),
            )
        except Exception as problem:
            eff = self._effective_known_status(job_id, known_status)
            diag = _safe_checkpoint_diagnostics(problem, eff, schema_revisions=self.startup_schema)
            if _is_transient_db_lock(problem):
                LOGGER.warning(
                    "Job %s hit transient database lock during %s (%s); scheduling retry.",
                    job_id,
                    known_status,
                    type(problem).__name__,
                )
                self.fail(
                    job_id,
                    eff,
                    Error(
                        "TRANSIENT_DB_LOCK",
                        "The database was temporarily busy. The worker will retry this checkpoint.",
                        409,
                        True,
                    ),
                    diagnostics=diag,
                )
            else:
                LOGGER.exception("Job %s encountered %s during %s", job_id, type(problem).__name__, known_status)
                self.fail(
                    job_id,
                    eff,
                    Error("INTERNAL_ERROR", "The worker hit an unexpected checkpoint error."),
                    diagnostics=diag,
                )
        finally:
            stop.set()
            heartbeat.join(timeout=2)
            with db(self.conf, write=True) as session:
                row = session.get(Job, job_id)
                if row is not None and row.lease_owner == self.owner:
                    row.lease_owner = row.lease_until = None
                    release_resource_lease(session, resource_kind="job", resource_key=f"job:{job_id}", holder_id=self.owner)
                    if known_status != row.status:
                        job_event(
                            session,
                            row,
                            "Worker checkpoint persisted.",
                            stage=known_status,
                            elapsed_seconds=round(monotonic() - started, 3),
                        )
        return True

    def _effective_known_status(self, job_id: str, fallback: str | None) -> str | None:
        with db(self.conf) as session:
            row = session.get(Job, job_id)
            if row and (fallback is None or ((row.applied or {}).get("execution") or {}).get("workflow_engine") == "langgraph_v1"):
                return row.status
        return fallback

    def run_langgraph(self, job):
        from .agents.graphs.production import execute_production_graph

        if job.status in {"queued", "revision_requested"}:
            from .runtime_adapters import preflight_required_runtime

            preflight_required_runtime((job.applied or {}).get("execution") or {})
        execute_production_graph(self.conf, job.id, lease_owner=self.owner)

    def fail(self, identifier, known, problem, *, diagnostics: dict[str, object] | None = None):
        if problem.code == "LEASE_LOST":
            return
        try:
            with db(self.conf, write=True) as session:
                row = self.current(session, identifier)
                if (known is not None and row.status != known) or row.status not in ACTIVE:
                    return
                row.resume_status = row.status
                err_payload = {"code": problem.code, "message": str(problem), "retriable": bool(problem.retriable)}
                if diagnostics:
                    err_payload["diagnostics"] = diagnostics
                row.error = err_payload
                if problem.retriable and row.step_attempt < 2:
                    row.step_attempt += 1
                    row.next_at = later(5 * (2**row.step_attempt))
                    job_event(
                        session,
                        row,
                        "Transient failure. The worker will reconcile or retry this checkpoint.",
                        code=problem.code,
                        retry=row.step_attempt,
                        **({"diagnostics": diagnostics} if diagnostics else {}),
                    )
                    return
                transition(
                    session,
                    row,
                    "blocked_external" if problem.code in EXTERNAL else "failed",
                    str(problem),
                    code=problem.code,
                    **({"diagnostics": diagnostics} if diagnostics else {}),
                    **({"notification_kind": "budget_interrupted"} if problem.code in {
                        "REMOTE_SESSION_BUDGET_EXCEEDED", "QUOTA_EXCEEDED", "PROVIDER_SPEND_LIMIT_EXCEEDED",
                    } else {}),
                )
                if (row.config or {}).get("auto_rule_id"):
                    rule = session.get(Rule, row.config["auto_rule_id"])
                    if rule:
                        rule.last_result = {"status": row.status, "job_id": row.id, "reason": str(problem)}
        except Error as err:
            if err.code == "LEASE_LOST":
                return
            raise

    def begin(self, job):
        with db(self.conf, write=True) as session:
            row = self.current(session, job.id)
            if row.status != job.status:
                return
            row.attempt += 1
            if row.status == "revision_requested":
                transition(session, row, "scripting", "Revision started from the saved research and prior version.")
            else:
                needs_discovery = row.config["entry_mode"] == "autonomous" or not row.topic
                next_stage = "discovering" if needs_discovery else "researching"
                transition(session, row, next_stage, "Production started from the persistent queue.")

    def discover(self, job):
        is_auto = job.config["entry_mode"] == "autonomous"
        dedup_window_hours = 168
        if is_auto:
            with db(self.conf) as session:
                rule = scoped_rule(session, job)
                config = AutopilotInput.model_validate(rule.config)
                dedup_window_hours = config.dedup_window_hours
                prior_ctx = [
                    {"title": p.title}
                    for p in session.scalars(select(Topic).where(Topic.workspace_id == job.workspace_id))
                ]
            candidates = ranked_topics(config, prior_topics=prior_ctx)
        else:
            candidates = genre_topic_candidates(
                job.config.get("genre") or "educational",
                job.config.get("region") or "US",
                job.config.get("audience") or "General audience",
                job.applied.get("source_budget", 4),
            )
        with db(self.conf, write=True) as session:
            from .autopilot import select_novel_topic

            row = self.current(session, job.id)
            if row.status != job.status:
                return
            rule = scoped_rule(session, row) if is_auto else None
            prior = list(session.scalars(select(Topic).where(Topic.workspace_id == row.workspace_id)))
            cutoff = (utcnow() - timedelta(hours=dedup_window_hours)).isoformat()
            prior_job_topics = list(
                session.scalars(
                    select(Job.topic).where(
                        Job.workspace_id == row.workspace_id,
                        Job.topic.is_not(None),
                        Job.created_at >= cutoff,
                    )
                )
            )
            chosen = select_novel_topic(
                candidates,
                prior,
                prior_job_topics,
                dedup_window_hours=dedup_window_hours,
            )
            if not chosen and not is_auto and candidates:
                chosen = candidates[0]
            if not chosen:
                raise Error(
                    "NO_QUALIFIED_TOPIC", "No fresh, sufficiently sourced and distinct topic matched the request.", 422
                )
            row.topic = chosen["topic"]
            row.research = {"discovery": chosen, "ranked_candidates": candidates}
            if is_auto:
                session.add(
                    Topic(
                        workspace_id=row.workspace_id,
                        job_id=row.id,
                        fingerprint=chosen["fingerprint"],
                        title=row.topic,
                        evidence=chosen,
                    )
                )
                rule.last_result = {"status": "selected", "job_id": row.id, "candidate": chosen}
            transition(
                session,
                row,
                "researching",
                (
                    "Autopilot selected a fresh topic from retrieved evidence."
                    if is_auto
                    else f"Genre discovery selected topic '{row.topic}' from verified sources."
                ),
                score=chosen["score"],
                signal=chosen["signal"],
            )

    def research(self, job):
        selections = job.applied.get("model_selection", job.config)
        with db(self.conf) as session:
            research = selections["stage1"]
            creative_provider, _, creative_creds = resolve(session, self.conf, job.workspace_id, research, "research")
            providers.research_model(
                creative_provider, creative_creds, research.get("model"), research.get("reasoning_effort"),
            )
            coding = selections["stage2"]
            provider, _, _ = resolve(session, self.conf, job.workspace_id, coding, "production")
            providers.get_coding_driver(provider).validate_model(coding.get("model"), coding.get("reasoning_effort"))
        initial = job.research or {}
        results = dossier(job.topic, job.applied["source_budget"], initial.get("discovery", {}).get("sources"))
        with db(self.conf, write=True) as session:
            row = self.current(session, job.id)
            if row.status != job.status:
                return
            row.research = initial | results
            transition(session, row, "scripting", "Source evidence checkpointed.", retrieved=len(results["sources"]))

    def script(self, job):
        with db(self.conf) as session:
            if session.get(Workspace, job.workspace_id).settings.get("paused"):
                raise Error("STUDIO_PAUSED", "The workspace paused new paid work.", 409, True)
            provider, connection, creds = resolve(
                session, self.conf, job.workspace_id, job.applied.get("model_selection", job.config)["stage1"], "research"
            )
            selection = job.applied.get("model_selection", job.config)["stage1"]
            model = providers.research_model(provider, creds, selection.get("model"), selection.get("reasoning_effort"))
            draft = job.applied.get("creative_plan") or {}
            assignments = draft.get("reference_assignments", []) if draft.get("decision") == "regenerate" else []
            delivery = reference_delivery_plan(
                job.applied.get("reference_observations", []), provider, model,
                job.config.get("reference_vision", False), assignments,
            )
            images = load_vision_images(self.conf, session, job.workspace_id, job.project_id, delivery)

        def charge(kind, amount, result):
            with db(self.conf, write=True) as session:
                row = self.current(session, job.id)
                if row.status != job.status:
                    raise Error("LEASE_LOST", "The job stopped before the next paid request.")
                if kind == "reserve":
                    requests = float(row.applied.get("research_reserved", 0))
                    committed = row.applied.get("managed_reserved_cents", 0) / 100
                    if amount + 0.01 > production_headroom_usd(session, row, requests + committed):
                        raise Error("QUOTA_EXCEEDED", "The job budget cannot safely cover another model request.")
                    row.applied = row.applied | {"research_reserved": requests + amount}
                else:
                    session.add(
                        Usage(
                            workspace_id=row.workspace_id,
                            job_id=row.id,
                            provider=provider,
                            model=result["model"],
                            stage="research",
                            metrics=result["usage"] | {
                                "request_id": result["request_id"], "attempt_ref": row.attempt_ref,
                                "attempt_number": row.attempt, "outcome": "completed",
                            },
                            amount=amount,
                            basis="estimated" if amount is not None else "unavailable",
                        )
                    )

        options = {"vision_images": images} if images else {}
        spec, model, brief = prepare(job, provider, creds, charge, **options)
        with db(self.conf, write=True) as session:
            row = self.current(session, job.id)
            if row.status != job.status:
                return
            row.spec, row.brief, row.stage1_provider, row.stage1_model = spec, brief, provider, model
            if delivery:
                row.applied = row.applied | {"reference_delivery": {
                    "schema_version": "1.0.0", "creative": {"provider": provider, "model": model, "assets": delivery},
                }}
            requires_review = row.config["generation"].get("review_creative_plan", False)
            previous_plan = row.applied.get("creative_plan") or {}
            number = previous_plan["number"] + 1 if previous_plan.get("decision") == "regenerate" else 1
            assignments = previous_plan.get("reference_assignments", []) if number > 1 else []
            plan = {
                "id": uid(),
                "schema_version": "1.0.0",
                "sha256": digest({"video_spec": spec, "director_brief_md": brief, "reference_assignments": assignments}),
                "number": number,
                "decision": None if requires_review else "auto",
            }
            if assignments:
                plan["reference_assignments"] = assignments
            row.applied = row.applied | {"creative_plan": plan}
            if connection != "environment":
                record = session.get(Connection, connection)
                if record:
                    record.capabilities = record.capabilities | {
                        "status": "ready",
                        "reason": "A real structured output and director brief were validated.",
                        "last_verified_at": now(),
                    }
            transition(
                session,
                row,
                PLAN_REVIEW if requires_review else "generating",
                "VideoSpec and director_brief.md passed schema, timeline and source checks.",
                provider=provider,
                model=model,
                spec_sha256=digest(spec),
                notification_kind="script_ready",
            )

    def path(self, job):
        directory = self.conf.data_dir / "work" / job.id / (job.attempt_ref or "unassigned")
        directory.mkdir(parents=True, exist_ok=True)
        return directory

    def _openai_tts_key(self, session, workspace_id) -> str | None:
        try:
            _, _, creds = resolve(session, self.conf, workspace_id, {"provider": "openai"}, "research")
            return creds.get("api_key")
        except Error:
            return None

    def _stage2_settings_payload(self, job, provider: str, model: str | None) -> dict:
        spec_sha = hashlib.sha256(canonical(job.spec)).hexdigest()
        brief_sha = hashlib.sha256((job.brief or "").encode("utf-8")).hexdigest()
        default_model = (
            providers.production.OPENAI_DEFAULT_MODEL
            if provider == "openai_agents"
            else (
                providers.self_managed.DEFAULT_SELF_MANAGED_MODEL
                if provider == "self_managed_openai"
                else providers.production.ANTHROPIC_DEFAULT_MODEL
            )
        )
        return {
            "schema_version": "2.0.0",
            "job_id": job.id,
            "attempt_id": job.attempt_ref,
            "video_spec_sha256": spec_sha,
            "director_brief_sha256": brief_sha,
            "provider_id": provider,
            "provider_model_id": model or default_model,
            "requested_settings": job.config,
            "applied_settings": job.applied,
            "target_format": job.applied["render"],
            "music_enabled": job.applied["render"].get("music", "auto") != "off",
            "caption_enabled": job.applied["render"].get("caption", True),
            "narration_enabled": job.applied["render"].get("narration", True),
            "python_frame_ready": dynamic_renderer_status()["python_frame_ready"],
        }

    def _checkpoint_narration(self, session, job, stems_root, inventory, *, checkpointed_speech: bool = False):
        checkpoint_narration_inventory(
            self.conf, session, job, stems_root, inventory, attempt_ref=job.attempt_ref, checkpointed_speech=checkpointed_speech,
        )

    _checkpoint_session_usage = staticmethod(checkpoint_session_usage)

    def generate(self, job):
        with db(self.conf, write=True) as session:
            row = self.current(session, job.id)
            if row.status != job.status:
                return
            selection = row.applied.get("model_selection", row.config)["stage2"]
            provider, connection, creds = resolve(
                session,
                self.conf,
                row.workspace_id,
                selection,
                "production",
                prior_provider=row.stage2_provider if row.attempt_ref else None,
                prior_connection=row.stage2_connection,
                prior_hash=row.stage2_connection_hash,
            )
            if not row.remote_id and not row.dispatch_attempted:
                require_pinned_skill_access(session, row)
            skill_manifest = coding_skill_manifest(row.applied.get("skills_manifest") or {})
            skill_resources = (
                coding_skill_resources(session, self.conf, skill_manifest.get("skills", []))
                if not row.remote_id and not row.dispatch_attempted else {}
            )
            if any(provider not in skill["compatible_providers"] for skill in skill_manifest.get("skills", [])):
                raise Error("SKILL_INCOMPATIBLE", "The selected coding agent cannot use the snapshotted skills.", 422)
            requested_model = selection.get("model")
            effort = selection.get("reasoning_effort")
            submission_model = row.applied.get("managed_submission_model") if row.attempt_ref else None
            if not row.remote_id and not row.dispatch_attempted:
                submission_model, effort = providers.get_coding_driver(provider).resolve_config(
                    creds, submission_model or requested_model, effort,
                )
            if not row.attempt_ref:
                if session.get(Workspace, job.workspace_id).settings.get("paused"):
                    raise Error("STUDIO_PAUSED", "The workspace paused new paid work.", 409, True)
                row.attempt_ref = uid()
                row.stage2_provider, row.stage2_connection = provider, connection
                row.stage2_connection_hash = digest(creds)
                spent = (
                    float(row.applied.get("research_reserved", 0.0))
                    + float(row.applied.get("narration_reserved_usd", 0.0))
                    + float(row.applied.get("managed_reserved_cents", 0)) / 100.0
                )
                if int(production_headroom_usd(session, row, spent) * 100) < 1:
                    raise Error("QUOTA_EXCEEDED", "The remaining video budget cannot fund managed production.")
                row.applied = row.applied | {
                    "managed_started_at": now(),
                    "managed_budget_cents": None,
                    "managed_attempt_committed_cents": 0,
                    "managed_usage_id": None,
                    "managed_submission_model": submission_model,
                    "managed_terminal_usage": None,
                    "managed_resume_grace_until": None,
                    "managed_budget_warning_sent": False,
                }
                job_event(
                    session,
                    row,
                    "Persisted the remote VIDEO CODING AGENT submission intent.",
                    provider=provider,
                    reference=row.attempt_ref,
                )
            ref = row.attempt_ref
            budget = row.applied.get("managed_budget_cents")
            prior_intent, remote_id = row.dispatch_attempted, row.remote_id
            pending_limit = row.applied.get("managed_pending_limit_cents")
            if pending_limit and session.get(Workspace, row.workspace_id).settings.get("paused"):
                raise Error("STUDIO_PAUSED", "The workspace paused managed session continuation.", 409, True)
            tts_key = self._openai_tts_key(session, row.workspace_id)
            voice_sel_snap = row.applied.get("voice_selection") or {}
            raw_cfg_snap = voice_sel_snap.get("voice_config")
            speaker_cast_snap = voice_sel_snap.get("speaker_cast") or {}
            speech_creds_cache: dict[str, dict] = {}
            needed_speech_providers: set[str] = set()
            if isinstance(raw_cfg_snap, dict) and raw_cfg_snap.get("provider_id"):
                needed_speech_providers.add(raw_cfg_snap["provider_id"])
            for entry in speaker_cast_snap.values():
                if isinstance(entry, dict) and entry.get("provider_id"):
                    needed_speech_providers.add(entry["provider_id"])
            if not remote_id and not prior_intent:
                for pid in needed_speech_providers:
                    _, _, c, _ = resolve_speech_credentials(session, self.conf, row.workspace_id, pid)
                    speech_creds_cache[pid] = c
                if isinstance(raw_cfg_snap, dict) and raw_cfg_snap.get("provider_id") and raw_cfg_snap.get("voice_id"):
                    validate_custom_voice_access(
                        session, row.workspace_id, row.project_id, raw_cfg_snap["provider_id"], raw_cfg_snap["voice_id"],
                    )
                for entry in speaker_cast_snap.values():
                    if isinstance(entry, dict) and entry.get("provider_id") and entry.get("voice_id"):
                        validate_custom_voice_access(
                            session, row.workspace_id, row.project_id, entry["provider_id"], entry["voice_id"],
                        )
            speech_headroom = production_headroom_usd(
                session,
                row,
                float(row.applied.get("research_reserved", 0.0))
                + float(row.applied.get("narration_reserved_usd", 0.0))
                + float(row.applied.get("managed_reserved_cents", 0)) / 100.0,
            )
            job = row

        directory = self.path(job)
        observations = job.applied.get("reference_observations", [])
        model_for_submission = submission_model or requested_model
        if not remote_id:
            op_key = f"legacy-coding:{job.id}:{ref}"
            if prior_intent:
                result = providers.get_coding_driver(provider).recover_submission(creds, ref)
                if not result:
                    with db(self.conf, write=True) as session:
                        op_row = session.scalar(
                            select(ProviderOperation).where(
                                ProviderOperation.workspace_id == job.workspace_id,
                                ProviderOperation.idempotency_key == op_key,
                            )
                        )
                        if op_row is not None:
                            op_row.state = "unknown"
                            op_row.error = {"code": "REMOTE_SUBMISSION_UNKNOWN"}
                            op_row.updated_at = now()
                    raise Error(
                        "REMOTE_SUBMISSION_UNKNOWN",
                        "Provider has not confirmed the submission. Reconcile by correlation ID without submitting again.",
                        409,
                        True,
                    )
                remote_id = result["remote_id"]
                with db(self.conf, write=True) as session:
                    row = self.current(session, job.id)
                    row.remote_id = remote_id
                    op_row = session.scalar(
                        select(ProviderOperation).where(
                            ProviderOperation.workspace_id == job.workspace_id,
                            ProviderOperation.idempotency_key == op_key,
                        )
                    )
                    if op_row is not None:
                        op_row.remote_operation_id = remote_id
                        op_row.state = "running"
                        op_row.error = None
                        op_row.updated_at = now()
            else:
                from .agents.services.speech_checkpoint import durable_speech_dispatch

                stems_root = directory / "broker_stems"
                inventory_path = directory / "asset_inventory.json"
                used_speech_checkpoint = False
                if inventory_path.is_file():
                    inventory = json.loads(inventory_path.read_text("utf-8"))
                else:
                    voice_sel = job.applied.get("voice_selection") or {}
                    raw_cfg = voice_sel.get("voice_config")
                    speaker_cast = voice_sel.get("speaker_cast") or {}
                    effective_cfg = VoiceConfiguration.model_validate(raw_cfg) if raw_cfg else None
                    failed_speech_usage: list[dict] = []

                    def _speech_checkpoint(s_provider, s_model, s_dest, s_inputs, s_synth):
                        return durable_speech_dispatch(
                            self.conf,
                            workspace_id=job.workspace_id,
                            project_id=job.project_id,
                            job_id=job.id,
                            attempt_ref=ref,
                            provider=s_provider,
                            model=s_model,
                            destination=s_dest,
                            inputs=s_inputs,
                            synthesize=s_synth,
                            domain="legacy_speech",
                            lease_owner=self.owner,
                            reuse_unchanged_stem=True,
                        )

                    def _speech_resolver(pid: str):
                        if pid not in speech_creds_cache:
                            with db(self.conf) as s:
                                _, _, c, _ = resolve_speech_credentials(s, self.conf, job.workspace_id, pid)
                                speech_creds_cache[pid] = c
                        return get_speech_adapter(pid), speech_creds_cache[pid]

                    def _custom_validator(pid: str, vid: str):
                        with db(self.conf) as s:
                            validate_custom_voice_access(s, job.workspace_id, job.project_id, pid, vid)

                    def _budget_guard(est_usd: float, ctx: dict):
                        cum_est = float(ctx.get("cumulative_estimated_usd", est_usd))
                        if round(cum_est, 6) > round(speech_headroom, 6):
                            raise Error("QUOTA_EXCEEDED", "Narration cost exceeds the remaining job budget.", 402)

                    def _usage_recorder(entry: dict):
                        if entry.get("failed_paid_attempt"):
                            failed_speech_usage.append(entry)

                    # Execute speech synthesis strictly OUTSIDE any database transaction
                    if effective_cfg or speaker_cast:
                        used_speech_checkpoint = True
                        try:
                            inventory = synthesize_narration_stems(
                                job.spec,
                                stems_root,
                                narration_enabled=job.applied["render"].get("narration", True),
                                requested_voice_id=effective_cfg.voice_id if effective_cfg else job.config.get("voice_id"),
                                openai_api_key=tts_key,
                                voice_config=effective_cfg,
                                speaker_cast=speaker_cast,
                                speech_resolver=_speech_resolver,
                                custom_voice_validator=_custom_validator,
                                budget_guard=_budget_guard,
                                usage_recorder=_usage_recorder,
                                speech_checkpoint=_speech_checkpoint,
                                attempt=job.attempt or 1,
                            )
                        except ProviderError as err:
                            if failed_speech_usage:
                                with db(self.conf, write=True) as u_sess:
                                    for fu in failed_speech_usage:
                                        u_sess.add(Usage(
                                            workspace_id=job.workspace_id,
                                            job_id=job.id,
                                            stage="narration",
                                            provider=fu.get("provider_id") or "speech",
                                            model=fu.get("model_id"),
                                            amount=None,
                                            basis="unavailable",
                                            metrics=fu | {"project_id": job.project_id},
                                        ))
                            raise Error(err.code, str(err), safe_speech_error_status(err), err.retriable) from None
                    else:
                        used_speech_checkpoint = bool(tts_key)
                        inventory = synthesize_narration_stems(
                            job.spec,
                            stems_root,
                            narration_enabled=job.applied["render"].get("narration", True),
                            requested_voice_id=job.config.get("voice_id"),
                            openai_api_key=tts_key,
                            budget_guard=_budget_guard,
                            speech_checkpoint=_speech_checkpoint if tts_key else None,
                            attempt=job.attempt or 1,
                        )
                    inventory_path.write_bytes(canonical(inventory))

                with db(self.conf, write=True) as session:
                    row = self.current(session, job.id)
                    if row.status != job.status:
                        return
                    self._checkpoint_narration(
                        session,
                        row,
                        stems_root,
                        inventory,
                        checkpointed_speech=used_speech_checkpoint,
                    )
                    if session.get(Workspace, job.workspace_id).settings.get("paused"):
                        raise Error("STUDIO_PAUSED", "The workspace paused new paid work.", 409, True)
                    if row.applied.get("managed_budget_cents") is None:
                        committed = int(row.applied.get("managed_reserved_cents", 0))
                        spent = (
                            float(row.applied.get("research_reserved", 0.0))
                            + float(row.applied.get("narration_reserved_usd", 0.0))
                            + committed / 100.0
                        )
                        total_remaining = int(production_headroom_usd(session, row, spent) * 100)
                        remaining_attempts = max(1, row.config["generation"]["max_iterations"] - row.attempt + 1)
                        budget = total_remaining // remaining_attempts if total_remaining >= remaining_attempts else total_remaining
                        if budget < 1:
                            raise Error("QUOTA_EXCEEDED", "The remaining video budget cannot fund managed production.")
                        row.applied = row.applied | {
                            "managed_budget_cents": budget,
                            "managed_reserved_cents": committed + budget,
                            "managed_attempt_committed_cents": budget,
                        }
                    else:
                        budget = int(row.applied["managed_budget_cents"])
                    require_pinned_skill_access(session, row)
                    row.dispatch_attempted = True
                    existing_op = session.scalar(
                        select(ProviderOperation).where(
                            ProviderOperation.workspace_id == row.workspace_id,
                            ProviderOperation.idempotency_key == op_key,
                        )
                    )
                    if existing_op is None:
                        existing_op = ProviderOperation(
                            workspace_id=row.workspace_id,
                            project_id=row.project_id,
                            job_id=row.id,
                            domain="coding_session",
                            provider_id=provider,
                            model_id=model_for_submission or "default",
                            operation_type="start_execution",
                            idempotency_key=op_key,
                            attempt_ref=ref[:120],
                            state="dispatching",
                            dispatch_attempted=True,
                            estimated_cost_usd=round(budget / 100.0, 4),
                            request_snapshot={
                                "reasoning_effort": effort,
                                "container_size": "medium" if row.config["generation"]["preset"] == "studio" else "small",
                            },
                        )
                        session.add(existing_op)
                    else:
                        existing_op.state = "dispatching"
                        existing_op.dispatch_attempted = True
                        existing_op.updated_at = now()
                    job = row

                revision_ctx, prior_sources = self.revision_context(job)
                stage2_settings = self._stage2_settings_payload(job, provider, model_for_submission)
                container_size = "medium" if job.config["generation"]["preset"] == "studio" else "small"
                inputs = {
                    "spec": job.spec,
                    "research": job.research,
                    "brief": job.brief,
                    "settings": stage2_settings,
                    "asset_inventory": inventory,
                    "revision": revision_ctx,
                    "prior_sources": prior_sources,
                    "budget_cents": budget,
                    "container_size": container_size,
                    "reasoning_effort": effort,
                }
                if skill_manifest:
                    inputs["skills_manifest"] = skill_manifest
                    inputs["skill_resources"] = skill_resources
                if observations:
                    inputs["reference_observations"] = observations
                try:
                    from .upload_cleanup import tracking

                    with tracking(self.conf, job.id, provider, creds):
                        result = providers.get_coding_driver(provider).start_execution(
                            creds, ref, inputs, model=model_for_submission
                        )
                except Exception as exc:
                    err_code = getattr(exc, "code", "REMOTE_SUBMISSION_UNKNOWN")
                    with db(self.conf, write=True) as session:
                        op_row = session.scalar(
                            select(ProviderOperation).where(
                                ProviderOperation.workspace_id == job.workspace_id,
                                ProviderOperation.idempotency_key == op_key,
                            )
                        )
                        if op_row is not None:
                            op_row.state = "rejected" if err_code in {"UNSUPPORTED_MODEL_SETTING", "UNSUPPORTED_CAPABILITY", "QUOTA_EXCEEDED"} else "unknown"
                            op_row.error = {"code": err_code}
                            op_row.updated_at = now()
                    raise
            with db(self.conf, write=True) as session:
                row = self.current(session, job.id)
                row.remote_id, row.stage2_model = result["remote_id"], result.get("model")
                row.applied = row.applied | {"managed_reasoning_effort": result.get("reasoning_effort") or effort}
                op_row = session.scalar(
                    select(ProviderOperation).where(
                        ProviderOperation.workspace_id == row.workspace_id,
                        ProviderOperation.idempotency_key == op_key,
                    )
                )
                if op_row is not None:
                    op_row.remote_operation_id = row.remote_id
                    op_row.model_id = row.stage2_model or op_row.model_id
                    op_row.state = "running"
                    op_row.error = None
                    op_row.updated_at = now()
                if skill_manifest and not prior_intent:
                    row.applied = row.applied | {"skills_manifest": row.applied["skills_manifest"] | {
                        "state": "supplied", "attempt_ref": ref, "coding_resources": coding_resource_summary(skill_resources),
                    }}
                if observations and not prior_intent:
                    references = row.applied.get("reference_delivery") or {"schema_version": "1.0.0"}
                    creative_assets = (references.get("creative") or {}).get("assets") or []
                    scene_ids_by_asset = {entry["asset_id"]: entry["scene_ids"] for entry in creative_assets}
                    row.applied = row.applied | {"reference_delivery": references | {
                        "coding": {"provider": provider, "attempt_ref": ref, "assets": [
                            entry | {"reason": "coding_text_only", "scene_ids": scene_ids_by_asset.get(entry["asset_id"], [])}
                            for entry in reference_delivery_plan(observations, provider, model_for_submission, False)
                        ]},
                    }}
                if row.status == job.status:
                    job_event(
                        session,
                        row,
                        "Managed VIDEO CODING AGENT session ID persisted.",
                        provider=provider,
                        remote_id=row.remote_id,
                    )
                    row.next_at = now() if provider == "self_managed_openai" else later(3)
            return

        if pending_limit:
            providers.continue_openai_budget(creds, remote_id, pending_limit)
            with db(self.conf, write=True) as session:
                row = self.current(session, job.id)
                if row.status != job.status:
                    return
                row.applied = row.applied | {
                    "managed_pending_limit_cents": None,
                    "managed_resume_grace_until": later(20),
                }
                row.next_at = later(5)
                job_event(session, row, "OpenAI confirmed the updated budget on the existing session.")
            return

        status = providers.get_coding_driver(provider).poll_execution(creds, remote_id)
        remote_state = status["status"]
        if (
            status.get("error_code") == "REMOTE_SESSION_BUDGET_EXCEEDED"
            and (job.applied.get("managed_resume_grace_until") or "") > now()
        ):
            with db(self.conf, write=True) as session:
                row = self.current(session, job.id)
                if row.status == job.status:
                    row.next_at = later(5)
            return
        if remote_state == "running":
            with db(self.conf, write=True) as session:
                row = self.current(session, job.id)
                if row.status != job.status:
                    return
                threshold = session.get(Workspace, row.workspace_id).settings.get("session_budget_warning_percent", 80)
                limit = row.applied.get("managed_budget_cents", 0)
                observed = (status.get("usage") or {}).get("provider_cost_usd")
                if limit and observed is not None and 10_000 * observed >= threshold * limit and not row.applied.get("managed_budget_warning_sent"):
                    row.applied = row.applied | {"managed_budget_warning_sent": True}
                    job_event(
                        session, row, "The provider reports that this coding session is approaching its budget.",
                        notification_kind="budget_warning", observed_usd=observed, session_limit_cents=limit,
                    )
                if utcnow() - datetime.fromisoformat(row.applied["managed_started_at"]) > timedelta(
                    seconds=row.config["generation"]["timeout_seconds"]
                ):
                    transition(
                        session,
                        row,
                        "cancellation_requested",
                        "Managed execution reached its time limit. Cancellation requested.",
                    )
                    return
                last = row.applied.get("provider_activity")
                if status.get("events") and status["events"] != last:
                    row.applied = row.applied | {"provider_activity": status["events"]}
                    for message in status["events"]:
                        job_event(session, row, message)
                row.next_at = later(5)
            return

        with db(self.conf, write=True) as session:
            row = self.current(session, job.id)
            if row.status != job.status:
                return
            checkpoint_session_usage(session, row, status.get("usage") or {}, remote_state == "completed")
            job = row
        if remote_state != "completed":
            message = next(iter(status.get("events") or []), "The managed coding agent did not complete its turn.")
            err_code = status.get("error_code") or "REMOTE_EXECUTION_FAILED"
            raise Error(err_code, message)

        payloads = providers.get_coding_driver(provider).collect_outputs(creds, remote_id)
        raw_manifest = json.loads(payloads["production-manifest.json"])
        if raw_manifest.get("remote_session_id") in {None, "", "SESSION_ID_PENDING", "unknown"}:
            raw_manifest["remote_session_id"] = remote_id
        if not raw_manifest.get("provider_id"):
            raw_manifest["provider_id"] = provider
        if not raw_manifest.get("provider_model_id") and job.stage2_model:
            raw_manifest["provider_model_id"] = job.stage2_model

        try:
            validated_manifest, _ = validate_project_bundle(
                raw_manifest,
                payloads["project.zip"],
                expected_job_id=job.id,
                expected_attempt_id=job.attempt_ref,
                expected_provider_id=provider,
            )
        except Error as exc:
            if job.attempt < job.config["generation"]["max_iterations"]:
                self._schedule_repair(job.id, str(exc), payloads.get("project.zip"))
                return
            raise

        for remote_name, local_name in VENDOR_FILES.items():
            if payloads.get(remote_name):
                (directory / local_name).write_bytes(payloads[remote_name])
        (directory / "production-manifest.json").write_bytes(canonical(validated_manifest))
        files = {name: file_hash(directory / name) for name in VENDOR_FILES.values() if (directory / name).is_file()}
        with db(self.conf, write=True) as session:
            row = self.current(session, job.id)
            if row.status != job.status:
                return
            row.applied = row.applied | {"agent_artifact_hashes": files}
            op_row = session.scalar(
                select(ProviderOperation).where(
                    ProviderOperation.workspace_id == row.workspace_id,
                    ProviderOperation.idempotency_key == f"legacy-coding:{row.id}:{ref}",
                )
            )
            if op_row is not None:
                usage_info = status.get("usage") or {}
                op_row.state = "completed"
                op_row.remote_operation_id = remote_id
                op_row.observed_cost_usd = usage_info.get("provider_cost_usd")
                op_row.cost_basis = usage_info.get("cost_basis") or ("provider_reported" if usage_info.get("provider_cost_usd") is not None else "unavailable")
                op_row.result_metadata = {
                    "artifacts": sorted(files),
                    "manifest_sha256": file_hash(directory / "production-manifest.json"),
                    "remote_session_id": remote_id,
                }
                op_row.updated_at = now()
            if connection != "environment":
                record = session.get(Connection, connection)
                if (
                    record
                    and resolve(
                        session,
                        self.conf,
                        row.workspace_id,
                        row.applied.get("model_selection", row.config)["stage2"],
                        "production",
                        prior_provider=provider,
                        prior_connection=connection,
                        prior_hash=row.stage2_connection_hash,
                    )[0]
                    == provider
                ):
                    record.capabilities = record.capabilities | {
                        "status": "ready",
                        "reason": "Real managed coding session and authored source project verified.",
                        "last_verified_at": now(),
                    }
            transition(
                session,
                row,
                "rendering",
                "Downloaded and verified v2.0.0 cloud-authored video project.",
                files=files,
                source_files=[f["path"] for f in validated_manifest["generated_source_files"]],
                engine=validated_manifest["runtime"]["engine"],
            )

    def _schedule_repair(self, job_id: str, error_message: str, failed_zip: bytes | None = None):
        with db(self.conf, write=True) as session:
            row = self.current(session, job_id)
            if failed_zip:
                (self.path(row) / "failed_project.zip").write_bytes(failed_zip)
            row.attempt += 1
            prior_rev = row.revision or {}
            row.revision = prior_rev | {
                "repair_error": error_message[-1500:], "repair_attempt": row.attempt, "repair_ref": row.attempt_ref,
            }
            row.remote_id = row.attempt_ref = None
            row.dispatch_attempted = False
            if row.status == "rendering":
                transition(
                    session,
                    row,
                    "generating",
                    f"Render failed; scheduling bounded VIDEO CODING AGENT repair (attempt {row.attempt}).",
                    error=error_message[:200],
                )
            else:
                row.next_at = now()
                job_event(
                    session,
                    row,
                    f"Source validation failed; scheduling bounded VIDEO CODING AGENT repair (attempt {row.attempt}).",
                    error=error_message[:200],
                )

    def revision_context(self, job) -> tuple[dict | None, dict[str, str]]:
        if not job.revision:
            return None, {}
        prior_sources: dict[str, str] = {}
        version_id = job.revision.get("version_id")
        if version_id:
            with db(self.conf) as session:
                previous = session.scalar(
                    select(Artifact).where(Artifact.version_id == version_id, Artifact.kind == "agent_project")
                )
            if previous:
                data = artifact_path(self.conf, previous.storage_key)
                if file_hash(data) == previous.sha256:
                    prior_sources = read_prior_text_sources(data)
        repair_ref = job.revision.get("repair_ref")
        if isinstance(repair_ref, str) and len(repair_ref) == 36 and all(c in "abcdef0123456789-" for c in repair_ref):
            failed_zip = self.conf.data_dir / "work" / job.id / repair_ref / "failed_project.zip"
            prior_sources = read_prior_text_sources(failed_zip) or prior_sources
        return job.revision, prior_sources

    def render(self, job):
        directory = self.path(job)
        for name, checksum in job.applied["agent_artifact_hashes"].items():
            if file_hash(directory / name) != checksum:
                raise Error("ARTIFACT_INVALID", "The remote project checkpoint changed before rendering.")
        manifest_bytes = (directory / "production-manifest.json").read_bytes()
        archive_bytes = (directory / "agent_project.zip").read_bytes()
        inventory = (
            json.loads((directory / "asset_inventory.json").read_text("utf-8"))
            if (directory / "asset_inventory.json").is_file()
            else {"assets": []}
        )
        cloud_mp4 = (directory / "cloud_video.mp4").read_bytes() if (directory / "cloud_video.mp4").is_file() else None
        stems_dir = directory / "broker_stems" / "assets" / "audio"

        options = job.applied["render"] | {"preset": job.config["generation"]["preset"]}
        if job.config.get("voice_id"):
            options["voice_id"] = job.config["voice_id"]
        last = 0
        started = monotonic()

        def progress(done, total):
            nonlocal last
            if done == total or done >= last + max(24, total // 10):
                with db(self.conf, write=True) as session:
                    row = self.current(session, job.id)
                    if row.status != job.status:
                        raise Error("LEASE_LOST", "The renderer received a cancellation request.")
                    job_event(
                        session,
                        row,
                        "Frames rendered from cloud-authored project.",
                        frames_done=done,
                        frames_total=total,
                    )
                last = done

        output = directory / f"render-{uid()}"
        try:
            result = render_authored_project(
                job.spec,
                manifest_bytes,
                archive_bytes,
                output,
                motion_lock=(job.applied.get("cp2") or {}).get("committed_runtime"),
                motion_cache=self.conf.data_dir / "motion-cache" / job.workspace_id / job.id,
                options=options,
                asset_inventory=inventory,
                stems_dir=stems_dir if stems_dir.is_dir() else None,
                cloud_mp4_bytes=cloud_mp4,
                on_progress=progress,
            )
        except Error as exc:
            if exc.code == "SOURCE_UNVERIFIED" and job.attempt < job.config["generation"]["max_iterations"]:
                self._schedule_repair(job.id, str(exc), archive_bytes)
                return
            raise

        with db(self.conf, write=True) as session:
            row = self.current(session, job.id)
            if row.status != job.status:
                return
            row.applied = row.applied | {"render_directory": output.name}
            session.add(
                Usage(
                    workspace_id=row.workspace_id,
                    job_id=row.id,
                    provider=f"avs_{result['manifest']['engine']}",
                    stage="render",
                    metrics={
                        "seconds": round(monotonic() - started, 3),
                        "width": options["width"],
                        "height": options["height"],
                        "fps": options["fps"],
                        "concurrency": options["concurrency"],
                        "render_mode": result["manifest"]["render_mode"],
                        "attempt_ref": row.attempt_ref,
                        "attempt_number": row.attempt,
                        "outcome": "completed",
                    },
                    basis="unavailable",
                )
            )
            transition(
                session,
                row,
                "qa",
                "Source-project render and FFprobe decode checks finished.",
                passed=result["qa"]["passed"],
                engine=result["manifest"]["engine"],
            )

    def render_graph_narration(self, job):
        revision = job.applied["graph_narration_revision"]
        directory = self.conf.data_dir / "work" / job.id / revision["directory"]
        inventory_path = directory / "asset_inventory.json"
        if not inventory_path.is_file() or file_hash(inventory_path) != revision["inventory_sha256"]:
            raise Error("ARTIFACT_INVALID", "The saved revised narration inventory failed its hash check.")
        base, paths = narration_base_artifacts(self.conf, job, revision["base_version_id"],
                                               ("video", "thumbnail", "project", "agent_project", "agent_manifest"))
        with db(self.conf) as session:
            source = session.get(Version, base.provenance.get("visual_source_version_id") or base.id)
        if source is None or source.job_id != job.id:
            raise Error("ARTIFACT_INVALID", "The authored spec for this narration revision is unavailable.")
        manifest_bytes = paths["agent_manifest"].read_bytes()
        archive_bytes = paths["agent_project"].read_bytes()
        output = directory / f"render-{uid()}"
        inventory = json.loads(inventory_path.read_text("utf-8"))
        stems_dir = directory / "broker_stems" / "assets" / "audio"
        for asset in inventory.get("assets", []):
            stem = (directory / "broker_stems" / asset["path"]).resolve()
            if not stem.is_relative_to(stems_dir.resolve()) or not stem.is_file() or file_hash(stem) != asset["sha256"]:
                raise Error("ARTIFACT_INVALID", "A revised narration stem failed its hash check.")
        options = job.applied["render"] | {"preset": job.config["generation"]["preset"], "narration": True}
        render_authored_project(job.spec, manifest_bytes, archive_bytes, output, options=options,
                                asset_inventory=inventory, stems_dir=stems_dir,
                                motion_lock=(job.applied.get("cp2") or {}).get("committed_runtime"),
                                preserved_visuals=(paths["video"], paths["thumbnail"]),
                                base_audio_project=paths["project"], authored_spec=source.spec)
        copyfile(paths["agent_project"], directory / "agent_project.zip")
        copyfile(paths["agent_manifest"], directory / "production-manifest.json")
        with db(self.conf, write=True) as session:
            row = self.current(session, job.id)
            if row.status != "rendering" or row.active_version_id != revision["base_version_id"]:
                raise Error("LEASE_LOST", "The base version changed before the narration mix was ready.")
            row.applied = row.applied | {"render_directory": output.name}
            transition(session, row, "qa", "Narration and captions updated using the saved video stream.")

    def qa(self, job):
        narration_revision = job.applied.get("graph_narration_revision")
        directory = (self.conf.data_dir / "work" / job.id / narration_revision["directory"]
                     if narration_revision else self.path(job))
        output = directory / job.applied["render_directory"]
        qa = json.loads((output / "qa.json").read_text("utf-8"))
        if not qa.get("passed") or not qa.get("authored_source_verified"):
            raise Error("QA_FAILED", "Rendered output failed technical or source-authorship QA.")
        qa["publication_blockers"] = publication_blockers(job.spec, job.research)
        if (
            (narration_revision or job.applied["render"]["narration"])
            and qa.get("audio_info", {}).get("fallback_used")
            and os.getenv("STUDIO_VOICE_DISTRIBUTION_APPROVED") != "1"
        ):
            qa["publication_blockers"].append("Fallback system voice used; confirm distribution rights before release.")
        qa["claims_status"] = "human_verification_required"
        base = None
        if narration_revision:
            with db(self.conf) as session:
                base = session.get(Version, narration_revision["base_version_id"])
            if base is None or base.job_id != job.id:
                raise Error("VERSION_CONFLICT", "The base video is unavailable for narration quality review.")
            qa["publication_blockers"] = list(dict.fromkeys(
                qa["publication_blockers"] + base.qa.get("publication_blockers", [])
            ))
            qa["base_video_stream_reused"] = True
        qa["creative_qa"] = evaluate_creative_qa(technical_qa=qa, spec=job.spec)
        (directory / "review_qa.json").write_bytes(canonical(qa))
        (directory / "video_spec.json").write_bytes(canonical(job.spec))
        (directory / "research.json").write_bytes(canonical(job.research))
        (directory / "director_brief.md").write_text(job.brief, "utf-8")
        checksum = file_hash(output / "video.mp4")
        agent_manifest = json.loads((directory / "production-manifest.json").read_text("utf-8"))
        inv_path = directory / "asset_inventory.json"
        asset_inv = json.loads(inv_path.read_text("utf-8")) if inv_path.is_file() else {"assets": []}
        with db(self.conf, write=True) as session:
            row = lock_row(session, Job, job.id)
            if row is None or row.lease_owner != self.owner or row.lease_until <= now():
                raise Error("LEASE_LOST", "Another worker owns this checkpoint.")
            if row.status != job.status:
                return
            if base and row.active_version_id != base.id:
                raise Error("VERSION_CONFLICT", "The base video changed before the narration revision was saved.")
            number = (
                session.scalar(select(func.coalesce(func.max(Version.number), 0)).where(Version.job_id == row.id)) + 1
            )
            version = Version(
                job_id=row.id,
                number=number,
                sha256=checksum,
                spec=row.spec,
                research=row.research,
                qa=qa,
                metadata_={
                    "title": row.spec["publishing"]["suggested_title"][:100],
                    "caption": row.spec["publishing"]["suggested_caption"][:2200],
                    "privacy": "private",
                    "account_ids": row.config["stage3"]["destination_account_ids"],
                },
                provenance={
                    **(base.provenance if base else {}),
                    "stage1_provider": row.stage1_provider,
                    "stage1_model": row.stage1_model,
                    "stage2_provider": row.stage2_provider,
                    "stage2_model": row.stage2_model,
                    "remote_id": row.remote_id,
                    "attempt_ref": row.attempt_ref,
                    "spec_sha256": digest(row.spec),
                    "director_brief_sha256": hashlib.sha256((row.brief or "").encode("utf-8")).hexdigest(),
                    "runtime_engine": agent_manifest["runtime"]["engine"],
                    "render_mode": qa.get("render_mode", "hybrid"),
                    "generated_source_files": agent_manifest["generated_source_files"],
                    "source_artifact_sha256": agent_manifest["source_artifact_sha256"],
                    "scene_provenance": build_scene_provenance(
                        spec=row.spec,
                        research=row.research,
                        manifest=agent_manifest,
                        asset_inventory=asset_inv,
                        creative_qa_report=qa.get("creative_qa"),
                        technical_qa=qa,
                        reference_delivery=row.applied.get("reference_delivery"),
                    ),
                    **({"licensed_assets": asset_inv["licensed_assets"]} if asset_inv.get("licensed_assets") else {}),
                    **({"reference_delivery": row.applied["reference_delivery"]} if row.applied.get("reference_delivery") else {}),
                    **({"skills_manifest": skill_provenance(row.applied["skills_manifest"])} if row.applied.get("skills_manifest") else {}),
                    **({
                        "parent_version_id": base.id,
                        "narration_attempt_ref": narration_revision["directory"],
                        "source_video_spec_sha256": agent_manifest["video_spec_sha256"],
                        "visual_source_version_id": base.provenance.get("visual_source_version_id") or base.id,
                        "revision_kind": "narration",
                    } if base else {}),
                },
            )
            session.add(version)
            session.flush()
            for kind, (name, mime) in ARTIFACTS.items():
                path = output / name if (output / name).exists() else directory / name
                if path.is_file():
                    identifier = uid()
                    key = f"{row.workspace_id}/{identifier}"
                    sha, size = store_file(self.conf, key, path)
                    session.add(
                        Artifact(
                            id=identifier,
                            version_id=version.id,
                            kind=kind,
                            storage_key=key,
                            sha256=sha,
                            size=size,
                            mime=mime,
                            filename=name,
                        )
                    )
            from .delivery import queue_delivery_materialization, revoke_variant_approvals

            session.flush()
            revoke_variant_approvals(session, job_id=row.id)
            queue_delivery_materialization(session, row, version)
            row.active_version_id, row.error, row.revision = version.id, None, None
            if base:
                row.applied = {key: value for key, value in row.applied.items() if key != "graph_narration_revision"}
            transition(
                session,
                row,
                "awaiting_review",
                ("The revised narration mix is ready for human review." if base else
                 "An immutable, playable version rendered from cloud-authored source is ready for human review."),
                version=number,
                asset_sha256=checksum,
            )

    def cancel(self, job):
        if job.applied.get("graph_narration_revision"):
            with db(self.conf, write=True) as session:
                row = self.current(session, job.id)
                if row.status == "cancellation_requested":
                    row.applied = {key: value for key, value in row.applied.items() if key != "graph_narration_revision"}
                    transition(session, row, "canceled", "The narration revision was canceled.")
            return
        with db(self.conf) as session:
            scenes = list(session.scalars(select(ProviderOperation).where(
                ProviderOperation.workspace_id == job.workspace_id, ProviderOperation.job_id == job.id,
                ProviderOperation.domain == "scene_coding", ProviderOperation.state.in_({"dispatching", "running"}),
            )))
            if scenes:
                preference = job.applied["model_selection"]["stage2"]
                _, _, scene_creds = resolve(session, self.conf, job.workspace_id, preference, "production",
                                            prior_provider=job.stage2_provider, prior_connection=job.stage2_connection,
                                            prior_hash=job.stage2_connection_hash)
        for scene in scenes:
            driver = providers.get_coding_driver(scene.provider_id)
            remote = scene.remote_operation_id
            if not remote:
                recovered = driver.recover_submission(scene_creds, scene.attempt_ref)
                if not recovered:
                    raise Error("REMOTE_SUBMISSION_UNKNOWN", "Pending scene work could not be found yet.", 409, True)
                remote = recovered["remote_id"]
            status = driver.poll_execution(scene_creds, remote)
            if status["status"] == "running" and not driver.cancel_execution(scene_creds, remote):
                with db(self.conf, write=True) as session:
                    self.current(session, job.id).next_at = later(8)
                return
            with db(self.conf, write=True) as session:
                self.current(session, job.id)
                op = session.get(ProviderOperation, scene.id)
                op.remote_operation_id = remote
                op.state = "canceled" if status["status"] == "running" else status["status"]
                op.updated_at = now()
        if job.dispatch_attempted:
            with db(self.conf) as session:
                provider, _, creds = resolve(
                    session,
                    self.conf,
                    job.workspace_id,
                    job.applied.get("model_selection", job.config)["stage2"],
                    "production",
                    prior_provider=job.stage2_provider,
                    prior_connection=job.stage2_connection,
                    prior_hash=job.stage2_connection_hash,
                )
            remote = job.remote_id
            if not remote:
                result = providers.get_coding_driver(provider).recover_submission(creds, job.attempt_ref)
                if not result:
                    raise Error("REMOTE_SUBMISSION_UNKNOWN", "Pending remote work could not be found yet.", 409, True)
                remote = result["remote_id"]
            driver = providers.get_coding_driver(provider)
            status = driver.poll_execution(creds, remote)
            if status["status"] == "running" and not driver.cancel_execution(creds, remote):
                with db(self.conf, write=True) as session:
                    row = self.current(session, job.id)
                    row.next_at = later(8)
                return
        with db(self.conf, write=True) as session:
            row = self.current(session, job.id)
            transition(session, row, "canceled", "The worker confirmed there is no active production for this request.")


def scoped_rule(session, job):
    rule_id = job.config.get("auto_rule_id")
    rule = session.get(Rule, rule_id) if rule_id else None
    if rule is None or rule.workspace_id != job.workspace_id:
        raise Error("RULE_NOT_FOUND", "The Autopilot rule is no longer available.")
    return rule


def main():
    from .capacity import reclaim_stale_leases
    from .delivery import process_pending_delivery
    from .editor_service import process_pending_edit
    from .intelligence import process_discovery
    from .paid_intelligence import process_paid_intelligence
    from .skill_source import process_skill_source

    parser = argparse.ArgumentParser(description="Run a durable Studio worker.")
    parser.add_argument("--once", action="store_true", help="Process at most one runnable checkpoint.")
    parser.add_argument("--publisher", action="store_true", help="Run the isolated publication worker.")
    arguments = parser.parse_args()
    conf = Config()
    logging.basicConfig(level=logging.INFO)
    if not arguments.publisher and not os.getenv("STUDIO_MOTION_SOCKET") and not os.getenv("STUDIO_RENDER_SOCKET"):
        from .media.motion_guard import recover

        recover()
    with db(conf, write=True) as session:
        reclaim_stale_leases(session)
    interval = 0.0
    cleanup_at = 0.0
    stale_check_at = 0.0
    prefer_discovery = True
    worker = Worker(conf)
    startup_fingerprint = None if arguments.once else _studio_source_fingerprint()
    watch_source = not arguments.once and os.getenv("STUDIO_DISABLE_STALE_RELOAD_EXIT") != "1"
    if arguments.publisher:
        from . import instagram, youtube
    signal.signal(signal.SIGTERM, shutdown.request_shutdown)
    while not shutdown.draining:
        if not arguments.once and monotonic() >= stale_check_at:
            stale_check_at = monotonic() + 5
            if worker.schema_drifted():
                LOGGER.error("Worker detected database schema migration; exiting stale worker cleanly.")
                return
            if watch_source and startup_fingerprint is not None and _studio_source_fingerprint() != startup_fingerprint:
                LOGGER.error("Worker detected updated backend source files on disk; exiting stale worker cleanly.")
                return
        try:
            if arguments.publisher:
                worked = youtube.process_one(conf) or instagram.process_one(conf)
            else:
                if monotonic() >= cleanup_at:
                    from .upload_cleanup import recover_one

                    try:
                        cleanup_at = monotonic() + (1 if recover_one(conf) else 10)
                    except Exception:
                        cleanup_at = monotonic() + 30
                        LOGGER.warning("Upload cleanup deferred until the next worker scan.")
                if monotonic() >= interval:
                    schedule(conf)
                    interval = monotonic() + 20
                if shutdown.draining:
                    return
                worked = (
                    (prefer_discovery and (process_paid_intelligence(conf) or process_skill_source(conf) or process_discovery(conf)))
                    or process_pending_delivery(conf) or worker.process_one()
                    or process_pending_edit(conf) or _process_one_video_op(conf)
                    or (not prefer_discovery and (process_paid_intelligence(conf) or process_skill_source(conf) or process_discovery(conf)))
                )
                prefer_discovery = not prefer_discovery
        except Exception:
            LOGGER.exception("Worker loop iteration failed.")
            if arguments.once:
                raise
            sleep(2)
            continue
        if arguments.once:
            return
        if not worked:
            sleep(1)


def _process_one_video_op(conf: Config) -> bool:
    if spending.no_spend():
        return False
    from .video_gen_service import ACTIVE_OP_STATES, advance_video_operation

    with db(conf) as session:
        op = session.scalar(
            select(ProviderOperation)
            .where(ProviderOperation.domain == "video_generation", ProviderOperation.state.in_(ACTIVE_OP_STATES),
                   ProviderOperation.next_at <= now())
            .order_by(ProviderOperation.next_at, ProviderOperation.created_at)
            .limit(1)
        )
    if op is None:
        return False
    try:
        advance_video_operation(conf, op.workspace_id, op.id)
    except (Error, ProviderError) as problem:
        LOGGER.info("Video operation %s could not advance (%s)", op.id, problem.code)
        with db(conf, write=True) as session:
            row = session.get(ProviderOperation, op.id)
            if row.state == op.state:
                row.error = {"code": problem.code, "message": str(problem)}
                row.next_at = later(30)
    return True


if __name__ == "__main__":
    main()
