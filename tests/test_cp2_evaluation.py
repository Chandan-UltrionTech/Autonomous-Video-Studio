"""W10: native AV evaluator contract (fixture HTTP), coverage honesty, candidate selection matrix and repair planning.
Fixture responses prove routing, schema and evidence validation, not perception quality."""
import hashlib
import json
import subprocess

import httpx
import pytest
from cp2_helpers import make_job
from sqlalchemy import select
from studio.config import Config
from studio.contracts import Error
from studio.db import ProductionRun, User, Workspace, bootstrap, create_schema, db, uid
from studio.evaluation import selection
from studio.evaluation.av_provider import GeminiAVEvaluator, frame_fallback_review, targeted_windows
from studio.evaluation.review import Interval, validate_review


def _video(tmp_path, seconds=4):
    path = tmp_path / "c.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=d={seconds}:s=160x120:r=12",
                    "-f", "lavfi", "-i", f"sine=d={seconds}", "-shortest", "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


def test_gemini_contract_full_video_windows_and_separate_audio(tmp_path):
    video = _video(tmp_path)
    audio = tmp_path / "mix.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-vn", str(audio)], check=True)
    digest = hashlib.sha256(video.read_bytes()).hexdigest()
    seen = {"interactions": [], "uploads": 0, "deleted": []}

    def handler(request: httpx.Request):
        url = str(request.url)
        assert request.headers["x-goog-api-key"] == "AIza-test-key-0000000000000000000000"
        if url.endswith("/upload/v1beta/files"):
            assert request.headers["X-Goog-Upload-Protocol"] == "resumable"
            seen["uploads"] += 1
            return httpx.Response(200, headers={"x-goog-upload-url": f"https://generativelanguage.googleapis.com/up/{seen['uploads']}"})
        if "/up/" in url:
            n = url.rsplit("/", 1)[1]
            return httpx.Response(200, json={"file": {"name": f"files/f{n}", "uri": f"https://generativelanguage.googleapis.com/v1beta/files/f{n}",
                                                      "state": "PROCESSING", "sizeBytes": str(len(request.read()))}})
        if request.method == "DELETE":
            seen["deleted"].append(request.url.path)
            return httpx.Response(200, json={})
        if "/v1beta/files/f" in url and request.method == "GET":
            n = url.rsplit("f", 1)[1]
            return httpx.Response(200, json={"name": f"files/f{n}", "uri": f"https://generativelanguage.googleapis.com/v1beta/files/f{n}", "state": "ACTIVE"})
        if url.endswith("/v1beta/interactions"):
            body = json.loads(request.content)
            seen["interactions"].append(body)
            assert request.headers["Api-Revision"] == "2026-05-20"
            assert body["response_format"]["mime_type"] == "application/json"
            part = body["input"][0]
            if part["type"] == "audio":
                out = {"scores": {"audio": 2.0, "intelligibility": 1.5, "motion": 5},
                       "findings": [{"criterion": "intelligibility", "severity": "major", "start_seconds": 1.0,
                                     "end_seconds": 2.5, "scene_ids": ["s2"], "observation": "Narration masked by tone.",
                                     "suggested_repair": "Duck music under speech", "repair_class": "audio_mix", "confidence": 0.7}]}
            elif "start_offset" in part["processing"]:
                out = {"scores": {}, "findings": [{"criterion": "motion", "severity": "minor", "start_seconds": 0.2,
                                                   "end_seconds": 0.9, "scene_ids": ["s1"], "observation": "Hook holds too long.",
                                                   "repair_class": "timing", "confidence": 0.5}]}
            else:
                assert part["processing"] == {"type": "static", "fps": 1.0, "content_layers": ["frames", "audio"]}
                out = {"scores": {"hook": 3, "storytelling": 3, "visual_originality": 2, "motion": 3, "editing": 3,
                                  "continuity": 4, "technical_presentation": 4, "audio": 3},
                       "findings": [{"criterion": "visual_originality", "severity": "major", "start_seconds": 2.0,
                                     "end_seconds": 3.8, "scene_ids": ["s2"], "observation": "Generic test pattern.",
                                     "repair_class": "scene_code", "confidence": 0.8}]}
            return httpx.Response(200, json={"output_text": json.dumps(out), "usage": {"total_tokens": 1234}})
        raise AssertionError(url)

    evaluator = GeminiAVEvaluator("gemini-4-hydrogen", transport=httpx.MockTransport(handler), sleep=lambda _: None)
    scenes = [{"id": "s1", "start_seconds": 0, "end_seconds": 2}, {"id": "s2", "start_seconds": 2, "end_seconds": 4}]
    windows = targeted_windows(4.0, {"near_static_intervals": [[1.0, 1.4]]}, scenes)
    review = evaluator.review({"api_key": "AIza-test-key-0000000000000000000000"}, video=video, audio=audio,
                              candidate_sha256=digest, duration=4.0, scenes=scenes, windows=windows[:1])
    assert seen["deleted"] == ["/v1beta/files/f1", "/v1beta/files/f2"]
    assert review.full_av_review and seen["uploads"] == 2 and len(seen["interactions"]) == 3
    assert seen["interactions"][1]["input"][0]["processing"]["start_offset"] == "0.00s"
    assert review.scores["intelligibility"] == 1.5 and review.scores["motion"] == 3  # audio pass cannot score motion
    assert {f.modality for f in review.findings} == {"native_video", "native_audio"}
    assert review.weighted_score() == pytest.approx(2.8)
    with pytest.raises(Error):
        evaluator.review({"api_key": "AIza-test-key-0000000000000000000000"}, video=video, audio=None,
                         candidate_sha256="0" * 64, duration=4.0, scenes=scenes, windows=[])
    with pytest.raises(Error):
        GeminiAVEvaluator("gemini-2.5-flash")  # no documented video processing support


