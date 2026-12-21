"""Offline matched AVS benchmark. Only share the public directory with reviewers."""
import argparse
import hashlib
import json
import math
import re
import secrets
import shutil
import subprocess
import zipfile
from collections import defaultdict
from fractions import Fraction
from pathlib import Path
from statistics import median, pstdev

CASES = ("lake", "mascot", "story", "motion", "mechanism")
ARMS = ("baseline", "upgrade")
WEIGHTS = dict(originality=20, story=20, hook=15, motion=15, audio=10, editing=10, continuity=5, technical=5)


def plan():
    lines = Path(__file__).with_name("CREATIVE_BENCHMARK.md").read_text("utf8").split("## Creative Production 2.0 preregistration")[1]
    tasks = [line.split("|")[2].strip() for line in lines.splitlines() if line.startswith("| ")][1:6]
    return [{"case": case, "brief": task, "replicate": i, "arm": arm, "profile": "45s-720x1280-24fps",
             "status": "pending", "job": "", "revision": "", "model": "", "effort": "", "tools": [],
             "cap_cents": None, "repair_cap": None, "cost_cents": None, "seconds": None, "source": "",
             "asset_sha256": [], "attempts": None,
             "source_sha256": "", "video": "", "video_sha256": "", "critical_clear": None}
            for case, task in zip(CASES, tasks, strict=True) for i in range(3) for arm in ARMS]


