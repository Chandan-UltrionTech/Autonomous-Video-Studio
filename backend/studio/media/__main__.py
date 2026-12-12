from __future__ import annotations

import argparse
import zipfile
from pathlib import Path

from . import rerender_project
from .sandbox_runner import rerender_authored_project


def main() -> None:
    parser = argparse.ArgumentParser(description="Rerender a saved Autonomous Video Studio project")
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with zipfile.ZipFile(args.project) as archive:
        is_legacy = "project.json" in archive.namelist()
    result = (
        rerender_project(args.project, args.output)
        if is_legacy
        else rerender_authored_project(args.project, args.output)
    )
    print(result["files"]["video"])
    if not result["qa"]["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
