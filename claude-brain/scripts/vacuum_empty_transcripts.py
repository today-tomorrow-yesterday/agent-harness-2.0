#!/usr/bin/env python3
"""vacuum_empty_transcripts — Safely back up claude-brain.db and remove empty transcript rows.

Uses SQLite's online backup API (WAL-safe) before deleting rows where
`content IS NULL OR length(trim(content)) = 0`, rebuilds transcripts_fts, and VACUUMs.
Verifies `id INTEGER PRIMARY KEY` first so VACUUM never renumbers transcript IDs linked
to `transcript_vec.rowid`.

Usage:
  python claude-brain/scripts/vacuum_empty_transcripts.py --dry-run
  python claude-brain/scripts/vacuum_empty_transcripts.py --apply
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import pathlib
import sqlite3
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "claude-brain.db"
BACKUP_DIR = ROOT / "db-backup"

EMPTY_WHERE = "content IS NULL OR length(trim(content)) = 0"


def _connect(path: pathlib.Path, load_vec: bool = False) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path), timeout=60)
    conn.execute("PRAGMA busy_timeout=60000;")
    if load_vec:
        try:
            import sqlite_vec
            conn.enable_load_extension(True)
            sqlite_vec.load(conn)
            conn.enable_load_extension(False)
        except Exception:
            pass
    return conn


def _online_backup(src_path: pathlib.Path, dst_path: pathlib.Path) -> None:
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(str(src_path), timeout=60)
    dst = sqlite3.connect(str(dst_path))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Back up claude-brain.db and vacuum empty transcript rows.")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)

    if not DB_PATH.exists():
        print(f"Database not found: {DB_PATH}", file=sys.stderr)
        return 1

    before_mb = round(os.path.getsize(DB_PATH) / 1048576, 1)
    conn = _connect(DB_PATH, load_vec=True)
    try:
        schema = conn.execute("SELECT sql FROM sqlite_master WHERE name='transcripts'").fetchone()[0]
        if "INTEGER PRIMARY KEY" not in schema.upper():
            print("ABORT: transcripts.id is not INTEGER PRIMARY KEY; VACUUM could shift rowids.", file=sys.stderr)
            return 2

        total = conn.execute("SELECT COUNT(*) FROM transcripts").fetchone()[0]
        empty = conn.execute(f"SELECT COUNT(*) FROM transcripts WHERE {EMPTY_WHERE}").fetchone()[0]
        print(f"DB size: {before_mb} MB | total rows: {total:,} | empty rows: {empty:,} | non-empty: {total - empty:,}")

        if args.dry_run:
            return 0

        if empty == 0:
            print("No empty rows to remove.")
            return 0
    finally:
        conn.close()

    ts = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_path = BACKUP_DIR / f"claude-brain-pre-vacuum-{ts}.db"
    print(f"Creating online backup at {backup_path} ...")
    _online_backup(DB_PATH, backup_path)
    print(f"Backup complete ({round(os.path.getsize(backup_path) / 1048576, 1)} MB).")

    conn = _connect(DB_PATH, load_vec=True)
    try:
        try:
            vec_del = conn.execute(
                f"DELETE FROM transcript_vec WHERE rowid IN (SELECT id FROM transcripts WHERE {EMPTY_WHERE})"
            ).rowcount
            print(f"Removed {vec_del:,} empty-row entries from transcript_vec.")
        except sqlite3.OperationalError as e:
            print(f"Note: skipped transcript_vec cleanup ({e})")

        deleted = conn.execute(f"DELETE FROM transcripts WHERE {EMPTY_WHERE}").rowcount
        print(f"Deleted {deleted:,} empty rows from transcripts.")
        conn.commit()

        print("Rebuilding transcripts_fts ...")
        conn.execute("INSERT INTO transcripts_fts(transcripts_fts) VALUES('rebuild')")
        conn.commit()

        print("Running VACUUM ...")
        conn.execute("VACUUM")
        after_total = conn.execute("SELECT COUNT(*) FROM transcripts").fetchone()[0]
    finally:
        conn.close()

    after_mb = round(os.path.getsize(DB_PATH) / 1048576, 1)
    saved_mb = round(before_mb - after_mb, 1)
    print(f"Done! DB size: {before_mb} MB -> {after_mb} MB (saved {saved_mb} MB) | rows remaining: {after_total:,}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