def _base(**over):
    data = {"candidate_sha256": "a" * 64, "duration_seconds": 10, "evaluator": {"provider": "x"},
            "requested_coverage": [], "effective_coverage": [
                {"start_seconds": 0, "end_seconds": 10, "modality": "native_video", "layers": ["frames", "audio"]}],
            "scores": {}, "findings": [], "full_av_review": True}
    return data | over


def test_review_validation_is_coverage_honest():
    validate_review(_base())
    bad = [
        _base(full_av_review=False),  # must match coverage
        _base(effective_coverage=[{"start_seconds": 0, "end_seconds": 10, "modality": "frame"}]),  # frame != full AV
        _base(findings=[{"criterion": "hook", "severity": "minor", "start_seconds": 11, "end_seconds": 12,
                         "observation": "late", "modality": "native_video", "confidence": .5}]),
        _base(findings=[{"criterion": "audio", "severity": "minor", "start_seconds": 1, "end_seconds": 2,
                         "observation": "noise", "modality": "native_audio", "confidence": .5}]),  # audio not reviewed
        _base(effective_coverage=[{"start_seconds": 0, "end_seconds": 10, "modality": "native_video", "layers": ["frames"]}],
              full_av_review=False, scores={"audio": 3}),  # audio criterion without audio input
    ]
    for data in bad:
        with pytest.raises(Error):
            validate_review(data)
    partial = frame_fallback_review("a" * 64, 10, [1, 5, 9], [], {"hook": 3, "audio": 4}, "provider unavailable")
    assert not partial.full_av_review and "audio" not in partial.scores and partial.weighted_score() is None
    windows = targeted_windows(20, {"near_static_intervals": [[6, 9]]}, [{"id": "a", "start_seconds": 0},
                                                                         {"id": "b", "start_seconds": 12}])
    assert [(w.start_seconds, w.end_seconds) for w in windows][:3] == [(0, 3), (6, 9), (11.25, 12.75)]


def _review(digest, score, serious=0, defect="motion"):
    scores = {k: score for k in ("hook", "storytelling", "visual_originality", "motion", "audio", "editing", "continuity",
                                 "technical_presentation")}
    findings = [{"criterion": defect, "severity": "major", "start_seconds": 1, "end_seconds": 2, "observation": "issue",
                 "modality": "native_video", "confidence": .8, "repair_class": "scene_code"}] * serious
    return validate_review(_base(candidate_sha256=digest, scores=scores, findings=findings))


