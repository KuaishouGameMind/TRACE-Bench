# Arag CLI

High-performance Agent RAG search tool providing keyword search, semantic search, chunk reading, and more.

## Requirements

- Rust 1.75+ (required when building from source)
- **No Python dependencies** (since v0.4.0, embedding is fully handled via HTTP API)
- **markitdown** (optional, required for `build-index --input-dir`): `pip install 'markitdown[all]'`

## Installation

### For Agent (Recommended)

Send the following prompt to your Agent to auto-install:

> Please help me install the arag-cli tool:
> - Linux/macOS: run `curl -sSL <INSTALL_URL>/install.sh | bash`
> - Windows: download and run `<INSTALL_URL>/install.bat`
>
> After installation, run `arag-cli health` to verify.

The script automatically: downloads the source package, detects/installs Rust, installs markitdown, compiles, installs to `~/.cargo/bin/`, installs the Skill to `~/.agents/skills/arag-cli/`.

### Manual Build

```bash
# Install Rust (if not already installed)
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh
source ~/.cargo/env

# Build
cd arag/arag-rust
cargo build --release

# Link to PATH (only needed once)
ln -sf "$(pwd)/target/release/arag-cli" ~/.cargo/bin/arag-cli
```

## Usage

All commands default to the active knowledge base (`~/.arag/kb/<active_kb>/`), which can be overridden via `--kb <name>` or `-i/--index-dir`.

### Keyword Search

```bash
arag-cli keyword-search "warrior" "skill" -k 5
```

```json
{
  "tool": "keyword_search",
  "query": { "keywords": ["warrior", "skill"], "top_k": 5 },
  "results": [
    {
      "chunk_id": "1850",
      "score": 10.5857,
      "snippet": "Unique appearance: a giant sword glowing with orange-red light | Sequence 9 Warrior: ...",
      "matched_keywords": ["warrior"]
    }
  ],
  "meta": { "total_results": 5, "search_time_ms": 522, "retrieved_tokens": 414 }
}
```

### Semantic Search

```bash
arag-cli semantic-search "What are the sequences of the Warrior pathway" -k 5
```

### Read Chunk

```bash
arag-cli read-chunk "1850"
```

### Build Index

```bash
# Requires markitdown: pip install 'markitdown[all]'
arag-cli build-index --input-dir ./data/raw
```

Supports arbitrary file formats (auto-converted via markitdown):

| Format | Processing |
|--------|------------|
| `.md` / `.txt` | Native read (no subprocess) |
| `.csv` / `.tsv` | Native CSV parsing |
| PDF / DOCX / XLSX / PPTX / HTML / XML / EPUB | markitdown subprocess conversion |
| Images (OCR) / Audio (transcription) / ZIP | markitdown subprocess conversion |
| `.exe` / `.dll` / `.mp4` / `.rar` etc. | Auto-skipped |

**Chunk Strategy (structure-aware splitting):**
- Markdown structure parsing: heading / paragraph / table / code_block / list
- Tables and code blocks are atomic units, never truncated
- Each chunk prefix injects the current heading chain (`[H1 > H2]`)
- Large tables auto-converted to natural language descriptions

**Optional Parameters:**

| Parameter | Description | Default |
|-----------|-------------|---------|
| `--mode` | Build mode: replace (full rebuild) / append (add new) / update (incremental) | replace |
| `--chunk-size` | Chunk size (characters) | 800 |
| `--chunk-overlap` | Chunk overlap characters | 100 |
| `--batch-size` | Embedding encoding batch size | 64 |
| `--markitdown-timeout` | Single file conversion timeout (seconds) | 120 |
| `--jobs` | Maximum markitdown concurrency | 8 |

**`--mode` Description**:
- `replace` (default): Full index rebuild, generates/overwrites `manifest.json`
- `append`: Append new content, chunk IDs use `u_<n>` format, does not modify existing chunks
- `update`: Auto-detect changes based on file `mtime/size` diff, delete old chunks and rebuild (requires existing manifest.json)

#### Method 3: Build from Existing chunks.json

```bash
arag-cli build-index -c chunks.json
```

`chunks.json` format:

```json
[
  {"id": "0", "text": "Chunk content..."},
  {"id": "1", "text": "Chunk content..."}
]
```

### Inspect Index

```bash
arag-cli inspect-index
```

### Health Check

```bash
arag-cli health
```

Output includes version, tool list, index status, embedding backend config (base_url + model), and markitdown availability (available + version).

### Multi-KB Management

