"""Archive complete, standalone Gadgetbridge exports. Linux, Python >= 3.11."""

import fcntl
import hashlib
import os
import shutil
import sqlite3
import stat
import sys
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

NAMES = ("Gadgetbridge", "Gadgetbridge.db")


def signature(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size < 100:
        raise ValueError("expected a regular, nonempty SQLite export")
    for suffix in ("-wal", "-shm", "-journal"):
        if path.with_name(path.name + suffix).exists():
            raise ValueError("SQLite sidecar present; waiting for standalone export")
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def check(path):
    with path.open("rb") as f:
        if f.read(16) != b"SQLite format 3\0":
            raise ValueError("invalid SQLite header")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise ValueError("SQLite quick_check failed")
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def sync_dir(path):
    fd = os.open(path, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def recover(db, raw):
    db.execute("""CREATE TABLE IF NOT EXISTS snapshots (
        sha256 TEXT PRIMARY KEY, filename TEXT UNIQUE, bytes INTEGER,
        source TEXT, signature TEXT, received_ns INTEGER, checked_ns INTEGER)""")
    known = {row[0] for row in db.execute("SELECT filename FROM snapshots")}
    for file in raw.glob("*_*.sqlite"):
        if file.name in known:
            continue
        digest = check(file)
        if file.stem.rsplit("_", 1)[1] != digest:
            raise ValueError("archived file does not match its SHA-256")
        with db:
            db.execute("INSERT INTO snapshots(sha256,filename,bytes) VALUES(?,?,?)",
                       (digest, file.name, file.stat().st_size))
        print("Recovered archive metadata")


def archive(db, raw, src, delay):
    before = signature(src)
    previous = db.execute("SELECT filename FROM snapshots WHERE source=? AND signature=?",
                          (src.name, str(before))).fetchone()
    if previous and (raw / previous[0]).exists():
        print(f"{src.name}: unchanged")
        return
    time.sleep(delay)
    if signature(src) != before:
        raise ValueError("export still changing")

    temp = raw / ".ingest.part"
    try:
        fd = os.open(src, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as source, temp.open("xb") as out:
            if os.fstat(fd).st_ino != before[1]:
                raise ValueError("export replaced before copy")
            shutil.copyfileobj(source, out)
            out.flush()
            os.fchmod(out.fileno(), 0o400)
            os.fsync(out.fileno())
        digest = check(temp)
        if signature(src) != before or temp.stat().st_size != before[2]:
            raise ValueError("export changed during copy")

        row = db.execute("SELECT filename FROM snapshots WHERE sha256=?", (digest,)).fetchone()
        if row and (raw / row[0]).exists():
            filename = row[0]
            result = "duplicate"
        else:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
            filename = f"{stamp}_{digest}.sqlite"
            os.link(temp, raw / filename)  # Atomic publication, never overwrite.
            sync_dir(raw)
            result = "archived"
        with db:
            db.execute("INSERT OR REPLACE INTO snapshots VALUES(?,?,?,?,?,?,?)",
                       (digest, filename, before[2], src.name, str(before), before[4], time.time_ns()))
        print(f"{src.name}: {result}")
    finally:
        temp.unlink(missing_ok=True)


def ingest(root, delay=5):
    raw = root / "raw/gadgetbridge"
    meta = root / "metadata"
    incoming = root / "incoming/gadgetbridge"
    with (meta / "ingest.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        (raw / ".ingest.part").unlink(missing_ok=True)
        with closing(sqlite3.connect(meta / "ingest.sqlite")) as db:
            recover(db, raw)
            errors = []
            for name in NAMES:
                src = incoming / name
                if not os.path.lexists(src):
                    continue
                try:
                    archive(db, raw, src, delay)
                except (OSError, sqlite3.Error, ValueError) as e:
                    errors.append(f"{name}: {e}")
            # Only expose the newest snapshot inside Grafana's read-only mount.
            latest = max(raw.glob("*_*.sqlite"), default=None)
            target = root / "processed/latest.sqlite"
            if latest and not (target.exists() and target.samefile(latest)):
                pending = target.with_name(".latest.part")
                pending.unlink(missing_ok=True)
                os.link(latest, pending)
                pending.replace(target)
                sync_dir(target.parent)
            if errors:
                raise RuntimeError("; ".join(errors))


if __name__ == "__main__":
    os.umask(0o077)
    try:
        ingest(Path(sys.argv[1]).resolve())
    except (OSError, sqlite3.Error, ValueError, RuntimeError) as exc:
        sys.exit(f"Ingestion failed: {exc}")
