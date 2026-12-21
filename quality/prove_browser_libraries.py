"""Render a local Three.js and GSAP fixture using pinned packages and AVS's offline browser renderer."""

import argparse
import base64
import hashlib
import io
import json
import tarfile
import zipfile
from pathlib import Path
from uuid import uuid4

from studio.contracts import digest
from studio.media.audio import run_local
from studio.media.sandbox_runner import render_authored_project
from studio.motion_skill import motion_resource

PACKAGES = {
    "three-0.180.0.tgz": (
        "o+qycAMZrh+TsE01GqWUxUIKR1AL0S8pq7zDkYOQw8GqfX8b8VoCKYUoHbhiX5j+7hr8XsuHDVU6+gkQJQKg9w==",
        {"build/three.module.min.js": "three.module.min.js", "build/three.core.min.js": "three.core.min.js",
         "LICENSE": "THREE-LICENSE.txt"},
    ),
    "gsap-3.13.0.tgz": (
        "QL7MJ2WMjm1PHWsoFrAQH/J8wUeqZvMtHO58qdekHpCfhvhSL4gSiz6vJf5EeMP0LOn3ZCprL2ki/gjED8ghVw==",
        {"dist/gsap.min.js": "gsap.min.js"},
    ),
}

HTML = b"""<!doctype html><meta charset=utf-8><style>body{margin:0;overflow:hidden}</style>
<script src="./vendor/gsap.min.js"></script><script type="module" src="./src/mechanism.js"></script>"""

MECHANISM = b"""import * as THREE from '../vendor/three.module.min.js';
if (THREE.REVISION !== '180' || gsap.version !== '3.13.0') throw new Error('Unexpected library versions');
const render = new THREE.WebGLRenderer({antialias: true});
document.body.append(render.domElement);
const scene = new THREE.Scene();
scene.background = new THREE.Color('#101f34');
const camera = new THREE.PerspectiveCamera(35, 1, .1, 40);
camera.position.set(7, 5, 9);
camera.lookAt(0, 0, 0);
const group = new THREE.Group();
const hub = new THREE.Mesh(new THREE.TorusGeometry(1.1, .26, 16, 40),
  new THREE.MeshStandardMaterial({color: '#3dc5bc', metalness: .2, roughness: .44}));
hub.rotation.x = Math.PI / 2;
group.add(hub);
const axle = new THREE.Mesh(new THREE.CylinderGeometry(.3, .3, 2.1),
  new THREE.MeshStandardMaterial({color: '#ffc56e'}));
scene.add(group, axle, new THREE.HemisphereLight('#fdedd8', '#405981', 3));
const key = new THREE.DirectionalLight('#fff9e5', 3);
key.position.set(4, 7, 2);
scene.add(key);
const motion = gsap.timeline({paused: true});
motion.fromTo(group.position, {y: 1.35}, {y: 0, duration: .8, ease: 'power2.inOut'}, 0);
motion.fromTo(group.rotation, {z: -.52}, {z: 0, duration: .8, ease: 'power2.inOut'}, 0);
motion.fromTo(camera.position, {x: 7}, {x: 2, duration: 2, ease: 'power1.inOut'}, 0);
window.__AVS_RENDER_FRAME__ = (_frame, time, _duration, width, height) => {
  render.setSize(width, height, false);
  camera.aspect = width / height;
  camera.updateProjectionMatrix();
  motion.seek(time);
  camera.lookAt(0, .25, 0);
  render.render(scene, camera);
};
window.__AVS_READY__ = true;
"""


def sha(data):
    return hashlib.sha256(data).hexdigest()


