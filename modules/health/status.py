"""Profile a read-only archive, never the changing replica."""

import json
import sqlite3
import sys
import time
import xml.etree.ElementTree as ET
from contextlib import closing
from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection, HTTPException
from pathlib import Path

import polars as pl

from ingest import NAMES, signature


def last_sync(folder_id):
    try:
        config = ET.parse(Path.home() / ".local/state/syncthing/config.xml")
        with closing(HTTPConnection("127.0.0.1", 8384, timeout=2)) as api:
            api.request("GET", "/rest/stats/folder",
                        headers={"X-API-Key": config.findtext("gui/apikey")})
            last = json.load(api.getresponse())[folder_id]["lastFile"]
            if last and not last["deleted"] and last["filename"] in ("Gadgetbridge", "Gadgetbridge.db"):
                return last["at"]
    except (OSError, HTTPException, ET.ParseError, KeyError, TypeError, ValueError):
        pass
    return "unknown (no confirmed transfer or Syncthing offline)"


# Only classify fields with an explicit interpretation. Zero is meaningful
# for counters. -1, NULL and impossible sensor codes are not measurements.
BOUNDS = {
    "STEPS": (0, None), "STEP_COUNT": (0, None), "DISTANCE": (0, None),
    "CALORIES": (0, None), "HEART_RATE": (1, 254), "RESTING_HEART_RATE": (1, 254),
    "SPO": (1, 100), "SPO2": (1, 100), "STRESS": (1, 100),
    "SLEEP_SCORE": (0, 100), "STAGE": (0, 254), "AVG_HRV": (1, 65534),
    "AVG_HEART_RATE": (1, 254), "AVG_OXYGEN_SATURATION": (1, 100),
    "STATUS": (0, 254), "TEMPERATURE": (1, 65534), "CADENCE": (0, 65534),
    "SPEED": (0, None), "DURATION": (0, None), "STEP_RATE": (0, 65534),
}


def epochs(series):
    # Identify units by plausible date, per value. Exclude relative times,
    # sentinels, and future clocks from freshness.
    result = pl.repeat(None, len(series), dtype=pl.Float64, eager=True)
    units = []
    for scale, unit in [(1, "s"), (1e3, "ms"), (1e6, "us"), (1e9, "ns")]:
        seconds = series / scale
        valid = seconds.is_between(946684800, time.time() + 300).fill_null(False)
        if valid.any():
            units.append(unit)
            result = seconds.zip_with(valid, result)
    return result, "/".join(units) or "unknown"


def decode_heart_rate(values):
    signed = values.is_between(-128, -2) & (values == values.floor())
    return (values + 256).zip_with(signed.fill_null(False), values)


def intervals(ts):
    delta = ts.drop_nulls().sort().diff().drop_nulls()
    positive = delta.filter(delta > 0)
    if positive.is_empty():
        return "n/a"
    return f"{positive.min():g}/{positive.median():g}/{positive.max():g}s"


