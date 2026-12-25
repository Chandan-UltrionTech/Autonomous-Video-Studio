"""Produce the release ledger from verbose pytest logs. Only case IDs and outcomes are retained."""
import argparse
import json
import re
from collections import Counter
from pathlib import Path

LINE = re.compile(r"^(tests/.*?::.+?) +(PASSED|FAILED|ERROR|SKIPPED)\b")
REASONS = {
    "test_cp2_assets": "MinIO image unavailable to initial process",
    "test_cp2_graph": "Motion image pins absent in initial process",
    "test_cp2_guest_skills": "Pinned development guest not configured at collection",
    "test_cp2_runtimes": "Pinned motion runtime not configured at collection",
    "test_development": "Local isolated development runtime unavailable at collection",
    "test_motion_guard": "Real motion guard opt-in absent at collection",
    "test_references": "Approved reference container opt-in absent",
    "test_socket_owner": "Linux Unix socket and peer credential semantics",
}


def read_log(path):
    outcomes = {}
    for line in path.read_text(encoding="utf8", errors="replace").splitlines():
        match = LINE.match(line)
        if match:
            outcomes[match[1]] = match[2]
    if not outcomes:
        raise ValueError(path.name)
    return outcomes


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("logs", nargs="+", type=Path)
    parser.add_argument("--collection", required=True, type=Path)
    args = parser.parse_args()
    cases = {}
    counts = {}
    for path in args.logs:
        log = read_log(path)
        counts[path.stem] = dict(Counter(log.values()))
        for case, status in log.items():
            row = cases.setdefault(case, {"runs": {}})
            row["runs"][path.stem] = status
            if status == "SKIPPED":
                row["skip_reason"] = ("Linux private-directory permissions" if "requires_private_directory" in case
                                      else REASONS.get(case.split("/")[-1].split(".")[0], "Review skip reason"))
            if status != "SKIPPED" or "latest_execution" not in row:
                row["latest_execution"] = status
    collected = {line for line in args.collection.read_text(encoding="utf8").splitlines()
                 if line.startswith("tests/") and "::" in line}
    superseded = {}
    for case in cases.keys() - collected:
        if sum(item.startswith(case + "[") for item in collected) >= 2:
            superseded[case] = cases.pop(case)
    if not collected or collected != cases.keys():
        raise ValueError({"missing": sorted(collected - cases.keys()), "extra": sorted(cases.keys() - collected)})
    summary = dict(Counter(v["latest_execution"] for v in cases.values()))
    evidence = {"suite_counts": counts, "unique_case_outcomes": summary, "superseded": superseded, "cases": cases}
    Path(__file__).with_name("submission-tests.json").write_text(json.dumps(evidence, indent=2), encoding="utf8")
    print(counts, summary)
    for case, row in cases.items():
        if row["latest_execution"] != "PASSED" or row.get("skip_reason") == "Review skip reason":
            print(case, row["latest_execution"])
    if summary != {"PASSED": len(cases)}:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
