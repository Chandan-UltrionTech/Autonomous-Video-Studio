"""Decode locally synthesized media with known timing, level and motion defects."""

import shutil
import wave
from array import array

import pytest
from studio.evaluation.av_provider import targeted_windows
from studio.evaluation.technical import measure_scenes, technical_findings
from studio.media.audio import run_local
from studio.media.audio_timeline import match_sfx, onsets
from studio.media.qa import validate_video

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="FFmpeg required")


def clip(tmp_path, visuals, sound, duration):
    path = tmp_path / "local.mp4"
    result = run_local([
        "ffmpeg", "-v", "error", "-nostdin", "-f", "lavfi", "-i", visuals, "-f", "lavfi", "-i", sound,
        "-t", str(duration), "-c:v", "libx264", "-threads", "2", "-qp", "0", "-pix_fmt", "yuv420p",
        "-c:a", "aac", str(path),
    ])
    assert not result.returncode, result.stderr
    qa = validate_video(path, {"width": 160, "height": 90, "codec": "h264", "fps": 24,
                               "music": "off", "narration": True}, duration, speech_expected=True)
    assert qa["analysis"], qa
    return path, qa


def test_decode_motion_repeat_and_intentional_loop(tmp_path):
    path, qa = clip(tmp_path, "testsrc2=s=160x90:r=24:d=2,loop=loop=1:size=48:start=0",
                    "sine=frequency=440:sample_rate=48000", 4)
    assert qa["passed"]
    scenes = [{"id": str(i), "start_seconds": i * 2, "end_seconds": i * 2 + 2} for i in range(2)]
    measured, error = measure_scenes(path, scenes, 4, {})
    assert not error
    findings = technical_findings(qa["analysis"], measured, 4)
    assert [(f.criterion, f.scene_ids) for f in findings] == [("editing", ["1"])]
    measured[1]["intentional_repeat"] = True
    assert not technical_findings(qa["analysis"], measured, 4)
    _, failure = measure_scenes(tmp_path / "missing.mp4", scenes, 4, {})
    assert failure


def test_decode_black_opening_and_silent_speech(tmp_path):
    _, qa = clip(tmp_path, "color=black:s=160x90:r=24:d=0.75[a];testsrc2=s=160x90:r=24:d=2.25[b];"
                 "[a][b]concat=n=2:v=1:a=0,fps=24", "anullsrc=r=48000:cl=mono", 3)
    assert not qa["passed"]
    scene = {"id": "open", "start_seconds": 0, "end_seconds": 3, "speech_expected": True}
    assert {"hook", "intelligibility"} <= {f.criterion for f in technical_findings(qa["analysis"], [scene], 3)}


def test_decode_static_hold_and_overloaded_audio(tmp_path):
    _, qa = clip(tmp_path, "color=blue:s=160x90:r=24", "sine=frequency=1000:sample_rate=48000,volume=24", 4)
    analysis = qa["analysis"]
    assert analysis["near_static_intervals"]
    assert targeted_windows(4, analysis, [])
    scene = {"id": "hold", "start_seconds": 0, "end_seconds": 4}
    assert {f.criterion for f in technical_findings(analysis, [scene], 4)} == {"motion", "audio"}
    scene["intended_hold"] = True
    assert {f.criterion for f in technical_findings(analysis, [scene], 4)} == {"audio"}


def test_isolated_sfx_onset_and_ambiguous_anchors(tmp_path):
    path = tmp_path / "effect.wav"
    pcm = array("h", [0]) * 96000
    pcm[60000:60480] = array("h", [8000]) * 480
    with wave.open(str(path), "wb") as stream:
        stream.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
        stream.writeframes(pcm.tobytes())
    events = onsets(path)["onsets_seconds"]
    anchor = {"scene_id": "a", "expected": 1.0}
    scene = {"id": "a", "start_seconds": 0, "end_seconds": 2}
    for anchors, times, expected in [([anchor], events, ["sync"]), ([anchor] * 2, events, []),
                                     ([anchor], events + [1.1], []), ([anchor], [1.12], []), ([anchor], [], [])]:
        info = {"sfx_alignment": match_sfx(anchors, times)}
        measured, error = measure_scenes(None, [scene], 2, info)
        assert not error
        assert [f.criterion for f in technical_findings({}, measured, 2)] == expected


def test_padding_cannot_hide_rushed_speech(tmp_path):
    from studio.media.audio_qa import analyze_audio_stem

    path = tmp_path / "padded.wav"
    with wave.open(str(path), "wb") as stream:
        stream.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
        stream.writeframes(bytes(96000) + array("h", [4000, -4000] * 24000).tobytes() + bytes(96000))
    result = analyze_audio_stem(path, transcript="one two three four five six")
    assert result["metrics"]["words_per_second"] == 6
    assert result["metrics"]["duration_seconds"] == 3
    assert result["metrics"]["speech_span"]["start_seconds"] == 1
    assert any("rushed" in warning for warning in result["warnings"])


def test_review_windows_cover_late_defects_and_payoff():
    analysis = {"near_static_intervals": [
        {"start_seconds": a, "end_seconds": b} for a, b in [(0, 1.1), (4.8, 5.6), (6, 11.25), (20, 22)]
    ]}
    scenes = [{"start_seconds": t} for t in (0, 5.6, 11.25, 16.9)]
    windows = targeted_windows(45, analysis, scenes)
    assert len(windows) == 4
    assert windows[0].start_seconds == 0 and windows[-1].end_seconds == 45
    assert any(w.start_seconds == 6 and w.end_seconds == 11.25 for w in windows)
    assert not targeted_windows(45, analysis, scenes, max_windows=0)