def test_candidate_selection_matrix(tmp_path):
    conf = Config(data_dir=tmp_path, database_url=f"sqlite:///{(tmp_path / 'e.db').as_posix()}")
    create_schema(conf)
    bootstrap(conf, "Eval Studio", "e@example.com", "correct horse battery")
    with db(conf, write=True) as s:
        ws, user = s.scalar(select(Workspace)).id, s.scalar(select(User)).id
        job = make_job(s, ws, user)
        run = ProductionRun(id=uid(), workspace_id=ws, job_id=job.id, graph_name="creative_production", graph_version="3.0.0",
                            thread_id=uid(), status="running")
        s.add(run)
        s.flush()

        def cand(sha, passed=True):
            return selection.register_candidate(s, workspace_id=ws, production_run_id=run.id, job_id=job.id,
                                                video_sha256=sha * 64, source_manifest_sha256="0" * 64, runtime="web_canvas",
                                                technical_qa={"passed": passed})

        a = cand("a")
        selection.attach_review(s, a, _review("a" * 64, 3.0, serious=1))
        assert selection.select_best(s, production_run_id=run.id, challenger_id=a.id, expected_fence=None).changed
        b = cand("b", passed=False)  # deterministic repair failure
        assert not selection.select_best(s, production_run_id=run.id, challenger_id=b.id, expected_fence=1).changed
        c = cand("c")
        selection.attach_review(s, c, _review("c" * 64, 2.6))  # valid but weaker
        assert selection.select_best(s, production_run_id=run.id, challenger_id=c.id, expected_fence=1).reason == "improvement_below_threshold"
        e = cand("e")
        selection.attach_review(s, e, validate_review(_base(candidate_sha256="e" * 64, scores={"hook": 5},
                                                            effective_coverage=[{"start_seconds": 0, "end_seconds": 10, "modality": "frame"}],
                                                            full_av_review=False)))
        assert selection.select_best(s, production_run_id=run.id, challenger_id=e.id, expected_fence=1).reason == "evaluations_not_comparable"
        d = cand("d")
        selection.attach_review(s, d, _review("d" * 64, 3.6))
        with pytest.raises(Error) as exc:  # stale worker holding an old fence cannot move the pointer
            selection.select_best(s, production_run_id=run.id, challenger_id=d.id, expected_fence=0)
        assert exc.value.code == "LEASE_LOST"
        decision = selection.select_best(s, production_run_id=run.id, challenger_id=d.id, expected_fence=1)
        assert decision.changed and selection.best(s, run.id).id == d.id
        assert {x.disposition for x in (a, b, c, d, e)} == {"superseded", "invalid", "rejected", "selected"}
        with pytest.raises(Error):
            selection.attach_review(s, d, _review("f" * 64, 4))  # review for a different digest


def test_repair_plan_respects_reserve_and_round_limits():
    review = validate_review(_base(findings=[
        {"criterion": "motion", "severity": "critical", "start_seconds": 1, "end_seconds": 3, "scene_ids": ["s1"],
         "observation": "Static", "modality": "native_video", "confidence": .9, "repair_class": "scene_code"},
        {"criterion": "audio", "severity": "major", "start_seconds": 4, "end_seconds": 6, "scene_ids": ["s2"],
         "observation": "Clipping", "modality": "native_video", "confidence": .8, "repair_class": "audio_mix"},
        {"criterion": "editing", "severity": "major", "start_seconds": 0, "end_seconds": 10, "observation": "Restructure",
         "modality": "native_video", "confidence": .6, "repair_class": "full_restructure"}]))
    costs = {"scene_code": 1.0, "audio_mix": 0.1, "full_restructure": 5.0}
    plan = selection.plan_repairs(review, remaining_budget_usd=3.0, reserve_usd=1.5, cost_per_class=costs, rounds_used=0, max_rounds=2)
    assert [p["repair_class"] for p in plan] == ["audio_mix", "scene_code"]  # restructure exceeds headroom above reserve
    assert selection.plan_repairs(review, remaining_budget_usd=3, reserve_usd=0, cost_per_class=costs, rounds_used=2, max_rounds=2) == []
    assert Interval(start_seconds=0, end_seconds=1, modality="frame")


@pytest.mark.parametrize("analysis,scene,expected", [
    ({"black_segments": [{"start": 0, "end": 0.34}]}, {}, "hook"),
    ({"near_static_intervals": [{"start_seconds": 0, "end_seconds": 2}]}, {"intended_hold": True}, None),
    ({}, {"measured_cues": [{"expected": 1, "actual": 1.5}]}, "sync"),
    ({"true_peak_dbtp": 1.2}, {}, "audio"),
    ({"quiet_intervals": [{"start_seconds": 2, "end_seconds": 4}]}, {"speech_expected": True}, "intelligibility"),
    ({}, {"frame_sequence_sha256": "a" * 64}, "editing"),
])
def test_measured_technical_layer(analysis, scene, expected):
    from studio.evaluation.technical import supplement

    scenes = [{"id": "s1", "start_seconds": 0, "end_seconds": 2, "frame_sequence_sha256": "a" * 64,
               "intended_hold": True}, {"id": "s2", "start_seconds": 2, "end_seconds": 4, **scene}]
    review = supplement(frame_fallback_review("b" * 64, 4, [1], [], {}, "fixture"), analysis, scenes)
    assert not review.full_av_review
    assert [f.criterion for f in review.findings] == ([expected] if expected else [])
    assert all(f.modality == "technical" for f in review.findings)


