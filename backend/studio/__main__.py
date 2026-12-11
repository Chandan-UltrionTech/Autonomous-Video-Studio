import argparse
import sys
import warnings
from getpass import GetPassWarning, getpass

from sqlalchemy.exc import SQLAlchemyError

from .config import Config
from .db import bootstrap


def main() -> None:
    parser = argparse.ArgumentParser(description="Autonomous Video Studio operator commands")
    commands = parser.add_subparsers(dest="command", required=True)
    setup = commands.add_parser("bootstrap", help="Create a workspace and its initial administrator")
    setup.add_argument("--name", required=True, help="Workspace name")
    setup.add_argument("--email", required=True, help="Administrator email")
    args = parser.parse_args()
    name = args.name.strip()
    email = args.email.strip()
    if not 1 <= len(name) <= 160 or not 3 <= len(email) <= 254 or "@" not in email:
        parser.error("Supply a valid workspace name and administrator email.")
    if not sys.stdin.isatty():
        parser.error("Run bootstrap in an interactive terminal so the password can be entered privately.")

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            password = getpass("Administrator password: ")
            if password != getpass("Repeat password: "):
                parser.error("Passwords must match.")
        slug = bootstrap(Config(), name, email, password)
    except ValueError as error:
        parser.exit(2, f"{error}\n")
    except SQLAlchemyError:
        parser.exit(1, "Database operation failed. Verify your database connection and run Alembic migrations.\n")
    except GetPassWarning:
        parser.exit(1, "Use a terminal that supports disabling password echo.\n")
    except (EOFError, KeyboardInterrupt):
        parser.exit(130, "\nBootstrap canceled.\n")
    print(f"Created workspace {slug}. Use this workspace ID at sign-in.")


if __name__ == "__main__":
    main()
