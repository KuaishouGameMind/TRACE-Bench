/// Query history (Phase 1b): permanently append each query/read record, infer adoption relationship on write.
///
/// File location: `~/.arag/kb/<name>/history.jsonl`
/// append-only, never auto-cleared. Fails silently, does not block main query.
use serde::{Deserialize, Serialize};
use std::io::{BufRead, BufReader, Write};
use std::path::{Path, PathBuf};

const HISTORY_FILE: &str = "history.jsonl";
/// Max entries to scan backwards when inferring followup
const FOLLOWUP_SCAN_LIMIT: usize = 20;
/// Max followup delay (milliseconds)
const FOLLOWUP_MAX_DELAY_MS: u64 = 60_000;

/// Record structure for one history.jsonl line
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct HistoryEntry {
    /// RFC3339 timestamp
    pub ts: String,
    /// Command name: semantic_search | keyword_search | read_chunk
    pub cmd: String,

    // ─── Search-type fields ───────────────────────────────────────
    #[serde(skip_serializing_if = "Option::is_none")]
    pub query: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub top_k: Option<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub hit_chunk_ids: Option<Vec<String>>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub hit_count: Option<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub empty: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub cache_hit: Option<bool>,

    // ─── Read/Expand-type fields ──────────────────────────────────
    #[serde(skip_serializing_if = "Option::is_none")]
    pub chunk_ids: Option<Vec<String>>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub expand: Option<bool>,

    // ─── Followup inference (read_chunk entries only) ─────────────────
    #[serde(skip_serializing_if = "Option::is_none")]
    pub followup_to_query: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub followup_delay_ms: Option<u64>,

    /// End-to-end elapsed time (milliseconds)
    pub elapsed_ms: u64,
}

/// History query options
#[derive(Default)]
pub struct HistoryQueryOpts {
    pub last_n: Option<usize>,
    pub grep: Option<String>,
    pub since: Option<String>, // "YYYY-MM-DD"
    pub until: Option<String>,
    pub empty_only: bool,
    /// Reserved: group by adoption chain
    #[allow(dead_code)]
    pub followup_chains: bool,
    /// Reserved: output adoption rate stats only
    #[allow(dead_code)]
    pub adoption_rate_only: bool,
    /// Reserved: replay the Nth history query
    #[allow(dead_code)]
    pub replay: Option<usize>,
}

/// Append a history record (fails silently)
pub fn append(history_path: &Path, entry: &HistoryEntry) {
    if let Some(parent) = history_path.parent() {
        if std::fs::create_dir_all(parent).is_err() {
            return;
        }
    }
    let line = match serde_json::to_string(entry) {
        Ok(l) => l,
        Err(_) => return,
    };
    if let Ok(mut file) = std::fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(history_path)
    {
        let _ = writeln!(file, "{}", line);
    }
}

/// Read last N entries from history file (reverse scan)
fn read_last_n(history_path: &Path, n: usize) -> Vec<HistoryEntry> {
    if !history_path.exists() {
        return vec![];
    }
    let file = match std::fs::File::open(history_path) {
        Ok(f) => f,
        Err(_) => return vec![],
    };
    let mut entries: Vec<HistoryEntry> = Vec::new();
    for line in BufReader::new(file).lines().flatten() {
        let t = line.trim().to_string();
        if t.is_empty() {
            continue;
        }
        if let Ok(e) = serde_json::from_str::<HistoryEntry>(&t) {
            entries.push(e);
        }
    }
    if entries.len() > n {
        entries[entries.len() - n..].to_vec()
    } else {
        entries
    }
}

