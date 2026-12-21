# Remotion offline verification

The AVS probe renders the bundled Orbit composition. It is a trusted fixture. The managed project planner continues to exclude Remotion. Do not mount user projects or credentials in this image.

1. Check the operator's eligibility under the [Remotion license FAQ](https://www.remotion.dev/docs/license/faq). Leave the determination unset if unknown. This individually owned test used the free license.
2. Verify the local development image before building. The build downloads public dependencies using the committed npm lock. The render uses no network.
3. Run these commands from the repository root in a fresh PowerShell process. Set the license variable only for confirmed eligible individual or small-team use.

```powershell
$env:STUDIO_NO_SPEND='1'
$base = docker image inspect avs-development:cp2 --format '{{.Id}}'
if ($base -ne 'sha256:2bfff182e5e54265267d81981bf00fb49e87e84f9c5691c96639cd1d9bb1d17e') { throw 'Unexpected base image' }
docker build --pull=false -t avs-remotion:verify-40550 infra/remotion
if ($LASTEXITCODE) { throw 'Image build failed' }
$env:STUDIO_REMOTION_IMAGE = docker image inspect avs-remotion:verify-40550 --format '{{.Id}}'
$env:STUDIO_REMOTION_LICENSE_DETERMINATION='free_tier_eligible'
.venv\Scripts\python -m pytest -q -ra tests/test_cp2_runtimes.py -k remotion
```

The check requires 24 decoded frames at 320 by 180 and at least 20 distinct frame hashes. It runs Chromium from the local development base with a read-only root filesystem and temporary working storage. A blocked webpack cache write is harmless when the full decode passes. The probe can take up to 120 seconds. Avoid setting the image globally on services that do not need this check.
