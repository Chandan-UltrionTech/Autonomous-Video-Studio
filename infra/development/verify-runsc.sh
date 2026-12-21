#!/usr/bin/env bash
# From the repository root using an isolated local Docker endpoint and the project Python environment.
set -euo pipefail
export STUDIO_NO_SPEND=1 STUDIO_DEV_PREVIEWS=1 AVS_TEST_GUEST_RUNTIME=runsc
unset AVS_TEST_TRUSTED_RUNC
export PYTHONPATH="$PWD/backend" PYTHONDONTWRITEBYTECODE=1
[[ ${STUDIO_DEV_IMAGE:-} =~ ^sha256:[0-9a-f]{64}$ ]] || { echo 'Pin the reviewed STUDIO_DEV_IMAGE first.' >&2; exit 1; }
docker info --format '{{range $key,$value := .Runtimes}}{{$key}}{{println}}{{end}}' | grep -Fx runsc
test "$(docker image inspect "$STUDIO_DEV_IMAGE" --format '{{.Id}}')" = "$STUDIO_DEV_IMAGE"
docker run --rm --pull=never --runtime=runsc --network=none --read-only --cap-drop=ALL \
  --security-opt=no-new-privileges --user=65534:65534 --entrypoint=python3 "$STUDIO_DEV_IMAGE" \
  -c 'import os; print(os.uname()); assert os.getuid() == 65534'
report=$(mktemp)
trap 'rm -f -- "$report"' EXIT
python -m pytest -p no:cacheprovider -q -ra --tb=short --junitxml="$report" tests/test_development.py tests/test_cp2_guest_skills.py
python - "$report" <<'PY'
import sys
from xml.etree import ElementTree
root = ElementTree.parse(sys.argv[1])
cases = {c.get("name") for c in root.iter("testcase")}
required = {"test_real_development_isolation", "test_real_offline_preview",
            "test_guest_real_execution_isolation_and_restore", "test_malicious_and_slow_skills_are_contained"}
if not required <= cases or any(True for _ in root.iter("skipped")):
    sys.exit("Incomplete gVisor verification")
PY
