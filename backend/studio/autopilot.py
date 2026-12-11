import math
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select

from .contracts import AutopilotInput, CreateVideo, Error, digest, utcnow
from .db import Job, Rule, User, Workspace, db, now
from .research import SENSITIVE, nasa_candidates, trend_candidates, words
from .workflow import audit, enqueue


def ranked_topics(rule):
    outages = []
    try:
        candidates = trend_candidates(rule.region, rule.max_age_hours, rule.min_sources)
    except (Error, ValueError) as exc:
        outages.append(str(exc))
        candidates = []
    categories = words(" ".join(rule.categories))
    output = []
    for candidate in candidates:
        rank_candidate(candidate, rule, categories, output)
    if not output:
        try:
            for candidate in nasa_candidates(rule.max_age_hours, rule.min_sources):
                rank_candidate(candidate, rule, categories, output)
        except (Error, ValueError) as exc:
            outages.append(str(exc))
    if not output and len(outages) == 2:
        raise Error("SOURCE_UNAVAILABLE", "The configured live discovery endpoints did not respond.", 503, True)
    return sorted(output, key=lambda item: item["score"], reverse=True)[:12]


def rank_candidate(candidate, rule, categories, output):
    title = candidate["topic"]
    evidence = " ".join([title] + [row["title"] for row in candidate["sources"]])
    token_set = words(evidence)
    if any(exclusion.casefold() in evidence.casefold() for exclusion in rule.exclusions if exclusion.strip()):
        return
    if SENSITIVE.search(title) or (categories and not token_set & categories):
        return
    age = max(0, (utcnow() - datetime.fromisoformat(candidate["published_at"])).total_seconds() / 3600)
    search_floor = candidate["search_count_floor"]
    components = {
        "freshness": round(30 * max(0, 1 - age / rule.max_age_hours), 2),
        "distinct_publishers": min(24, len({s["publisher"].casefold() for s in candidate["sources"]}) * 6),
        "audience_terms": min(15, len(words(rule.audience) & token_set) * 5),
        "regional_match": 6 if candidate["region"] == rule.region else 0,
        "search_count_signal": min(25, round(5 * math.log10(1 + search_floor), 2)) if search_floor else 0,
    }
    output.append(
        candidate
        | {
            "score_components": components,
            "score": round(sum(components.values()), 2),
            "selection_reason": "Ranked by observed freshness, publisher diversity, audience relevance and available search signals.",
            "fingerprint": digest(sorted(words(title))),
            "observed_at": utcnow().isoformat(),
        }
    )


def enqueue_rule(session, row, actor, key):
    past = session.scalar(select(Job).where(Job.workspace_id == row.workspace_id, Job.idempotency_key == key))
    if past:
        if past.config.get("auto_rule_id") != row.id or past.user_id != actor:
            raise Error("IDEMPOTENCY_CONFLICT", "This request key has already been used.")
        return past
    config = AutopilotInput.model_validate(row.config)
    local = utcnow().astimezone(ZoneInfo(config.timezone))
    start = local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(ZoneInfo("UTC")).isoformat()
    today = session.scalars(select(Job).where(Job.workspace_id == row.workspace_id, Job.created_at >= start)).all()
    own = [j for j in today if j.config.get("auto_rule_id") == row.id]
    if (
        len(own) >= config.max_daily_jobs
        or sum(j.reserved for j in own) + config.video.generation.max_cost > config.max_daily_spend
    ):
        raise Error("QUOTA_EXCEEDED", "The Autopilot rule reached its daily budget or job count.")
    values = config.video.model_dump() | {
        "entry_mode": "autonomous",
        "topic": None,
        "auto_rule_id": row.id,
        "region": config.region,
        "audience": config.audience,
        "language": config.language,
    }
    item = enqueue(session, row.workspace_id, actor, CreateVideo.model_validate(values), key)
    row.last_run_at, row.last_result = now(), {"job_id": item.id, "status": "queued"}
    return item


def schedule(conf):
    with db(conf, write=True) as session:
        for row in session.scalars(select(Rule)):
            settings = session.get(Workspace, row.workspace_id).settings
            if not row.config.get("enabled") or settings.get("paused"):
                continue
            local = utcnow().astimezone(ZoneInfo(row.config["timezone"]))
            day = local.date().isoformat()
            if row.last_day == day or local.strftime("%H:%M") < row.config["local_time"]:
                continue
            row.last_day = day
            actor = session.get(User, row.user_id)
            if "admin" not in actor.roles and "producer" not in actor.roles:
                row.last_result = {"status": "blocked", "reason": "Rule owner cannot create jobs."}
                continue
            try:
                enqueue_rule(session, row, row.user_id, f"rule:{row.id}:{day}")
            except Error as exc:
                row.last_result = {"status": "blocked", "reason": str(exc)}
                audit(session, row.workspace_id, row.user_id, "rule.skipped", row.id, code=exc.code)
