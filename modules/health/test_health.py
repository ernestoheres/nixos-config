import io
import sqlite3
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import ingest
import status


class HealthTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.src = self.root / "incoming/gadgetbridge/Gadgetbridge.db"
        self.raw = self.root / "raw/gadgetbridge"
        self.meta = self.root / "metadata"
        for directory in (self.src.parent, self.raw, self.meta, self.root / "processed"):
            directory.mkdir(parents=True)
        with closing(sqlite3.connect(self.src)) as db:
            db.executescript("""
                CREATE TABLE HUAWEI_ACTIVITY_SAMPLE(timestamp, steps, heart_rate);
                INSERT INTO HUAWEI_ACTIVITY_SAMPLE VALUES
                    (1700000000, 0, -1), (1700000000, -1, 80),
                    (1700000060000, 2, 0), (1700000120, -1, 255);
                CREATE TABLE HUAWEI_NEW_SAMPLE(timestamp, unknown);
                INSERT INTO HUAWEI_NEW_SAMPLE VALUES (123, 42);
            """)

    def run_ingest(self):
        ingest.ingest(self.root, delay=0)

    def test_duplicates_and_immutable_input(self):
        original = self.src.read_bytes(), ingest.signature(self.src)
        self.run_ingest()
        self.run_ingest()
        self.src.with_suffix("").write_bytes(original[0])
        self.run_ingest()
        self.assertEqual(original, (self.src.read_bytes(), ingest.signature(self.src)))
        file, = self.raw.glob("*.sqlite")
        self.assertEqual(file.read_bytes(), original[0])
        self.assertEqual(file.stat().st_mode & 0o777, 0o400)
        self.src.with_suffix("").unlink()
        with closing(sqlite3.connect(self.src)) as db:
            db.execute("DELETE FROM HUAWEI_ACTIVITY_SAMPLE")
            db.commit()
        self.run_ingest()
        self.assertEqual(len(list(self.raw.glob("*.sqlite"))), 2)
        self.assertEqual(file.read_bytes(), original[0])
        self.assertEqual((self.root / "processed/latest.sqlite").read_bytes(), self.src.read_bytes())

    def test_corruption_and_incomplete_export(self):
        data = self.src.read_bytes()
        for invalid in [b"", b"x" * 500, data[:4096]]:
            self.src.write_bytes(invalid)
            with self.assertRaises(RuntimeError):
                self.run_ingest()
        self.src.write_bytes(data)
        self.src.with_name("Gadgetbridge.db-wal").touch()
        with self.assertRaises(RuntimeError):
            self.run_ingest()
        self.assertFalse(list(self.raw.iterdir()))

    def test_replaced_during_validation(self):
        check = ingest.check

        def replace(path):
            replacement = self.root / "next"
            replacement.write_bytes(self.src.read_bytes())
            replacement.replace(self.src)
            return check(path)

        with patch.object(ingest, "check", replace), self.assertRaises(RuntimeError):
            self.run_ingest()
        self.assertFalse(list(self.raw.iterdir()))
        self.run_ingest()

    def test_interrupted_after_publication(self):
        with patch.object(ingest, "sync_dir", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.run_ingest()
        self.src.unlink()
        (self.raw / ".ingest.part").write_bytes(b"unfinished")
        self.run_ingest()
        file, = self.raw.iterdir()
        with closing(sqlite3.connect(self.meta / "ingest.sqlite")) as db:
            self.assertEqual(db.execute("SELECT filename FROM snapshots").fetchall(), [(file.name,)])

    def test_units_sentinels_and_shared_timestamps(self):
        output = io.StringIO()
        with closing(sqlite3.connect(self.src)) as db, redirect_stdout(output):
            self.assertEqual(status.profile(db), 1700000060)
        text = output.getvalue()
        for expected in ["4 rows", "s/ms", "STEPS: 2 valid, 50.0%", "HEART_RATE: 1 valid, 75.0%",
                         "60/60/60s", "HUAWEI_NEW_SAMPLE: 1 rows"]:
            self.assertIn(expected, text)


if __name__ == "__main__":
    unittest.main()