def profile(db):
    latest = 0
    modalities = set()
    tables = db.execute("""SELECT name FROM pragma_table_list
        WHERE schema='main' AND type='table' AND upper(name) GLOB 'HUAWEI_*' ORDER BY name""")
    for (name,) in tables:
        table = '"' + name.replace('"', '""') + '"'
        count = db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
        print(f"{name}: {count:,} rows")
        if not count:
            continue
        cols = {row[1].upper() for row in db.execute(f"PRAGMA table_info({table})")}
        bounds = {k: v for k, v in BOUNDS.items() if k in cols}
        if name.upper() != "HUAWEI_EMOTIONS_SAMPLE":
            bounds.pop("STATUS", None)
        if name.upper() == "HUAWEI_HRV_VALUE_SAMPLE" and "VALUE" in cols:
            bounds["VALUE"] = (1, 65534)
        times = [k for k in ("TIMESTAMP", "END_TIMESTAMP", "START_TIMESTAMP") if k in cols]
        if not bounds and not times:
            continue
        fields = ", ".join(f'''CASE WHEN typeof("{k}") IN ('integer','real')
                            THEN CAST("{k}" AS REAL) END AS "{k}"''' for k in times + list(bounds))
        frame = pl.read_database(f"SELECT {fields} FROM {table}", db, infer_schema_length=None)
        ts = pl.repeat(None, count, dtype=pl.Float64, eager=True)
        for key in times:
            values, units = epochs(frame[key].cast(pl.Float64))
            ts = ts.fill_null(values)
            print(f"  {key}: {units}, {values.null_count()} unknown")
        if times:
            print(f"  interval min/median/max: {intervals(ts)}")
        for key, (low, high) in bounds.items():
            values = frame[key].cast(pl.Float64)
            if key == "HEART_RATE" and name.upper() in (
                "HUAWEI_ACTIVITY_SAMPLE", "HUAWEI_WORKOUT_DATA_SAMPLE"
            ):
                values = decode_heart_rate(values)
            valid = (values.is_finite() & (values >= low)).fill_null(False)
            if high is not None:
                valid &= values <= high
            n = valid.sum()
            measured = ts.filter(valid)
            if n:
                modalities.add("HRV" if key == "VALUE" else key)
                latest = max(latest, measured.max() or 0)
            print(f"  {key}: {n:,} valid, {100 * (count - n) / count:.1f}% missing/invalid, "
                  f"interval {intervals(measured)}")
    print("Available modalities:", ", ".join(sorted(modalities)) or "none identified")
    return latest


def utc_time(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat()


def replica_status(root):
    """Distinguish source-file freshness from ingestion and measurement age."""
    incoming = root / "incoming/gadgetbridge"
    index = root / "metadata/ingest.sqlite"
    for name in NAMES:
        src = incoming / name
        try:
            info = src.lstat()
        except FileNotFoundError:
            continue
        except OSError as exc:
            print(f"Replica {name}: unavailable ({exc})")
            continue
        print(f"Replica {name}: source mtime {utc_time(info.st_mtime)}, "
              f"local ctime {utc_time(info.st_ctime)} ({info.st_size:,} bytes)")
        try:
            stamp = signature(src)
        except (OSError, ValueError) as exc:
            print(f"  Not ready for ingestion: {exc}")
            continue
        try:
            with closing(sqlite3.connect(index.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
                row = db.execute("SELECT filename FROM snapshots WHERE source=? AND signature=?",
                                 (name, str(stamp))).fetchone()
            if row and (root / "raw/gadgetbridge" / row[0]).is_file():
                print("  Current replica signature: accepted")
            else:
                print("  Current replica signature: not indexed (pending, or duplicate alias)")
        except sqlite3.Error:
            print("  Current replica signature: index unavailable")
    if not any((incoming / name).exists() for name in NAMES):
        print("Replica: no supported export filename found")


def status(root, folder_id):
    print("Last confirmed Syncthing file transfer:", last_sync(folder_id))
    replica_status(root)
    files = sorted((root / "raw/gadgetbridge").glob("*_*.sqlite"))
    print("Archived snapshots:", len(files))
    if files:
        print(f"Latest archive: {files[-1].name.split('_')[0]} ({files[-1].stat().st_size:,} bytes)")
    target = root / "processed/latest.sqlite"
    if not target.is_file():
        print("Published snapshot: missing; run health-ingest.service.")
        return
    if files and target.samefile(files[-1]):
        print("Published snapshot: matches latest archive")
    else:
        print("Published snapshot: does not match latest archive; run health-ingest.service.")
    # Read the same atomically published file as Grafana, not an arbitrary
    # newer raw snapshot. An immutable connection is safe for this inode.
    with closing(sqlite3.connect(target.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        latest = profile(db)
    if latest:
        print("Latest measurement:", utc_time(latest))
        print("Freshness:", timedelta(seconds=int(max(0, time.time() - latest))), "old")
    else:
        print("Latest measurement / freshness: unknown")


if __name__ == "__main__":
    status(Path(sys.argv[1]).resolve(), sys.argv[2])
