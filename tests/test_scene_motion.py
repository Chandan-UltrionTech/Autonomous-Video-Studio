"""Synthetic scene boundaries and cache behavior. Real render checks live in test_cp2_graph."""
import hashlib
import json

import pytest
from studio.contracts import Error
from studio.media import scene_motion as scenes


@pytest.mark.parametrize("engine,entry", [("manim", "scene.py"), ("remotion", "src/index.tsx")])
def test_isolated_cut_invalidation(tmp_path, monkeypatch, engine, entry):
    calls = []
    files = {"avs-scenes.json": json.dumps({"schema_version": "1.0.0", "scene_ids": ["one", "two"]}).encode(),
             f"scenes/000/{entry}": b"first", f"scenes/001/{entry}": b"second",
             "assets/audio/voice.wav": b"mix", "shared/background.png": b"bg"}
    settings = dict(width=720, height=1280, fps=24)
    runtime = {"engine": engine, "version": "test", "render_command": f"avs-{engine} Main"}
    spec = {"duration_target_seconds": 2, "scenes": [
        {"id": "one", "start_seconds": 0, "end_seconds": 1.07},
        {"id": "two", "start_seconds": 1.07, "end_seconds": 2},
    ]}

    def render(project, output, lock, profile, cfg, duration, progress):
        assert not (project / "scenes").exists() and not (project / "assets/audio").exists()
        calls.append(((project / entry).read_bytes(), round(duration * cfg["fps"])))
        output.write_bytes((project / entry).read_bytes() + (project / "shared/background.png").read_bytes())
        return {"visual_sha256": hashlib.sha256(output.read_bytes()).hexdigest()}

    monkeypatch.setattr(scenes, "isolated_runtime", lambda: "runsc")
    monkeypatch.setattr(scenes, "render_motion", render)
    monkeypatch.setattr(scenes, "_verify_visual", lambda path, *_: {"visual_sha256": scenes._hash(path)})
    monkeypatch.setattr(scenes, "_assemble", lambda parts, out, *_: out.write_bytes(b"".join(p.read_bytes() for p in parts)))

    def run(n, image="pin", tenant="a"):
        folder = tmp_path / str(n)
        folder.mkdir()
        result = scenes.render_scenes(files, folder / "video.mp4", {"probe": {"image": image}}, runtime,
                                      settings, spec, None, tmp_path / tenant)
        return [s["reused"] for s in result["scenes"]]

    assert run(1) == [False, False]
    assert calls == [(b"first", 26), (b"second", 22)]
    files["assets/audio/voice.wav"] = b"new voice"
    assert run(2) == [True, True]
    files[f"scenes/001/{entry}"] = b"revision"
    assert run(3) == [True, False]
    assert len(calls) == 3
    files["shared/background.png"] = b"changed"
    assert run(4) == [False, False]
    assert run(5, tenant="b") == [False, False]
    assert run(6, image="new") == [False, False]
    settings["fps"] = 30
    assert run(7) == [False, False]
    for path in (tmp_path / "a").glob("*/visual.mp4"):
        path.write_bytes(b"tampered")
    with pytest.raises(Error, match="integrity"):
        run(8)
    spec["scenes"].reverse()
    with pytest.raises(Error, match="IDs"):
        run(9)


@pytest.mark.parametrize("ids", [[], [1], ["a", "a"], [""], None, ["x"] * 65])
def test_invalid_scene_index(ids):
    with pytest.raises(Error):
        scenes.scene_ids(json.dumps({"schema_version": "1.0.0", "scene_ids": ids}))
