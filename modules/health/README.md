# Gadgetbridge on `default`

Run the following from the flake directory. Ensure new module files are visible
to Git first (`git add -N modules/health`); keep the data outside this repository.

```sh
nix flake check --no-build --no-write-lock-file
nixos-rebuild build --flake .#default
sudo nixos-rebuild switch --flake .#default
systemctl --user daemon-reload
systemctl --user start health-ingest.path health-ingest.timer health-grafana.service
health-status
```

The system starts Syncthing at boot as `ernestoh`. User lingering starts the
watcher, fallback timer and Grafana even before login. This also keeps other
enabled user services running after logout. No USB or ADB is required.

## Pairing

- Desktop ID: `syncthing device-id --home="$HOME/.local/state/syncthing"`.
  Compare the full IDs on both devices. Keep the desktop identity and API key
  private in `~/.local/state/syncthing`. For a replacement phone update
  `devices.android.id` and `folderId` in `default.nix`, then remove the obsolete
  device in Syncthing. Unmanaged folders and devices persist.
- In Syncthing-Fork share **Health** (`Documents/health`, actual ID
  `feney-wlop1`) with the desktop as **Send Only**. Keep the phone's export
  directly in this folder as `Gadgetbridge.db` or `Gadgetbridge`. The desktop
  label is `gadgetbridge` and the folder is Receive Only.
- For mobile networks enable running on mobile data, global discovery and
  relays on the phone. Allow background activity. Discovery and relays see
  connection metadata; file transfers are end-to-end encrypted. Both devices
  need overlapping online time. No router port forwarding is required.
- [Syncthing](http://127.0.0.1:8384): `ernestoh`, initial password in
  `~/.local/state/syncthing/gui-password` on a fresh setup. Never share that file.

## Files and maintenance

Everything below is relative to `~/Documents/health` (private, mode 0700):

- `incoming/gadgetbridge` is the only replicated directory. Ten previous
  versions in `.stversions` are separate from archive retention. Don't edit it.
- `raw/gadgetbridge`: UTC arrival timestamp + SHA-256, mode 0400. Never pruned
  by ingestion. This protects against accidental writes, not the owner or root.
- `metadata/ingest.sqlite`: one row per digest with the latest accepted source
  signature, local ctime and check time in ns. The file lock serializes runs.
  The next run cleans a partial copy and reindexes any published orphan after
  verifying its digest, even if the source is gone. If the index is damaged,
  stop the path, timer and service, move the index aside and start them again.
  A rebuilt index cannot recover original receipt metadata.
- `processed/latest.sqlite` is an atomically replaced hard link to the newest
  archive. Keep `processed` and `raw` on the same filesystem. Never edit it.
  Monitor `du -sh ~/Documents/health` and `df -h ~`. Frequent full exports add
  up. Back up raw snapshots separately with encryption. Local permissions do
  not encrypt the disk or swap.

`health-status` separates the last confirmed export transfer reported by
Syncthing, the incoming replica's source mtime and local ctime, its accepted
signature in the ingestion index, the newest archive, and the snapshot
actually published to Grafana. Source mtime is not the phone's last sensor
measurement; ctime is a local metadata-change timestamp, not proof of transfer.
It profiles the published immutable snapshot, counting all Huawei tables. Valid counts use explicit numeric bounds in `status.py`, not medical
quality criteria. NULL, nonnumeric, -1 and out-of-range values count as
missing. Zero steps count; zero pulse does not. Huawei activity/workout
`HEART_RATE` signed-byte encodings -128 through -2 are decoded to 128 through
254 before validation; -1 remains missing. This is query-time decoding only:
raw snapshots are not modified. The activity dashboard uses the same
interpretation and normalizes epoch units before filtering by time.
Unmapped fields and dictionary
codes are not interpreted. Times are inferred per value (s/ms/us/ns, 2000 to
now + 5 min). Freshness uses the latest recognized measurement. Intervals are
positive gaps across each table/field; simultaneous rows still count. With
multiple devices these are combined intervals. Check new firmware conventions
before extending these rules.

## Local Grafana

[Huawei Band 11](http://127.0.0.1:27461/d/band-11) opens by default. The layout
is inspired by [Health Tracker](https://chyuang.com/projects/health-tracker/),
with queries specific to Huawei. Change the 3-hour window in the top right.
The latest activity and tables always describe the entire snapshot.
[Explore](http://127.0.0.1:27461/explore) → **Gadgetbridge**. User `ernestoh`;
read the initial password with `cat ~/.local/state/health-grafana/admin-password`.
Grafana sees `processed` read-only and its own private state. Try this as a table in Explore:

```sql
SELECT count(*) AS records FROM HUAWEI_ACTIVITY_SAMPLE;
```

## Troubleshooting and tests

```sh
systemctl status syncthing syncthing-init
systemctl --user status health-ingest.path health-ingest.timer health-grafana
journalctl --user -u health-ingest -u health-grafana -n 40
systemctl --user start health-ingest.service
```

A current Gadgetbridge app does **not** imply a current SQLite export.
Watch-to-phone synchronization and database export are separate steps. If the
replica source mtime is old, open Gadgetbridge → Settings → Automations, check
the database export interval and destination, then use **Run AutoExport now**
([official instructions](https://gadgetbridge.org/internals/automations/auto-export/)).
Check that Syncthing-Fork sees the new export and the devices are connected.

If the replica changes but its signature is not indexed, run
`systemctl --user start health-ingest.service` and inspect the ingestion journal.
An export that changes during copying, has a SQLite sidecar, or fails
`quick_check` isn't archived. Wait for a complete standalone export. The timer
retries after 15 minutes. A duplicate with another filename may have a shared
archive entry under the other alias. If a rapid series of events exhausts the
systemd start limit, reset the failed units and restart the path.

If the published snapshot does not match the latest archive, run ingestion
again. If the published snapshot matches but its measurement time is old,
the export itself may lack newer usable measurements. Refresh the dashboard
and compare its activity panel with `health-status` (which includes auxiliary
modalities). The pinned SQLite datasource opens and closes its database
connection per query, so restarting Grafana is not the first diagnostic step.

Run fixture tests without touching the live directory, from the flake root:

```sh
nix shell --impure --expr 'let p = (builtins.getFlake (toString ./.)).nixosConfigurations.default.pkgs; in p.python3.withPackages (ps: [ ps.polars ])' -c python -B modules/health/test_health.py
```
