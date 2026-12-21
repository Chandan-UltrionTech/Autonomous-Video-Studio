"""Synthetic ballot tests never write to the actual comparison register."""
import json

import pytest

from quality.matched_benchmark import WEIGHTS, blind, plan, score, sha


def test_offline_blind_protocol(tmp_path, monkeypatch):
    rows = plan()
    assert len(rows) == 30
    for i, row in enumerate(rows):
        fixture = tmp_path / f"fixture-{i}"
        fixture.write_bytes(str(i).encode())
        row.update(job=str(i), revision=row["arm"], model="test", effort="test", cap_cents=1, repair_cap=0, attempts=1,
                   status="completed", seconds=1, source=str(fixture), source_sha256=sha(fixture),
                   video=str(fixture), video_sha256=sha(fixture), critical_clear=True)
    with pytest.raises(ValueError, match="source project"):
        blind(rows, tmp_path / "invalid")
    monkeypatch.setattr("quality.matched_benchmark.validate_media", lambda row: None)
    blind(rows, tmp_path / "batch")
    key = json.loads((tmp_path / "batch/private.json").read_text())
    public = (tmp_path / "batch/public/ballot.json").read_text()
    page = (tmp_path / "batch/public/index.html").read_text("utf8")
    assert "baseline" not in page and "upgrade" not in page and str(tmp_path) not in page
    assert all(pair in page for pair in key)
    assert "upgrade" not in public and "baseline" not in public
    votes = [v | {"reviewer": str(i), "timestamped_notes": "0:01 test only", "preference": "tie",
                  "A": dict.fromkeys(WEIGHTS, 4), "B": dict.fromkeys(WEIGHTS, 4)}
             for i in range(3) for v in json.loads(public)]
    assert not score(key, votes)["numeric_targets_met"]
    for v in votes:
        v["preference"] = "A" if key[v["pair"]][0]["arm"] == "upgrade" else "B"
    result = score(key, votes)
    assert result["numeric_targets_met"] and result["majority_pairs"]["upgrade"] == 15
    split = [dict(v) for v in votes]
    for vote in split[:5] + split[15:20]:
        vote["preference"] = "B" if vote["preference"] == "A" else "A"
    uneven = score(key, split)
    assert uneven["individual_preference"] > .7 and uneven["preference"] == 10/15
    assert not uneven["numeric_targets_met"] and not uneven["budget_clear"]
    assert score(key, [])["status"] == "PENDING_HUMAN_EVALUATION"
    flagged = score(key, [votes[0] | {"critical_issue": True}, *votes[1:]])
    assert not flagged["numeric_targets_met"] and flagged["critical_issue_pairs"] == [votes[0]["pair"]]
    assert result["variation_by_pair"][votes[0]["pair"]]["A"]["ratings"] == 3
    assert result["judgments"] == 45 and result["reviewers"] == 3 and result["upgrade_score_stddev"] == 0
    with pytest.raises(ValueError, match="timestamp"):
        score(key, [votes[0] | {"timestamped_notes": "0:49 after the end"}])
    rows[0]["asset_sha256"] = ["a" * 64]
    with pytest.raises(ValueError, match="Unmatched asset"):
        blind(rows, tmp_path / "unmatched")
    assert not (tmp_path / "unmatched").exists()
    rows[0]["asset_sha256"] = []
    assert not score(key, votes[:-1])["complete"]
    with pytest.raises(ValueError):
        score(key, votes + votes)
    rows[1]["status"] = "exhausted"
    blind(rows, tmp_path / "failure")
    failed = json.loads((tmp_path / "failure/private.json").read_text())
    assert score(failed, [])["failed_jobs"] == ["1"]
    rows[0]["video_sha256"] = "incorrect"
    with pytest.raises(ValueError):
        blind(rows, tmp_path / "corrupted")


def test_real_benchmark_media_validation(tmp_path):
    import subprocess
    import zipfile

    from quality.matched_benchmark import validate_media

    project = tmp_path / "project.zip"
    with zipfile.ZipFile(project, "w") as z:
        z.writestr("scene.py", "print(1)")
    video = tmp_path / "video.mp4"
    row = {"source": project, "video": video}
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=size=720x1280:rate=24",
                    "-f", "lavfi", "-i", "sine=frequency=330", "-t", "45", "-c:v", "libx264",
                    "-preset", "ultrafast", "-threads", "2", "-c:a", "aac", str(video)], check=True)
    validate_media(row)
    video.write_bytes(video.read_bytes()[:512])
    with pytest.raises(ValueError):
        validate_media(row)
