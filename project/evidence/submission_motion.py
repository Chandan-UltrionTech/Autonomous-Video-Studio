"""OFFLINE_VERIFIED fixture harness. No provider calls. Only runsc executes scene sources."""
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

from studio.agents.specialists.video_coder import validate_motion_chapters
from studio.media.motion import isolated_runtime
from studio.media.scene_motion import render_scenes
from studio.runtime_adapters import ADAPTERS, validate_runtime_package

ROOT = Path(__file__).parent / "submission-media"
CHAPTERS = [
    ("The problem", 0, 30), ("List repeat tasks", 30, 90), ("Score the tasks", 90, 210),
    ("Select one", 210, 300), ("Try a small test", 300, 360), ("Next step", 360, 390),
]
MANIM = """
from manim import *
import json
p=json.load(open("avs-render.json"))
class Chapter(Scene):
    def construct(self):
        self.camera.background_color = "#102237"
        self.add(Text("LABEL",font_size=36).shift(UP))
        self.add(Text("OFFLINE FIXTURE",font_size=18,color="#acf2d7").shift(UP*2))
        bar = Rectangle(width=10, height=0.16, stroke_width=0, fill_color="#acf2d7", fill_opacity=1).shift(DOWN)
        self.play(GrowFromEdge(bar,LEFT), rate_func=linear, run_time=p["frames"]/p["fps"])
"""
REMOTION = """
import React from 'react';
import {Composition,registerRoot,useCurrentFrame,AbsoluteFill} from 'remotion';
import p from '../avs-render.json';
const Panel=()=> <AbsoluteFill style={{background:'#102237',justifyContent:'center',alignItems:'center',
fontFamily:'sans-serif',color:'white',fontSize:18}}>
<div style={{color:'#acf2d7',fontSize:10}}>OFFLINE FIXTURE</div>
<div style={{padding:12}}>LABEL</div>
<div style={{background:'#acf2d7',width:240*(useCurrentFrame()+1)/p.frames,height:4}}/>
</AbsoluteFill>;
registerRoot(()=> <Composition id="Chapter" component={Panel} width={p.width} height={p.height}
 fps={p.fps} durationInFrames={p.frames}/>);
"""


def check(engine):
    assert __debug__ and os.environ["STUDIO_NO_SPEND"] == "1" and isolated_runtime() == "runsc"
    assert engine in ("manim", "remotion")
    adapter = ADAPTERS[engine]
    image = os.environ[adapter.image_env]
    lock = {"runtime": engine, "adapter_version": adapter.version, "probe": {"image": image}}
    runtime = {"engine": engine, "version": adapter.version, "working_directory": ".",
               "render_command": f"avs-{engine} Chapter", "output": "video.mp4"}
    scenes = [{"id": f"ch{i+1}", "start_seconds": start, "end_seconds": end}
              for i, (_, start, end) in enumerate(CHAPTERS)]
    spec = {"duration_target_seconds": 390, "scenes": scenes}
    entries = {"avs-scenes.json": json.dumps({"schema_version": "1.0.0",
                                            "scene_ids": [s["id"] for s in scenes]}).encode()}
    for i, (name, _, _) in enumerate(CHAPTERS):
        entries[f"scenes/{i:03}/{adapter.entrypoints[0]}"] = (
            MANIM if engine == "manim" else REMOTION).replace("LABEL", name).encode()
    manifest = {"runtime": runtime, "render_mode": "hybrid", "generated_source_files": [
        {"path": name, "sha256": hashlib.sha256(data).hexdigest()} for name, data in entries.items()]}
    validate_runtime_package(lock, manifest, entries)
    validate_motion_chapters(spec, entries)
    with tempfile.TemporaryDirectory() as tmp:
        cache = Path(tmp) / "cache"
        for attempt in ("initial", "replay"):
            folder = Path(tmp) / attempt
            folder.mkdir()
            output = folder / "visual.mp4"
            receipt = render_scenes(entries, output, lock, runtime, {"width": 320, "height": 180, "fps": 12},
                                    spec, None, cache)
            assert receipt["frames"] == 4680 and receipt["isolation"] == "runsc"
            assert all(s["reused"] == (attempt == "replay") for s in receipt["scenes"])
            print(engine, attempt, receipt["visual_sha256"], flush=True)
            if attempt == "initial":
                original = receipt["visual_sha256"]
            else:
                assert original == receipt["visual_sha256"]
                (ROOT / f"{engine}-motion.json").write_text(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    check(sys.argv[1])
