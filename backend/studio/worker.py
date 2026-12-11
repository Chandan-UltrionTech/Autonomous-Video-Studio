import argparse
import json
import logging
import os
import threading
from datetime import datetime, timedelta
from time import monotonic, sleep

from sqlalchemy import func, or_, select

from . import providers
from .autopilot import ranked_topics, schedule
from .config import Config
from .connections import resolve
from .contracts import AutopilotInput, Error, canonical, digest, utcnow
from .db import Artifact, Connection, Job, Rule, Topic, Usage, Version, Workspace, db, now, uid
from .media import COMPOSITION_SCHEMA, TEMPLATE_ID, TEMPLATE_VERSION, render_video
from .media.composition import validate_plan
from .research import dossier, words
from .storage import artifact_path, file_hash, store_file
from .story import prepare, publication_blockers
from .workflow import ACTIVE, job_event, transition

LOGGER = logging.getLogger("studio.worker")
EXTERNAL = {
    "AUTH_REQUIRED",
    "UNSUPPORTED_CAPABILITY",
    "API_PERMISSION_DENIED",
    "PAYMENT_REQUIRED",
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
    "brief": ("director_brief.md", "text/plain"),
    "composition": ("composition.json", "application/json"),
    "review_qa": ("review_qa.json", "application/json"),
    "agent_project": ("agent_project.zip", "application/zip"),
    "agent_manifest": ("production-manifest.json", "application/json"),
}
VENDOR_FILES = {
    "composition.json": "composition.json",
    "project.zip": "agent_project.zip",
    "production-manifest.json": "production-manifest.json",
}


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
            LOGGER.error("Job %s encountered %s during %s", job_id, type(problem).__name__, known_status)
            self.fail(
                job_id,
                known_status,
                Error("STAGE_OUTPUT_INVALID", f"The {known_status} checkpoint did not return valid output."),
            )
        except Exception as problem:
            LOGGER.error("Job %s encountered %s during %s", job_id, type(problem).__name__, known_status)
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
                next_stage = "discovering" if row.config["entry_mode"] == "autonomous" else "researching"
                transition(session, row, next_stage, "Production started from the persistent queue.")

    def discover(self, job):
        with db(self.conf) as session:
            rule = scoped_rule(session, job)
            config = AutopilotInput.model_validate(rule.config)
        candidates = ranked_topics(config)
        with db(self.conf, write=True) as session:
            row = self.current(session, job.id)
            if row.status != job.status:
                return
            rule = scoped_rule(session, row)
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
            if not chosen:
                raise Error(
                    "NO_QUALIFIED_TOPIC", "No fresh, sufficiently sourced and distinct topic matched the rule.", 422
                )
            row.topic = chosen["topic"]
            row.research = {"discovery": chosen, "ranked_candidates": candidates}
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
                "Autopilot selected a fresh topic from the retrieved evidence.",
                score=chosen["score"],
                signal=chosen["signal"],
            )

    def research(self, job):
        # Check both connectors before sending any billable Stage 1 request.
        with db(self.conf) as session:
            resolve(session, self.conf, job.workspace_id, job.config["stage1"], "research")
            resolve(session, self.conf, job.workspace_id, job.config["stage2"], "production")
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
                session, self.conf, job.workspace_id, job.config["stage1"], "research"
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
                        "reason": "A real structured output was validated.",
                        "last_verified_at": now(),
                    }
            transition(
                session,
                row,
                "generating",
                "VideoSpec passed schema, timeline and source-reference checks.",
                provider=provider,
                model=model,
                spec_sha256=digest(spec),
            )

    def path(self, job):
        directory = self.conf.data_dir / "work" / job.id / (job.attempt_ref or "unassigned")
        directory.mkdir(parents=True, exist_ok=True)
        return directory

    def generate(self, job):
        with db(self.conf, write=True) as session:
            row = self.current(session, job.id)
            if row.status != job.status:
                return
            provider, connection, creds = resolve(
                session,
                self.conf,
                row.workspace_id,
                row.config["stage2"],
                "production",
                prior_provider=row.stage2_provider if row.attempt_ref else None,
                prior_connection=row.stage2_connection,
                prior_hash=row.stage2_connection_hash,
            )
            if not row.attempt_ref:
                if session.get(Workspace, job.workspace_id).settings.get("paused"):
                    raise Error("STUDIO_PAUSED", "The workspace paused new paid work.", 409, True)
                row.attempt_ref = uid()
                row.stage2_provider, row.stage2_connection = provider, connection
                row.stage2_connection_hash = digest(creds)
                committed = row.applied.get("managed_reserved_cents", 0)
                budget = int((row.reserved - row.applied.get("research_reserved", 0)) * 100) - committed
                if budget < 1:
                    raise Error("QUOTA_EXCEEDED", "The remaining video budget cannot fund managed production.")
                row.applied = row.applied | {
                    "managed_started_at": now(),
                    "managed_budget_cents": budget,
                    "managed_reserved_cents": committed + budget,
                }
                job_event(
                    session,
                    row,
                    "Persisted the remote submission intent.",
                    provider=provider,
                    reference=row.attempt_ref,
                )
            ref = row.attempt_ref
            budget = row.applied.get("managed_budget_cents")
            prior_intent, remote_id = row.dispatch_attempted, row.remote_id
            row.dispatch_attempted = True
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
                inputs = {
                    "spec": job.spec,
                    "research": job.research,
                    "brief": job.brief,
                    "template": {"id": TEMPLATE_ID, "version": TEMPLATE_VERSION},
                    "composition_schema": COMPOSITION_SCHEMA,
                    "revision": self.revision_context(job),
                    "budget_cents": budget,
                }
                result = providers.submit(provider, creds, ref, inputs, model=job.config["stage2"].get("model"))
            with db(self.conf, write=True) as session:
                row = self.current(session, job.id)
                row.remote_id, row.stage2_model = result["remote_id"], result.get("model")
                if row.status == job.status:
                    job_event(session, row, "Managed session ID persisted.", provider=provider, remote_id=row.remote_id)
                    row.next_at = later(3)
            return
        status = providers.poll(provider, creds, remote_id)
        remote_state = status["status"]
        if remote_state == "running":
            with db(self.conf, write=True) as session:
                row = self.current(session, job.id)
                if row.status != job.status:
                    return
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
        if remote_state != "completed":
            message = next(iter(status.get("events") or []), "The managed agent did not complete its turn.")
            raise Error("REMOTE_EXECUTION_FAILED", message)
        payloads = providers.collect(provider, creds, remote_id)
        if not payloads.get("composition.json") or not payloads.get("project.zip"):
            raise Error(
                "ARTIFACT_MISSING", "Managed session returned no composition or source project archive.", 409, True
            )
        plan = validate_plan(job.spec, json.loads(payloads["composition.json"]))
        revision = self.revision_context(job)
        if revision and revision.get("scene_ids") and revision.get("prior_composition"):
            edited = set(revision["scene_ids"])
            original = {item["scene_id"]: item for item in revision["prior_composition"]["scenes"]}
            plan["scenes"] = [
                scene if scene["scene_id"] in edited else original[scene["scene_id"]] for scene in plan["scenes"]
            ]
        directory = self.path(job)
        for remote_name, local_name in VENDOR_FILES.items():
            if payloads.get(remote_name):
                (directory / local_name).write_bytes(payloads[remote_name])
        (directory / "composition.json").write_bytes(canonical(plan))
        files = {name: file_hash(directory / name) for name in VENDOR_FILES.values() if (directory / name).is_file()}
        with db(self.conf, write=True) as session:
            row = self.current(session, job.id)
            if row.status != job.status:
                return
            row.applied = row.applied | {"agent_artifact_hashes": files}
            metrics = status.get("usage") or {}
            amount = metrics.get("provider_cost_usd")
            session.add(
                Usage(
                    workspace_id=row.workspace_id,
                    job_id=row.id,
                    provider=provider,
                    model=row.stage2_model,
                    stage="production",
                    metrics=metrics,
                    amount=amount,
                    basis="observed"
                    if amount is not None and metrics.get("cost_status") == "observed"
                    else "estimated"
                    if amount is not None
                    else "unavailable",
                )
            )
            if connection != "environment":
                record = session.get(Connection, connection)
                if (
                    record
                    and resolve(
                        session,
                        self.conf,
                        row.workspace_id,
                        row.config["stage2"],
                        "production",
                        prior_provider=provider,
                        prior_connection=connection,
                        prior_hash=row.stage2_connection_hash,
                    )[0]
                    == provider
                ):
                    record.capabilities = record.capabilities | {
                        "status": "ready",
                        "reason": "Real managed session and project download verified.",
                        "last_verified_at": now(),
                    }
            transition(
                session,
                row,
                "rendering",
                "Downloaded and checksummed the managed project and composition.",
                files=files,
            )

    def revision_context(self, job):
        if not job.revision:
            return None
        with db(self.conf) as session:
            previous = session.scalar(
                select(Artifact).where(
                    Artifact.version_id == job.revision["version_id"], Artifact.kind == "composition"
                )
            )
        if previous:
            data = artifact_path(self.conf, previous.storage_key)
            if file_hash(data) != previous.sha256:
                raise Error("ARTIFACT_INVALID", "Prior composition failed its integrity check.")
            return job.revision | {"prior_composition": json.loads(data.read_text("utf-8"))}
        return job.revision

    def render(self, job):
        directory = self.path(job)
        for name, checksum in job.applied["agent_artifact_hashes"].items():
            if file_hash(directory / name) != checksum:
                raise Error("ARTIFACT_INVALID", "The remote project checkpoint changed before rendering.")
        plan = validate_plan(job.spec, json.loads((directory / "composition.json").read_text("utf-8")))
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
                        session, row, "Frames encoded by the trusted renderer.", frames_done=done, frames_total=total
                    )
                last = done

        output = directory / f"render-{uid()}"
        result = render_video(job.spec, output, options=options, on_progress=progress, production_plan=plan)
        with db(self.conf, write=True) as session:
            row = self.current(session, job.id)
            if row.status != job.status:
                return
            row.applied = row.applied | {"render_directory": output.name}
            session.add(
                Usage(
                    workspace_id=row.workspace_id,
                    job_id=row.id,
                    provider="studio_vector",
                    stage="render",
                    metrics={
                        "seconds": round(monotonic() - started, 3),
                        "width": options["width"],
                        "height": options["height"],
                        "fps": options["fps"],
                        "concurrency": options["concurrency"],
                    },
                    basis="unavailable",
                )
            )
            transition(
                session,
                row,
                "qa",
                "Render and decode checks finished. Persisting the verified version.",
                passed=result["qa"]["passed"],
            )

    def qa(self, job):
        directory = self.path(job)
        output = directory / job.applied["render_directory"]
        qa = json.loads((output / "qa.json").read_text("utf-8"))
        if not qa.get("passed"):
            raise Error("QA_FAILED", "Rendered output failed technical QA. Inspect the failed render report.")
        qa["publication_blockers"] = publication_blockers(job.spec, job.research)
        if job.applied["render"]["narration"] and os.getenv("STUDIO_VOICE_DISTRIBUTION_APPROVED") != "1":
            qa["publication_blockers"].append("The operator has not attested system voice distribution rights.")
        qa["claims_status"] = "human_verification_required"
        (directory / "review_qa.json").write_bytes(canonical(qa))
        (directory / "video_spec.json").write_bytes(canonical(job.spec))
        (directory / "research.json").write_bytes(canonical(job.research))
        (directory / "director_brief.md").write_text(job.brief, "utf-8")
        checksum = file_hash(output / "video.mp4")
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
                    "template_id": TEMPLATE_ID,
                    "template_version": TEMPLATE_VERSION,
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
            row.active_version_id, row.error = version.id, None
            transition(
                session,
                row,
                "awaiting_review",
                "An immutable, playable version is ready for human review.",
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
                    job.config["stage2"],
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
        from .youtube import process_one
    while True:
        if arguments.publisher:
            worked = process_one(conf)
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
