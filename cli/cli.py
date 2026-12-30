import argparse
import shutil
import os
import sys
import textwrap
import importlib.metadata
from importlib.resources import files
from pathlib import Path

from dotenv import load_dotenv, find_dotenv

load_dotenv(find_dotenv(usecwd=True), override=False)

def get_version():
    try:
        return importlib.metadata.version("pg-r2-backup")
    except importlib.metadata.PackageNotFoundError:
        return "dev"


def doctor():
    print("pg-r2-backup doctor\n")
    failed = not shutil.which("pg_dump")
    print("[FAIL] pg_dump not found in PATH" if failed else "[OK] pg_dump found")

    try:
        import config
        from backup import database
        database.database_settings(database.get_database_url())
    except ImportError as error:
        print(f"[FAIL] Cannot import {error.name}. Reinstall pg-r2-backup and its dependencies.")
        return 1
    except ValueError as error:
        print(f"[FAIL] {error}")
        return 1

    if config.VALIDATE_LOCAL_BACKUP and config.DUMP_FORMAT in ("dump", "custom", "tar"):
        if not shutil.which("pg_restore"):
            print("[FAIL] pg_restore is required in PATH for local archive validation.")
            failed = True
    database_var = "DATABASE_PUBLIC_URL" if config.USE_PUBLIC_URL else "DATABASE_URL"
    print(f"[OK] Configuration valid for {database_var} (local checks only)")
    print(f"Timezone: {config.TIMEZONE}")
    print("Compression: 7z (encrypted)" if config.BACKUP_PASSWORD else "Compression: gzip")
    print("Local backups: kept after upload" if config.KEEP_LOCAL_BACKUP
          else "Local backups: deleted after upload")
    print("\n" + ("Doctor check failed." if failed else "Doctor check complete."))
    return 1 if failed else 0


def config_show():
    print("pg-r2-backup config\n")

    config = {
        "RUN_MODE": os.environ.get("RUN_MODE", "daemon"),
        "USE_PUBLIC_URL": os.environ.get("USE_PUBLIC_URL", "false"),
        "DUMP_FORMAT": os.environ.get("DUMP_FORMAT", "dump"),
        "VALIDATE_LOCAL_BACKUP": os.environ.get("VALIDATE_LOCAL_BACKUP", "true"),
        "FILENAME_PREFIX": os.environ.get("FILENAME_PREFIX", "backup"),
        "BACKUP_PREFIX": os.environ.get("BACKUP_PREFIX", "postgres-backups/"),
        "MAX_BACKUPS": os.environ.get("MAX_BACKUPS", "7"),
        "MAX_FAILED_BACKUPS": os.environ.get("MAX_FAILED_BACKUPS", "3"),
        "PG_DUMP_TIMEOUT_SECONDS": os.environ.get("PG_DUMP_TIMEOUT_SECONDS", "0"),
        "KEEP_LOCAL_BACKUP": os.environ.get("KEEP_LOCAL_BACKUP", "false"),
        "BACKUP_TIME": (os.getenv("BACKUP_TIME") or "00:00").strip() or "00:00",
        "TIMEZONE": (os.getenv("TIMEZONE") or "UTC").strip() or "UTC",
        "R2_BUCKET_NAME": os.environ.get("R2_BUCKET_NAME", ""),
        "R2_ENDPOINT": os.environ.get("R2_ENDPOINT", ""),
        "R2_ACCESS_KEY": "********" if os.environ.get("R2_ACCESS_KEY") else "",
        "R2_SECRET_KEY": "********" if os.environ.get("R2_SECRET_KEY") else "",
        "BACKUP_PASSWORD": "********" if os.environ.get("BACKUP_PASSWORD") else "",
    }

    for key, value in config.items():
        print(f"{key:<18} : {value}")

def init_env():
    try:
        example = Path(".env.example")
        if not example.is_file():
            example = files("cli").joinpath("env.example")
        template = example.read_bytes()
        fd = os.open(".env", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as output:
            output.write(template)
    except FileExistsError:
        print("[ERROR] .env already exists")
        return 1
    except OSError as error:
        print(f"[ERROR] Cannot initialize .env: {error.strerror}")
        return 1

    print("[SUCCESS] .env created. Edit it before running backups.")
    return 0


def schedule_info():
    print(textwrap.dedent("""
    pg-r2-backup scheduling

    Internal daemon:
      RUN_MODE=daemon
      BACKUP_TIME=03:00
      TIMEZONE=Asia/Kuala_Lumpur

      TIMEZONE is optional (default: UTC).

    Linux / macOS (cron):
      0 0 * * * pg-r2-backup run

    Windows (Task Scheduler):
      Program : pg-r2-backup
      Args    : run
      Start in: folder containing .env (working directory)

    Railway / Docker:
      Use the platform scheduler when configured externally.

    Note:
      TIMEZONE only controls internal daemon scheduling.
      External schedulers use their own timezone settings.
    """).strip())

def main():
    parser = argparse.ArgumentParser(
        prog="pg-r2-backup",
        description="PostgreSQL backup tool for S3-compatible storage",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=textwrap.dedent("""
            Examples:
              pg-r2-backup doctor
              pg-r2-backup run
              pg-r2-backup config show
              pg-r2-backup init
              pg-r2-backup schedule
        """)
    )

    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {get_version()}"
    )

    subparsers = parser.add_subparsers(dest="command")

    subparsers.add_parser("run", help="Run backup immediately")
    subparsers.add_parser("doctor", help="Check environment & dependencies")
    subparsers.add_parser("schedule", help="Show scheduling examples")

    config_parser = subparsers.add_parser("config", help="Show configuration")
    config_sub = config_parser.add_subparsers(dest="subcommand")
    config_sub.add_parser("show", help="Show current configuration")

    subparsers.add_parser("init", help="Create .env from .env.example")

    args = parser.parse_args()

    if args.command == "run":
        from main import run_backup
        sys.exit(0 if run_backup() else 1)

    elif args.command == "doctor":
        sys.exit(doctor())

    elif args.command == "config" and args.subcommand == "show":
        config_show()

    elif args.command == "init":
        sys.exit(init_env())

    elif args.command == "schedule":
        schedule_info()

    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
