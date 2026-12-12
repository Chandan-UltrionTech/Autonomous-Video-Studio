import argparse
import hashlib
import json
import logging
import os
import threading
from datetime import datetime, timedelta
from pathlib import Path
from time import monotonic, sleep

from sqlalchemy import func, or_, select

from . import providers
from .autopilot import ranked_topics, schedule
from .config import Config
from .connections import resolve
from .contracts import AutopilotInput, Error, canonical, digest, utcnow
from .db import Artifact, Connection, Job, Rule, StageArtifact, Topic, Usage, Version, Workspace, db, now, uid
from .manifest import inspect_archive, validate_project_bundle
from .media.sandbox_runner import dynamic_renderer_status, render_authored_project
from .media.tts_broker import synthesize_narration_stems
from .research import dossier, genre_topic_candidates, words
from .storage import artifact_path, file_hash, store_file
from .story import prepare, publication_blockers
from .workflow import ACTIVE, job_event, transition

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
TEXT_SOURCE_SUFFIXES = {".html", ".js", ".mjs", ".ts", ".tsx", ".jsx", ".css", ".py", ".json", ".md", ".sh", ".txt"}


def later(seconds):
    return (utcnow() + timedelta(seconds=seconds)).isoformat()


def claim(conf, owner):
    with db(conf, write=True) as session:
        query = select(Job).where(
            Job.status.in_(ACTIVE), Job.next_at <= now(), or_(Job.lease_until.is_(None), Job.lease_until <= now())
        )
        for job in session.scalars(query.order_by(Job.priority.desc(), Job.next_at, Job.created_at).limit(80)):
            settings = session.get(Workspace, job.workspace_id).settings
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
            return job.id
    return None


def _extract_prior_text_sources(zip_path: Path, max_total_bytes: int = 350_000) -> dict[str, str]:
    if not zip_path.is_file():
        return {}
    try:
        entries = inspect_archive(zip_path.read_bytes())
    except Error:
        return {}
    sources: dict[str, str] = {}
    used = 0
    for rel_path, raw in sorted(entries.items()):
        suffix = Path(rel_path).suffix.lower()
        if suffix not in TEXT_SOURCE_SUFFIXES or rel_path.startswith("assets/"):
            continue
        if len(raw) > 80_000 or used + len(raw) > max_total_bytes:
            continue
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            continue
        sources[rel_path] = text
        used += len(raw)
    return sources


