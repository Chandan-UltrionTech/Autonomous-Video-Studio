import html
import ipaddress
import json
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

import httpx
from defusedxml.ElementTree import fromstring

from studio import spending

from .contracts import Error, digest, utcnow

TREND_NS = "{https://trends.google.com/trending/rss}"
TRUSTED_ENDPOINTS = {
    "trends": "https://trends.google.com/trending/rss",
    "crossref": "https://api.crossref.org/works",
    "wikipedia": "https://en.wikipedia.org/w/api.php",
    "nasa": "https://www.nasa.gov/news-release/feed/",
}
HEADERS = {"User-Agent": "AutonomousVideoStudio/1.0 (https://www.ultriontech.com; contact@ultriontech.com)"}
SENSITIVE = re.compile(
    r"\b(?:clinical|outbreak|diagnos\w*|vaccin\w*|election\w*|mortgage|trading|lawsuit|war|killed|arrest\w*|alleg\w*|treatment\w*)\b",
    re.I,
)
STOP = set(
    "the a an and or of on in with is do are does how about why from to it at after s new has as their for".split()
)
MARKET_PRICE = re.compile(r"\b(?:share|stock)\s+prices?\b", re.I)
FRESHNESS = re.compile(r"\b(?:today|current|latest|right now|this week)\b", re.I)
HISTORICAL = re.compile(r"\b(?:historical|history|last year|(?:19|20)\d{2})\b", re.I)
PRICE_VALUE = re.compile(
    r"(?:₹|\$|\b(?:INR|USD|EUR|GBP|Rs\.?))\s*\d|\d\s+(?:rupees?|INR|USD|EUR|GBP)\b", re.I,
)


@dataclass(frozen=True)
class ResearchIntent:
    topic: str
    subject_terms: tuple[str, ...]
    market_price: bool
    max_age_days: int | None


def research_intent(topic: str) -> ResearchIntent:
    market = bool(MARKET_PRICE.search(topic))
    subject = FRESHNESS.sub("", MARKET_PRICE.sub("", HISTORICAL.sub("", topic))) if market else topic
    anchors = words(re.sub(r"\b(?:price|stock|share|price history|what|when|much)\b", "", subject, flags=re.I)) if market else words(subject)
    fresh = (market or bool(FRESHNESS.search(topic))) and not HISTORICAL.search(topic)
    age = (1 if re.search(r"\btoday\b", topic, re.I) else 7) if fresh else None
    return ResearchIntent(topic, tuple(sorted(anchors)), market, age)


def fresh_evidence(source: dict, intent: ResearchIntent, *, excerpt: str = "", now: datetime | None = None) -> bool:
    if intent.max_age_days is None:
        return True
    explicit_dates = set(re.findall(r"\b\d{4}-\d{2}-\d{2}\b", excerpt))
    if len(explicit_dates) > 1:
        return False
    value = next(iter(explicit_dates), source.get("published_at"))
    if not isinstance(value, str) or not re.match(r"^\d{4}-\d{2}-\d{2}(?:$|T)", value):
        return False
    try:
        published = datetime.fromisoformat(value)
    except ValueError:
        return False
    now = now or utcnow()
    published = published.replace(tzinfo=timezone.utc) if published.tzinfo is None else published
    if len(value) == 10:
        return 0 <= (now.date() - published.date()).days <= intent.max_age_days
    return timedelta() <= now - published <= timedelta(days=intent.max_age_days)


def _source_identity(url: str) -> str:
    parsed = urlsplit(url)
    parts = sorted(
        (name, value) for name, value in parse_qsl(parsed.query, keep_blank_values=True)
        if not name.casefold().startswith("utm_") and name.casefold() not in {"fbclid", "gclid"}
    )
    return urlunsplit(("https", (parsed.hostname or "").removeprefix("www."),
                       parsed.path.rstrip("/"), urlencode(parts), ""))


