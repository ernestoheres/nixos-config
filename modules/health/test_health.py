import io
import os
import time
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


    def test_signed_heart_rate_and_mixed_timestamp_freshness(self):
        # A fresh pulse-only sample is encoded as -106 (150 bpm).
        # Before the fix both CLI and dashboard report the old reading.
        now = int(time.time()) - 60
        old = now - 22 * 3600
        with closing(sqlite3.connect(self.src)) as db:
            db.executescript("DELETE FROM HUAWEI_ACTIVITY_SAMPLE; "
                             "ALTER TABLE HUAWEI_ACTIVITY_SAMPLE ADD COLUMN SPO;")
            db.executemany("INSERT INTO HUAWEI_ACTIVITY_SAMPLE VALUES (?, ?, ?, ?)", [
                (old, -1, 80, -1),
                (now * 1000, -1, -106, -1),
                ((now + 10) * 1000000, -1, -1, -1),
                ((now + 20) * 1000000000, -1, 255, -1),
            ])
            db.commit()
            raw_max = db.execute("SELECT MAX(TIMESTAMP) FROM HUAWEI_ACTIVITY_SAMPLE "
                                 "WHERE STEPS >= 0 OR HEART_RATE BETWEEN 1 AND 254").fetchone()[0]
            self.assertEqual(raw_max, old)
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertEqual(status.profile(db), now)
            self.assertIn("HEART_RATE: 2 valid", output.getvalue())
            source = (Path(__file__).parent / "activity.sql").read_text()
            latest = db.execute(f"""SELECT MAX(TIMESTAMP) FROM ({source})
                WHERE STEPS >= 0 OR HEART_RATE BETWEEN 1 AND 254 OR SPO BETWEEN 1 AND 100""").fetchone()[0]
            self.assertEqual(latest, now)
            rows = db.execute(f"""SELECT TIMESTAMP, HEART_RATE FROM ({source})
                WHERE HEART_RATE BETWEEN 1 AND 254 ORDER BY TIMESTAMP""").fetchall()
            self.assertEqual(rows, [(old, 80), (now, 150)])
            # Fresh oxygen-only samples also count as activity freshness;
            # future clocks and sensor sentinels must not advance it.
            db.executemany("INSERT INTO HUAWEI_ACTIVITY_SAMPLE VALUES (?, ?, ?, ?)", [
                (now + 5, -1, -1, 98),
                (now + 10000, 0, 100, -1)])
            with redirect_stdout(io.StringIO()):
                self.assertEqual(status.profile(db), now + 5)
            latest = db.execute(f"""SELECT MAX(TIMESTAMP) FROM ({source})
                WHERE STEPS >= 0 OR HEART_RATE BETWEEN 1 AND 254 OR SPO BETWEEN 1 AND 100""").fetchone()[0]
            self.assertEqual(latest, now + 5)

    def test_signed_byte_domain(self):
        source = (Path(__file__).parent / "activity.sql").read_text()
        with closing(sqlite3.connect(self.src)) as db:
            db.executescript("DELETE FROM HUAWEI_ACTIVITY_SAMPLE; "
                             "ALTER TABLE HUAWEI_ACTIVITY_SAMPLE ADD COLUMN SPO;")
            values = list(range(-128, 256)) + [-129, -2.5, None, "bad"]
            db.executemany("INSERT INTO HUAWEI_ACTIVITY_SAMPLE VALUES (1700000000,-1,?,-1)",
                           [(v,) for v in values])
            actual = db.execute(f"SELECT HEART_RATE FROM ({source})").fetchall()
            expected = [(v + 256 if isinstance(v, int) and -128 <= v <= -2
                         else None if isinstance(v, str) else v,) for v in values]
            self.assertEqual(actual, expected)
            with redirect_stdout(io.StringIO()) as out:
                status.profile(db)
            self.assertIn("HEART_RATE: 381 valid", out.getvalue())  # 127 signed + 254 positive

    def capture_status(self):
        with patch.object(status, "last_sync", return_value="unknown"), redirect_stdout(io.StringIO()) as out:
            status.status(self.root, "fixture")
        return out.getvalue()

    def test_status_distinguishes_replica_archive_and_published_snapshot(self):
        self.assertIn("Published snapshot: missing", self.capture_status())
        self.run_ingest()
        first, = self.raw.glob("*.sqlite")
        self.assertIn("Current replica signature: accepted", self.capture_status())
        self.assertIn("Published snapshot: matches latest archive", self.capture_status())
        with closing(sqlite3.connect(self.src)) as db:
            db.execute("INSERT INTO HUAWEI_ACTIVITY_SAMPLE VALUES (1700000180,-1,-106)")
            db.commit()
        self.assertIn("Current replica signature: not indexed", self.capture_status())
        self.run_ingest()
        self.assertIn("Latest measurement: 2023-11-14T22:16:20+00:00", self.capture_status())
        # Reproduce stale publication independent of Syncthing: readable older
        # inode remains at the dashboard path while a newer archive exists.
        target = self.root / "processed/latest.sqlite"
        target.unlink()
        os.link(first, target)
        output = self.capture_status()
        self.assertIn("Published snapshot: does not match latest archive", output)
        self.assertIn("Latest measurement: 2023-11-14T22:14:20+00:00", output)
        self.run_ingest()
        self.assertIn("Published snapshot: matches latest archive", self.capture_status())
        self.assertIn("Latest measurement: 2023-11-14T22:16:20+00:00", self.capture_status())

    def test_status_rejects_sidecar_without_reading_changing_export(self):
        self.run_ingest()
        self.src.with_name("Gadgetbridge.db-wal").touch()
        self.assertIn("Not ready for ingestion: SQLite sidecar present", self.capture_status())


if __name__ == "__main__":
    unittest.main()
