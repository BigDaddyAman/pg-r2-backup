import gzip
import os
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


@unittest.skipUnless(
    os.getenv("GITHUB_ACTIONS") == "true"
    and os.getenv("RUNNER_ENVIRONMENT") == "github-hosted"
    and os.getenv("RUN_DUMMY_POSTGRES_TEST") == "true",
    "Only runs in the GitHub-hosted PostgreSQL workflow",
)
class PostgresRoundTrip(unittest.TestCase):
    def test_restore_synthetic_records(self):
        import psycopg2
        import py7zr
        import subprocess

        source = "postgresql://dummy_user:dummy_password@postgres:5432/dummy_source"
        env = {
            "PATH": os.environ["PATH"],
            "PYTHON_DOTENV_DISABLED": "1",
            "DATABASE_URL": source,
            "PGPASSWORD": "dummy_password",
            "PGCONNECT_TIMEOUT": "5",
            "R2_ACCESS_KEY": "unused",
            "R2_SECRET_KEY": "unused",
            "R2_BUCKET_NAME": "unused",
            "R2_ENDPOINT": "https://unused.invalid",
        }
        with patch.dict(os.environ, env, clear=True), patch("dotenv.load_dotenv"):
            from backup import archive, database

            rows = [(1, "dummy one"), (2, "dummy 'two'"), (3, None)]
            with closing(psycopg2.connect(source)) as conn:
                conn.autocommit = True
                with conn.cursor() as cursor:
                    cursor.execute("CREATE TABLE samples (id integer PRIMARY KEY, label text)")
                    cursor.executemany("INSERT INTO samples VALUES (%s, %s)", rows)

            for fmt in ("dump", "tar", "sql"):
                for suffix, password in (("gz", None), ("7z", "dummy-archive-password")):
                    with self.subTest(fmt=fmt, suffix=suffix), TemporaryDirectory() as tmp:
                        dump = Path(tmp) / f"sample.{fmt}"
                        packed = Path(f"{dump}.{suffix}")
                        flag, _ = database.FORMATS[fmt]
                        database.dump_database(source, flag, str(dump))
                        size = database.validate_dump(dump, flag)
                        with patch.object(archive, "BACKUP_PASSWORD", password):
                            archive.create_archive(str(dump), str(packed), print)
                            archive.validate_archive(packed, size)

                        dump.unlink()
                        if password:
                            with py7zr.SevenZipFile(packed, "r", password=password) as reader:
                                reader.extractall(path=tmp)
                        else:
                            dump.write_bytes(gzip.decompress(packed.read_bytes()))

                        target = f"dummy_restore_{fmt}_{suffix}"
                        connection = ["-h", "postgres", "-p", "5432", "-U", "dummy_user", "-w"]
                        subprocess.run(["createdb", *connection, target], check=True)
                        if fmt == "sql":
                            command = ["psql", "-X", "-v", "ON_ERROR_STOP=1", "-f", str(dump)]
                        else:
                            command = ["pg_restore", "--exit-on-error", str(dump)]
                        subprocess.run(
                            [command[0], *connection, "-d", target, *command[1:]], check=True
                        )
                        with closing(psycopg2.connect(
                            host="postgres", port=5432, user="dummy_user", dbname=target
                        )) as restored:
                            with restored.cursor() as cursor:
                                cursor.execute("SELECT id, label FROM samples ORDER BY id")
                                self.assertEqual(cursor.fetchall(), rows)
