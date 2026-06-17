/// Query cache (Phase 1a): persistent cache based on JSONL append + in-memory HashMap index.
///
/// File location: `~/.arag/kb/<name>/cache/queries.jsonl`
/// Cache key specification:
///   semantic  → "sem|<query_norm>|<top_k>|<model>|<index_mtime>"
///   keyword   → "kw|<keywords_sorted>|<top_k>|<index_mtime>"
///   read_chunk→ "rc|<ids_sorted>|<index_mtime>"
use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::fs::{File, OpenOptions};
use std::io::{BufRead, BufReader, Read, Seek, SeekFrom, Write};
use std::path::{Path, PathBuf};

const CACHE_FILE: &str = "queries.jsonl";
const CACHE_DIR: &str = "cache";
/// Suggest compact when file exceeds this size
const COMPACT_SUGGEST_BYTES: u64 = 50 * 1024 * 1024;

/// Cache entry (one JSONL line)
#[derive(Serialize, Deserialize, Clone)]
struct CacheEntry {
    key: String,
    cmd: String,
    index_mtime: u64,
    #[serde(skip_serializing_if = "Option::is_none")]
    model: Option<String>,
    ts: u64,
    hit_count: u32,
    result: serde_json::Value,
}

/// cache stats output
#[derive(Serialize)]
pub struct CacheStats {
    pub tool: &'static str,
    pub kb: String,
    pub total_entries: usize,
    pub file_size_bytes: u64,
    pub unique_keys: usize,
    pub stale_entries: usize,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub compact_suggested: Option<bool>,
}

/// Query cache: key → file byte offset in-memory index
pub struct QueryCache {
    path: PathBuf,
    /// key → byte offset of that line in the file
    index: HashMap<String, u64>,
    /// current end-of-file byte position (for append tracking)
    file_size: u64,
}

/// Get mtime of arag_index.json (second-level unix timestamp), returns 0 on failure
pub fn get_index_mtime(index_dir: &str) -> u64 {
    Path::new(index_dir)
        .join("arag_index.json")
        .metadata()
        .ok()
        .and_then(|m| m.modified().ok())
        .and_then(|t| t.duration_since(std::time::UNIX_EPOCH).ok())
        .map(|d| d.as_secs())
        .unwrap_or(0)
}

fn now_epoch() -> u64 {
    std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .unwrap_or_default()
        .as_secs()
}

/// Build cache key for semantic_search
pub fn semantic_key(query: &str, top_k: usize, model: &str, index_mtime: u64) -> String {
    // Unicode NFC normalization: simple trim instead (no unicode-normalization dependency)
    let q = query.trim();
    format!("sem|{}|{}|{}|{}", q, top_k, model, index_mtime)
}

/// Build cache key for keyword_search
pub fn keyword_key(keywords: &[String], top_k: usize, index_mtime: u64) -> String {
    let mut sorted = keywords.to_vec();
    sorted.sort();
    format!("kw|{}|{}|{}", sorted.join(","), top_k, index_mtime)
}

/// Build cache key for read_chunk
pub fn read_chunk_key(chunk_ids: &[String], index_mtime: u64) -> String {
    let mut sorted = chunk_ids.to_vec();
    sorted.sort();
    format!("rc|{}|{}", sorted.join(","), index_mtime)
}

/// Build cache key for hybrid search
pub fn hybrid_key(
    query: &str,
    top_k: usize,
    model: &str,
    personalized: bool,
    bm25_weight: f64,
    sem_weight: f64,
    index_mtime: u64,
) -> String {
    let q = query.trim();
    let p = if personalized { 1 } else { 0 };
    format!("hy|{}|{}|{}|{}|{}|{}|{}", q, top_k, model, p, bm25_weight, sem_weight, index_mtime)
}

impl QueryCache {
    /// Open cache (auto-create on first put if not exists), rebuild in-memory index
    pub fn open(index_dir: &str) -> Self {
        let path = Path::new(index_dir).join(CACHE_DIR).join(CACHE_FILE);
        let mut cache = QueryCache {
            path,
            index: HashMap::new(),
            file_size: 0,
        };
        cache.rebuild_index();
        // Large file hint (print to stderr, does not affect main output)
        if cache.file_size > COMPACT_SUGGEST_BYTES {
            eprintln!(
                "  ⚠ Cache file is large ({:.1}MB), consider running arag-cli cache compact",
                cache.file_size as f64 / 1024.0 / 1024.0
            );
        }
        cache
    }

    fn rebuild_index(&mut self) {
        self.index.clear();
        self.file_size = 0;
        if !self.path.exists() {
            return;
        }
        let file = match File::open(&self.path) {
            Ok(f) => f,
            Err(_) => return,
        };
        if let Ok(meta) = self.path.metadata() {
            self.file_size = meta.len();
        }
        let mut reader = BufReader::new(file);
        let mut offset: u64 = 0;
        loop {
            let mut line = String::new();
            match reader.read_line(&mut line) {
                Ok(0) => break,
                Ok(n) => {
                    let trimmed = line.trim();
                    if !trimmed.is_empty() {
                        if let Ok(entry) = serde_json::from_str::<CacheEntry>(trimmed) {
                            // Later entries override earlier ones (keep latest offset)
                            self.index.insert(entry.key.clone(), offset);
                        }
                    }
                    offset += n as u64;
                }
                Err(_) => break,
            }
        }
    }

