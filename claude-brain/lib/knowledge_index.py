#!/usr/bin/env python3
"""knowledge_index — Unified SQLite FTS5 + sqlite-vec + Personalized PageRank knowledge store.

Indexes curated Markdown corpora configured under `knowledge_index.sources` in
`claude-brain/config.yaml` (defaulting to the repo's `memory/` folder plus any
extra doc/wiki roots you configure) into one local SQLite DB (`knowledge.db`),
reusing the same local embedding model (`BAAI/bge-base-en-v1.5`) as claude-brain.

Zero external services: no Postgres, no PGLite, no Bun daemon, no Ollama server,
and no API keys.

Features:
  - Incremental mtime/size sync (`sync`): unchanged files are skipped in <0.3s;
    only new or edited Markdown files are re-chunked and re-embedded.
  - Hybrid search (`mode="hybrid"`): FTS5 BM25 + `sqlite-vec` cosine ANN fused
    via Reciprocal Rank Fusion (RRF), grouped by document in original section
    order (OP-RAG) with CRAG confidence banding.
  - Multi-hop graph search (`mode="graph"`): Bipartite passage-entity
    Personalized PageRank connecting `[[wikilinks]]`, relative `.md` links,
    folders, tags, and key terms.
  - Safe page reader (`get_page`): reads full Markdown files strictly confined
    inside configured roots (path-traversal safe).

Usage:
  python claude-brain/lib/knowledge_index.py sync [--no-embed]
  python claude-brain/lib/knowledge_index.py search "query" [--mode hybrid|graph|fts]
"""
from __future__ import annotations

import argparse
import collections
import json
import math
import os
import pathlib
import re
import sqlite3
import sys
import time

os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("TQDM_DISABLE", "1")
os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
REPO_ROOT = ROOT.parent

STOP = {
    "the", "and", "for", "with", "that", "this", "from", "into", "over", "under",
    "have", "will", "not", "use", "using", "used", "keep", "make", "only", "all",
    "when", "where", "what", "how", "why", "who", "which", "your", "their", "our",
    "you", "they", "them", "its", "are", "was", "were", "been", "being", "can",
    "could", "would", "should", "may", "might", "must", "more", "most", "some",
    "any", "each", "other", "than", "then", "also", "just", "like", "about", "after",
    "before", "between", "through", "because", "while", "without", "within", "across",
    "page", "section", "note", "notes", "source", "summary", "overview", "example",
    "examples", "step", "steps", "file", "files", "link", "links", "https", "http",
    "www", "com", "youtube",
}
_WIKILINK_RE = re.compile(r"\[\[([^\]|#]+)")
_MDLINK_RE = re.compile(r"\[[^\]]+\]\(([^)#]+\.md)\)")
_TOK_RE = re.compile(r"[a-z0-9][a-z0-9_-]{2,}")


def load_kb_config() -> dict:
    cfg_path = ROOT / "config.yaml"
    cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
    cfg = cfg or {}
    kb = cfg.get("knowledge_index") or {}
    sources = kb.get("sources") or {}
    if not sources:
        mem_dir = REPO_ROOT / "memory"
        if mem_dir.exists():
            sources = {"memory": {"root": str(mem_dir), "dirs": [""]}}
    return {
        "db_path": pathlib.Path(kb.get("db_path") or (ROOT / "knowledge.db")),
        "model_name": (cfg.get("semantic_search") or {}).get("model", "BAAI/bge-base-en-v1.5"),
        "sources": sources,
    }