class Worker:
    def __init__(self, conf):
        self.conf = conf
        self.owner = uid()

    def current(self, session, identifier):
        item = session.get(Job, identifier)
        if item.lease_owner != self.owner or item.lease_until <= now():
            raise Error("LEASE_LOST", "Another worker owns this checkpoint.")
        return item

    def heartbeat(self, identifier, stop):
        while not stop.wait(max(1, self.conf.lease_seconds / 3)):
            with db(self.conf, write=True) as session:
                row = session.get(Job, identifier)
                if row.lease_owner != self.owner:
                    return
                row.lease_until = later(self.conf.lease_seconds)

    def process_one(self):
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
        except (Error, providers.ProviderError) as problem:
            self.fail(job_id, known_status, problem)
        except (ValueError, OSError, RuntimeError) as problem:
            LOGGER.exception("Job %s encountered %s during %s", job_id, type(problem).__name__, known_status)
            self.fail(
                job_id,
                known_status,
                Error("STAGE_OUTPUT_INVALID", f"The {known_status} checkpoint did not return valid output."),
            )
        except Exception as problem:
            LOGGER.error("Job %s encountered %s during %s: %s", job_id, type(problem).__name__, known_status, problem)
            self.fail(job_id, known_status, Error("INTERNAL_ERROR", "The worker hit an unexpected checkpoint error."))
        finally:
            stop.set()
            heartbeat.join(timeout=2)
            with db(self.conf, write=True) as session:
                row = session.get(Job, job_id)
                if row.lease_owner == self.owner:
                    row.lease_owner = row.lease_until = None
                    if known_status != row.status:
                        job_event(
                            session,
                            row,
                            "Worker checkpoint persisted.",
                            stage=known_status,
                            elapsed_seconds=round(monotonic() - started, 3),
                        )
        return True

    def fail(self, identifier, known, problem):
        if problem.code == "LEASE_LOST":
            return
        with db(self.conf, write=True) as session:
            row = self.current(session, identifier)
            if row.status != known or row.status not in ACTIVE:
                return
            row.resume_status = row.status
            row.error = {"code": problem.code, "message": str(problem), "retriable": bool(problem.retriable)}
            if problem.retriable and row.step_attempt < 2:
                row.step_attempt += 1
                row.next_at = later(5 * (2**row.step_attempt))
                job_event(
                    session,
                    row,
                    "Transient failure. The worker will reconcile or retry this checkpoint.",
                    code=problem.code,
                    retry=row.step_attempt,
                )
                return
            transition(
                session,
                row,
                "blocked_external" if problem.code in EXTERNAL else "failed",
                str(problem),
                code=problem.code,
                **({"notification_kind": "budget_interrupted"} if problem.code in {
                    "REMOTE_SESSION_BUDGET_EXCEEDED", "QUOTA_EXCEEDED", "PROVIDER_SPEND_LIMIT_EXCEEDED",
                } else {}),
            )
            if row.config.get("auto_rule_id"):
                rule = session.get(Rule, row.config["auto_rule_id"])
                if rule:
                    rule.last_result = {"status": row.status, "job_id": row.id, "reason": str(problem)}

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
        if is_auto:
            with db(self.conf) as session:
                rule = scoped_rule(session, job)
                config = AutopilotInput.model_validate(rule.config)
            candidates = ranked_topics(config)
        else:
            candidates = genre_topic_candidates(
                job.config.get("genre") or "educational",
                job.config.get("region") or "US",
                job.config.get("audience") or "General audience",
                job.applied.get("source_budget", 4),
            )
        with db(self.conf, write=True) as session:
            row = self.current(session, job.id)
            if row.status != job.status:
                return
            rule = scoped_rule(session, row) if is_auto else None
            prior = session.scalars(select(Topic).where(Topic.workspace_id == row.workspace_id)).all()
            used = [words(item.title) for item in prior] + [
                words(title)
                for title in session.scalars(
                    select(Job.topic).where(Job.workspace_id == row.workspace_id, Job.topic.is_not(None))
                )
            ]

            def novel(candidate):
                tokens = words(candidate["topic"])
                return all(len(tokens & other) / max(1, len(tokens | other)) < 0.72 for other in used)

            chosen = next((candidate for candidate in candidates if novel(candidate)), None)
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
            providers.validate_managed_effort(provider, coding.get("model"), coding.get("reasoning_effort"))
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

        def charge(kind, amount, result):
            with db(self.conf, write=True) as session:
                row = self.current(session, job.id)
                if row.status != job.status:
                    raise Error("LEASE_LOST", "The job stopped before the next paid request.")
                if kind == "reserve":
                    requests = float(row.applied.get("research_reserved", 0))
                    committed = row.applied.get("managed_reserved_cents", 0) / 100
                    if requests + committed + amount + 0.01 > row.reserved:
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
                            metrics=result["usage"] | {"request_id": result["request_id"]},
                            amount=amount,
                            basis="estimated" if amount is not None else "unavailable",
                        )
                    )

        spec, model, brief = prepare(job, provider, creds, charge)
        with db(self.conf, write=True) as session:
            row = self.current(session, job.id)
            if row.status != job.status:
                return
            row.spec, row.brief, row.stage1_provider, row.stage1_model = spec, brief, provider, model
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
                "generating",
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
        return {
            "schema_version": "2.0.0",
            "job_id": job.id,
            "attempt_id": job.attempt_ref,
            "video_spec_sha256": spec_sha,
            "director_brief_sha256": brief_sha,
            "provider_id": provider,
            "provider_model_id": model or providers.production.OPENAI_DEFAULT_MODEL
            if provider == "openai_agents"
            else (model or providers.production.ANTHROPIC_DEFAULT_MODEL),
            "requested_settings": job.config,
            "applied_settings": job.applied,
            "target_format": job.applied["render"],
            "music_enabled": job.applied["render"].get("music", "auto") != "off",
            "caption_enabled": job.applied["render"].get("caption", True),
            "narration_enabled": job.applied["render"].get("narration", True),
            "python_frame_ready": dynamic_renderer_status()["python_frame_ready"],
        }

    def _checkpoint_narration(self, session, job, stems_root, inventory):
        assets = inventory["assets"]
        if not assets or session.scalar(select(StageArtifact.id).where(
            StageArtifact.job_id == job.id, StageArtifact.attempt_ref == job.attempt_ref,
        ).limit(1)):
            return
        first = None
        for asset in assets:
            source = (stems_root / asset["path"]).resolve()
            if not source.is_relative_to(stems_root.resolve()) or source.suffix.lower() != ".wav":
                raise Error("ARTIFACT_INVALID", "The narration checkpoint has an invalid WAV path.")
            identifier = uid()
            digest_value, size = store_file(self.conf, f"{job.workspace_id}/{identifier}", source)
            if digest_value != asset["sha256"] or size != asset["bytes"]:
                raise Error("ARTIFACT_INVALID", "The narration file no longer matches its checkpoint.")
            session.add(StageArtifact(
                id=identifier, job_id=job.id, attempt_ref=job.attempt_ref,
                scene_id=asset["scene_id"], sha256=digest_value, size=size,
            ))
            first = first or identifier
        job_event(
            session, job, "Narration is available to play.", notification_kind="narration_ready", artifact_id=first,
        )
        cloud_assets = [asset for asset in assets if asset["origin"] == "openai_tts:gpt-4o-mini-tts"]
        if cloud_assets:
            session.add(Usage(
                workspace_id=job.workspace_id, job_id=job.id, stage="narration", provider="openai",
                model="gpt-4o-mini-tts", basis="unavailable",
                metrics={
                    "clips": len(cloud_assets), "preview_seconds": round(sum(a["duration_seconds"] for a in cloud_assets), 2),
                    "source": "normalized_preview",
                },
            ))

    def _checkpoint_session_usage(self, session, job, metrics, completed):
        record_id = job.applied.get("managed_usage_id")
        item = session.get(Usage, record_id) if record_id else None
        if item is None:
            item = Usage(
                workspace_id=job.workspace_id, job_id=job.id, provider=job.stage2_provider,
                model=job.stage2_model, stage="production",
            )
            session.add(item)
        item.metrics = (item.metrics or {}) | metrics | {"remote_session_id": job.remote_id}
        item.amount = item.metrics.get("provider_cost_usd")
        item.basis = item.metrics["cost_status"] if item.amount is not None else "unavailable"
        session.flush()
        applied = {"managed_usage_id": item.id, "managed_terminal_usage": item.metrics}
        if item.amount is not None:
            budget = job.applied.get("managed_budget_cents", 0)
            committed = job.applied.get("managed_attempt_committed_cents", budget)
            observed = round(item.amount * 100)
            updated = observed if completed else max(observed, committed)
            applied |= {
                "managed_reserved_cents": max(0, job.applied.get("managed_reserved_cents", 0) - committed) + updated,
                "managed_attempt_committed_cents": updated,
            }
        job.applied = job.applied | applied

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
            requested_model = selection.get("model")
            effort = selection.get("reasoning_effort")
            submission_model = row.applied.get("managed_submission_model") if row.attempt_ref else None
            if provider == "openai_agents" and not row.remote_id and not row.dispatch_attempted:
                submission_model, effort = providers.openai_session_settings(
                    creds, submission_model or requested_model, effort,
                )
            if not row.attempt_ref:
                if session.get(Workspace, job.workspace_id).settings.get("paused"):
                    raise Error("STUDIO_PAUSED", "The workspace paused new paid work.", 409, True)
                row.attempt_ref = uid()
                row.stage2_provider, row.stage2_connection = provider, connection
                row.stage2_connection_hash = digest(creds)
                committed = row.applied.get("managed_reserved_cents", 0)
                total_remaining = int((row.reserved - row.applied.get("research_reserved", 0)) * 100) - committed
                remaining_attempts = max(1, row.config["generation"]["max_iterations"] - row.attempt + 1)
                budget = total_remaining // remaining_attempts if total_remaining >= remaining_attempts else total_remaining
                if budget < 1:
                    raise Error("QUOTA_EXCEEDED", "The remaining video budget cannot fund managed production.")
                row.applied = row.applied | {
                    "managed_started_at": now(),
                    "managed_budget_cents": budget,
                    "managed_reserved_cents": committed + budget,
                    "managed_attempt_committed_cents": budget,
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
            job = row

        directory = self.path(job)
        if not remote_id:
            if prior_intent:
                result = providers.recover_submission(provider, creds, ref)
                if not result:
                    raise Error(
                        "REMOTE_SUBMISSION_UNKNOWN",
                        "Provider has not confirmed the submission. Reconcile by correlation ID without submitting again.",
                        409,
                        True,
                    )
            else:
                stems_root = directory / "broker_stems"
                inventory_path = directory / "asset_inventory.json"
                if inventory_path.is_file():
                    inventory = json.loads(inventory_path.read_text("utf-8"))
                else:
                    inventory = synthesize_narration_stems(
                        job.spec,
                        stems_root,
                        narration_enabled=job.applied["render"].get("narration", True),
                        requested_voice_id=job.config.get("voice_id"),
                        openai_api_key=tts_key,
                    )
                    inventory_path.write_bytes(canonical(inventory))

                revision_ctx, prior_sources = self.revision_context(job)
                model_for_submission = submission_model or requested_model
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
                with db(self.conf, write=True) as session:
                    row = self.current(session, job.id)
                    if row.status != job.status:
                        return
                    self._checkpoint_narration(session, row, stems_root, inventory)
                    if session.get(Workspace, job.workspace_id).settings.get("paused"):
                        raise Error("STUDIO_PAUSED", "The workspace paused new paid work.", 409, True)
                    row.dispatch_attempted = True
                result = providers.submit(provider, creds, ref, inputs, model=model_for_submission)
            with db(self.conf, write=True) as session:
                row = self.current(session, job.id)
                row.remote_id, row.stage2_model = result["remote_id"], result.get("model")
                row.applied = row.applied | {"managed_reasoning_effort": result.get("reasoning_effort") or effort}
                if row.status == job.status:
                    job_event(
                        session,
                        row,
                        "Managed VIDEO CODING AGENT session ID persisted.",
                        provider=provider,
                        remote_id=row.remote_id,
                    )
                    row.next_at = later(3)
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

        status = providers.poll(provider, creds, remote_id)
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
            self._checkpoint_session_usage(session, row, status.get("usage") or {}, remote_state == "completed")
            job = row
        if remote_state != "completed":
            message = next(iter(status.get("events") or []), "The managed coding agent did not complete its turn.")
            err_code = status.get("error_code") or "REMOTE_EXECUTION_FAILED"
            raise Error(err_code, message)

        payloads = providers.collect(provider, creds, remote_id)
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
                    prior_sources = _extract_prior_text_sources(data)
        repair_ref = job.revision.get("repair_ref")
        if isinstance(repair_ref, str) and len(repair_ref) == 36 and all(c in "abcdef0123456789-" for c in repair_ref):
            failed_zip = self.conf.data_dir / "work" / job.id / repair_ref / "failed_project.zip"
            prior_sources = _extract_prior_text_sources(failed_zip) or prior_sources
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

    def qa(self, job):
        directory = self.path(job)
        output = directory / job.applied["render_directory"]
        qa = json.loads((output / "qa.json").read_text("utf-8"))
        if not qa.get("passed") or not qa.get("authored_source_verified"):
            raise Error("QA_FAILED", "Rendered output failed technical or source-authorship QA.")
        qa["publication_blockers"] = publication_blockers(job.spec, job.research)
        if (
            job.applied["render"]["narration"]
            and qa.get("audio_info", {}).get("fallback_used")
            and os.getenv("STUDIO_VOICE_DISTRIBUTION_APPROVED") != "1"
        ):
            qa["publication_blockers"].append("Fallback system voice used; confirm distribution rights before release.")
        qa["claims_status"] = "human_verification_required"
        (directory / "review_qa.json").write_bytes(canonical(qa))
        (directory / "video_spec.json").write_bytes(canonical(job.spec))
        (directory / "research.json").write_bytes(canonical(job.research))
        (directory / "director_brief.md").write_text(job.brief, "utf-8")
        checksum = file_hash(output / "video.mp4")
        agent_manifest = json.loads((directory / "production-manifest.json").read_text("utf-8"))
        with db(self.conf, write=True) as session:
            row = self.current(session, job.id)
            if row.status != job.status:
                return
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
            row.active_version_id, row.error, row.revision = version.id, None, None
            transition(
                session,
                row,
                "awaiting_review",
                "An immutable, playable version rendered from cloud-authored source is ready for human review.",
                version=number,
                asset_sha256=checksum,
            )

    def cancel(self, job):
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
                result = providers.recover_submission(provider, creds, job.attempt_ref)
                if not result:
                    raise Error("REMOTE_SUBMISSION_UNKNOWN", "Pending remote work could not be found yet.", 409, True)
                remote = result["remote_id"]
            status = providers.poll(provider, creds, remote)
            if status["status"] == "running" and not providers.cancel(provider, creds, remote):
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
    parser = argparse.ArgumentParser(description="Run a durable Studio worker.")
    parser.add_argument("--once", action="store_true", help="Process at most one runnable checkpoint.")
    parser.add_argument("--publisher", action="store_true", help="Run the isolated publication worker.")
    arguments = parser.parse_args()
    conf = Config()
    logging.basicConfig(level=logging.INFO)
    interval = 0.0
    worker = Worker(conf)
    if arguments.publisher:
        from . import instagram, youtube
    while True:
        if arguments.publisher:
            worked = youtube.process_one(conf) or instagram.process_one(conf)
        else:
            if monotonic() >= interval:
                schedule(conf)
                interval = monotonic() + 20
            worked = worker.process_one()
        if arguments.once:
            return
        if not worked:
            sleep(1)


if __name__ == "__main__":
    main()
