import gzip
import hashlib
import os
import shutil

import py7zr

from config import BACKUP_PASSWORD


def create_archive(backup_file, compressed_file, log):
    if BACKUP_PASSWORD:
        log("[INFO] Encrypting backup with 7z...")
        with py7zr.SevenZipFile(compressed_file, "w", password=BACKUP_PASSWORD) as archive:
            archive.write(backup_file, arcname=os.path.basename(backup_file))
        log("[SUCCESS] Backup encrypted successfully")
    else:
        log("[INFO] Compressing backup with gzip...")
        gzip_compress(backup_file)
        log("[SUCCESS] Backup compressed successfully")

    if not os.path.isfile(compressed_file) or os.path.getsize(compressed_file) == 0:
        raise ValueError("Compressed backup file is missing or empty.")


def validate_archive(path, dump_size):
    try:
        check_archive_contents(path, dump_size)
    except Exception as error:
        kind = "7z" if BACKUP_PASSWORD else "gzip"
        raise ValueError(f"Local {kind} integrity check failed ({type(error).__name__}).") from error



def check_archive_contents(path, dump_size):
    if BACKUP_PASSWORD:
        with py7zr.SevenZipFile(path, "r", password=BACKUP_PASSWORD) as archive:
            entries = archive.list()
            if (not archive.needs_password() or len(entries) != 1
                    or entries[0].uncompressed != dump_size or archive.testzip() is not None):
                raise ValueError("Encrypted 7z archive failed validation.")
    else:
        with gzip.open(path, "rb") as archive:
            while archive.read(1024 * 1024):
                pass
            if archive.tell() != dump_size:
                raise ValueError("Decompressed size differs from the PostgreSQL dump.")



def gzip_compress(src):
    dst = src + ".gz"
    with open(src, "rb") as f_in:
        with gzip.open(dst, "wb") as f_out:
            shutil.copyfileobj(f_in, f_out)
    return dst


def sha256_of(path, chunk_size=1024 * 1024):
    digest = hashlib.sha256()

    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(chunk_size), b""):
            digest.update(chunk)

    return digest.hexdigest()
