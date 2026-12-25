"""Run from the repository root after building web/dist. No existing database is used."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from p8_claim_race import with_cluster


def run_suite(directory, dsn):
    env = dict(os.environ, STUDIO_TEST_POSTGRES_DSN=dsn, PYTHONUTF8="1", PYTHONUNBUFFERED="1")
    env.pop("STUDIO_ENABLE_LONG_PROGRAMS", None)
    password = dsn.split(":", 2)[2].split("@", 1)[0]
    path = Path(tempfile.gettempdir()) / (directory.name + ".log")
    print("Transcript", path, flush=True)
    with path.open("x", encoding="utf-8") as log:
        with subprocess.Popen(
            [sys.executable, "-m", "pytest", "-v", "-ra", "--tb=short", "--durations=8"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, text=True, encoding="utf-8", errors="replace",
        ) as test:
            for line in test.stdout:
                log.write(line.replace(password, "[redacted]"))
                log.flush()
            code = test.wait()
    print("\n".join(path.read_text(encoding="utf-8").splitlines()[-28:]), flush=True)
    return code


if __name__ == "__main__":
    sys.exit(with_cluster(run_suite))
