import re
from datetime import datetime

import boto3
from boto3.s3.transfer import TransferConfig
from boto3.session import Config

from config import (
    BACKUP_PREFIX,
    FILENAME_PREFIX,
    MAX_BACKUPS,
    R2_ACCESS_KEY,
    R2_BUCKET_NAME,
    R2_ENDPOINT,
    R2_SECRET_KEY,
    S3_REGION,
)


def create_client():
    return boto3.client(
        "s3",
        endpoint_url=R2_ENDPOINT,
        aws_access_key_id=R2_ACCESS_KEY,
        aws_secret_access_key=R2_SECRET_KEY,
        region_name=S3_REGION,
        config=Config(
            s3={"addressing_style": "path"},
            retries={"max_attempts": 5, "mode": "standard"},
            connect_timeout=30,
            read_timeout=300
        )
    )


def upload_backup(client, compressed_file, key, size, local_sha256, log):
    transfer_config = TransferConfig(
        multipart_threshold=8 * 1024 * 1024,
        multipart_chunksize=8 * 1024 * 1024,
        max_concurrency=4,
        use_threads=True
    )

    log("[INFO] Uploading backup to R2...")

    client.upload_file(
        compressed_file,
        R2_BUCKET_NAME,
        key,
        ExtraArgs={"Metadata": {
            "managed-by": "postgres-backup-app",
            "sha256": local_sha256
        }},
        Config=transfer_config
    )

    remote = client.head_object(Bucket=R2_BUCKET_NAME, Key=key)

    if remote["ContentLength"] != size:
        raise ValueError("Uploaded file size mismatch.")

    if remote.get("Metadata", {}).get("managed-by") != "postgres-backup-app":
        raise ValueError("Backup ownership metadata verification failed.")

    remote_sha256 = remote.get("Metadata", {}).get("sha256")

    if remote_sha256 != local_sha256:
        raise ValueError("Uploaded checksum metadata mismatch.")


def apply_retention(client, new_key, log):
    log("[INFO] Starting safe backup retention...")

    paginator = client.get_paginator("list_objects_v2")
    backups = []

    for page in paginator.paginate(Bucket=R2_BUCKET_NAME, Prefix=BACKUP_PREFIX):
        for obj in page.get("Contents", []):
            key = obj["Key"]

            if not is_valid_backup(key):
                continue

            try:
                head = client.head_object(Bucket=R2_BUCKET_NAME, Key=key)
            except Exception as e:
                log(f"[WARNING] Cannot verify {key}: {e}. Skipping.")
                continue

            if head.get("Metadata", {}).get("managed-by") != "postgres-backup-app":
                log(f"[INFO] Skipping unmanaged object: {key}")
                continue

            backups.append(obj)

    backups.sort(
        key=lambda x: (x["LastModified"], x["Key"]),
        reverse=True
    )
    log(f"[INFO] Found {len(backups)} verified backups.")

    verified_keys = {obj["Key"] for obj in backups}

    if len(verified_keys) != len(backups):
        raise RuntimeError("Duplicate backup keys in retention list. Aborting cleanup.")

    if new_key not in verified_keys:
        raise RuntimeError("New backup missing from verified retention list. Aborting cleanup.")

    if any(obj["Key"] == new_key for obj in backups[MAX_BACKUPS:]):
        raise RuntimeError("New backup would be deleted. Aborting cleanup.")

    retention_errors = 0
    deleted_count = 0

    for obj in backups[MAX_BACKUPS:]:
        key = obj["Key"]

        try:
            if not is_valid_backup(key):
                raise ValueError("Invalid backup filename.")

            head = client.head_object(Bucket=R2_BUCKET_NAME, Key=key)

            if head.get("Metadata", {}).get("managed-by") != "postgres-backup-app":
                raise ValueError("Unmanaged object; refusing deletion.")

            client.delete_object(Bucket=R2_BUCKET_NAME, Key=key)
            deleted_count += 1
            log(f"[INFO] Deleted old backup: {key}")

        except Exception as e:
            retention_errors += 1
            log(f"[ERROR] Could not delete {key}: {e}")

    if retention_errors:
        log(f"[WARNING] Retention completed with {retention_errors} error(s).")
    else:
        log(f"[SUCCESS] Retention completed. Deleted {deleted_count} old backup(s).")


def is_valid_backup(key):
    if not key.startswith(BACKUP_PREFIX):
        return False

    filename = key[len(BACKUP_PREFIX):]

    if not filename or "/" in filename:
        return False

    pattern = (
        rf"{re.escape(FILENAME_PREFIX)}_"
        r"(\d{8})_(\d{6})_(\d{6})"
        r"\.(?:dump|sql|tar)"
        r"(?:\.gz|\.7z)"
    )

    match = re.fullmatch(pattern, filename)

    if not match:
        return False

    try:
        datetime.strptime(
            f"{match.group(1)}_{match.group(2)}_{match.group(3)}",
            "%Y%m%d_%H%M%S_%f"
        )
        return True

    except ValueError:
        return False