/// Parse RFC3339 string (our own generated format) to epoch seconds
/// Format is fixed as "YYYY-MM-DDTHH:MM:SSZ"
pub fn rfc3339_to_epoch(s: &str) -> u64 {
    // Remove trailing Z
    let s = s.trim_end_matches('Z');
    let (date_str, time_str) = match s.split_once('T') {
        Some(p) => p,
        None => return 0,
    };
    let mut dp = date_str.splitn(3, '-');
    let y: u64 = dp.next().and_then(|x| x.parse().ok()).unwrap_or(0);
    let mo: u64 = dp.next().and_then(|x| x.parse().ok()).unwrap_or(0);
    let d: u64 = dp.next().and_then(|x| x.parse().ok()).unwrap_or(0);
    let mut tp = time_str.splitn(3, ':');
    let h: u64 = tp.next().and_then(|x| x.parse().ok()).unwrap_or(0);
    let mi: u64 = tp.next().and_then(|x| x.parse().ok()).unwrap_or(0);
    let sec: u64 = tp.next().and_then(|x| x.parse().ok()).unwrap_or(0);

    // Calculate days from 1970-01-01 to YYYY-MM-DD
    let days = days_since_epoch(y, mo, d);
    days * 86400 + h * 3600 + mi * 60 + sec
}

fn is_leap(y: u64) -> bool {
    y % 4 == 0 && (y % 100 != 0 || y % 400 == 0)
}

pub fn days_since_epoch(year: u64, month: u64, day: u64) -> u64 {
    let mut days: u64 = 0;
    for y in 1970..year {
        days += if is_leap(y) { 366 } else { 365 };
    }
    let month_days: [u64; 12] = [
        31,
        if is_leap(year) { 29 } else { 28 },
        31,
        30,
        31,
        30,
        31,
        31,
        30,
        31,
        30,
        31,
    ];
    for m in 0..(month.saturating_sub(1) as usize) {
        days += month_days[m];
    }
    days + day.saturating_sub(1)
}

/// Infer whether read_chunk is a followup to a previous search (called before writing to history)
///
/// Algorithm: scan last 20 history entries backwards, find the most recent search entry.
/// If current time minus its time ≤ 60s and chunk_ids ⊆ hit_chunk_ids, treat as followup.
pub fn infer_followup(
    history_path: &Path,
    chunk_ids: &[String],
    current_epoch: u64,
) -> Option<(String, u64)> {
    let recent = read_last_n(history_path, FOLLOWUP_SCAN_LIMIT);
    // Scan from newest backwards
    for entry in recent.iter().rev() {
        let is_search = entry.cmd == "semantic_search" || entry.cmd == "keyword_search";
        if !is_search {
            continue;
        }
        let query = match &entry.query {
            Some(q) => q.clone(),
            None => continue,
        };
        let hit_ids = match &entry.hit_chunk_ids {
            Some(ids) => ids,
            None => continue,
        };
        let prev_epoch = rfc3339_to_epoch(&entry.ts);
        // Prevent clock regression or invalid timestamp
        if current_epoch < prev_epoch {
            continue;
        }
        let delay_ms = (current_epoch - prev_epoch) * 1000;
        if delay_ms > FOLLOWUP_MAX_DELAY_MS {
            continue;
        }
        // chunk_ids ⊆ hit_chunk_ids
        let is_subset = chunk_ids.iter().all(|id| hit_ids.contains(id));
        if is_subset {
            return Some((query, delay_ms));
        }
    }
    None
}

/// Query history (filter + pagination)
pub fn query_history(history_path: &Path, opts: &HistoryQueryOpts) -> Vec<HistoryEntry> {
    if !history_path.exists() {
        return vec![];
    }
    let file = match std::fs::File::open(history_path) {
        Ok(f) => f,
        Err(_) => return vec![],
    };

    let mut entries: Vec<HistoryEntry> = BufReader::new(file)
        .lines()
        .flatten()
        .filter_map(|line| {
            let t = line.trim().to_string();
            if t.is_empty() {
                return None;
            }
            serde_json::from_str::<HistoryEntry>(&t).ok()
        })
        .filter(|e| {
            // grep filter
            if let Some(grep) = &opts.grep {
                if !e
                    .query
                    .as_deref()
                    .unwrap_or("")
                    .to_lowercase()
                    .contains(&grep.to_lowercase())
                {
                    return false;
                }
            }
            // since filter
            if let Some(since) = &opts.since {
                if e.ts.as_str() < since.as_str() {
                    return false;
                }
            }
            // until filter
            if let Some(until) = &opts.until {
                if e.ts.as_str() > until.as_str() {
                    return false;
                }
            }
            // empty_only
            if opts.empty_only && e.empty != Some(true) {
                return false;
            }
            true
        })
        .collect();

    // last_n
    if let Some(n) = opts.last_n {
        if entries.len() > n {
            let start = entries.len() - n;
            entries = entries[start..].to_vec();
        }
    }

    entries
}