    /// Query cache. Returns Some(result_json) on hit, None on miss or stale.
    /// Fails silently (no panic).
    pub fn get(&self, key: &str, index_mtime: u64, model: Option<&str>) -> Option<serde_json::Value> {
        let &offset = self.index.get(key)?;
        let mut file = File::open(&self.path).ok()?;
        file.seek(SeekFrom::Start(offset)).ok()?;
        let mut reader = BufReader::new(file);
        let mut line = String::new();
        reader.read_line(&mut line).ok()?;
        let entry: CacheEntry = serde_json::from_str(line.trim()).ok()?;
        // Validate index_mtime
        if entry.index_mtime != index_mtime {
            return None;
        }
        // Validate model (semantic_search only)
        if let Some(m) = model {
            if entry.model.as_deref() != Some(m) {
                return None;
            }
        }
        Some(entry.result)
    }

    /// Append to cache. Write failure is silent, does not affect main query.
    pub fn put(
        &mut self,
        key: String,
        cmd: &str,
        index_mtime: u64,
        model: Option<String>,
        result: &serde_json::Value,
    ) {
        // Result validity check: results field must be an array (or result field exists)
        let valid = result.get("results").map(|v| v.is_array()).unwrap_or(true);
        if !valid {
            return;
        }
        let entry = CacheEntry {
            key: key.clone(),
            cmd: cmd.to_string(),
            index_mtime,
            model,
            ts: now_epoch(),
            hit_count: 1,
            result: result.clone(),
        };
        let line = match serde_json::to_string(&entry) {
            Ok(l) => l,
            Err(_) => return,
        };
        // Ensure cache directory exists
        if let Some(parent) = self.path.parent() {
            if std::fs::create_dir_all(parent).is_err() {
                return;
            }
        }
        let mut file = match OpenOptions::new().create(true).append(true).open(&self.path) {
            Ok(f) => f,
            Err(_) => return,
        };
        let line_with_nl = format!("{}\n", line);
        let byte_len = line_with_nl.len() as u64;
        let offset = self.file_size;
        if file.write_all(line_with_nl.as_bytes()).is_ok() {
            self.index.insert(key, offset);
            self.file_size += byte_len;
        }
    }

    /// Statistics
    pub fn stats(&self, kb_name: &str) -> CacheStats {
        let unique_keys = self.index.len();
        let total_entries = self.count_total_entries();
        let stale = total_entries.saturating_sub(unique_keys);
        CacheStats {
            tool: "cache_stats",
            kb: kb_name.to_string(),
            total_entries,
            file_size_bytes: self.file_size,
            unique_keys,
            stale_entries: stale,
            compact_suggested: if self.file_size > COMPACT_SUGGEST_BYTES {
                Some(true)
            } else {
                None
            },
        }
    }

    fn count_total_entries(&self) -> usize {
        if !self.path.exists() {
            return 0;
        }
        let file = match File::open(&self.path) {
            Ok(f) => f,
            Err(_) => return 0,
        };
        BufReader::new(file)
            .lines()
            .filter_map(|l| l.ok())
            .filter(|l| {
                let t = l.trim();
                !t.is_empty() && serde_json::from_str::<serde_json::Value>(t).is_ok()
            })
            .count()
    }

    /// Deduplicate compact: rewrite file, keep only the last entry per key (latest)
    pub fn compact(&mut self) {
        if !self.path.exists() {
            return;
        }
        let mut content = String::new();
        {
            let mut file = match File::open(&self.path) {
                Ok(f) => f,
                Err(_) => return,
            };
            let _ = file.read_to_string(&mut content);
        }
        // Collect sequentially, later entries override earlier ones
        let mut ordered: Vec<CacheEntry> = Vec::new();
        let mut seen: HashMap<String, usize> = HashMap::new();
        for line in content.lines() {
            let t = line.trim();
            if t.is_empty() {
                continue;
            }
            if let Ok(entry) = serde_json::from_str::<CacheEntry>(t) {
                match seen.get(&entry.key).copied() {
                    Some(idx) => ordered[idx] = entry,
                    None => {
                        seen.insert(entry.key.clone(), ordered.len());
                        ordered.push(entry);
                    }
                }
            }
        }
        // Write temp file then rename
        let tmp = self.path.with_extension("jsonl.tmp");
        let mut out = match File::create(&tmp) {
            Ok(f) => f,
            Err(_) => return,
        };
        for entry in &ordered {
            if let Ok(line) = serde_json::to_string(entry) {
                let _ = writeln!(out, "{}", line);
            }
        }
        let _ = std::fs::rename(&tmp, &self.path);
        self.rebuild_index();
    }

    /// Clear cache file
    pub fn clear(&mut self) {
        let _ = std::fs::remove_file(&self.path);
        self.index.clear();
        self.file_size = 0;
    }
}
