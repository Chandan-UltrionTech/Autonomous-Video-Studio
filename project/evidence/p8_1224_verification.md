# P8 offline verification, 24 December 2026

Windows and Ubuntu WSL2, uncommitted tree on f9b8476d0fb1f228496640ddddc9a95d393a2bf1. No provider access, registry pulls, deployment or pilot. The long-program flag remains off by default.

## Runtime and storage

The local verification cache contained development, Manim and Remotion. Two private Linux Docker endpoints used runsc release-20261214.0 by default. The renderer endpoint had no bridge. The disposable MinIO endpoint bound the test port to loopback with IP forwarding disabled. Docker Desktop stayed stopped.

Read the MinIO RELEASE.2025-10-15T17-29-55Z linux/amd64 containerd blobs from the stopped local Docker disk. Verified OCI index `0c5eb2bc9d952f0969e0d1f99bc2d2d347ddd0992a3fde41b5034526f526601d`, manifest `2facf1386855347949a7df313b9c8be5d741a5f6d83a0199898331fd5e5edb78`, config and both compressed and uncompressed layer digests. Docker loaded the expected image ID.

`python -m pytest -q tests/test_cp2_assets.py::test_s3_parity_multipart_immutability_and_restart --tb=short` initially exited 1 because the object disappeared on restart. Added an anonymous /data volume to the disposable container. The identical selection passed in 6.56 s (exit 0) and passed again in the suite, covering multipart abort, overwrite rejection, signed URL and tamper checks, restart and readback hash. No assertions or storage implementation changed.

## Reproduction

The temporary CLI on PATH forwarded binary streams and encoded arguments to the private Docker sockets, routing MinIO separately. Remotion used the prior operator-confirmed eligibility.

~~~powershell
$env:STUDIO_NO_SPEND='1'
$env:Path="$PWD/.venv/Scripts;$env:Path"
$env:STUDIO_DEV_IMAGE='sha256:88b20423686d5b4a5638288d483023dd25cc86c7fe98f632e64e2c3a25d285fc'
$env:STUDIO_PYTHON_SANDBOX_IMAGE=$env:STUDIO_DEV_IMAGE
$env:STUDIO_MANIM_IMAGE='sha256:47849f21239969e11c963a5a0a66b2e9785719595755f90b5a9329b086860b2b'
$env:STUDIO_REMOTION_IMAGE='sha256:b6fc49f595aa9fca72282ac854e83162e23a67736764710e39ee9649e94c4717'
$env:STUDIO_REMOTION_LICENSE_DETERMINATION='free_tier_eligible'
$env:STUDIO_DEV_PREVIEWS='1'
$env:AVS_TEST_GUEST_RUNTIME='runsc'
$env:AVS_TEST_MOTION_GUARD='1'
$env:AVS_TEST_REFERENCE_CONTAINER='1'
$env:AVS_TEST_MINIO_IMAGE='sha256:13c33b1b5166704079458ee96983f3fe22ee4dd3822ed5acd7f63a7c63286ce8'

npm --prefix web run build
$env:PYTEST_ADDOPTS='--ignore=archive'
python project/evidence/p8_full_suite.py
~~~

The temporary CLI failed with WSL RPC handle errors in the stripped guest environment. `python -m pytest -q tests/test_cp2_guest_skills.py -k "guest_real or malicious" --tb=short -x` exited 1 before and after redirecting streams. Providing SystemRoot and WINDIR to the Windows bridge resolved it. The worker environment and sandbox restrictions were unchanged. The suite had already evaluated its development skip at collection.

Additional commands exited 0. Selections overlap.

~~~powershell
# 14 passed after the bridge fix
python -m pytest -q tests/test_cp2_guest_skills.py tests/test_development.py --tb=short -ra
# Linux broker, 1 passed
wsl -d Ubuntu --exec env STUDIO_NO_SPEND=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=backend python3 tests/test_socket_owner.py
# 27 unit and 28 browser tests
npm --prefix web run test:unit
npm --prefix web run test -- --workers=1
$env:PYTHONPATH="$PWD/backend;$PWD"
python project/evidence/p8_claim_race.py
python project/evidence/p8_browser_boundaries.py
ruff check backend tests quality
~~~

Build exited 0 with a bundle size warning. Playwright logged one refused loopback proxy request for publish accounts. The separate real API browser journey passed with cut rendering, comparison images and partial account recovery. Four PostgreSQL operator/worker orderings passed.

The Unix lease test ran inside the pinned non-root runsc development image with no network, read-only root, all capabilities dropped and tmpfs. Streamed the test, required media modules and pure Python test dependencies. The first harness lacked py.py (exit 1 before collection). With that dependency included, `pytest -p no:cacheprovider -q test_motion_guard.py::test_recovery_requires_private_directory` passed in 0.21 s, exit 0.

Disposable SQLite and PostgreSQL 18.3 each ran the following sequence with scratch STUDIO_DATA_DIR and DATABASE_URL via p8_claim_race.with_cluster. Every command exited 0. Both ended at 0027_campaign_commands with no drift.

~~~powershell
python -m alembic upgrade head
python -m alembic check
python -m alembic downgrade 0022_multi_account_and_schedules
python -m alembic upgrade head
python -m alembic check
python -m alembic current
~~~

## Media

[Measured fixture results](p8_1224_media.json) cover the full run's separate six-color 640x360 L1 fixture stored with source, ffprobe, assembly report and plan in .studio-data/p8-offline-1224. Counted 11,700 frames at 30 fps. Measured 390.000 s video and 390.021333 s audio. Compared first and last frame colors of each chapter and counted positive zero crossings for one second starting two seconds into each. All six tones matched within 1 Hz. Default FFmpeg output timing duplicated a frame and downsampling warned about timestamps. Verified the unmodified source using passthrough frame timing and native 48 kHz audio. [Managed worker and portrait versions](p8_1223_local.md) use a different 24 fps master. These remain synthetic tests.


## Final reconciliation

[Results and transcript digests](p8_1224_results.json) identify the five exceptions. The full invocation exited 1 in 2748.74 s. After fixing the CLI, a recheck of the two guest/development modules and MinIO passed 15 cases in 52.85 s. Inspection found that explicit container removal left anonymous volumes on this engine. Removed the three disposable volumes and changed teardown to checked `docker rm -f -v`. Only that fixture changed after the full selection.

`python -m pytest -v -ra --tb=short tests/test_cp2_assets.py tests/test_cp2_guest_skills.py tests/test_development.py` exited 0 with 22 passed in 64.89 s. Both Linux checks also passed again. Matched all 467 distinct IDs to passes across runs. No second complete invocation. Both private engines reported zero containers and zero volumes before shutdown. Removed the temporary Windows CLI and image copy. The two fingerprints use the evidence ledger method across 454 files including alembic.ini. Ruff and git diff --check exited 0.