def check(condition, message):
    if not condition:
        raise ValueError(message)


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def validate_media(row):
    source, video = Path(row["source"]), Path(row["video"]).resolve()
    check(zipfile.is_zipfile(source), "Expected a source project ZIP")
    with zipfile.ZipFile(source) as archive:
        check(any(Path(f.filename).suffix.lower() in {".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".html"}
                  and f.file_size for f in archive.infolist()), "Missing executable project source")
    try:
        args = ["-v", "error", "-protocol_whitelist", "file", "-f", "mov"]
        probe = subprocess.run(["ffprobe", *args, "-show_streams", "-of", "json", str(video)],
                               capture_output=True, check=True, timeout=30)
        streams = json.loads(probe.stdout)["streams"]
        visual, = [st for st in streams if st["codec_type"] == "video"]
        audio, = [st for st in streams if st["codec_type"] == "audio"]
        check((visual["width"], visual["height"]) == (720, 1280)
              and Fraction(visual["avg_frame_rate"]) == 24 and int(visual["nb_frames"]) == 1080
              and all(abs(float(st["duration"]) - 45) <= 1/24 for st in (visual, audio)),
              "Benchmark output profile mismatch")
        subprocess.run(["ffmpeg", "-nostdin", "-xerror", *args, "-i", str(video), "-map", "0:v:0",
                        "-map", "0:a:0", "-f", "null", "-"], check=True, timeout=180, capture_output=True)
    except (subprocess.SubprocessError, KeyError, ZeroDivisionError) as exc:
        raise ValueError("Invalid benchmark audiovisual evidence") from exc


def validate_register(rows):
    expected = plan()
    check(len(rows) == len(expected), "Keep all 30 rows including failures")
    jobs, pairs, revisions = set(), defaultdict(list), defaultdict(set)
    for row, template in zip(rows, expected, strict=True):
        for key in ("case", "brief", "replicate", "arm", "profile"):
            check(row[key] == template[key], f"Changed protocol field {key}")
        check(row["job"] and row["job"] not in jobs, "Missing or duplicate job")
        jobs.add(row["job"])
        check(row["status"] in {"completed", "failed", "exhausted"}, "Record the actual outcome")
        check(row["revision"] and row["model"] and row["effort"] and type(row["seconds"]) in (int, float)
              and math.isfinite(row["seconds"]) and row["seconds"] > 0, "Missing run evidence")
        check(type(row.get("attempts")) is int and row["attempts"] >= 1, "Missing attempt count")
        check(isinstance(row.get("asset_sha256"), list) and all(
            isinstance(v, str) and re.fullmatch("[a-f0-9]{64}", v) for v in row["asset_sha256"]), "Invalid asset pin")
        check(row["cost_cents"] is None or (type(row["cost_cents"]) in (int, float)
              and math.isfinite(row["cost_cents"]) and row["cost_cents"] >= 0), "Invalid cost")
        revisions[row["arm"]].add(row["revision"])
        check(type(row["cap_cents"]) is int and row["cap_cents"] > 0 and type(row["repair_cap"]) is int
              and row["repair_cap"] >= 0, "Missing budget")
        if row["status"] == "completed":
            for kind in ("video", "source"):
                check(sha(row[kind]) == row[kind+"_sha256"], "Artifact digest mismatch")
            validate_media(row)
        pairs[row["case"], row["replicate"]].append(row)
    check(all(len(v) == 1 for v in revisions.values()) and revisions["baseline"] != revisions["upgrade"],
          "Expected two distinct frozen revisions")
    items = list(pairs.values())
    for left, right in items:
        for field in ("model", "effort", "tools", "asset_sha256", "cap_cents", "repair_cap"):
            check(left[field] == right[field], f"Unmatched {field}")
    return items


def blind(rows, root):
    items = validate_register(rows)
    secrets.SystemRandom().shuffle(items)
    key, ballots = {}, []
    public = root / "public"
    public.mkdir(parents=True)
    for left, right in items:
        pair = secrets.token_hex(8)
        ordered = [left, right] if secrets.randbits(1) else [right, left]
        key[pair] = ordered
        if any(r["status"] != "completed" for r in ordered):
            continue
        ballot = {"pair": pair, "reviewer": "", "preference": "", "timestamped_notes": ""}
        for letter, row in zip("AB", ordered, strict=True):
            dest = public / f"{pair}-{letter}.mp4"
            shutil.copyfile(row["video"], dest)
            check(sha(dest) == row["video_sha256"], "Review copy changed")
            ballot[letter] = dict.fromkeys(WEIGHTS)
        ballots.append(ballot)
    (root / "private.json").write_text(json.dumps(key, indent=2))
    (public / "ballot.json").write_text(json.dumps(ballots, indent=2))
    # Embed only random pair IDs and rubric weights. Never embed the private arm key.
    template = Path(__file__).with_name("review_ballot.html").read_text("utf8")
    page = template.replace("__PAIR_IDS__", json.dumps([v["pair"] for v in ballots]))
    (public / "index.html").write_text(page.replace("__WEIGHTS__", json.dumps(WEIGHTS)), "utf8")


def score(key, ballots):
    seen, ratings = set(), defaultdict(list)
    wins = losses = ties = 0
    pair_scores = defaultdict(list)
    vetoes = set()
    counts = defaultdict(int)
    margins = defaultdict(int)
    for vote in ballots:
        pair, reviewer = vote["pair"], vote["reviewer"].strip().casefold()
        check(pair in key and reviewer and (pair, reviewer) not in seen, "Unknown pair or duplicate reviewer")
        check(re.search(r"(?<![\d:])(?:00:)?0{1,2}:(?:[0-3]\d|4[0-4])(?![\d:])", vote["timestamped_notes"]),
              "Add a timestamp within the video")
        check(type(vote.get("critical_issue", False)) is bool, "Invalid critical issue flag")
        if vote.get("critical_issue"):
            vetoes.add(pair)
        seen.add((pair, reviewer))
        counts[pair] += 1
        choice = vote["preference"]
        check(choice in ("A", "B", "tie"), "Unknown preference")
        ties += choice == "tie"
        for letter, row in zip("AB", key[pair], strict=True):
            check(row["status"] == "completed", "Cannot score a failed video")
            scores = vote[letter]
            check(set(scores) == set(WEIGHTS) and all(type(n) is int and 0 <= n <= 5 for n in scores.values()),
                  "Each criterion requires an integer from 0 to 5")
            weighted = sum(scores[k]*w for k, w in WEIGHTS.items()) / 100
            ratings[row["case"], row["arm"]].append(weighted)
            pair_scores[pair, letter].append(weighted)
            if choice == letter:
                wins += row["arm"] == "upgrade"
                losses += row["arm"] == "baseline"
                margins[pair] += 1 if row["arm"] == "upgrade" else -1
    rows = [r for pair in key.values() for r in pair]
    failed = [r["job"] for r in rows if r["status"] != "completed"]
    complete = len(key) == 15 and not failed and all(counts[p] >= 3 for p in key)
    over_budget = [r["job"] for r in rows if r["cost_cents"] is not None and r["cost_cents"] > r["cap_cents"]]
    clear = all(r["critical_clear"] is True for r in rows) and not over_budget and not vetoes
    individual = wins / (wins + losses) if wins + losses else None
    decisive = [m for m in margins.values() if m]
    preference = sum(m > 0 for m in decisive) / len(decisive) if decisive else None
    medians = {c: {a: median(ratings[c, a]) if ratings[c, a] else None for a in ARMS} for c in CASES}
    upgraded = [n for c in CASES for n in ratings[c, "upgrade"]]
    overall = median(upgraded) if upgraded else None
    variation = {pair: {letter: {"ratings": len(values), "spread": max(values) - min(values),
                               "stddev": pstdev(values)} for letter in "AB" if (values := pair_scores[pair, letter])}
                 for pair in key}
    return {"schema_version": "1.1.0", "individual_preference": individual,
            "budget_clear": not over_budget and all(r["cost_cents"] is not None for r in rows),
            "status": "REVIEWED" if complete else "PENDING_HUMAN_EVALUATION",
            "variation_by_pair": variation, "critical_issue_pairs": sorted(vetoes), "complete": complete, "failed_jobs": failed, "critical_clear": clear, "wins": wins, "losses": losses,
            "reviewers": len({reviewer for _, reviewer in seen}), "judgments": len(seen),
            "upgrade_score_stddev": pstdev(upgraded) if upgraded else None,
            "majority_pairs": {"upgrade": sum(margins[p] > 0 for p in counts),
                               "baseline": sum(margins[p] < 0 for p in counts),
                               "tie": sum(margins[p] == 0 for p in counts)},
            "over_budget_jobs": over_budget, "unknown_cost_jobs": [r["job"] for r in rows if r["cost_cents"] is None],
            "ties": ties, "preference": preference, "medians": medians, "upgrade_median": overall,
            "numeric_targets_met": bool(complete and clear and preference and preference >= .7 and overall >= 4
                                        and all(m["upgrade"] >= m["baseline"] for m in medians.values()))}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["plan", "blind", "score"])
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    root = args.root
    if args.action == "plan":
        root.mkdir(parents=True)
        (root / "runs.json").write_text(json.dumps(plan(), indent=2))
    elif args.action == "blind":
        blind(json.loads((root / "runs.json").read_text()), root)
    else:
        key = json.loads((root / "private.json").read_text())
        register = json.loads((root / "runs.json").read_text())
        pairs = validate_register(register)
        check(len(key) == len(pairs) and all(re.fullmatch("[a-f0-9]{16}", pair) for pair in key),
              "Invalid blind assignment")
        for pair, rows in key.items():
            match = next((item for item in pairs if rows == item or rows == item[::-1]), None)
            check(match is not None, "Private assignment differs from the register")
            pairs.remove(match)
            if all(r["status"] == "completed" for r in rows):
                for letter, row in zip("AB", rows, strict=True):
                    check(sha(root / "public" / f"{pair}-{letter}.mp4") == row["video_sha256"], "Video changed")
        votes = [v for path in (root / "reviews").glob("*.json") for v in json.loads(path.read_text("utf8"))]
        print(json.dumps(score(key, votes), indent=2))