```bash
# List all knowledge bases (* marks the active one)
arag-cli kb list

# Switch active knowledge base
arag-cli kb use <name>

# Create a new knowledge base
arag-cli kb create my-kb

# View knowledge base details
arag-cli kb info

# Remove a knowledge base
arag-cli kb remove old-kb

# Rename a knowledge base
arag-cli kb rename old-name new-name
```

Knowledge bases are stored at `~/.arag/kb/<name>/`, and the active KB is recorded in `~/.arag/active_kb`.

The legacy `~/.arag/index/` is auto-migrated to `~/.arag/kb/default/` on first run.

### Auto Update (Tool Version)

```bash
# Check and update to the latest version
arag-cli update

# Force reinstall (executes even when versions match)
arag-cli update --force
```

### Scheduled KB Auto-Update (New in v0.7.0)

Enable auto-update when building the index, then use the `daemon` command to run a persistent monitor that triggers incremental updates on schedule:

```bash
# 1. Build initial index and enable auto-update (every 60 minutes)
arag-cli build-index --input-dir /path/to/docs --mode replace \
    --auto-update --auto-update-interval 60

# 2. Start the daemon (persistent, scans all configured KBs)
arag-cli daemon

# Run in background (via nohup)
nohup arag-cli daemon > /tmp/arag-daemon.log 2>&1 &

# Disable auto-update
arag-cli build-index --input-dir /path/to/docs --mode update --no-auto-update
```

**How it works**:
- `--auto-update` writes config (interval, input_dir) to the `auto_update` field in `manifest.json`
- `daemon` scans all KBs under `~/.arag/kb/`, finds those with `auto_update.enabled=true`, and triggers subprocess `build-index --mode update` on their respective intervals
- After each run, `last_run_ts` and `last_status` are written back to the manifest for diagnostics

### Output Tool Schema

```bash
arag-cli schema
arag-cli schema --tool keyword_search
```

### Global Parameters

| Parameter | Description |
|-----------|-------------|
| `--kb <name>` | Specify knowledge base name (`~/.arag/kb/<name>/`) |
| `-i, --index-dir <PATH>` | Directly specify index directory (higher priority than --kb) |
| `--format <json\|text>` | Output format, default `json` |
| `--session <PATH>` | Session file path |

**KB Resolution Priority**: `--index-dir` > `--kb` > `active_kb file` > `"default"`

## Environment Variables

| Variable | Description |
|----------|-------------|
| `ARAG_INDEX_DIR` | Index directory (overridable by `-i`, highest priority) |
| `ARAG_KB` | Knowledge base name (overridable by `--kb`) |
| `ARAG_SESSION` | Session file path |
| `ARAG_EMBEDDING_BASE_URL` | Embedding API address (required, no built-in default) |
| `ARAG_EMBEDDING_MODEL` | Embedding model name (overrides built-in default) |
| `ARAG_EMBEDDING_API_KEY` | Embedding API key (required) |

## Performance

Test environment: 12,462 Chunks, 158,286 sentences, 384-dim embeddings

> Note: End-to-end timings are auto-sampled by `scripts/bench.py` (warmup 1, N=5 median, `/usr/bin/time -v` timing); criterion bench only covers BM25/tokenizer/chunker internal micro-benchmarks.

| Command | Python (Legacy) | <!--BENCH:version-->Rust (v1.1.1)<!--/BENCH:version--> |
|---------|--------|------|
| schema | 7.19s | <!--BENCH:schema-->0.000ms<!--/BENCH:schema--> |
| health | 7.42s | <!--BENCH:health-->160ms<!--/BENCH:health--> |
| keyword-search (e2e) | 7.96s | <!--BENCH:kw_e2e-->160ms<!--/BENCH:kw_e2e--> |
| keyword-search (pure search) | 766ms | <!--BENCH:kw_pure-->503ms<!--/BENCH:kw_pure--> |
| semantic-search (e2e) | - | <!--BENCH:sem_e2e-->0.000ms<!--/BENCH:sem_e2e--> † |
| read-chunk | - | <!--BENCH:read_chunk-->0.000ms<!--/BENCH:read_chunk--> |
| Peak Memory | ~1.2 GB | <!--BENCH:mem-->~110 MB<!--/BENCH:mem--> |
| Binary Size | ~300 MB | <!--BENCH:binary-->5.1 MB<!--/BENCH:binary--> |

† Includes embedding API network latency (measured on intranet)

## Architecture