def test_static_evidence_alone_never_spends_a_repair():
    from studio.evaluation.review import full_coverage
    from studio.evaluation.technical import supplement

    assert not full_coverage([], 0.3)
    scenes = [{"id": "s1", "start_seconds": 0, "end_seconds": 5}]
    analysis = {"near_static_intervals": [{"start_seconds": 0, "end_seconds": 4}]}
    review = supplement(frame_fallback_review("b" * 64, 5, [1], [], {}, "fixture"), analysis, scenes)
    assert review.findings[0].severity == "info"
    assert not selection.plan_repairs(review, remaining_budget_usd=10, reserve_usd=1,
                                      cost_per_class={}, rounds_used=0, max_rounds=2)


def test_patch_evidence_preserves_identity_and_rejects_zero_confidence():
    review = _review("a" * 64, 3, serious=1)
    opts = dict(remaining_budget_usd=10, reserve_usd=1, cost_per_class={}, rounds_used=0, max_rounds=2)
    patch, = selection.plan_repairs(review, **opts)
    assert patch["candidate_sha256"] == review.candidate_sha256
    assert patch["window"] == [1, 2] and patch["priority"] == 1 and patch["confidence"] == 0.8
    review.findings[0].confidence = 0
    assert not selection.plan_repairs(review, **opts)


def test_window_evidence_cannot_invent_audio_or_other_times():
    window = Interval(start_seconds=4, end_seconds=6, modality="native_video", layers=["frames"])
    findings, limits = [], []
    result = {"findings": [{"criterion": "audio", "start_seconds": 4, "end_seconds": 5},
                           {"criterion": "motion", "start_seconds": 0, "end_seconds": 2}]}
    GeminiAVEvaluator._merge(result, "native_video", findings, {}, limits, window=window)
    assert not findings and len(limits) == 2


def test_higher_score_cannot_hide_replacement_serious_defect():
    from types import SimpleNamespace

    def candidate(score, criterion):
        review = _review("a" * 64, score, serious=1, defect=criterion)
        return SimpleNamespace(disposition="valid", evaluations=[review.model_dump()])

    promote, reason, _ = selection.compare(candidate(3, "motion"), candidate(4, "audio"))
    assert not promote and reason == "new_serious_regressions"


@pytest.mark.parametrize("outcome", ["success", "ambiguous", "unfunded"])
def test_native_critic_budget_and_crash_replay(tmp_path, monkeypatch, outcome):
    from studio.db import BillableEvent
    from studio.evaluation.dispatch import evaluate_once
    from studio.finance import authorize_budget_reservation
    from studio.providers.http import ProviderError

    conf = Config(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path.as_posix()}/review.db")
    create_schema(conf)
    bootstrap(conf, "Critic", "critic@example.test", "a secure fixture passphrase")
    with db(conf, write=True) as session:
        ws, actor = session.scalar(select(Workspace)).id, session.scalar(select(User)).id
        job = make_job(session, ws, actor, applied={"production_plan": {"version": 1}})
        job.reserved = 1.0
        authorize_budget_reservation(session, workspace_id=ws, actor_id=actor, job_id=job.id, project_id=None,
                                     quote_id=None, amount_micro_usd=1000000, idempotency_key="native")
        job_id = job.id
    calls = []

    def critic(self, credentials, **media):
        calls.append(media["candidate_sha256"])
        if outcome == "ambiguous":
            raise ProviderError("Lost response")
        return _review(media["candidate_sha256"], 4)

    monkeypatch.setattr(GeminiAVEvaluator, "review", critic)
    policy = {"reserve_for_final_render_usd": 0.99 if outcome == "unfunded" else 0.2,
              "av_evaluator": {"provider": "gemini", "model": "gemini-3.5-flash-lite", "authorized": True}}
    for _ in range(2):
        review, limitation = evaluate_once(conf, job_id, "run", lambda row: None, {}, policy,
                                           candidate_sha256="a" * 64, duration=10, windows=[])
        assert bool(review) == (outcome == "success")
        assert bool(limitation) == (outcome != "success")
    with db(conf) as session:
        events = session.scalars(select(BillableEvent)).all()
        assert len(events) == len(calls) == int(outcome != "unfunded")
        if events:
            from studio.finance import (
                reconcile_invoice_adjustment,
                release_unused_reservation,
                workspace_budget_exposure,
            )

            assert workspace_budget_exposure(session, ws) == 1_000_000
            assert events[0].cost_basis == "forecast"
            assert events[0].state == ("completed" if outcome == "success" else "reconciliation_required")
            release_unused_reservation(session, workspace_id=ws, job_id=job_id)
            session.flush()
            assert workspace_budget_exposure(session, ws) == events[0].cost_micro_usd
            if outcome == "ambiguous":
                events[0].created_at = "2025-01-01T00:00:00+00:00"
                session.flush()
                assert workspace_budget_exposure(session, ws) == events[0].cost_micro_usd
            for _ in range(2):
                reconcile_invoice_adjustment(session, workspace_id=ws, event_id=events[0].id,
                                             invoice_ref="test-only", actual_cost_usd=0.02)
                assert workspace_budget_exposure(session, ws) == (20_000 if outcome == "success" else 0)


