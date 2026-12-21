"""Disposable development runs. Only the infrastructure worker invokes the container CLI."""
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from hashlib import sha256
from uuid import uuid4

from .contracts import Error
from .media.audio import child_env
from .motion_skill import OUTPUT

ENTRIES = {"dev_python_v1": ("python3", "scripts/motion.py"), "dev_node_v1": ("node", "scripts/motion.js")}


def _command(docker, image, name, runtime):
    return [
        docker, "run", "--rm", "--pull=never", "--name", name, "--runtime=runsc", "--interactive",
        "--network=none", "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
        "--user=65534:65534", "--pids-limit=32", "--memory=256m", "--memory-swap=256m", "--cpus=1",
        "--tmpfs=/tmp:rw,nosuid,nodev,noexec,size=16m", "--log-driver=none",
        "--entrypoint", runtime, image,
    ]


def _policy(pin):
    image = os.getenv("STUDIO_DEV_IMAGE", "")
    approved = os.getenv("STUDIO_DEV_APPROVED_PACKAGES", "").split(",")
    docker = shutil.which("docker.exe" if os.name == "nt" else "docker")
    if not docker or not re.fullmatch("sha256:[a-f0-9]{64}", image) or pin["sha256"] not in approved:
        raise Error("SKILL_BLOCKED", "Approve this exact package and configure an isolated development image.", 409)
    return docker, image


def pin_runtime(pin):
    policy = pin.get("execution_policy")
    if policy not in ENTRIES:
        return
    docker, image = _policy(pin)
    runtime, _ = ENTRIES[policy]
    _run(docker, image, runtime, b"", probe=True)
    pin["development_image"] = image


def _run(docker, image, runtime, program, *, probe=False, guest_args=None, max_bytes=8192, cancel=None):
    name = "avs-development-" + uuid4().hex
    command = _command(docker, image, name, runtime)
    if guest_args is not None:
        command[command.index("--memory=256m")] = "--memory=1024m"
        command[command.index("--memory-swap=256m")] = "--memory-swap=1024m"
        command[command.index("--pids-limit=32")] = "--pids-limit=128"
        command[command.index("--tmpfs=/tmp:rw,nosuid,nodev,noexec,size=16m")] = "--tmpfs=/tmp:rw,nosuid,nodev,noexec,size=256m"
        command += guest_args
    else:
        command += ["--version"] if probe else (["-I", "-B", "-"] if runtime == "python3" else ["-"])
    with tempfile.TemporaryFile() as source:
        source.write(program)
        source.seek(0)
        try:
            process = subprocess.Popen(command, stdin=source, stdout=subprocess.PIPE,
                                       stderr=subprocess.DEVNULL, env=child_env())
        except OSError:
            raise Error("RUNTIME_NOT_READY", "The isolated development worker could not start.", 503) from None

        def stop():
            process.kill()
            try:
                subprocess.run([docker, "rm", "--force", name], env=child_env(), timeout=5,
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except (OSError, subprocess.TimeoutExpired):
                pass

        finished = threading.Event()

        def monitor():
            for _ in range(120 if guest_args is not None else 48):
                if finished.wait(.25):
                    return
                if cancel is not None and cancel.is_file():
                    break
            stop()

        timer = threading.Thread(target=monitor, daemon=True)
        timer.start()
        try:
            with process.stdout:
                data = process.stdout.read(max_bytes + 1)
            if len(data) > max_bytes:
                stop()
                raise Error("SKILL_INVALID", "Development output exceeded its size limit.", 422)
            if process.wait() or not data:
                raise Error("RUNTIME_NOT_READY" if probe else "SKILL_BLOCKED",
                            "Isolated development run failed. Check runsc, the pinned image and script.", 409)
            return data
        finally:
            finished.set()
            timer.join()


def execute_motion(pin, program):
    docker, image = _policy(pin)
    if image != pin.get("development_image"):
        raise Error("SKILL_BLOCKED", "Development image changed. A new quote is required.", 409)
    runtime, _ = ENTRIES[pin["execution_policy"]]
    data = _run(docker, image, runtime, program)
    try:
        samples = json.loads(data)
        if (not isinstance(samples, list) or len(samples) != 61
                or any(type(x) not in (int, float) or not abs(x) <= 8 for x in samples)):
            raise ValueError
    except (ValueError, RecursionError):
        raise Error("SKILL_INVALID", "Expected 61 finite motion samples in the range -8 to 8.", 422) from None
    result = json.dumps({"version": "1.0", "normalized_step": "1/60", "samples": samples}, separators=(",", ":"))
    return result, {"runtime": pin["execution_policy"], "image": image, "program_sha256": sha256(program).hexdigest(),
                    "output_sha256": sha256(result.encode()).hexdigest(), "path": OUTPUT, "samples": samples}
