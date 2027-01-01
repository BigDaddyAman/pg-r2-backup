import os
import re
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import schedule
from filelock import FileLock, Timeout

from backup import archive, database, storage
from config import (
    BACKUP_PREFIX,
    BACKUP_TIME,
    DATABASE_PUBLIC_URL,
    DATABASE_URL,
    DUMP_FORMAT,
    FILENAME_PREFIX,
    KEEP_LOCAL_BACKUP,
    MAX_FAILED_BACKUPS,
    RUN_MODE,
    TIMEZONE,
    USE_PUBLIC_URL,
    VALIDATE_LOCAL_BACKUP,
)

BACKUP_DIR = Path("backups")


def log(msg):
    for url in (DATABASE_URL, DATABASE_PUBLIC_URL):
        if url:
            msg = msg.replace(url, "[redacted]")
    msg = re.sub(r"postgres(?:ql)?://\S+", "[redacted]", msg, flags=re.IGNORECASE)
    print(msg, flush=True)


def acquire_backup_lock():
    lock = FileLock(".backup.lock", timeout=0)

    try:
        lock.acquire()
        log("[INFO] Backup lock acquired.")
        return lock

    except Timeout:
        log("[WARNING] Another backup is already running.")
        return None


def retain_failed_upload(archive):
    if MAX_FAILED_BACKUPS == 0:
        log(f"[WARNING] Keeping local backup after upload failure: {archive}")
        return

    current = archive.with_name(archive.name + ".failed")
    if current.exists() or current.is_symlink():
        raise FileExistsError(f"Failed backup already exists: {current}")
    archive.rename(current)
    log(f"[WARNING] Keeping failed upload locally: {current}")

    previous = sorted(
        path for path in current.parent.glob("*.failed")
        if path != current and not path.is_symlink() and path.is_file()
        and storage.is_valid_backup(BACKUP_PREFIX + path.name.removesuffix(".failed"))
    )
    for path in previous[:max(0, len(previous) + 1 - MAX_FAILED_BACKUPS)]:
        path.unlink()
        log(f"[INFO] Removed older failed upload: {path}")


def run_backup():
    lock_file = acquire_backup_lock()

    if lock_file is None:
        return False

    compressed_file = None
    archive_complete = False
    upload_success = False

    try:
        if storage.MAX_BACKUPS < 1:
            raise ValueError("MAX_BACKUPS must be at least 1")

        if shutil.which("pg_dump") is None:
            raise RuntimeError("pg_dump not found. Install postgresql-client.")

        database_url = database.get_database_url()
        log(f"[INFO] Using {'public' if USE_PUBLIC_URL else 'private'} database URL")

        pg_format, ext = database.FORMATS[DUMP_FORMAT]
        BACKUP_DIR.mkdir(mode=0o700, exist_ok=True)
        if BACKUP_DIR.is_symlink():
            raise ValueError("Refusing to store backups in a symbolic link.")
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
        backup_file = str(BACKUP_DIR / f"{FILENAME_PREFIX}_{timestamp}.{ext}")
        archive_name = backup_file + (".7z" if archive.BACKUP_PASSWORD else ".gz")
        if os.path.lexists(backup_file) or os.path.lexists(archive_name):
            raise FileExistsError("Backup path already exists. Refusing to overwrite it.")
        key = BACKUP_PREFIX + Path(archive_name).name

        try:
            log(f"[INFO] Creating backup {backup_file}")

            database.dump_database(database_url, pg_format, backup_file)
            if VALIDATE_LOCAL_BACKUP:
                log("[INFO] Checking local PostgreSQL dump...")
                dump_size = database.validate_dump(backup_file, pg_format)

            compressed_file = archive_name
            archive.create_archive(backup_file, compressed_file, log)
            if VALIDATE_LOCAL_BACKUP:
                log("[INFO] Checking compressed archive integrity...")
                archive.validate_archive(compressed_file, dump_size)
                log("[SUCCESS] Local backup validation passed.")
            archive_complete = True
        finally:
            if os.path.exists(backup_file):
                os.remove(backup_file)

        size = os.path.getsize(compressed_file)
        log(f"[INFO] Final backup size: {size / 1024 / 1024:.2f} MB")

        local_sha256 = archive.sha256_of(compressed_file)
        log(f"[INFO] SHA-256: {local_sha256}")

        client = storage.create_client()
        storage.upload_backup(client, compressed_file, key, size, local_sha256, log)
        upload_success = True
        log(f"[SUCCESS] Backup uploaded: {key} | size={size} bytes | sha256={local_sha256}")

        storage.apply_retention(client, key, log)
        return True

    except Exception as e:
        log(f"[ERROR] Backup process failed: {e}")
        return False

    finally:
        try:
            if compressed_file and os.path.exists(compressed_file):
                if not archive_complete:
                    os.remove(compressed_file)
                    log("[INFO] Removed incomplete archive")
                elif KEEP_LOCAL_BACKUP:
                    log("[INFO] Keeping local backup (KEEP_LOCAL_BACKUP=true)")
                elif not upload_success:
                    retain_failed_upload(Path(compressed_file))
                else:
                    os.remove(compressed_file)
                    log("[INFO] Local backup deleted")
        except OSError as e:
            log(f"[WARNING] Local cleanup failed: {e}")
        finally:
            lock_file.release()
            log("[INFO] Backup lock released.")


def scheduled_backup():
    try:
        success = run_backup()

        if not success:
            log("[ERROR] Scheduled backup failed.")

    except Exception as e:
        log(f"[ERROR] Scheduled backup exception: {e}")


def run_daemon():
    log(
        f"[INFO] Daemon mode: scheduled daily "
        f"at {BACKUP_TIME} ({TIMEZONE})"
    )

    schedule.every().day.at(
        BACKUP_TIME,
        TIMEZONE
    ).do(scheduled_backup)

    while True:
        try:
            schedule.run_pending()
            time.sleep(30)

        except KeyboardInterrupt:
            log("[INFO] Backup service stopped by user")
            break

        except Exception as e:
            log(f"[ERROR] Scheduler error: {e}")
            time.sleep(30)


def main():
    log(f"[INFO] Starting backup service in '{RUN_MODE}' mode")

    if RUN_MODE in ("railway", "cli"):
        success = run_backup()
        sys.exit(0 if success else 1)

    elif RUN_MODE == "daemon":
        run_daemon()


if __name__ == "__main__":
    main()
