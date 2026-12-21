import argparse
import json
import sys
import warnings
from getpass import GetPassWarning, getpass

from sqlalchemy.exc import SQLAlchemyError

from .config import Config
from .db import bootstrap, rotate_admin_password

METADATA_PROVIDERS = ("openai", "anthropic", "gemini", "openai_agents", "claude_managed", "self_managed_openai")


def local_status():
    """Inspect this process without opening a database, probing providers or starting containers."""
    import shutil

    from .media.audio import speech_engine
    from .media.sandbox_runner import PLAYWRIGHT_ENTRY, RUNNER_SCRIPT
    from .runtime_adapters import ADAPTERS
    from .spending import no_spend

    return {
        "scope": "current_process", "no_spend": no_spend(),
        "system_speech_engine": speech_engine(), "ffmpeg": bool(shutil.which("ffmpeg")),
        "ffprobe": bool(shutil.which("ffprobe")), "node": bool(shutil.which("node")),
        "browser_runner_files": PLAYWRIGHT_ENTRY.is_file() and RUNNER_SCRIPT.is_file(),
        "webgl_bundle_probe": ADAPTERS["webgl_three_gsap"].probe().available,
    }


def verify_provider_metadata(args) -> int:
    managed = args.provider in {"openai_agents", "claude_managed", "self_managed_openai"}
    stage = "production" if managed else "research"
    report = {
        "provider": args.provider,
        "model": args.model,
        "capability": f"{stage}_metadata_read",
        "required_credentials": "An authorized provider connection in the named workspace.",
        "maximum_generation_spend_usd": 0,
        "public_action": False,
        "output": "JSON on stdout",
        "success_criteria": "Read the selected model using adapter metadata endpoints.",
        "status": "planned",
    }
    if managed:
        report["success_criteria"] += " Confirm managed session-list access and required resources."
    if args.execute:
        from sqlalchemy import select

        from .connections import resolve
        from .contracts import Error
        from .db import Workspace, db
        from .providers import ProviderError, get_coding_driver, probe_research_model
        from .spending import require_remote

        conf = Config()
        try:
            require_remote()
            with db(conf) as session:
                workspace_id = session.scalar(select(Workspace.id).where(Workspace.slug == args.workspace))
                if not workspace_id:
                    raise Error("WORKSPACE_NOT_FOUND", "Use an existing workspace.")
                _, _, credentials = resolve(session, conf, workspace_id, {"provider": args.provider}, stage)
            if managed:
                get_coding_driver(args.provider).probe(credentials | {"model": args.model})
            else:
                probe_research_model(args.provider, credentials, args.model)
            report["status"] = "metadata_verified"
        except (Error, ProviderError) as error:
            report.update(status="failed", code=error.code)
        except SQLAlchemyError:
            report.update(status="failed", code="DATABASE_NOT_READY")
    print(json.dumps(report, indent=2))
    return 2 if report["status"] == "failed" else 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Autonomous Video Studio operator commands")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("local-status", help="Check local tools and spending policy without contacting providers")
    setup = commands.add_parser("bootstrap", help="Create a workspace and its initial administrator")
    setup.add_argument("--name", required=True, help="Workspace name")
    setup.add_argument("--email", required=True, help="Administrator email")
    rotation = commands.add_parser("rotate-admin-password", help="Reset one administrator password and revoke sessions")
    rotation.add_argument("--workspace", required=True, help="Existing workspace slug")
    rotation.add_argument("--email", required=True, help="Administrator email")
    metadata = commands.add_parser("verify-provider-metadata", help="Plan or run a zero-generation metadata probe")
    metadata.add_argument("--workspace", required=True)
    metadata.add_argument("--provider", choices=METADATA_PROVIDERS, required=True)
    metadata.add_argument("--model", required=True)
    metadata.add_argument(
        "--execute", action="store_true", help="Use the named workspace's credentials for read-only calls."
    )
    demo = commands.add_parser("seed-ceo-demo", help="Seed a repeatable playable CEO showcase project")
    demo.add_argument("--workspace", default="studio", help="Existing workspace slug")
    gc_cmd = commands.add_parser("gc-artifacts", help="Scan or quarantine/delete verified orphan storage artifacts")
    gc_cmd.add_argument("--execute", action="store_true", help="Move orphans to quarantine / delete expired quarantine.")
    gc_cmd.add_argument("--grace-seconds", type=int, default=3600)
    gc_cmd.add_argument("--quarantine-seconds", type=int, default=86400)
    args = parser.parse_args()
    if args.command == "local-status":
        print(json.dumps(local_status(), indent=2))
        return
    if args.command == "verify-provider-metadata":
        raise SystemExit(verify_provider_metadata(args))
    if args.command == "seed-ceo-demo":
        from .demo_seed import seed_ceo_demo

        print(json.dumps(seed_ceo_demo(Config(), args.workspace.strip()), indent=2))
        raise SystemExit(0)
    if args.command == "gc-artifacts":
        from .artifact_gc import run_artifact_gc

        report = run_artifact_gc(
            Config(),
            dry_run=not args.execute,
            grace_seconds=args.grace_seconds,
            quarantine_seconds=args.quarantine_seconds,
        )
        print(json.dumps(report, indent=2))
        raise SystemExit(0)
    email = args.email.strip()
    if not 3 <= len(email) <= 254 or "@" not in email:
        parser.error("Supply a valid administrator email.")
    if args.command == "bootstrap" and not 1 <= len(args.name.strip()) <= 160:
        parser.error("Supply a valid workspace name.")
    if args.command == "rotate-admin-password" and not 1 <= len(args.workspace.strip()) <= 72:
        parser.error("Supply a valid workspace slug.")
    if not sys.stdin.isatty():
        parser.error("Use an interactive terminal so the password can be entered privately.")

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            password = getpass("New administrator password: ")
            if password != getpass("Repeat password: "):
                parser.error("Passwords must match.")
        if args.command == "bootstrap":
            slug = bootstrap(Config(), args.name.strip(), email, password)
            print(f"Created workspace {slug}. Use this workspace ID at sign-in.")
        else:
            revoked = rotate_admin_password(Config(), args.workspace.strip(), email, password)
            print(f"Password rotated. Revoked sessions: {revoked}.")
    except ValueError as error:
        parser.exit(2, f"{error}\n")
    except SQLAlchemyError:
        parser.exit(1, "Database operation failed. Verify your database connection and run Alembic migrations.\n")
    except GetPassWarning:
        parser.exit(1, "Use a terminal that supports disabling password echo.\n")
    except (EOFError, KeyboardInterrupt):
        parser.exit(130, "\nOperation canceled.\n")


if __name__ == "__main__":
    main()
