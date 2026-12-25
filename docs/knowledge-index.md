# Unified SQLite Knowledge Index (FTS5 + `sqlite-vec` + Graph)

`claude-brain` now includes a **built-in local knowledge index** (`claude-brain/lib/knowledge_index.py` → `claude-brain/knowledge.db`) exposed directly through the same `brain-server` MCP (`search_knowledge` and `get_knowledge_page`).

This replaces the earlier optional GBrain (Bun + PGLite + Ollama HTTP daemon) architecture with **zero extra services**:

- **One local SQLite stack:** `claude-brain.db` (conversation history) + `knowledge.db` (curated Markdown corpora such as `memory/` and your own notes/wiki).
- **Three search modes:**
  - `mode="hybrid"` (default): SQLite FTS5 BM25 keyword search + `sqlite-vec` 768-dim cosine vector search, fused with Reciprocal Rank Fusion (RRF) and grouped by document in original section order.
  - `mode="graph"`: Bipartite passage–entity Personalized PageRank connecting `[[wikilinks]]`, relative `.md` links, folders, tags, and key terms.
  - `mode="fts"`: Instant keyword search with zero model load.
- **Shared local embeddings:** Reuses `BAAI/bge-base-en-v1.5` via `sentence-transformers` (already installed by `claude-brain/requirements.txt`). No Ollama, no Bun, no Postgres/PGLite, no daemon port locks, no API keys.
- **Safe page reader:** `get_knowledge_page(path)` reads full Markdown pages strictly confined to your configured `knowledge_index.sources` roots.

## Set it up

1. Install Python dependencies (already done during `/onboard`):
   ```bash
   python3 -m pip install -r claude-brain/requirements.txt
   ```
2. Configure your Markdown sources in `claude-brain/config.yaml` (if omitted, it automatically indexes this repo's `memory/` folder):
   ```yaml
   knowledge_index:
     db_path: "claude-brain/knowledge.db"
     sources:
       memory:
         root: "memory"
         dirs: [""]
       # Optional second corpus (e.g. a personal wiki or Obsidian vault):
       # wiki:
       #   root: "/path/to/your/wiki"
       #   dirs: [""]
   ```
3. Build or incrementally refresh the index:
   ```bash
   python3 claude-brain/lib/knowledge_index.py sync
   ```
   Unchanged files are skipped by `(mtime_ns, size)` in under a second; only new or edited Markdown files are re-chunked and re-embedded.

## Query from CLI or Claude Code

From the terminal:
```bash
python3 claude-brain/lib/knowledge_index.py search "your query" --mode hybrid
python3 claude-brain/lib/knowledge_index.py search "your query" --mode graph
python3 claude-brain/lib/knowledge_index.py search "your query" --mode fts
```

Inside Claude Code (via `brain-server` MCP):
- `search_knowledge(query, source=None, domain=None, mode="hybrid", top_docs=6)`
- `get_knowledge_page(path)` — e.g. `memory:feedback/never_commit_without_permission.md`

## Database maintenance

- **Memory-mapped reads:** `brain-server` sets `PRAGMA mmap_size` automatically for fast vector scans.
- **Vacuum empty transcript rows:** If historical imports left blank rows in `claude-brain.db`, run a WAL-safe online backup + cleanup:
  ```bash
  python3 claude-brain/scripts/vacuum_empty_transcripts.py --dry-run
  python3 claude-brain/scripts/vacuum_empty_transcripts.py --apply
  ```
- **Bi-temporal decisions:** `claude-brain/lib/decisions_temporal.py migrate` adds `invalidated_at` / `superseded_by` columns to `decisions` so newer decisions can supersede older ones without deleting history.