/// Compute search → read adoption chains (search entries with followup)
pub fn followup_chains(history_path: &Path) -> Vec<(HistoryEntry, HistoryEntry)> {
    if !history_path.exists() {
        return vec![];
    }
    let file = match std::fs::File::open(history_path) {
        Ok(f) => f,
        Err(_) => return vec![],
    };
    let all: Vec<HistoryEntry> = BufReader::new(file)
        .lines()
        .flatten()
        .filter_map(|l| serde_json::from_str::<HistoryEntry>(l.trim()).ok())
        .collect();

    let mut chains = Vec::new();
    for i in 0..all.len() {
        if all[i].followup_to_query.is_some() {
            // Find the corresponding search entry backwards
            let follow_query = all[i].followup_to_query.as_deref().unwrap_or("");
            if let Some(search) = all[..i].iter().rev().find(|e| {
                (e.cmd == "semantic_search" || e.cmd == "keyword_search")
                    && e.query.as_deref() == Some(follow_query)
            }) {
                chains.push((search.clone(), all[i].clone()));
            }
        }
    }
    chains
}

/// Compute global adoption rate: searches with followup / total searches
pub fn adoption_rate(history_path: &Path) -> (usize, usize, f64) {
    if !history_path.exists() {
        return (0, 0, 0.0);
    }
    let file = match std::fs::File::open(history_path) {
        Ok(f) => f,
        Err(_) => return (0, 0, 0.0),
    };
    // Read all search entries
    let all: Vec<HistoryEntry> = BufReader::new(file)
        .lines()
        .flatten()
        .filter_map(|l| serde_json::from_str::<HistoryEntry>(l.trim()).ok())
        .collect();

    let total_searches = all
        .iter()
        .filter(|e| e.cmd == "semantic_search" || e.cmd == "keyword_search")
        .count();

    // Count unique search queries with followup from read_chunk entries
    let searches_with_followup = all
        .iter()
        .filter(|e| e.followup_to_query.is_some())
        .filter_map(|e| e.followup_to_query.as_deref())
        .collect::<std::collections::HashSet<_>>()
        .len();

    let rate = if total_searches > 0 {
        searches_with_followup as f64 / total_searches as f64
    } else {
        0.0
    };
    (searches_with_followup, total_searches, rate)
}

/// Count total history entries
pub fn total_count(history_path: &Path) -> usize {
    if !history_path.exists() {
        return 0;
    }
    let file = match std::fs::File::open(history_path) {
        Ok(f) => f,
        Err(_) => return 0,
    };
    BufReader::new(file)
        .lines()
        .flatten()
        .filter(|l| !l.trim().is_empty())
        .count()
}

/// Export history entries as Markdown table
pub fn export_md(entries: &[HistoryEntry]) -> String {
    let mut out = String::new();
    out.push_str("| # | Time | Command | Query/Chunk | Results | Elapsed(ms) |\n");
    out.push_str("|---|------|------|-----------|--------|----------|\n");
    for (i, e) in entries.iter().enumerate() {
        let joined = e.chunk_ids.as_ref().map(|ids| ids.join(","));
        let query_or_ids = e
            .query
            .as_deref()
            .or_else(|| joined.as_deref())
            .unwrap_or("-")
            .to_string();
        let query_or_ids = if query_or_ids.len() > 40 {
            format!("{}…", &query_or_ids[..40])
        } else {
            query_or_ids
        };
        let hit = e
            .hit_count
            .map(|n| n.to_string())
            .unwrap_or_else(|| "-".to_string());
        out.push_str(&format!(
            "| {} | {} | {} | {} | {} | {} |\n",
            i + 1,
            e.ts,
            e.cmd,
            query_or_ids,
            hit,
            e.elapsed_ms
        ));
    }
    out
}

/// Get history file path
pub fn history_path(index_dir: &str) -> PathBuf {
    Path::new(index_dir).join(HISTORY_FILE)
}

