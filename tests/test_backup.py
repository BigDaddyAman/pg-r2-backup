import gzip
import hashlib
import os
import runpy
import subprocess
import unittest
from contextlib import chdir
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


TEST_ENV = {
    "DATABASE_URL": "postgresql://tester:dummy@db.invalid/example",
    "R2_ACCESS_KEY": "test-key",
    "R2_SECRET_KEY": "test-secret",
    "R2_BUCKET_NAME": "test-bucket",
    "R2_ENDPOINT": "https://storage.invalid",
}

with patch.dict(os.environ, TEST_ENV, clear=True), patch("dotenv.load_dotenv"):
    import main
    from backup import archive, database, storage


class ConfigTests(unittest.TestCase):
    def test_invalid_settings_are_rejected(self):
        for name, value in [
            ("MAX_BACKUPS", "0"),
            ("MAX_FAILED_BACKUPS", "-1"),
            ("PG_DUMP_TIMEOUT_SECONDS", "invalid"),
            ("FILENAME_PREFIX", "../backup"),
            ("BACKUP_PREFIX", "missing-slash"),
            ("BACKUP_TIME", "24:00"),
            ("DUMP_FORMAT", "zip"),
            ("USE_PUBLIC_URL", "true"),
        ]:
            with self.subTest(name=name), patch.dict(
                os.environ, {**TEST_ENV, name: value}, clear=True
            ), patch("dotenv.load_dotenv"):
                field = "DATABASE_PUBLIC_URL" if name == "USE_PUBLIC_URL" else name
                with self.assertRaisesRegex(ValueError, field):
                    runpy.run_module("config")


class BackupTests(unittest.TestCase):
    def test_valid_backup_names(self):
        for fmt in ("dump", "sql", "tar"):
            for archive in ("gz", "7z"):
                key = f"postgres-backups/backup_20240229_235959_123456.{fmt}.{archive}"
                with self.subTest(key=key):
                    self.assertTrue(storage.is_valid_backup(key))

    def test_unrelated_objects_are_excluded(self):
        for key in [
            "other/backup_20240101_000000_000000.sql.gz",
            "postgres-backups/nested/backup_20240101_000000_000000.sql.gz",
            "postgres-backups/backup_20240230_000000_000000.sql.gz",
            "postgres-backups/backup_20240101_000000_000000.sql.gz.failed",
        ]:
            with self.subTest(key=key):
                self.assertFalse(storage.is_valid_backup(key))

    @patch("backup.database.PG_DUMP_TIMEOUT_SECONDS", 5)
    @patch("backup.database.subprocess.run", side_effect=subprocess.TimeoutExpired("pg_dump", 5))
    def test_dump_timeout_removes_service_file(self, run):
        with patch.dict(os.environ, TEST_ENV, clear=True):
            with self.assertRaisesRegex(RuntimeError, "timed out after 5 seconds"):
                database.dump_database(database.DATABASE_URL, "c", "test.dump")
        env = run.call_args.kwargs["env"]
        self.assertEqual(run.call_args.kwargs["timeout"], 5)
        self.assertNotIn("DATABASE_URL", env)
        self.assertNotIn("R2_SECRET_KEY", env)
        self.assertFalse(Path(env["PGSERVICEFILE"]).exists())

    @patch("main.MAX_FAILED_BACKUPS", 2)
    @patch("main.log")
    def test_failed_upload_limit_preserves_unrelated_files(self, log):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            old = root / "backup_20240101_000000_000000.dump.gz.failed"
            recent = root / "backup_20240102_000000_000000.dump.gz.failed"
            current = root / "backup_20240103_000000_000000.dump.gz"
            unrelated = root / "other.failed"
            for path in (old, recent, current, unrelated):
                path.touch()
            main.retain_failed_upload(current)
            self.assertEqual(set(root.iterdir()), {
                recent, unrelated, root / (current.name + ".failed")
            })


