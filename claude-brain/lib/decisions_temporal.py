#!/usr/bin/env python3
"""decisions_temporal — Bi-temporal supersession tracking for claude-brain decisions.

Invalidate-don't-delete model:
  - Idempotently adds `invalidated_at` and `superseded_by` columns to `decisions`.
  - Finds earlier active decisions in the same project with lexical overlap so newer
    decisions can supersede older ones without losing audit history.

Usage:
  python claude-brain/lib/decisions_temporal.py migrate
  python claude-brain/lib/decisions_temporal.py find --project gen --text "Use SQLite instead of Postgres"
"""
from __future__ import annotations

import argparse
import pathlib
import re
import sqlite3
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent

_STOP = {
    "the", "and", "for", "with", "that", "this", "from", "into", "over", "under",
    "have", "will", "not", "use", "using", "used", "keep", "make", "only", "all",
    "instead", "rather", "than", "when", "where", "should", "must", "never", "always",
}
_TOK = re.compile(r"[a-z0-9]{3,}")


def _tokens(text: str) -> set[str]:
    return {t for t in _TOK.findall((text or "").lower()) if t not in _STOP}


def has_temporal_columns(conn: sqlite3.Connection) -> bool:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(decisions)").fetchall()}
    return "invalidated_at" in cols and "superseded_by" in cols


def migrate(conn: sqlite3.Connection) -> bool:
    """Idempotently add invalidated_at and superseded_by columns to decisions."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(decisions)").fetchall()}
    changed = False
    if "invalidated_at" not in cols:
        conn.execute("ALTER TABLE decisions ADD COLUMN invalidated_at TEXT")
        changed = True
    if "superseded_by" not in cols:
        conn.execute("ALTER TABLE decisions ADD COLUMN superseded_by INTEGER")
        changed = True
    if changed:
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_decisions_active "
            "ON decisions(project, invalidated_at, decision_number)"
        )
    return changed


def find_candidate_decisions(
    conn: sqlite3.Connection,
    project: str,
    new_desc: str,
    new_rat: str = "",
    exclude_id: int | None = None,
    before_decision_number: int | None = None,
    limit: int = 5,
) -> list[dict]:
    """Find up to `limit` active earlier decisions in the same project that share terms."""
    q_toks = _tokens(f"{new_desc} {new_rat}")
    if not q_toks:
        return []
    where = "project = ? AND invalidated_at IS NULL" if has_temporal_columns(conn) else "project = ?"
    params: list = [project]
    if exclude_id is not None:
        where += " AND id != ?"
        params.append(exclude_id)
    if before_decision_number is not None:
        where += " AND decision_number < ?"
        params.append(before_decision_number)

    rows = conn.execute(
        f"SELECT id, decision_number, description, rationale, created_at "
        f"FROM decisions WHERE {where} ORDER BY decision_number DESC LIMIT 200",
        params,
    ).fetchall()

    scored = []
    for r in rows:
        d_toks = _tokens(f"{r[2] or ''} {r[3] or ''}")
        shared = q_toks & d_toks
        if len(shared) >= 2:
            jaccard = len(shared) / max(len(q_toks | d_toks), 1)
            scored.append({
                "id": r[0],
                "decision_number": r[1],
                "description": r[2] or "",
                "rationale": r[3] or "",
                "created_at": r[4] or "",
                "shared": sorted(shared)[:6],
                "overlap": round(jaccard, 3),
            })
    scored.sort(key=lambda x: (len(x["shared"]), x["overlap"]), reverse=True)
    return scored[:limit]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Bi-temporal decision supersession helper.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("migrate", help="Add invalidated_at / superseded_by columns to claude-brain.db")
    t = sub.add_parser("find", help="Find active earlier decisions overlapping with a new decision")
    t.add_argument("--project", required=True)
    t.add_argument("--text", required=True)
    args = ap.parse_args(argv)

    db_path = ROOT / "claude-brain.db"
    conn = sqlite3.connect(str(db_path), timeout=15)
    try:
        if args.cmd == "migrate":
            changed = migrate(conn)
            conn.commit()
            print(f"migrate decisions: {'added temporal columns' if changed else 'already migrated'}")
            return 0
        cands = find_candidate_decisions(conn, args.project, args.text)
        print(f"Candidates ({len(cands)}):")
        for c in cands:
            print(f"  #{c['decision_number']} overlap={c['overlap']} shared={c['shared']} -- {c['description'][:90]}")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