def test_verified_native_duration_requires_complete_audio_and_video():
    from studio.evaluation.dispatch import verified_av_duration

    streams = [{"codec_type": "video", "duration": "6.0"}]
    qa = {"analysis": {"full_decode": True}, "ffprobe": {"format": {"duration": "6.0"}, "streams": streams}}
    assert verified_av_duration(qa) is None
    streams.append({"codec_type": "audio", "duration": "2.0"})
    assert verified_av_duration(qa) is None
    streams[1]["duration"] = "6.0"
    assert verified_av_duration(qa) == 6
    streams[1]["start_time"] = "nan"
    assert verified_av_duration(qa) is None
    streams[1]["start_time"] = "0"
    qa["analysis"]["full_decode"] = False
    assert verified_av_duration(qa) is None


@pytest.mark.parametrize("failure", ["processing", "identity", "uri", "response", "cleanup"])
def test_native_review_upload_lifetime(tmp_path, failure):
    video = tmp_path / "fixture.mp4"
    video.write_bytes(b"synthetic fixture for HTTP transport")
    deleted = []

    def handler(request):
        path = request.url.path
        if request.method == "DELETE":
            deleted.append(path)
            return httpx.Response(503 if failure == "cleanup" else 200, json={})
        if path == "/upload/v1beta/files":
            return httpx.Response(200, headers={"x-goog-upload-url": "https://generativelanguage.googleapis.com/up"})
        if path == "/up":
            return httpx.Response(200, json={"file": {"name": "files/owned", "state": "PROCESSING"}})
        if path == "/v1beta/files/owned":
            return httpx.Response(200, json={
                "name": "files/other" if failure == "identity" else "files/owned",
                "state": "FAILED" if failure == "processing" else "ACTIVE",
                "uri": "https://example.invalid/" if failure == "uri" else str(request.url),
            })
        assert path == "/v1beta/interactions" and failure in {"response", "cleanup"}
        return httpx.Response(200, json={"output_text": json.dumps({"scores": {}, "findings": []})
                                        if failure == "cleanup" else "invalid"})

    evaluator = GeminiAVEvaluator("gemini-3.5-flash-lite", transport=httpx.MockTransport(handler), sleep=lambda _: None)

    def run():
        return evaluator.review({"api_key": "AIza-test-key-0000000000000000000000"}, video=video, audio=None,
                                duration=4, scenes=[], windows=[], candidate_sha256=hashlib.sha256(video.read_bytes()).hexdigest())

    if failure == "cleanup":
        assert any("cleanup" in item for item in run().limitations)
        assert evaluator.cleanup_pending == ["files/owned"]
    else:
        from studio.providers.http import ProviderError

        with pytest.raises(ProviderError):
            run()
    assert deleted == ["/v1beta/files/owned"]


def test_repair_confidence_and_targeted_promotion():
    from types import SimpleNamespace

    opts = dict(remaining_budget_usd=10, reserve_usd=1, cost_per_class={}, rounds_used=0, max_rounds=2)
    base = _review("a" * 64, 3, serious=1)
    finding = base.findings[0]
    finding.confidence = 0.2
    assert not selection.plan_repairs(base, **opts)
    finding.repair_class = "full_restructure"
    finding.confidence = 0.7
    assert not selection.plan_repairs(base, **opts)
    finding.confidence = 0.9
    patch, = selection.plan_repairs(base, **opts)
    prior = SimpleNamespace(disposition="selected", evaluations=[base.model_dump()])
    improved = SimpleNamespace(disposition="valid", evaluations=[_review("b" * 64, 4, serious=1).model_dump()],
                               technical_qa={"repair_targets": [patch]})
    assert selection.compare(prior, improved)[:2] == (False, "requested_defect_not_fixed")
    improved.evaluations = [_review("b" * 64, 4).model_dump()]
    assert selection.compare(prior, improved)[0]
