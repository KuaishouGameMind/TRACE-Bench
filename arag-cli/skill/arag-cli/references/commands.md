# arag-cli Command Reference

## Core Commands

| Command | Description |
|---------|-------------|
| `arag-cli keyword-search <keywords> [-k top_k]` | BM25 keyword search, supports cache/history/neighbor expansion |
| `arag-cli semantic-search <query> [-k top_k]` | Semantic vector search, supports cache/history/neighbor expansion |
| `arag-cli search <query> [-k top_k] [--no-personalize] [--bm25-weight 0.4] [--sem-weight 0.6]` | Hybrid search (BM25+semantic RRF fusion+personalized ranking), supports cache/neighbor expansion |
| `arag-cli read-chunk <chunk_id> [chunk_id...]` | Read one or more chunk contents, supports cache/history/neighbor expansion |
| `arag-cli build-index --input-dir <path> [--mode replace\|append\|update]` | Build/incrementally update index |
| `arag-cli inspect-index` | Inspect index status |
| `arag-cli health` | Health check |
| `arag-cli schema [--tool name]` | Output tool JSON Schema |
| `arag-cli setup <preset>` | Install pre-built knowledge base to kb/<preset>/ |
| `arag-cli update [--force]` | Auto-update to latest version |
| `arag-cli kb <subcommand>` | Manage multiple knowledge bases |
| `arag-cli daemon [--index-root <path>]` | Scheduled auto-update daemon |
| `arag-cli cache <stats\|clear\|compact>` | Query cache management |
| `arag-cli history [--last N] [--grep STR]` | Query history viewing and statistics |
| `arag-cli profile [--hot-chunks N] [--cold-chunks] [--blind-spots] [--adoption-rate]` | User profile aggregation |
| `arag-cli note add <chunk_id> [--text STR \| --file FILE]` | Add/update chunk annotation |
| `arag-cli note show <chunk_id>` | View chunk annotation |
| `arag-cli note list` | List all annotated chunks |
| `arag-cli note remove <chunk_id>` | Remove chunk annotation |
| `arag-cli note export` | Export all annotations as JSON |
| `arag-cli pin --query <STR> --answer-md <FILE>` | Pin high-quality answer into knowledge base |
| `arag-cli pin-candidates [--top N]` | View pin-worthy candidates (read-only) |
| `arag-cli lint [--chunk-size 500] [--stale-months 6] [--issues-only]` | Knowledge base health check (7 checks: orphan chunks / low adoption / duplicates / stale / drift / oversized / blind spots) |

## Multi-KB Management (kb Command)

```bash
arag-cli kb list                    # List all knowledge bases with activation status
arag-cli kb use <name>              # Switch active knowledge base
arag-cli kb create <name>           # Create new knowledge base directory
arag-cli kb remove <name>           # Remove knowledge base (requires confirmation)
arag-cli kb info [name]             # View knowledge base details
arag-cli kb rename <old> <new>      # Rename knowledge base
```

Knowledge bases are stored at `~/.arag/kb/<name>/`, and the active KB is recorded in `~/.arag/active_kb`.

## Global Parameters

| Parameter | Description |
|-----------|-------------|
| `--kb <name>` | Specify knowledge base name (`~/.arag/kb/<name>/`) |
| `-i, --index-dir <PATH>` | Directly specify index directory (higher priority than --kb) |
| `--format <json\|text>` | Output format, default `json` |

**Resolution Priority**: `--index-dir` > `--kb` > `active_kb file` > `"default"`

## Usage Examples

```bash
# Keyword search (default active KB)
arag-cli keyword-search "warrior" "skill" -k 5

# Semantic search
arag-cli semantic-search "What are the sequences of the Warrior pathway" -k 5

# Hybrid search (recommended: BM25 + semantic fusion + personalized ranking)
arag-cli search "What are the sequences of the Warrior pathway" -k 10

# Hybrid search (disable personalization)
arag-cli search "warrior skills" -k 10 --no-personalize

# Read single or multiple chunks
arag-cli read-chunk "1850"
arag-cli read-chunk 154 331 404 666 970

# Read chunk and expand 2 neighbors before and after
arag-cli read-chunk 154 --expand-neighbors 2

# Search with neighbor expansion enabled
arag-cli keyword-search "warrior" "skill" -k 5 --expand-neighbors 1

# Search a specific KB
arag-cli --kb <name> keyword-search "boss skill"

# Knowledge base health check
arag-cli lint
arag-cli lint --issues-only --stale-months 3

# Chunk annotations
arag-cli note add 1850 --text "Important reference: Sequence 9-1 overview"
arag-cli note show 1850
arag-cli note list
arag-cli note export

# Pin high-quality answers
arag-cli pin --query "Warrior pathway full sequences" --answer-md answer.md
arag-cli pin-candidates --top 5

# Query cache management
arag-cli cache stats
arag-cli cache compact
arag-cli cache clear

# Query history
arag-cli history --last 20
arag-cli history --grep "warrior" --since 2026-04-01
arag-cli history --format md > history.md
arag-cli history --adoption-rate

# User profile
arag-cli profile --hot-chunks 10
arag-cli profile --blind-spots

# Incrementally append new files to index
arag-cli build-index --input-dir ./new_docs --mode append

# Incremental update based on mtime/size
arag-cli build-index --input-dir ./docs --mode update

# Enable auto-update (write manifest config, trigger every 60 minutes)
arag-cli build-index --input-dir ./docs --mode replace --auto-update --auto-update-interval 60

# Disable auto-update
arag-cli build-index --input-dir ./docs --mode update --no-auto-update

# Start auto-update daemon (persistent, scans all configured KBs)
arag-cli daemon
# Run in background (with systemd or nohup)
nohup arag-cli daemon > /tmp/arag-daemon.log 2>&1 &

# Switch KB
arag-cli kb list
arag-cli kb use <name>
```