def rank_sources(intent: ResearchIntent, items: list[dict], budget: int) -> list[dict]:
    anchors = set(intent.subject_terms)
    now = utcnow()

    def rank(item):
        title, excerpt = item.get("title") or "", item.get("excerpt") or ""
        words_in_source = words(f"{title} {excerpt}")
        direct = bool(anchors) and anchors <= words_in_source
        host = urlsplit(item["url"]).hostname or ""
        authoritative = item.get("kind") == "scholarly_metadata" or bool(re.search(r"\.(?:gov|edu)(?:\.[a-z]{2})?$", host))
        return (
            direct if intent.market_price else bool(anchors & words_in_source),
            fresh_evidence(item, intent, now=now),
            bool(PRICE_VALUE.search(excerpt)) if intent.market_price else False,
            len(anchors & words_in_source),
            bool(excerpt),
            authoritative,
        )

    candidates = (item for item in items if public_link(item.get("url")))
    seen_urls, seen_excerpts, publishers = set(), set(), set()
    primary, repeats = [], []
    for item in sorted(candidates, key=rank, reverse=True):
        url = _source_identity(item["url"])
        excerpt = " ".join(re.findall(r"\w+", (item.get("excerpt") or "").casefold()))
        if url in seen_urls or (len(excerpt) >= 40 and excerpt in seen_excerpts):
            continue
        seen_urls.add(url)
        seen_excerpts.add(excerpt)
        publisher = (item.get("publisher") or urlsplit(item["url"]).hostname).casefold().removeprefix("www.")
        if publisher in publishers:
            repeats.append(item)
        else:
            publishers.add(publisher)
            primary.append(item)
    # Diversity breaks ties within the same relevance and freshness class.
    return sorted(primary + repeats, key=lambda item: rank(item)[:4], reverse=True)[:budget]


def clean(text, limit=240):
    plain = html.unescape(re.sub(r"<[^>]{1,300}>", " ", text or ""))
    clean_text = "".join(ch for ch in plain if not unicodedata.category(ch).startswith("C") or ch.isspace())
    return " ".join(clean_text.split())[:limit]


