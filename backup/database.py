import os
import subprocess
import tempfile

from psycopg2.extensions import parse_dsn

from config import DATABASE_PUBLIC_URL, DATABASE_URL, PG_DUMP_TIMEOUT_SECONDS, USE_PUBLIC_URL


FORMATS = {
    "sql": ("p", "sql"),
    "plain": ("p", "sql"),
    "dump": ("c", "dump"),
    "custom": ("c", "dump"),
    "tar": ("t", "tar")
}


def get_database_url():
    database_url = (
        DATABASE_PUBLIC_URL
        if USE_PUBLIC_URL
        else DATABASE_URL
    )

    if not database_url:
        raise ValueError(
            f"[ERROR] {'DATABASE_PUBLIC_URL' if USE_PUBLIC_URL else 'DATABASE_URL'} is not configured."
        )

    if not database_url.startswith(("postgres://", "postgresql://")):
        raise ValueError("[ERROR] Invalid PostgreSQL connection URL.")

    return database_url


def database_settings(database_url):
    try:
        settings = parse_dsn(database_url)
    except Exception:
        raise ValueError("Invalid PostgreSQL connection URL.") from None

    for key, value in settings.items():
        if (key == "service" or "\n" in value or "\r" in value
                or value != value.rstrip() or len(f"{key}={value}".encode()) >= 1023):
            raise ValueError("Unsupported PostgreSQL service file setting.")
    return settings


def dump_database(database_url, pg_format, backup_file):
    settings = database_settings(database_url)
    service = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", delete=False)
    try:
        with service:
            service.write("[backup]\n")
            for key, value in settings.items():
                service.write(f"{key}={value}\n")

        env = os.environ.copy()
        for name in ("DATABASE_URL", "DATABASE_PUBLIC_URL", "PGPASSWORD",
                     "R2_ACCESS_KEY", "R2_SECRET_KEY", "BACKUP_PASSWORD"):
            env.pop(name, None)
        env.update(PGSERVICE="backup", PGSERVICEFILE=service.name)
        try:
            result = subprocess.run(
                ["pg_dump", "--no-password", "-F", pg_format, "--no-owner",
                 "--no-acl", "-f", backup_file],
                env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=PG_DUMP_TIMEOUT_SECONDS or None,
                check=False,
            )
        except subprocess.TimeoutExpired:
            raise RuntimeError(
                f"pg_dump timed out after {PG_DUMP_TIMEOUT_SECONDS} seconds. "
                "Check database connectivity and PG_DUMP_TIMEOUT_SECONDS."
            ) from None
        except (OSError, subprocess.SubprocessError, ValueError):
            raise RuntimeError("Could not execute pg_dump.") from None
        if result.returncode:
            raise RuntimeError(f"pg_dump failed with exit code {result.returncode}.")
    finally:
        os.unlink(service.name)


def validate_dump(path, pg_format):
    size = os.path.getsize(path)
    if not size:
        raise ValueError("PostgreSQL dump is empty.")
    if pg_format != "p":
        try:
            result = subprocess.run(
                ["pg_restore", "--list", "-F", pg_format, "--", path],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
            )
        except OSError as error:
            raise RuntimeError("Cannot run pg_restore. Check PostgreSQL client tools in PATH.") from error
        if result.returncode:
            raise ValueError("pg_restore could not read the archive catalog.")
    return size