class UploadTests(unittest.TestCase):
    old = "postgres-backups/backup_20240101_000000_000000.dump.gz"
    unmanaged = "postgres-backups/backup_20240102_000000_000000.dump.gz"

    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.enterContext(chdir(directory))
        self.enterContext(patch("backup.storage.MAX_BACKUPS", 1))
        self.enterContext(patch("main.log"))
        self.enterContext(patch("main.shutil.which", return_value="pg_dump"))
        self.enterContext(patch("backup.database.dump_database", side_effect=self.write_dump))
        self.restore = self.enterContext(patch("backup.database.subprocess.run"))
        self.restore.return_value.returncode = 0
        self.client = self.enterContext(patch("backup.storage.boto3.client")).return_value
        self.client.upload_file.side_effect = self.upload
        self.client.head_object.side_effect = self.head
        self.pages = self.client.get_paginator.return_value.paginate
        self.pages.side_effect = self.list_objects

    def write_dump(self, url, fmt, filename):
        Path(filename).write_bytes(b"test dump")

    def upload(self, filename, bucket, key, **kwargs):
        self.new = key
        self.archive = Path(filename)
        self.metadata = kwargs["ExtraArgs"]["Metadata"]
        self.size = self.archive.stat().st_size

    def head(self, Bucket, Key):
        if Key == self.new:
            return {"ContentLength": self.size, "Metadata": self.metadata}
        if Key != self.unmanaged:
            return {"Metadata": {"managed-by": "postgres-backup-app"}}
        return {}

    def list_objects(self, **kwargs):
        return [
            {"Contents": [{"Key": self.old, "LastModified": 1},
                          {"Key": self.unmanaged, "LastModified": 2}]},
            {"Contents": [{"Key": self.new, "LastModified": 3}]},
        ]

    def test_only_old_managed_backup_is_deleted(self):
        self.assertTrue(main.run_backup())
        self.assertEqual(self.archive.parent, Path("backups"))
        self.assertEqual(self.new, "postgres-backups/" + self.archive.name)
        self.client.delete_object.assert_called_once_with(Bucket="test-bucket", Key=self.old)
        self.assertFalse(self.archive.exists())
        self.assertFalse(self.archive.with_suffix("").exists())

    def test_invalid_catalog_stops_upload_and_retention(self):
        self.restore.return_value.returncode = 1
        for fmt, flag in (("dump", "c"), ("custom", "c"), ("tar", "t")):
            with self.subTest(fmt=fmt), patch("main.DUMP_FORMAT", fmt):
                self.assertFalse(main.run_backup())
                args = self.restore.call_args.args[0]
                self.assertEqual(args[:-1], ["pg_restore", "--list", "-F", flag, "--"])
                self.assertFalse(Path(args[-1]).exists())
                self.client.upload_file.assert_not_called()
                self.client.get_paginator.assert_not_called()

    @patch("main.DUMP_FORMAT", "sql")
    def test_sql_skips_pg_restore_but_rejects_empty_dump(self):
        self.assertTrue(main.run_backup())
        with patch("backup.database.dump_database", side_effect=lambda url, fmt, path: Path(path).touch()):
            self.assertFalse(main.run_backup())
        self.restore.assert_not_called()
        self.client.upload_file.assert_called_once()

    @patch("main.VALIDATE_LOCAL_BACKUP", False)
    def test_validation_opt_out(self):
        with patch("backup.archive.validate_archive") as validate:
            self.assertTrue(main.run_backup())
            validate.assert_not_called()
        self.restore.assert_not_called()

    @patch("main.KEEP_LOCAL_BACKUP", True)
    def test_truncated_gzip_is_removed_before_upload(self):
        def truncate(src):
            Path(src + ".gz").write_bytes(gzip.compress(Path(src).read_bytes())[:-4])

        with patch("backup.archive.gzip_compress", side_effect=truncate) as compress:
            self.assertFalse(main.run_backup())
            compress.assert_called_once()
        self.client.upload_file.assert_not_called()
        self.client.get_paginator.assert_not_called()
        self.assertEqual(list(main.BACKUP_DIR.glob("backup_*")), [])

    @patch("backup.archive.BACKUP_PASSWORD", "test-password")
    @patch("main.KEEP_LOCAL_BACKUP", True)
    def test_encrypted_archive_passes_then_rejects_damage(self):
        self.assertTrue(main.run_backup())
        self.assertEqual(self.archive.suffix, ".7z")
        with archive.py7zr.SevenZipFile(self.archive, "r", password="test-password") as reader:
            self.assertEqual(reader.getnames(), [self.archive.stem])
        data = bytearray(self.archive.read_bytes())
        data[32] ^= 1
        self.archive.write_bytes(data)
        with self.assertRaisesRegex(ValueError, "7z integrity check failed"):
            archive.validate_archive(self.archive, len(b"test dump"))

    def test_missing_new_backup_aborts_cleanup(self):
        self.pages.side_effect = None
        self.pages.return_value = [{"Contents": [
            {"Key": self.old, "LastModified": 1},
            {"Key": "postgres-backups/backup_20240103_000000_000000.dump.gz", "LastModified": 2},
        ]}]
        self.assertFalse(main.run_backup())
        self.pages.assert_called_once()
        self.client.delete_object.assert_not_called()

    def test_checksum_mismatch_preserves_recoverable_archive(self):
        self.client.head_object.side_effect = lambda **kwargs: {
            "ContentLength": self.size,
            "Metadata": {**self.metadata, "sha256": "wrong"},
        }
        self.assertFalse(main.run_backup())
        self.client.get_paginator.assert_not_called()
        failed = Path("backups") / (self.archive.name + ".failed")
        data = failed.read_bytes()
        self.assertEqual(gzip.decompress(data), b"test dump")
        self.assertEqual(self.metadata["sha256"], hashlib.sha256(data).hexdigest())

    def test_upload_error_keeps_local_copy_without_deleting_remote_objects(self):
        legacy = Path("backup_20230101_000000_000000.dump.gz.failed")
        legacy.touch()
        self.client.upload_file.side_effect = OSError("offline")
        self.assertFalse(main.run_backup())
        self.client.upload_file.assert_called_once()
        self.client.delete_object.assert_not_called()
        failed, = main.BACKUP_DIR.glob("*.failed")
        self.assertEqual(list(Path.cwd().glob("*.failed")), [legacy.resolve()])
        self.assertEqual(gzip.decompress(failed.read_bytes()), b"test dump")