def connect_kb(db_path: pathlib.Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=10000;")
    try:
        conn.execute("PRAGMA mmap_size=536870912;")
    except sqlite3.OperationalError:
        pass
    conn.execute("PRAGMA cache_size=-65536;")
    try:
        import sqlite_vec
        conn.enable_load_extension(True)
        sqlite_vec.load(conn)
        conn.enable_load_extension(False)
    except Exception:
        pass
    return conn


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS kb_files (
            key TEXT PRIMARY KEY,
            source TEXT NOT NULL,
            rel_path TEXT NOT NULL,
            mtime_ns INTEGER NOT NULL,
            size INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS kb_passages (
            id INTEGER PRIMARY KEY,
            file_key TEXT NOT NULL,
            source TEXT NOT NULL,
            rel_path TEXT NOT NULL,
            domain TEXT NOT NULL,
            sec_idx INTEGER NOT NULL,
            heading TEXT NOT NULL,
            title TEXT NOT NULL,
            content TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_kb_passages_file ON kb_passages(file_key);
        CREATE INDEX IF NOT EXISTS idx_kb_passages_src_dom ON kb_passages(source, domain);

        CREATE VIRTUAL TABLE IF NOT EXISTS kb_passages_fts USING fts5(
            title, heading, content, content='kb_passages', content_rowid='id'
        );

        CREATE TABLE IF NOT EXISTS kb_entities (
            id INTEGER PRIMARY KEY,
            key TEXT UNIQUE NOT NULL,
            df INTEGER NOT NULL,
            idf REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS kb_edges (
            passage_id INTEGER NOT NULL,
            entity_id INTEGER NOT NULL,
            weight REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_kb_edges_p ON kb_edges(passage_id);
        CREATE INDEX IF NOT EXISTS idx_kb_edges_e ON kb_edges(entity_id);
    """)
    try:
        conn.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS kb_vec USING vec0("
            "embedding float[768] distance_metric=cosine)"
        )
    except sqlite3.OperationalError:
        pass


def _parse_frontmatter(raw: str) -> tuple[dict, str]:
    raw = raw.lstrip("\ufeff")
    if not raw.startswith("---"):
        return {}, raw
    parts = raw.split("---", 2)
    if len(parts) < 3:
        return {}, raw
    meta: dict[str, object] = {}
    for line in parts[1].splitlines():
        m = re.match(r"^\s*([a-zA-Z0-9_-]+)\s*:\s*(.+?)\s*$", line)
        if not m:
            continue
        k, v = m.group(1).lower(), m.group(2).strip()
        if v.startswith("[") and v.endswith("]"):
            meta[k] = [x.strip().strip('"').strip("'") for x in v[1:-1].split(",") if x.strip()]
        else:
            meta[k] = v.strip('"').strip("'")
    return meta, parts[2].strip()


def _split_sections(body: str) -> list[tuple[int, str, str]]:
    sections: list[tuple[int, str, str]] = []
    cur_h = "Overview"
    cur_lines: list[str] = []
    idx = 0
    for line in body.splitlines():
        if line.startswith("## "):
            txt = "\n".join(cur_lines).strip()
            if len(txt) >= 25:
                sections.append((idx, cur_h, txt[:1500]))
                idx += 1
            cur_h = line[3:].strip()
            cur_lines = []
        else:
            cur_lines.append(line)
    txt = "\n".join(cur_lines).strip()
    if len(txt) >= 25:
        sections.append((idx, cur_h, txt[:1500]))
    if not sections and body.strip():
        sections.append((0, "Overview", body.strip()[:1500]))
    return sections


def _infer_domain(source: str, rel_path: str) -> str:
    parts = pathlib.PurePosixPath(rel_path).parts
    if len(parts) >= 2:
        if parts[0] == "experts" and len(parts) >= 3:
            return parts[1]
        return parts[0]
    return source


def _extract_entities(source: str, rel_path: str, meta: dict, heading: str, text: str) -> set[str]:
    ents: set[str] = {f"src:{source}"}
    parts = pathlib.PurePosixPath(rel_path).parts
    if len(parts) >= 2:
        ents.add(f"dir:{parts[0].lower()}")
    if len(parts) >= 3 and parts[0].lower() == "experts":
        ents.add(f"domain:{parts[1].lower()}")
        if not parts[2].startswith("_"):
            ents.add(f"expert:{parts[2].lower()}")
    for wl in _WIKILINK_RE.findall(text):
        k = wl.strip().lower().replace(" ", "-")
        if k:
            ents.add(f"link:{k}")
    for ml in _MDLINK_RE.findall(text):
        stem = pathlib.PurePosixPath(ml).stem.lower()
        if stem and not stem.startswith("_"):
            ents.add(f"link:{stem}")
    for field in ("tags", "tools", "domain", "expert", "category", "type"):
        val = meta.get(field)
        if isinstance(val, list):
            for v in val:
                k = str(v).strip().lower()
                if k and k not in STOP:
                    ents.add(f"tag:{k}")
        elif isinstance(val, str) and val.strip():
            k = val.strip().lower()
            if k not in STOP:
                ents.add(f"tag:{k}")
    for t in _TOK_RE.findall(f"{heading} {meta.get('title', '')}".lower()):
        if t not in STOP:
            ents.add(f"kw:{t}")
    counts = collections.Counter(t for t in _TOK_RE.findall(text.lower()) if t not in STOP and len(t) >= 4)
    for t, cnt in counts.most_common(12):
        if cnt >= 2:
            ents.add(f"kw:{t}")
    return ents


def _discover_files(sources: dict) -> list[tuple[str, str, pathlib.Path]]:
    found: list[tuple[str, str, pathlib.Path]] = []
    for src_name, spec in sources.items():
        root = pathlib.Path(spec["root"]).expanduser()
        if not root.is_absolute():
            root = (REPO_ROOT / root).resolve()
        if not root.exists():
            continue
        dirs = spec.get("dirs") or [""]
        for sub in dirs:
            target = root / sub if sub else root
            if not target.exists():
                continue
            for md in sorted(target.rglob("*.md")):
                rel = md.relative_to(root).as_posix()
                if any(p.startswith((".git", "00_inbox", "_scripts", "__pycache__")) for p in pathlib.PurePosixPath(rel).parts):
                    continue
                found.append((src_name, rel, md))
    return found


def _rebuild_graph(conn: sqlite3.Connection) -> tuple[int, int]:
    rows = conn.execute("SELECT id, source, rel_path, heading, title, content FROM kb_passages").fetchall()
    n_passages = max(len(rows), 1)
    p_ents: list[tuple[int, set[str]]] = []
    df: collections.Counter[str] = collections.Counter()
    for r in rows:
        ents = _extract_entities(r["source"], r["rel_path"], {"title": r["title"]}, r["heading"], r["content"])
        p_ents.append((r["id"], ents))
        for e in ents:
            df[e] += 1

    kept = {k: c for k, c in df.items() if c >= 2 and (not k.startswith("kw:") or c / n_passages <= 0.35)}
    conn.execute("DELETE FROM kb_edges")
    conn.execute("DELETE FROM kb_entities")
    ent_rows = [(k, c, round(math.log((n_passages + 1.0) / (c + 0.5)) + 1.0, 4)) for k, c in sorted(kept.items())]
    conn.executemany("INSERT INTO kb_entities(key, df, idf) VALUES (?, ?, ?)", ent_rows)
    ent_map = {r[1]: (r[0], r[2]) for r in conn.execute("SELECT id, key, idf FROM kb_entities").fetchall()}

    edge_rows = []
    for pid, ents in p_ents:
        for e in ents:
            if e not in ent_map:
                continue
            eid, idf = ent_map[e]
            boost = 2.0 if e.startswith(("link:", "expert:", "tag:")) else 1.0
            edge_rows.append((pid, eid, round(idf * boost, 4)))
    conn.executemany("INSERT INTO kb_edges(passage_id, entity_id, weight) VALUES (?, ?, ?)", edge_rows)
    return len(ent_rows), len(edge_rows)


def sync(embed: bool = True, embed_model=None) -> dict:
    """Incrementally sync configured Markdown sources into knowledge.db."""
    t0 = time.time()
    cfg = load_kb_config()
    conn = connect_kb(cfg["db_path"])
    try:
        ensure_schema(conn)
        existing = {
            r["key"]: (r["mtime_ns"], r["size"])
            for r in conn.execute("SELECT key, mtime_ns, size FROM kb_files").fetchall()
        }
        discovered = _discover_files(cfg["sources"])
        seen_keys: set[str] = set()
        changed_files = 0
        deleted_files = 0

        for src_name, rel, md in discovered:
            fkey = f"{src_name}:{rel}"
            seen_keys.add(fkey)
            st = md.stat()
            if existing.get(fkey) == (st.st_mtime_ns, st.st_size):
                continue
            changed_files += 1
            old_ids = [r[0] for r in conn.execute("SELECT id FROM kb_passages WHERE file_key = ?", (fkey,)).fetchall()]
            if old_ids:
                ph = ",".join("?" for _ in old_ids)
                try:
                    conn.execute(f"DELETE FROM kb_vec WHERE rowid IN ({ph})", old_ids)
                except sqlite3.OperationalError:
                    pass
                conn.execute("DELETE FROM kb_passages WHERE file_key = ?", (fkey,))

            raw = md.read_text(encoding="utf-8", errors="replace")
            meta, body = _parse_frontmatter(raw)
            title = str(meta.get("title") or meta.get("name") or md.stem.replace("-", " ").replace("_", " "))
            domain = _infer_domain(src_name, rel)
            for sec_idx, heading, content in _split_sections(body):
                conn.execute(
                    """INSERT INTO kb_passages(file_key, source, rel_path, domain, sec_idx, heading, title, content)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (fkey, src_name, rel, domain, sec_idx, heading, title, content),
                )
            conn.execute(
                "INSERT OR REPLACE INTO kb_files(key, source, rel_path, mtime_ns, size) VALUES (?, ?, ?, ?, ?)",
                (fkey, src_name, rel, st.st_mtime_ns, st.st_size),
            )

        stale_keys = set(existing) - seen_keys
        for fkey in stale_keys:
            deleted_files += 1
            old_ids = [r[0] for r in conn.execute("SELECT id FROM kb_passages WHERE file_key = ?", (fkey,)).fetchall()]
            if old_ids:
                ph = ",".join("?" for _ in old_ids)
                try:
                    conn.execute(f"DELETE FROM kb_vec WHERE rowid IN ({ph})", old_ids)
                except sqlite3.OperationalError:
                    pass
                conn.execute("DELETE FROM kb_passages WHERE file_key = ?", (fkey,))
            conn.execute("DELETE FROM kb_files WHERE key = ?", (fkey,))

        n_ents, n_edges = 0, 0
        if changed_files or deleted_files:
            conn.execute("INSERT INTO kb_passages_fts(kb_passages_fts) VALUES('rebuild')")
            n_ents, n_edges = _rebuild_graph(conn)
            conn.commit()

        embedded_now = 0
        if embed:
            try:
                missing = conn.execute(
                    """SELECT p.id, p.title, p.heading, p.content
                       FROM kb_passages p
                       LEFT JOIN kb_vec v ON v.rowid = p.id
                       WHERE v.rowid IS NULL"""
                ).fetchall()
            except sqlite3.OperationalError:
                missing = []

            if missing:
                import numpy as np
                if embed_model is None:
                    try:
                        import torch
                        dev = "cuda" if torch.cuda.is_available() else "cpu"
                    except Exception:
                        dev = "cpu"
                    from sentence_transformers import SentenceTransformer
                    embed_model = SentenceTransformer(cfg["model_name"], device=dev)
                texts = [f"{r['title']} — {r['heading']}\n{r['content'][:900]}" for r in missing]
                vecs = embed_model.encode(texts, batch_size=128, show_progress_bar=False)
                vecs = np.asarray(vecs, dtype=np.float32)
                conn.executemany(
                    "INSERT OR REPLACE INTO kb_vec(rowid, embedding) VALUES (?, ?)",
                    [(int(r["id"]), vecs[i].tobytes()) for i, r in enumerate(missing)],
                )
                conn.commit()
                embedded_now = len(missing)

        total_passages = conn.execute("SELECT COUNT(*) FROM kb_passages").fetchone()[0]
        return {
            "files_total": len(seen_keys),
            "files_changed": changed_files,
            "files_deleted": deleted_files,
            "passages_total": total_passages,
            "embedded_now": embedded_now,
            "entities": n_ents,
            "edges": n_edges,
            "seconds": round(time.time() - t0, 2),
        }
    finally:
        conn.close()


CRAG_HIGH_SIM = 0.85
CRAG_LOW_SIM = 0.78


def search(
    query: str,
    source: str | None = None,
    domain: str | None = None,
    mode: str = "hybrid",
    top_docs: int = 6,
    embed_model=None,
) -> str:
    """Search curated knowledge via hybrid (FTS5 + sqlite-vec), graph (PPR), or fts."""
    cfg = load_kb_config()
    if not cfg["db_path"].exists():
        return "Knowledge index not built yet. Run: python claude-brain/lib/knowledge_index.py sync"

    conn = connect_kb(cfg["db_path"])
    try:
        q_toks = [t for t in _TOK_RE.findall((query or "").lower()) if t not in STOP]
        if not q_toks:
            return f"No searchable keywords in '{query}'."

        where_extra = ""
        params_extra: list = []
        if source:
            where_extra += " AND p.source = ?"
            params_extra.append(source)
        if domain:
            where_extra += " AND p.domain = ?"
            params_extra.append(domain)

        fts_q = " OR ".join(f'"{t}"' for t in q_toks[:10])
        fts_rows = conn.execute(
            f"""SELECT p.id, p.source, p.rel_path, p.domain, p.sec_idx, p.heading, p.title, p.content
                FROM kb_passages_fts
                JOIN kb_passages p ON p.id = kb_passages_fts.rowid
                WHERE kb_passages_fts MATCH ?{where_extra}
                ORDER BY bm25(kb_passages_fts) LIMIT 40""",
            (fts_q, *params_extra),
        ).fetchall()

        if mode == "graph":
            return _search_ppr(conn, query, q_toks, fts_rows, source, domain, top_docs)

        sem_rows = []
        if mode == "hybrid" and embed_model is not None:
            try:
                import numpy as np
                qv = np.asarray(embed_model.encode(query), dtype=np.float32).tobytes()
                raw_sem = conn.execute(
                    f"""SELECT v.rowid AS id, v.distance, p.source, p.rel_path, p.domain,
                               p.sec_idx, p.heading, p.title, p.content
                        FROM kb_vec v
                        JOIN kb_passages p ON p.id = v.rowid
                        WHERE v.embedding MATCH ? AND k = 80{where_extra}
                        ORDER BY v.distance""",
                    (qv, *params_extra),
                ).fetchall()[:40]
                sem_rows = [dict(r, sim=float(1.0 - r["distance"] / 2.0)) for r in raw_sem]
            except Exception:
                sem_rows = []

        if not fts_rows and not sem_rows:
            return f"No knowledge matches found for '{query}'."

        # Reciprocal Rank Fusion (RRF)
        scores: dict[int, float] = {}
        meta: dict[int, dict] = {}
        for rank, r in enumerate(fts_rows, 1):
            pid = r["id"]
            scores[pid] = scores.get(pid, 0.0) + 1.0 / (60 + rank)
            meta[pid] = dict(r)
        for rank, r in enumerate(sem_rows, 1):
            pid = r["id"]
            scores[pid] = scores.get(pid, 0.0) + 1.0 / (60 + rank)
            if pid not in meta:
                meta[pid] = dict(r)
            else:
                meta[pid]["sim"] = r["sim"]

        if sem_rows:
            best_sim = max(r["sim"] for r in sem_rows)
            conf = "high" if best_sim >= CRAG_HIGH_SIM else ("ambiguous" if best_sim >= CRAG_LOW_SIM else "low")
            if conf == "low" and not fts_rows:
                return f"Confidence: low (best sim={best_sim:.3f}). No reliable knowledge match for '{query}'."
            conf_line = f"Confidence: {conf} (best sim={best_sim:.3f})"
        else:
            conf_line = "Mode: FTS5 keyword BM25"

        # Group by document, sort sections in original document order (OP-RAG)
        by_doc: dict[str, list[dict]] = collections.defaultdict(list)
        doc_score: dict[str, float] = {}
        for pid, sc in sorted(scores.items(), key=lambda x: x[1], reverse=True)[:35]:
            row = meta[pid]
            row["rrf"] = sc
            fkey = f"{row['source']}:{row['rel_path']}"
            by_doc[fkey].append(row)
            doc_score[fkey] = max(doc_score.get(fkey, 0.0), sc)

        lines = [f"## Knowledge Search Results ({min(len(doc_score), top_docs)} documents)", conf_line, ""]
        for fkey, _ in sorted(doc_score.items(), key=lambda x: x[1], reverse=True)[:top_docs]:
            secs = sorted(by_doc[fkey], key=lambda x: x["sec_idx"])[:3]
            first = secs[0]
            sim_tag = f", sim={max((s.get('sim', 0.0) for s in secs)):.3f}" if any("sim" in s for s in secs) else ""
            lines.append(f"### [{first['source']}] {first['rel_path']} — {first['title']} (domain={first['domain']}{sim_tag})")
            for s in secs:
                snippet = " ".join(s["content"].split())[:420]
                lines.append(f"  - **{s['heading']}**: {snippet}")
            lines.append("")
        lines.append("Tip: Use get_knowledge_page(path) with `source:rel_path` (e.g. `memory:feedback/...`) to read the full page.")
        return "\n".join(lines)
    finally:
        conn.close()


def _search_ppr(conn, query: str, q_toks: list[str], fts_rows: list, source: str | None, domain: str | None, top_docs: int) -> str:
    ent_seeds: dict[int, float] = {}
    for t in q_toks[:10]:
        for row in conn.execute(
            "SELECT id, idf FROM kb_entities WHERE key IN (?, ?, ?, ?)",
            (f"kw:{t}", f"tag:{t}", f"link:{t}", f"expert:{t}"),
        ).fetchall():
            ent_seeds[row["id"]] = ent_seeds.get(row["id"], 0.0) + float(row["idf"])

    if not fts_rows and not ent_seeds:
        return f"No graph matches found for '{query}'."

    p_adj: dict[int, list[tuple[int, float]]] = collections.defaultdict(list)
    e_adj: dict[int, list[tuple[int, float]]] = collections.defaultdict(list)
    p_deg: dict[int, float] = collections.defaultdict(float)
    e_deg: dict[int, float] = collections.defaultdict(float)
    for pid, eid, w in conn.execute("SELECT passage_id, entity_id, weight FROM kb_edges").fetchall():
        p_adj[pid].append((eid, w))
        e_adj[eid].append((pid, w))
        p_deg[pid] += w
        e_deg[eid] += w

    p_seed = {r["id"]: 1.0 / (i + 2.0) for i, r in enumerate(fts_rows[:20], 1)}
    tot = sum(p_seed.values()) + sum(ent_seeds.values())
    p_seed = {k: v / tot for k, v in p_seed.items()}
    e_seed = {k: v / tot for k, v in ent_seeds.items()}
    p_sc, e_sc = dict(p_seed), dict(e_seed)
    damping = 0.85

    for _ in range(15):
        ne = {k: (1.0 - damping) * v for k, v in e_seed.items()}
        for pid, sc in p_sc.items():
            deg = p_deg.get(pid)
            if deg and sc >= 1e-7:
                f = damping * sc / deg
                for eid, w in p_adj[pid]:
                    ne[eid] = ne.get(eid, 0.0) + f * w
        np_ = {k: (1.0 - damping) * v for k, v in p_seed.items()}
        for eid, sc in ne.items():
            deg = e_deg.get(eid)
            if deg and sc >= 1e-7:
                f = damping * sc / deg
                for pid, w in e_adj[eid]:
                    np_[pid] = np_.get(pid, 0.0) + f * w
        p_sc, e_sc = np_, ne

    top_pids = [pid for pid, _ in sorted(p_sc.items(), key=lambda x: x[1], reverse=True)[:40]]
    ph = ",".join("?" for _ in top_pids)
    p_map = {
        r["id"]: dict(r)
        for r in conn.execute(f"SELECT * FROM kb_passages WHERE id IN ({ph})", top_pids).fetchall()
    }

    by_doc: dict[str, list[dict]] = collections.defaultdict(list)
    doc_best: dict[str, float] = {}
    for pid in top_pids:
        r = p_map.get(pid)
        if not r:
            continue
        if source and r["source"] != source:
            continue
        if domain and r["domain"] != domain:
            continue
        fkey = f"{r['source']}:{r['rel_path']}"
        by_doc[fkey].append(r)
        doc_best[fkey] = max(doc_best.get(fkey, 0.0), p_sc[pid])

    bridges = [
        conn.execute("SELECT key FROM kb_entities WHERE id = ?", (eid,)).fetchone()[0]
        for eid, _ in sorted(e_sc.items(), key=lambda x: x[1], reverse=True)[:8]
    ]
    lines = [
        f"## Knowledge Graph Results ({min(len(doc_best), top_docs)} connected documents)",
        f"Bridge entities: {', '.join(bridges)}",
        "",
    ]
    for fkey, sc in sorted(doc_best.items(), key=lambda x: x[1], reverse=True)[:top_docs]:
        secs = sorted(by_doc[fkey], key=lambda x: x["sec_idx"])[:3]
        first = secs[0]
        lines.append(f"### [{first['source']}] {first['rel_path']} — {first['title']} (ppr={sc:.5f})")
        for s in secs:
            lines.append(f"  - **{s['heading']}**: {' '.join(s['content'].split())[:380]}")
        lines.append("")
    return "\n".join(lines)


def get_page(path_spec: str) -> str:
    """Safely read a full Markdown page inside configured knowledge roots.
    Accepts `source:rel_path` (e.g. `memory:feedback/...`) or a path inside a root."""
    cfg = load_kb_config()
    spec = (path_spec or "").strip().strip('"').strip("'")
    if not spec:
        return "Error: empty path."

    roots: dict[str, pathlib.Path] = {}
    for name, s in cfg["sources"].items():
        r = pathlib.Path(s["root"]).expanduser()
        if not r.is_absolute():
            r = (REPO_ROOT / r).resolve()
        else:
            r = r.resolve()
        if r.exists():
            roots[name.lower()] = r

    candidates: list[pathlib.Path] = []
    if ":" in spec and spec.split(":", 1)[0].lower() in roots:
        src, rel = spec.split(":", 1)
        candidates.append((roots[src.lower()] / rel.lstrip("/\\")).resolve())
    else:
        p = pathlib.Path(spec)
        if p.is_absolute():
            candidates.append(p.resolve())
        else:
            for r in roots.values():
                candidates.append((r / spec).resolve())

    for cand in candidates:
        for src_name, r in roots.items():
            try:
                cand.relative_to(r)
            except ValueError:
                continue
            if cand.is_file() and cand.suffix.lower() == ".md":
                txt = cand.read_text(encoding="utf-8", errors="replace")
                if len(txt) > 25000:
                    txt = txt[:25000] + f"\n\n...[truncated {len(txt) - 25000} chars]"
                return f"## [{src_name}] {cand.relative_to(r).as_posix()}\n\n{txt}"
    return f"Knowledge page not found (or outside allowed roots): {path_spec}"


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Unified SQLite knowledge index (FTS5 + sqlite-vec + PPR).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sync")
    s.add_argument("--no-embed", action="store_true")
    q = sub.add_parser("search")
    q.add_argument("query")
    q.add_argument("--source", default=None)
    q.add_argument("--domain", default=None)
    q.add_argument("--mode", default="hybrid", choices=("hybrid", "graph", "fts"))
    args = ap.parse_args(argv)

    if args.cmd == "sync":
        res = sync(embed=not args.no_embed)
        print(json.dumps(res, indent=2))
        return 0

    model = None
    if args.mode == "hybrid":
        try:
            from sentence_transformers import SentenceTransformer
            model = SentenceTransformer(load_kb_config()["model_name"])
        except Exception:
            model = None
    print(search(args.query, source=args.source, domain=args.domain, mode=args.mode, embed_model=model))
    return 0


if __name__ == "__main__":
    sys.exit(main())