def public_link(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        return None
    host = parsed.hostname or ""
    if parsed.scheme != "https" or port not in (None, 443) or parsed.username or parsed.password or len(value) > 1400:
        return None
    if (
        not re.fullmatch(r"[a-z0-9.-]+", host)
        or "." not in host
        or host.endswith((".local", ".internal", ".localhost"))
    ):
        return None
    try:
        ipaddress.ip_address(host)
    except ValueError:
        if not re.search(r"[a-z]{2,}$", host):
            return None
        return value
    return None


def get(source, params=None):
    try:
        with spending.http_client(follow_redirects=False, timeout=10, headers=HEADERS) as client:
            with client.stream("GET", TRUSTED_ENDPOINTS[source], params=params) as response:
                response.raise_for_status()
                content = bytearray()
                for piece in response.iter_bytes():
                    content += piece
                    if len(content) > 1_500_000:
                        raise ValueError("Evidence response exceeds the size limit.")
                return bytes(content)
    except (httpx.HTTPError, ValueError) as exc:
        raise Error(
            "SOURCE_UNAVAILABLE", f"The {source} evidence endpoint did not return usable data.", 503, True
        ) from exc


def words(text):
    return {v for v in re.findall(r"[^\W_]+", text.casefold()) if len(v) >= 3 and v not in STOP}


def rss_date(text):
    try:
        date = parsedate_to_datetime(text)
        return date.replace(tzinfo=timezone.utc) if date.tzinfo is None else date.astimezone(timezone.utc)
    except (ValueError, TypeError, OverflowError):
        return None


def source_entry(url, title, excerpt, publisher, kind, published=None):
    item = {
        "url": url,
        "title": clean(title),
        "excerpt": clean(excerpt, 400),
        "publisher": clean(publisher, 100),
        "kind": kind,
        "published_at": published,
        "observed_at": utcnow().isoformat(),
    }
    return item | {"snapshot_sha256": digest(item)}


def crossref(topic, budget):
    params = {
        "query.bibliographic": clean(topic),
        "rows": min(budget * 2, 18),
        "select": "title,abstract,published,DOI,publisher,container-title,type,relation",
    }
    raw = json.loads(get("crossref", params)).get("message", {}).get("items", [])
    result = []
    target = words(topic)
    for item in raw:
        title = next(iter(item.get("title", [])), "")
        doi = item.get("DOI", "")
        publisher = item.get("publisher", "")
        if not title or not publisher or not re.fullmatch(r"10\.\d{4,9}/[^\s]+", doi) or not target & words(title):
            continue
        parts = item.get("published", {}).get("date-parts", [[]])[0]
        published = "-".join(str(v).zfill(2) for v in parts)
        result.append(
            source_entry(
                "https://doi.org/" + quote(doi, safe="/().-_:;"),
                title,
                item.get("abstract", ""),
                publisher,
                "scholarly_metadata",
                published or None,
            )
        )
    return sorted(result, key=lambda item: (bool(item["excerpt"]), len(target & words(item["title"]))), reverse=True)[
        :budget
    ]


def wikipedia(topic, budget):
    raw = json.loads(
        get(
            "wikipedia",
            {
                "action": "query",
                "list": "search",
                "srsearch": clean(topic),
                "srlimit": min(budget, 8),
                "format": "json",
                "formatversion": 2,
            },
        )
    )
    return [
        source_entry(
            f"https://en.wikipedia.org/?curid={row['pageid']}",
            row["title"],
            row.get("snippet", ""),
            "Wikipedia",
            "reference_snippet",
        )
        for row in raw.get("query", {}).get("search", [])
        if type(row.get("pageid")) is int
    ]


def dossier(topic, budget, initial=None, *, followup=False, allow_sparse=False):
    failures = []
    items = list(initial or [])
    intent = research_intent(topic)
    query = topic
    if followup:
        if intent.market_price and intent.subject_terms:
            query = f"{' '.join(intent.subject_terms)} stock exchange closing share price"
        else:
            query = f"{topic} source evidence"
    with ThreadPoolExecutor(max_workers=2) as pool:
        sources = [
            (name, pool.submit(method, query, budget))
            for name, method in (("Crossref", crossref), ("Wikipedia", wikipedia))
        ]
        for name, call in sources:
            try:
                items.extend(call.result())
            except (Error, ValueError):
                failures.append(name)
    sources = rank_sources(intent, items, budget)
    if len(sources) < 2 and not allow_sparse:
        raise Error("SOURCE_UNVERIFIED", "Fewer than two usable references were retrieved for the topic.", 422, True)
    return {
        "topic": topic,
        "sources": sources,
        "unavailable_sources": failures,
        "observed_at": utcnow().isoformat(),
        "search_query": query,
        "evidence_limit": "Metadata and supplied excerpts only. Citations require editorial verification.",
    }


def trend_candidates(region, max_age, min_sources):
    root = fromstring(get("trends", {"geo": region}))
    output = []
    for item in root.findall(".//item")[:40]:
        title = clean(item.findtext("title"))
        published = rss_date(item.findtext("pubDate"))
        if (
            not title
            or not published
            or not utcnow() - timedelta(hours=max_age) <= published <= utcnow() + timedelta(hours=1)
        ):
            continue
        sources = []
        publishers = set()
        for related in item.findall(TREND_NS + "news_item"):
            link = public_link(related.findtext(TREND_NS + "news_item_url", ""))
            publisher = clean(related.findtext(TREND_NS + "news_item_source"))
            if not link or not publisher or publisher.casefold() in publishers:
                continue
            publishers.add(publisher.casefold())
            sources.append(
                source_entry(
                    link,
                    related.findtext(TREND_NS + "news_item_title"),
                    related.findtext(TREND_NS + "news_item_snippet"),
                    publisher,
                    "trend_context",
                )
            )
        if len(sources) >= min_sources:
            raw_traffic = clean(item.findtext(TREND_NS + "approx_traffic"), 40)
            traffic = int(re.sub(r"[^0-9]", "", raw_traffic) or 0)
            output.append(
                {
                    "topic": title,
                    "sources": sources,
                    "published_at": published.isoformat(),
                    "region": region,
                    "signal": "google_trending_now_rss",
                    "approx_traffic": raw_traffic,
                    "search_count_floor": traffic,
                    "origin": f"{TRUSTED_ENDPOINTS['trends']}?geo={region}",
                }
            )
    return output


def nasa_candidates(max_age, min_sources):
    root = fromstring(get("nasa"))
    candidates = []
    for item in root.findall(".//item")[:8]:
        title, publication = clean(item.findtext("title")), rss_date(item.findtext("pubDate"))
        link = public_link(item.findtext("link", ""))
        if (
            not title
            or not link
            or not publication
            or not utcnow() - timedelta(hours=max_age) <= publication <= utcnow() + timedelta(hours=1)
        ):
            continue
        candidates.append((title, publication, link, item.findtext("description")))

    def enrich(candidate):
        title, publication, link, excerpt = candidate
        related = crossref(title, min_sources + 1)
        key = words(title)
        related = [item for item in related if len(key & words(item["title"])) >= 2]
        if len({item["publisher"].casefold() for item in related}) < min_sources - 1:
            return None
        sources = [source_entry(link, title, excerpt, "NASA", "publisher_rss", publication.isoformat())] + related
        return {
            "topic": title,
            "sources": sources,
            "published_at": publication.isoformat(),
            "region": "global",
            "signal": "nasa_news_release",
            "search_count_floor": None,
            "origin": TRUSTED_ENDPOINTS["nasa"],
        }

    results = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        for task in [pool.submit(enrich, candidate) for candidate in candidates[:5]]:
            try:
                match = task.result()
                if match:
                    results.append(match)
            except (Error, ValueError):
                continue
    return results


GENRE_QUERIES = {
    "mystery": "unsolved historical mystery phenomenon",
    "science": "surprising bioluminescence or physics discovery",
    "history": "forgotten historical invention or expedition",
    "educational": "how everyday natural phenomena work",
    "comics": "famous detective mystery railway history",
    "technology": "breakthrough engineering invention",
    "nature": "extraordinary animal adaptation biology",
}


def extract_format_angles(
    topic: str,
    sources: list[dict],
    *,
    audience: str = "General audience",
    genre: str = "educational",
) -> dict[str, dict]:
    """Derive deterministic, provenance-backed creative angles for short-form (9:16) and long-form (16:9).

    Uses only the supplied verified source titles/excerpts. Never invents statistics, quotes, or trend scores.
    """
    clean_topic = clean(topic, 180)
    clean_audience = clean(audience, 120) or "General audience"
    valid_sources = [s for s in (sources or []) if public_link(s.get("url"))]
    lead = next((s for s in valid_sources if len((s.get("excerpt") or "").strip()) >= 20), valid_sources[0] if valid_sources else None)
    publishers = sorted({str(s.get("publisher") or "").strip() for s in valid_sources if s.get("publisher")})
    anchor_excerpt = clean((lead or {}).get("excerpt") or "", 180)
    anchor_url = (lead or {}).get("url") if lead else None
    source_count = len(valid_sources)

    return {
        "short_form": {
            "aspect_ratio": "9:16",
            "target_duration_range": [30, 60],
            "hook_angle": f"Fast visual question on {clean_topic} tailored for {clean_audience}",
            "opening_frame_cue": f"Lead immediately with the core contrast from {publishers[0] if publishers else genre} sources.",
            "payoff_focus": anchor_excerpt[:120] if anchor_excerpt else f"Deliver one clear, source-backed insight on {clean_topic}.",
            "loop_cue": "End on a visual or verbal callback to the opening question.",
            "grounded_source_url": anchor_url,
            "source_count": source_count,
        },
        "long_form": {
            "aspect_ratio": "16:9",
            "target_duration_range": [120, 180],
            "thesis_angle": f"Deep-dive {genre} breakdown of {clean_topic} for {clean_audience}",
            "chapter_arc": [
                "Opening question & why it matters now",
                f"Evidence overview across {len(publishers) or 1} publisher(s)",
                "Visual walkthrough of mechanism or timeline",
                "Key takeaway & open uncertainty notes",
            ],
            "evidence_anchor": anchor_excerpt if anchor_excerpt else f"Synthesize verified excerpts on {clean_topic}.",
            "grounded_source_url": anchor_url,
            "publishers": publishers[:5],
            "source_count": source_count,
        },
    }


def freshness_tier(published_at: str | None, *, now: datetime | None = None) -> str:
    """Classify source recency without fabricating numeric trend scores."""
    if not published_at:
        return "undated"
    try:
        dt = datetime.fromisoformat(published_at)
    except ValueError:
        return "undated"
    ref = now or utcnow()
    dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    age_hours = max(0.0, (ref - dt).total_seconds() / 3600)
    if age_hours <= 24:
        return "breaking_24h"
    if age_hours <= 72:
        return "recent_72h"
    if age_hours <= 168:
        return "weekly"
    return "evergreen"


def genre_topic_candidates(genre: str, region: str, audience: str, budget: int = 4) -> list[dict]:
    """Discover real, source-backed topics matching a genre when the user omits a topic (Journey B)."""
    clean_genre = clean(genre, 80) or "educational"
    seed = GENRE_QUERIES.get(clean_genre.casefold(), clean_genre)
    wiki_hits = []
    try:
        wiki_hits = wikipedia(seed, min(max(budget, 4), 8))
    except Error:
        wiki_hits = []
    candidates = []
    genre_tokens = words(clean_genre)
    for hit in wiki_hits[:5]:
        topic_title = hit["title"]
        try:
            ref_dossier = dossier(topic_title, max(2, min(budget, 4)), initial=[hit])
        except Error:
            continue
        score = 50 + len(ref_dossier["sources"]) * 8 + (10 if genre_tokens & words(hit["excerpt"]) else 0)
        angles = extract_format_angles(
            topic_title, ref_dossier["sources"], audience=audience, genre=clean_genre
        )
        candidates.append(
            {
                "topic": topic_title,
                "sources": ref_dossier["sources"],
                "published_at": utcnow().isoformat(),
                "region": region,
                "signal": f"genre_discovery:{clean_genre.lower()}",
                "search_count_floor": None,
                "origin": TRUSTED_ENDPOINTS["wikipedia"],
                "score": score,
                "freshness_tier": freshness_tier(utcnow().isoformat()),
                "format_angles": angles,
                "source_diversity_count": len({(s.get("publisher") or "").casefold() for s in ref_dossier["sources"] if s.get("publisher")}),
                "selection_reason": (
                    f"Selected via source-backed genre discovery for '{clean_genre}' "
                    f"({len(ref_dossier['sources'])} verified references)."
                ),
                "fingerprint": digest(sorted(words(topic_title))),
                "observed_at": utcnow().isoformat(),
            }
        )
    if not candidates:
        try:
            for item in trend_candidates(region, 168, 2)[:5]:
                item["score"] = 40 + len(item["sources"]) * 6
                item["freshness_tier"] = freshness_tier(item.get("published_at"))
                item["format_angles"] = extract_format_angles(
                    item["topic"], item["sources"], audience=audience, genre=clean_genre
                )
                item["source_diversity_count"] = len({(s.get("publisher") or "").casefold() for s in item["sources"] if s.get("publisher")})
                item["selection_reason"] = f"Fallback regional trend candidate for genre '{clean_genre}'."
                item["fingerprint"] = digest(sorted(words(item["topic"])))
                item["observed_at"] = utcnow().isoformat()
                candidates.append(item)
        except Error:
            pass
    return sorted(candidates, key=lambda row: row["score"], reverse=True)
