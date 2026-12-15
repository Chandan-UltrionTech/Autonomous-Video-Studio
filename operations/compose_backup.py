"""Capture or restore a coordinated PostgreSQL and media snapshot in Compose."""

import argparse
import hashlib
import json
import subprocess
import tarfile
from pathlib import Path, PurePosixPath

MANIFEST = "backup.json"
DATABASE = "studio.pg"
MEDIA = "studio-media.tar"


def run(compose, *command, **kwargs):
    return subprocess.run([*compose, *command], check=True, **kwargs)


def capture(compose, *command):
    return run(compose, *command, stdout=subprocess.PIPE, text=True).stdout.strip()


def require_quiescent(compose):
    running = set(capture(compose, "ps", "--services", "--status", "running").splitlines())
    if running != {"db"}:
        raise ValueError("Stop this project's API, renderer, worker, publisher, and web services. Leave db running.")


def describe(path):
    with path.open("rb") as file:
        return {"bytes": path.stat().st_size, "sha256": hashlib.file_digest(file, "sha256").hexdigest()}


def backup(compose, target):
    require_quiescent(compose)
    target.mkdir(mode=0o700)
    revision = capture(compose, "exec", "-T", "db", "psql", "-U", "studio", "-d", "studio",
                       "-Atc", "SELECT version_num FROM alembic_version")
    with (target / DATABASE).open("xb") as dump:
        run(compose, "exec", "-T", "db", "pg_dump", "-U", "studio", "-d", "studio",
            "--format=custom", "--no-owner", "--no-acl", stdout=dump)
    with (target / MEDIA).open("xb") as media:
        run(compose, "run", "--rm", "--no-deps", "-T", "--entrypoint", "tar", "api",
            "-C", "/var/lib/studio", "-cf", "-", ".", stdout=media)
    files = {name: describe(target / name) for name in (DATABASE, MEDIA)}
    require_quiescent(compose)
    (target / MANIFEST).write_text(json.dumps(
        {"version": 1, "alembic_revision": revision, "files": files}, indent=2,
    ) + "\n", encoding="utf-8")


def validate(source):
    manifest = json.loads((source / MANIFEST).read_text(encoding="utf-8"))
    if manifest["version"] != 1 or manifest["files"] != {name: describe(source / name) for name in (DATABASE, MEDIA)}:
        raise ValueError("Snapshot files do not match backup.json.")
    with tarfile.open(source / MEDIA, "r:") as archive:
        for entry in archive:
            path = PurePosixPath(entry.name)
            if path.is_absolute() or ".." in path.parts or "\\" in entry.name or not (entry.isfile() or entry.isdir()):
                raise ValueError("The media backup contains an unsafe archive entry.")
    return manifest["alembic_revision"]


def restore(compose, source):
    revision = validate(source)
    require_quiescent(compose)
    tables = capture(compose, "exec", "-T", "db", "psql", "-U", "studio", "-d", "studio",
                     "-Atc", "SELECT count(*) FROM pg_tables WHERE schemaname = 'public'")
    if tables != "0":
        raise ValueError("Restore requires a fresh Compose project with an empty PostgreSQL database.")
    contents = capture(compose, "run", "--rm", "--no-deps", "-T", "--entrypoint", "ls", "api", "-A", "/var/lib/studio")
    if contents:
        raise ValueError("Restore requires an empty media volume.")
    with (source / MEDIA).open("rb") as media:
        run(compose, "run", "--rm", "--no-deps", "-T", "--entrypoint", "tar", "api",
            "--no-same-owner", "--no-same-permissions", "-C", "/var/lib/studio", "-xf", "-", stdin=media)
    with (source / DATABASE).open("rb") as dump:
        run(compose, "exec", "-T", "db", "pg_restore", "-U", "studio", "--dbname=studio",
            "--single-transaction", "--no-owner", "--no-acl", stdin=dump)
    restored = capture(compose, "exec", "-T", "db", "psql", "-U", "studio", "-d", "studio",
                       "-Atc", "SELECT version_num FROM alembic_version")
    if restored != revision:
        raise ValueError("The restored schema revision differs from the snapshot.")
    print(f"Restored revision {restored}. AVS application services remain stopped.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    parser.add_argument("--env-file", required=True, type=Path)
    parser.add_argument("action", choices=("backup", "restore", "verify"))
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    compose = ["docker", "compose", "--env-file", str(args.env_file), "-p", args.project]
    try:
        if args.action == "backup":
            backup(compose, args.directory)
        elif args.action == "restore":
            restore(compose, args.directory)
        else:
            print(f"Backup checksums and file paths verified for revision {validate(args.directory)}.")
    except (OSError, ValueError, KeyError, tarfile.TarError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
