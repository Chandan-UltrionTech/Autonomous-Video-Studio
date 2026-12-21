# Local runtime verification | 17 December 2026

These checks supersede the earlier Docker and rendering blockers in [the local build report](CP2_LOCAL_BUILD_2026-12-17.md). No funded provider requests, paid licensing, publication or deployment. Public package downloads were needed to prepare the tools. The tests ran with STUDIO_NO_SPEND=1. The isolated test suite uses loopback MinIO and fixture transports.

## Results

- Docker Desktop used local Linux images. Trusted guest fixtures used runc there. Production isolation rules still require runsc.
- Ubuntu on WSL2 used a separate Docker 29.1.3 daemon with a private Unix socket, no bridge or TCP listener, gVisor release-20261214.0 and the original development image. The ordered root filesystem layer hashes matched across both stores. Desktop reported an image index ID while the Linux store reported the configuration ID. The guest kernel identified itself as 4.19.0-gvisor. The first Linux run passed 14 tests in 74.42 seconds. The repeat script requires all named isolation checks and rejects skips.
- The guest tests exercise non-root execution, no secret or Docker socket exposure, blocked external network access, restricted filesystems, tenant separation, workspace restoration, slow skills and offline previews. The reference tests exercise actual container inspection. These results apply to the tested local configurations.
- MinIO initially failed at fixture setup because the module-scoped fixture preceded the function-scoped network policy. The new function-scoped fixture explicitly depends on the test network policy and forbids Docker pulls. Multipart interruption cleanup, immutability and restart passed. Production S3 remains blocked by no-spend.
- Remotion now requires the license determination, pinned image, exact package version, offline render, successful decode, dimensions, frame count and motion. The first validation rejected a trailing CSV field from FFprobe. The corrected check reads the three requested fields. The owner confirmed individual use under the [free license](https://www.remotion.dev/docs/license/faq). This verification did not set a global license or enable a provider.
- [Manim GlowCycle](../.studio-data/zero-budget-1217/manim-verified.mp4) and [Remotion Orbit](../.studio-data/zero-budget-1217/remotion-verified.mp4) each contain 24 H.264 frames at 320 by 180 and 12 fps. Both silent fixtures were decoded and [sampled visually](../.studio-data/zero-budget-1217/verified-frames.jpg). They test standalone rendering. The managed planner continues to exclude these two engines. No agent-generated production video, hosted sandbox, reviewer decision or publishing approval is implied.

## Reproduction

Use the [Remotion image instructions](../infra/remotion/README.md). With the reviewed local images present, use a fresh PowerShell session in the repository root.

```powershell
$d="$PWD\.studio-data\zero-budget-1217"
New-Item -Type Directory -Force $d | Out-Null
$env:STUDIO_NO_SPEND='1'
$env:STUDIO_WEBGL_VENDOR_DIR="$PWD\.studio-data\avs-cp2-runtime-libraries\vendor"
$env:STUDIO_DEV_IMAGE='sha256:2bfff182e5e54265267d81981bf00fb49e87e84f9c5691c96639cd1d9bb1d17e'
$env:STUDIO_MANIM_IMAGE='sha256:d5506947885b4738a5106efb94c8b30eacc117c3270d2e87db72b9e72b884968'
$env:AVS_TEST_TRUSTED_RUNC='1'
$env:AVS_TEST_GUEST_RUNTIME='runc'
$env:AVS_TEST_MINIO_IMAGE='myclass-ai-local/minio:RELEASE.2025-10-15T17-29-55Z'
$env:AVS_TEST_REFERENCE_CONTAINER='1'
$env:STUDIO_PYTHON_SANDBOX_IMAGE='sha256:290949d026aef1532aeed08a6312ec9cdf8e10354b765f14593ce1abcaf50f6c'
$env:STUDIO_REMOTION_LICENSE_DETERMINATION='free_tier_eligible'
$env:STUDIO_REMOTION_IMAGE='sha256:3f30e94058cf2a46f6cc73a76b2e4febd89186f7c568a0e026cadc4258962f07'

.venv\Scripts\python -m pytest -q -ra --tb=short tests/test_cp2_runtimes.py tests/test_cp2_guest_skills.py tests/test_references.py tests/test_cp2_assets.py tests/test_no_spend.py *> "$d/docker-passed.log"
.venv\Scripts\ruff check backend tests migrations quality
git diff --check
```

The gVisor archive came from the [official release](https://github.com/google/gvisor/releases/tag/release-20261214.0) and matched its SHA512SUMS entry. Ubuntu packages were extracted separately after SHA256 checks against the local APT metadata. The Ubuntu test environment used uv sync --frozen --no-install-project --no-managed-python --python /usr/bin/python3 with a separate virtual environment. Desktop exported avs-development:cp2 using docker save and streamed it to docker load on the Linux endpoint.

For this machine the isolated test daemon used the following command in Ubuntu as root. The working directories are temporary caches. Never run a privileged command from an untrusted replacement directory. Use an approved Linux Docker host with runsc for repeat verification if the caches are gone.

```bash
set -eu
D=/var/tmp/avs-verify.7jDuqelR
export PATH=$D/tools/usr/bin:$D/tools/usr/sbin:$D:/usr/sbin:/usr/bin:/sbin:/bin
cd $D
export LD_LIBRARY_PATH=$D/tools/usr/lib/x86_64-linux-gnu
exec dockerd --config-file=$D/config.json --host=unix://$D/engine.sock --exec-root=$D/exec --data-root=$D/data --pidfile=$D/daemon.pid --add-runtime=runsc=$D/runsc --storage-driver=overlay2 --iptables=false --ip6tables=false --bridge=none --ip-forward=false --ip-masq=false --userland-proxy=false >$D/daemon.log 2>&1
```

The WSL user process used a private docker wrapper which invokes the Linux client with -H unix:///var/tmp/avs-verify.7jDuqelR/engine.sock. The process did not inherit the Windows fixture exception.

```bash
set -eu
D=/tmp/avs-verify.7jDuqelR
export PATH=$D/bin:$D/venv/bin:/usr/bin:/bin
export STUDIO_NO_SPEND=1 STUDIO_DEV_PREVIEWS=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD/backend" STUDIO_DEV_IMAGE=sha256:88b20423686d5b4a5638288d483023dd25cc86c7fe98f632e64e2c3a25d285fc
python -m pytest -p no:cacheprovider -q -ra --tb=short tests/test_development.py tests/test_cp2_guest_skills.py >.studio-data/zero-budget-1217/runsc.log 2>&1
bash infra/development/verify-runsc.sh > .studio-data/zero-budget-1217/runsc-verified.log 2>&1
```

## Final evidence

The corrected Desktop run passed 38 tests in 125.45 seconds. The independent Ubuntu verification script passed 14 tests in 71.48 seconds. Neither run skipped tests. The two selections overlap. These were focused runs covering the earlier container skips and the added Remotion tests. Full historical suite results remain in VERIFICATION.md.

The temporary Linux daemon was shut down after confirming zero containers. The WSL tools and image caches occupied roughly 4.1 GiB during testing. No persistent service or system Docker configuration was installed. The Windows Remotion image remains cached for reuse. The session-scoped configuration is required again for future runs.

[Download the evidence archive](../.studio-data/zero-budget-1217/AVS-runtime-verification.zip)
