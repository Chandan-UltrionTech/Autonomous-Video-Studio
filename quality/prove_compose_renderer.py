"""Run with the shipped worker Python. Uses authored fixtures and local speech only."""

import argparse
import hashlib
import io
import json
import subprocess
import wave
import zipfile
from pathlib import Path
from uuid import uuid4

from studio.contracts import digest
from studio.media.sandbox_runner import dynamic_renderer_status, render_authored_project

HTML = b"""<!doctype html><meta charset=utf-8><style>body{margin:0;overflow:hidden}</style>
<canvas id="chart"></canvas><script src="src/signal.js"></script>"""
SIGNAL = b"""
const canvas = document.querySelector('#chart');
window.__AVS_RENDER_FRAME__ = (frame, time, duration, width, height) => {
  canvas.width=width;
  canvas.height=height;
  const ctx=canvas.getContext('2d'), short=Math.min(width,height);
  ctx.fillStyle='#102132';
  ctx.fillRect(0,0,width,height);
  const landscape=width>height;
  ctx.fillStyle='#e0eee9';
  ctx.font=`bold ${Math.round(short*.066)}px sans-serif`;
  ctx.fillText('Reading a pulse', width*.09, height*(landscape?.36:.28));
  ctx.strokeStyle='#65dbc0';
  ctx.lineWidth=short*.012;
  ctx.beginPath();
  const left=width*(landscape?.50:.10), right=width*.90;
  for(let x=left;x<=right;x+=2){
    const phase=(x-left)/(right-left)*18-time*5;
    const y=height*(landscape?.49:.53)+Math.sin(phase)*Math.pow(Math.cos(phase/3),8)*short*.12;
    if (x===left) ctx.moveTo(x,y); else ctx.lineTo(x,y);
  }
  ctx.stroke();
};
"""
PYTHON = b"""
import argparse, math, os, subprocess
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

parser = argparse.ArgumentParser()
for key in ('width','height','fps'):
    parser.add_argument('--'+key, type=int, required=True)
parser.add_argument('--duration', type=float, required=True)
parser.add_argument('--output', required=True)
args=parser.parse_args()
assert os.getuid() != 0 and not Path('/run/avs-render').exists()
assert not os.access('/job/project', os.W_OK)
w,h=args.width,args.height
short=min(w,h)
font=ImageFont.truetype('LiberationSans-Bold.ttf',round(short*.066))
with subprocess.Popen([
    'ffmpeg','-nostdin','-v','error','-f','rawvideo','-pixel_format','rgb24',
    '-video_size',f'{w}x{h}','-framerate',str(args.fps),'-i','pipe:0',
    '-c:v','libx264','-threads','2','-pix_fmt','yuv420p','-preset','ultrafast',args.output
],stdin=subprocess.PIPE) as ffmpeg:
    for frame in range(round(args.duration*args.fps)):
        image=Image.new('RGB',(w,h),'#182035')
        draw=ImageDraw.Draw(image)
        draw.text((w*.09,h*.29),'Reading a pulse',font=font,fill='#e0eee9')
        for n in range(12):
            x=w*(.12+n*.069)
            y=h*.55+short*.13*math.sin(n*.55-frame*.29)
            r=short*.018
            draw.ellipse((x-r,y-r,x+r,y+r),fill='#fdb57c')
        ffmpeg.stdin.write(image.tobytes())
    ffmpeg.stdin.close()
    if ffmpeg.wait():
        raise RuntimeError('Frame encoding failed')
"""


def sha(data):
    return hashlib.sha256(data).hexdigest()


def render(output, stems, profile, width, height):
    narration = "A rising line shows the strongest part of a pulse."
    spec = {
        "job_id": str(uuid4()), "title": "Reading a pulse", "style_id": "motion_graphics",
        "format": {"width": width, "height": height, "fps": 12}, "duration_target_seconds": 3,
        "scenes": [{
            "id": "pulse", "start_seconds": 0, "end_seconds": 3,
            "caption_text": narration, "narration": narration,
        }],
    }
    files = {"index.html": HTML, "src/signal.js": SIGNAL} if profile == "web_canvas" else {"src/pulse_frames.py": PYTHON}
    with io.BytesIO() as buffer:
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, content in files.items():
                archive.writestr(name, content)
        source = buffer.getvalue()
    manifest = {
        "schema_version": "2.0.0", "job_id": spec["job_id"], "attempt_id": str(uuid4()),
        "video_spec_sha256": digest(spec), "director_brief_sha256": sha(b"show a moving pulse"),
        "provider_id": "openai_agents", "provider_model_id": "offline-test-fixture",
        "remote_session_id": "offline-test-fixture",
        "runtime": {
            "engine": profile, "version": "1.0.0",
            "render_command": "avs-web-render --entry index.html" if profile == "web_canvas" else "python src/pulse_frames.py",
            "working_directory": ".", "output": "video.mp4",
        },
        "generated_source_files": [{"path": name, "sha256": sha(content), "purpose": "pulse animation"}
                                   for name, content in files.items()],
        "assets": [], "requested_settings": {}, "applied_settings": {},
        "render_mode": "hybrid", "status": "project_ready", "rendered_mp4_sha256": None,
        "source_artifact_sha256": sha(source),
    }
    target = output / f"{profile}-{width}x{height}"
    result = render_authored_project(
        spec, manifest, source, target, stems_dir=stems,
        options={"narration": True, "preset": "fast"},
        asset_inventory={
            "tts_provider": "local_espeak_ng",
            "assets": [{
                "kind": "narration", "path": "assets/audio/pulse.wav",
                "scene_id": "pulse", "start_seconds": 0,
            }],
        },
    )
    qa = result["qa"]
    assert qa["passed"] and qa["analysis"]["full_decode"], qa["errors"]
    assert qa["audio_info"]["narration_stems"] == 1
    assert not qa["analysis"]["black_intervals_seconds"]
    assert all(int(stream["sample_rate"]) == 48000 for stream in qa["ffprobe"]["streams"]
               if stream["codec_type"] == "audio")
    assert "A rising line" in (target / "captions.vtt").read_text("utf-8")
    assert result["manifest"]["files"]["video"]["sha256"] == sha((target / "video.mp4").read_bytes())
    (target / "production-manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (target / "original-project.zip").write_bytes(source)
    print(json.dumps({"id": spec["job_id"], "directory": target.name, "files": result["manifest"]["files"]}), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    status = dynamic_renderer_status()
    assert status["ready"] and status["execution_boundary"] == "render_socket_v1", status
    args.output.mkdir()
    stems = args.output / "stems"
    stems.mkdir()
    subprocess.run([
        "espeak-ng", "-s", "230", "-v", "en-us", "-w", str(stems / "pulse.wav"),
        "A rising line shows the strongest part of a pulse.",
    ], check=True)
    with wave.open(str(stems / "pulse.wav"), "rb") as narration:
        assert 0 < narration.getnframes() / narration.getframerate() < 3
    for profile, width, height in (("web_canvas", 1080, 1920), ("web_canvas", 1920, 1080), ("python_frame", 1920, 1080)):
        render(args.output, stems, profile, width, height)


if __name__ == "__main__":
    main()