def package_files(directory):
    files, lock = {}, {}
    for name, (expected, members) in PACKAGES.items():
        data = (directory / name).read_bytes()
        if base64.b64encode(hashlib.sha512(data).digest()).decode("ascii") != expected:
            raise ValueError(f"Package digest mismatch for {name}")
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as package:
            for source, filename in members.items():
                member = package.getmember(f"package/{source}")
                if not member.isfile():
                    raise ValueError(f"Expected a regular package member for {name}: {source}")
                files[f"vendor/{filename}"] = package.extractfile(member).read()
        lock[name] = {"integrity": f"sha512-{expected}",
                      "files": {f"vendor/{name}": sha(files[f"vendor/{name}"]) for name in members.values()}}
    return files | {"vendor/lock.json": json.dumps(lock, sort_keys=True).encode()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packages", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--motion-proof", action="store_true", help="Apply the original damped seating skill")
    args = parser.parse_args()
    authored = {"index.html": HTML, "src/mechanism.js": MECHANISM}
    if args.motion_proof:
        program = b"1 t -6 * exp t 12 * cos * -"
        track, evidence = motion_resource(program)
        authored["src/mechanism.js"] = MECHANISM.replace(
            b"  motion.seek(time);",
            b"  motion.seek(time);\n  const curve = " + track.encode() + b""";
  const pos = Math.min(60, time * 50);
  const i = Math.min(59, Math.floor(pos));
  const ease = curve.samples[i] + (pos-i)*(curve.samples[i+1]-curve.samples[i]);
  group.position.y = 1.35 * (1 - ease);
  group.rotation.z = -.52 * (1 - ease);""",
        )
    with io.BytesIO() as buffer:
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as project:
            for name, content in (authored | package_files(args.packages)).items():
                project.writestr(zipfile.ZipInfo(name), content, compress_type=zipfile.ZIP_DEFLATED)
        archive = buffer.getvalue()
    spec = {"job_id": str(uuid4()), "title": "Hub seating on an axle", "style_id": "motion_graphics",
            "format": {"width": 360, "height": 640, "fps": 12}, "duration_target_seconds": 2,
            "scenes": [{"id": "hub", "start_seconds": 0, "end_seconds": 2, "narration": "", "caption_text": ""}]}
    manifest = {
        "schema_version": "2.0.0", "job_id": spec["job_id"], "attempt_id": str(uuid4()),
        "video_spec_sha256": digest(spec), "director_brief_sha256": sha(b"Seat a hub on an axle"),
        "provider_id": "openai_agents", "provider_model_id": "offline-test-fixture", "remote_session_id": "offline-test-fixture",
        "runtime": {"engine": "web_canvas", "version": "1.0.0", "render_command": "avs-web-render --entry index.html",
                    "working_directory": ".", "output": "video.mp4"},
        "generated_source_files": [{"path": name, "sha256": sha(content), "purpose": "mechanism animation"}
                                   for name, content in authored.items()],
        "assets": [], "requested_settings": {}, "applied_settings": {}, "render_mode": "hybrid",
        "status": "project_ready", "rendered_mp4_sha256": None, "source_artifact_sha256": sha(archive),
    }
    args.output.mkdir()
    if args.motion_proof:
        (args.output / "motion.avs").write_bytes(program)
        (args.output / "execution.json").write_text(json.dumps(evidence, indent=2))
        (args.output / "motion.json").write_text(track, encoding="ascii")
    result = render_authored_project(spec, manifest, archive, args.output,
                                     options={"narration": False, "music": "off", "caption": False, "preset": "fast"})
    assert result["qa"]["passed"] and result["qa"]["analysis"]["full_decode"], result["qa"]["errors"]
    video = args.output / "video.mp4"
    check = run_local(["ffmpeg", "-nostdin", "-v", "error", "-i", str(video), "-map", "0:v:0",
                       "-an", "-f", "framemd5", "-"], timeout=20)
    rows = [row for row in check.stdout.splitlines() if row and not row.startswith(b"#")]
    assert check.returncode == 0 and len(rows) == 24
    assert len({row.rsplit(b",", 1)[-1] for row in rows}) > 6, "The rendered mechanism did not move."
    (args.output / "original-project.zip").write_bytes(archive)
    (args.output / "production-manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps({"source_sha256": sha(archive), "mp4_sha256": sha(video.read_bytes()), "frames": len(rows)}))


if __name__ == "__main__":
    main()