```
src/
├── main.rs           # CLI entry point, Clap command routing (17 subcommands)
├── bm25.rs           # BM25 search engine + snippet extraction
├── cache.rs          # Query cache (JSONL append-write + in-memory index)
├── chunker.rs        # Structure-aware chunking (Markdown parsing/block aggregation/markitdown integration)
├── markitdown.rs     # markitdown subprocess wrapper (file format conversion)
├── index.rs          # Index loading (JSON + binary embeddings) + model_name validation
├── kb.rs             # Multi-KB lifecycle management (directory/activation/migration)
├── manifest.rs       # KB file manifest (mtime/size diff, append/update incremental support)
├── tokenizer.rs      # Token counting and truncation
├── embedding.rs      # Embedding entry point (calls HTTP API)
├── embedding_api.rs  # HTTP Embedding client (ureq, exponential backoff retry)
├── config.rs         # Embedding config (base_url / model / api_key via env)
├── error.rs          # Error code definitions
├── output.rs         # JSON output
├── session.rs        # AgentContext persistence
├── history.rs        # Query history (JSONL append-write + followup inference)
├── neighbors.rs      # Snippet neighbor expansion (adjacent chunks in same file)
├── notes.rs          # Chunk annotation storage (Markdown files)
├── profile.rs        # User profile aggregation (hot/cold chunks, clustering, blind spots, adoption rate)
├── search/           # Hybrid search module
│   ├── hybrid.rs      # BM25 + semantic RRF fusion
│   └── adaptive.rs    # Personalization config and adaptive scoring
└── commands/         # 17 subcommand implementations
    ├── common.rs      # Shared utilities (download/extract/version comparison)
    ├── keyword_search.rs
    ├── semantic_search.rs
    ├── read_chunk.rs
    ├── build_index.rs
    ├── inspect_index.rs
    ├── health.rs
    ├── schema.rs
    ├── update.rs
    ├── kb.rs
    ├── daemon.rs
    ├── cache.rs
    ├── history.rs
    ├── profile.rs
    ├── note.rs
    ├── pin.rs
    ├── search.rs
    └── lint.rs
```

## API Service

The `api/` directory contains a FastAPI HTTP service that wraps all `arag-cli` commands as REST endpoints via async subprocess calls.

### Architecture

```
api/
├── app/
│   ├── main.py           # FastAPI entry: middleware, route registration, /health, global exceptions
│   ├── api/v1/arag.py    # REST endpoint definitions (/arag/*)
│   ├── tools/arag_cli.py # Async subprocess wrapper: calls arag-cli binary via asyncio
│   ├── schemas/arag.py   # Pydantic request/response models
│   └── core/             # Configuration & logging
├── Dockerfile            # Multi-stage build: compiles Rust binary, then installs Python dependencies
├── start.sh              # uvicorn startup script
├── requirements.txt      # Python dependencies
└── tests/                # API tests
```

### How It Works

`app/tools/arag_cli.py` invokes `arag-cli --format json <subcommand>` via `asyncio.create_subprocess_exec`, parses the stdout JSON, and returns it. The API layer handles:

- **Request validation** (Pydantic models)
- **Unified response format** (`AragResponse`: code / data / text / message / request_id)
- **Timing logs** (JSONL format) and **error-to-HTTP mapping** (408 timeout / 503 runtime error)

All endpoints support `?format=text` to convert results into LLM-readable text.

### Endpoint Mapping

| Category | HTTP Endpoints | CLI Commands |
|----------|---------------|--------------|
| **Search** | `POST /arag/keyword-search`, `POST /arag/semantic-search`, `POST /arag/search` | `keyword-search`, `semantic-search`, `search` |
| **Read** | `POST /arag/read-chunk` | `read-chunk` |
| **Annotation** | `POST /arag/note` (action: add/show/list/remove/export) | `note` subcommands |
| **KB Ops** | `POST /arag/pin`, `GET /arag/pin-candidates`, `POST /arag/lint`, `POST /arag/cache` | `pin`, `pin-candidates`, `lint`, `cache` |
| **Diagnostics** | `GET /arag/history`, `GET /arag/profile`, `GET /arag/health` | `history`, `profile`, `health` |
| **Service** | `GET /health` | Aggregates service status + CLI health |

### Startup

```bash
cd api && pip install -r requirements.txt
# Ensure arag-cli is in PATH and ARAG_EMBEDDING_* env vars are set
./start.sh   # listens on 0.0.0.0:8080 by default
```

### Docker

```bash
docker build -f api/Dockerfile .
docker run -p 8080:8080 <image>
```

## License

MIT
