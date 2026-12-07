import sqlite3
import tempfile
import unittest
from pathlib import Path

from src.sqlitebackup import main


def make_database(path: Path) -> None:
    connection = sqlite3.connect(path)
    try:
        connection.execute("CREATE TABLE records (id INTEGER PRIMARY KEY)")
        connection.commit()
    finally:
        connection.close()


class CliErrorTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.out = self.root / "backups"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_absent_source_exits_two(self) -> None:
        code = main([str(self.root / "gone.db"), "--out", str(self.out)])
        self.assertEqual(code, 2)

    def test_negative_keep_exits_two(self) -> None:
        db = self.root / "app.db"
        make_database(db)
        code = main([str(db), "--out", str(self.out), "--keep", "-1"])
        self.assertEqual(code, 2)

    def test_quiet_run_still_writes_manifest(self) -> None:
        db = self.root / "app.db"
        make_database(db)
        code = main([str(db), "--out", str(self.out), "--quiet"])
        self.assertEqual(code, 0)
        self.assertTrue((self.out / "manifest.json").is_file())


if __name__ == "__main__":
    unittest.main()
