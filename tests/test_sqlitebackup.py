import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.sqlitebackup import (
    BackupError,
    build_manifest,
    create_backup,
    list_backups,
    main,
    prune_backups,
)


def make_database(path: Path, rows: int = 3) -> None:
    connection = sqlite3.connect(path)
    try:
        connection.execute(
            "CREATE TABLE records (id INTEGER PRIMARY KEY, name TEXT NOT NULL)"
        )
        connection.executemany(
            "INSERT INTO records (name) VALUES (?)",
            [(f"row-{index}",) for index in range(rows)],
        )
        connection.commit()
    finally:
        connection.close()


class BackupTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.db = self.root / "app.db"
        make_database(self.db)
        self.out = self.root / "backups"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_copy_reports_ok_integrity(self) -> None:
        record = create_backup(self.db, self.out)
        self.assertEqual(record.integrity, "ok")
        self.assertTrue(record.path.is_file())
        self.assertGreater(record.bytes, 0)
        self.assertGreater(record.pages, 0)

    def test_copy_keeps_rows(self) -> None:
        record = create_backup(self.db, self.out)
        connection = sqlite3.connect(record.path)
        try:
            total = connection.execute("SELECT COUNT(*) FROM records").fetchone()[0]
        finally:
            connection.close()
        self.assertEqual(total, 3)

    def test_prune_keeps_newest_copies(self) -> None:
        base = datetime(2024, 1, 1, tzinfo=timezone.utc)
        for index in range(4):
            create_backup(self.db, self.out, now=base + timedelta(minutes=index))
        removed = prune_backups(self.out, keep=2)
        self.assertEqual(len(removed), 2)
        self.assertEqual(len(list_backups(self.out)), 2)

    def test_manifest_counts_existing_copies(self) -> None:
        base = datetime(2024, 2, 1, tzinfo=timezone.utc)
        create_backup(self.db, self.out, now=base)
        create_backup(self.db, self.out, now=base + timedelta(minutes=5))
        manifest = build_manifest(self.out)
        self.assertEqual(manifest["count"], 2)
        self.assertEqual(manifest["prefix"], "backup")

    def test_missing_database_raises(self) -> None:
        with self.assertRaises(BackupError):
            create_backup(self.root / "absent.db", self.out)

    def test_cli_missing_database_exits_two(self) -> None:
        code = main([str(self.root / "absent.db"), "--out", str(self.out)])
        self.assertEqual(code, 2)

    def test_cli_zero_keep_exits_two(self) -> None:
        code = main([str(self.db), "--out", str(self.out), "--keep", "0"])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
