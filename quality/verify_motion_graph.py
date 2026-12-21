"""Offline CI gate for both hybrid motion profiles. Requires preloaded locked images and runsc."""
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[1]
    env = {**os.environ, "STUDIO_NO_SPEND": "1"}
    env.pop("AVS_TEST_TRUSTED_RUNC", None)
    for key in ("STUDIO_MANIM_IMAGE", "STUDIO_REMOTION_IMAGE"):
        if not re.fullmatch("sha256:[0-9a-f]{64}", env.get(key, "")):
            raise SystemExit(f"Pin {key} on the isolated worker first.")
    if env.get("STUDIO_REMOTION_LICENSE_DETERMINATION") not in {"company_license", "free_tier_eligible"}:
        raise SystemExit("Review Remotion licensing before the offline gate.")
    with tempfile.TemporaryDirectory() as work:
        report = Path(work) / "gate.xml"
        result = subprocess.run([sys.executable, "-m", "pytest", "-q", "-ra", "--tb=short",
                                 "tests/test_cp2_graph.py", "-k", "manim or remotion",
                                 f"--junitxml={report}"], cwd=root, env=env)
        if result.returncode:
            return result.returncode
        cases = list(ET.parse(report).getroot().iter("testcase"))
        expected = {f"test_cp2_graph_end_to_end[{engine}]" for engine in ("manim", "remotion")}
        if {item.get("name") for item in cases} != expected or any(item.find("skipped") is not None for item in cases):
            raise SystemExit("Incomplete motion graph verification. Check runsc and local dependencies.")
    print("Graph fixtures passed with gVisor. Provider and critic responses are simulated.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
