/// User profile aggregation (Phase 6): aggregates raw event stream from history.jsonl into a user profile.
///
/// Pure function projection; deleting profile.cache.json allows lossless rebuild; Agent can query explicitly.
/// Storage: `~/.arag/kb/<name>/profile.cache.json`
use serde::{Deserialize, Serialize};
use std::collections::{HashMap, HashSet};
use std::io::{BufRead, BufReader};
use std::path::{Path, PathBuf};

use crate::history::HistoryEntry;
use crate::index::AragIndex;
use crate::manifest::now_rfc3339;

/// Lazy rebuild threshold
const REBUILD_LINE_THRESHOLD: usize = 100;
const REBUILD_DAYS_THRESHOLD: f64 = 7.0;
const HOT_CHUNKS_LIMIT: usize = 100;
const COLD_CHUNKS_LIMIT: usize = 100;

const PROFILE_CACHE_FILE: &str = "profile.cache.json";

// ─── Public data structures ────────────────────────────────────────────

#[derive(Serialize, Deserialize, Clone, Default)]
pub struct HotChunk {
    pub chunk_id: String,
    pub hit_count: u64,
    pub followup_count: u64,
    pub score: u64,
    pub last_hit: String,
}

#[derive(Serialize, Deserialize, Clone, Default)]
pub struct ColdChunk {
    pub chunk_id: String,
    pub never_hit: bool,
}

#[derive(Serialize, Deserialize, Clone, Default)]
pub struct QueryCluster {
    pub cluster_keywords: Vec<String>,
    pub query_count: usize,
    pub representative_queries: Vec<String>,
    pub adoption_rate: f64,
}

#[derive(Serialize, Deserialize, Clone, Default)]
pub struct BlindSpot {
    pub cluster_keywords: Vec<String>,
    pub empty_count: usize,
    pub sample_queries: Vec<String>,
}

#[derive(Serialize, Deserialize, Clone, Default)]
pub struct GlobalStats {
    pub total_searches: u64,
    pub total_reads: u64,
    pub adoption_rate: f64,
    pub avg_followup_delay_ms: u64,
}

/// Complete user profile (also the serialization structure for profile.cache.json)
#[derive(Serialize, Deserialize, Clone, Default)]
pub struct UserProfile {
    pub generated_at: String,
    pub history_line_count: usize,
    pub hot_chunks: Vec<HotChunk>,
    pub cold_chunks: Vec<ColdChunk>,
    pub query_clusters: Vec<QueryCluster>,
    pub blind_spots: Vec<BlindSpot>,
    pub global_stats: GlobalStats,
}

impl UserProfile {
    /// Hot chunk personalized score (for Adaptive Ranking / Phase 3a)
    pub fn hot_score(&self, chunk_id: &str) -> f64 {
        self.hot_chunks
            .iter()
            .find(|c| c.chunk_id == chunk_id)
            .map(|c| c.score as f64)
            .unwrap_or(0.0)
    }

    /// Returns days since last hit for a chunk (for Adaptive Ranking).
    /// Returns 0.0 if not in hot_chunks or last_hit is empty.
    pub fn staleness_days(&self, chunk_id: &str) -> f64 {
        self.hot_chunks
            .iter()
            .find(|c| c.chunk_id == chunk_id)
            .and_then(|c| {
                if c.last_hit.is_empty() {
                    None
                } else {
                    Some(days_since(&c.last_hit))
                }
            })
            .unwrap_or(0.0)
    }
}

// ─── File path utilities ──────────────────────────────────────────────────

pub fn profile_cache_path(kb_dir: &str) -> PathBuf {
    Path::new(kb_dir).join(PROFILE_CACHE_FILE)
}

fn history_path(kb_dir: &str) -> PathBuf {
    Path::new(kb_dir).join("history.jsonl")
}

// ─── Lazy load entry ───────────────────────────────────────────────────

/// Lazy load entry: auto-detect whether rebuild is needed, silently return empty profile on failure.
pub fn load(kb_dir: &str, index: Option<&AragIndex>) -> UserProfile {
    let cache_path = profile_cache_path(kb_dir);
    let hist_path = history_path(kb_dir);

    let current_lines = count_lines(&hist_path);

    // Try loading existing cache
    if let Some(cached) = try_load_cache(&cache_path) {
        let stale_lines = current_lines > cached.history_line_count + REBUILD_LINE_THRESHOLD;
        let stale_days = days_since(&cached.generated_at) >= REBUILD_DAYS_THRESHOLD;
        if !stale_lines && !stale_days {
            return cached;
        }
    }

    // Need full rebuild
    rebuild(kb_dir, index)
}

/// Force full rebuild and persist cache.
pub fn rebuild(kb_dir: &str, index: Option<&AragIndex>) -> UserProfile {
    let hist_path = history_path(kb_dir);
    let entries = load_history(&hist_path);
    let profile = build_profile(&entries, index, hist_path.as_path());
    save_cache(kb_dir, &profile);
    profile
}

// ─── Core aggregation logic ─────────────────────────────────────────────────

fn build_profile(entries: &[HistoryEntry], index: Option<&AragIndex>, _hist: &Path) -> UserProfile {
    let history_line_count = entries.len();
    let generated_at = now_rfc3339();

    // 1. hot_chunks aggregation
    let hot_chunks = aggregate_hot_chunks(entries);

    // 2. cold_chunks (only computed when index is available)
    let cold_chunks = if let Some(idx) = index {
        aggregate_cold_chunks(entries, idx)
    } else {
        vec![]
    };

    // 3. query_clusters (search-type query clustering)
    let search_queries: Vec<(String, bool)> = entries
        .iter()
        .filter(|e| e.cmd == "keyword_search" || e.cmd == "semantic_search")
        .filter_map(|e| e.query.as_ref().map(|q| (q.clone(), e.empty.unwrap_or(false))))
        .collect();

    let query_clusters = cluster_queries(
        &search_queries.iter().filter(|(_, empty)| !empty).map(|(q, _)| q.as_str()).collect::<Vec<_>>(),
        &entries
            .iter()
            .filter(|e| e.cmd == "keyword_search" || e.cmd == "semantic_search")
            .filter_map(|e| e.query.as_ref().map(|q| (q.clone(), e.followup_to_query.is_some())))
            .collect::<Vec<_>>(),
    );

    // 4. blind_spots (empty-result query clustering)
    let empty_queries: Vec<&str> = search_queries
        .iter()
        .filter(|(_, empty)| *empty)
        .map(|(q, _)| q.as_str())
        .collect();
    let blind_spots = cluster_blind_spots(&empty_queries);

    // 5. global_stats
    let global_stats = compute_global_stats(entries);

    UserProfile {
        generated_at,
        history_line_count,
        hot_chunks,
        cold_chunks,
        query_clusters,
        blind_spots,
        global_stats,
    }
}

// ─── hot_chunks ───────────────────────────────────────────────────

fn aggregate_hot_chunks(entries: &[HistoryEntry]) -> Vec<HotChunk> {
    // Count hit_count, followup_count, and last_hit for each chunk_id in read_chunk events
    let mut hit_count: HashMap<String, u64> = HashMap::new();
    let mut followup_count: HashMap<String, u64> = HashMap::new();
    let mut last_hit: HashMap<String, String> = HashMap::new();

    for e in entries {
        if e.cmd != "read_chunk" {
            continue;
        }
        if let Some(ids) = &e.chunk_ids {
            for id in ids {
                *hit_count.entry(id.clone()).or_default() += 1;
                if e.followup_to_query.is_some() {
                    *followup_count.entry(id.clone()).or_default() += 1;
                }
                let ts = e.ts.clone();
                last_hit.entry(id.clone()).and_modify(|prev| {
                    if ts > *prev {
                        *prev = ts.clone();
                    }
                }).or_insert(ts);
            }
        }
    }

    let mut chunks: Vec<HotChunk> = hit_count
        .into_iter()
        .map(|(chunk_id, hc)| {
            let fc = followup_count.get(&chunk_id).copied().unwrap_or(0);
            let score = hc + fc * 2;
            HotChunk {
                last_hit: last_hit.get(&chunk_id).cloned().unwrap_or_default(),
                chunk_id,
                hit_count: hc,
                followup_count: fc,
                score,
            }
        })
        .collect();

    chunks.sort_by(|a, b| b.score.cmp(&a.score));
    chunks.truncate(HOT_CHUNKS_LIMIT);
    chunks
}

// ─── cold_chunks ──────────────────────────────────────────────────

fn aggregate_cold_chunks(entries: &[HistoryEntry], index: &AragIndex) -> Vec<ColdChunk> {
    let hit_ids: HashSet<String> = entries
        .iter()
        .filter(|e| e.cmd == "read_chunk")
        .filter_map(|e| e.chunk_ids.as_ref())
        .flatten()
        .cloned()
        .collect();

    let mut cold: Vec<ColdChunk> = index
        .chunks
        .keys()
        .filter(|id| !hit_ids.contains(*id))
        .map(|id| ColdChunk { chunk_id: id.clone(), never_hit: true })
        .collect();

    cold.sort_by(|a, b| a.chunk_id.cmp(&b.chunk_id));
    cold.truncate(COLD_CHUNKS_LIMIT);
    cold
}

// ─── Query clustering (Jaccard ≥ 0.5, plain text 2-gram) ─────────────────────

/// Extract Unicode character-level 2-gram set from query string (deduplicated)
fn extract_ngrams(q: &str) -> HashSet<String> {
    let chars: Vec<char> = q.chars().collect();
    let mut grams = HashSet::new();
    if chars.len() < 2 {
        // Single-character query: use itself
        for c in &chars {
            grams.insert(c.to_string());
        }
    } else {
        for w in chars.windows(2) {
            grams.insert(w.iter().collect());
        }
    }
    grams
}

fn jaccard(a: &HashSet<String>, b: &HashSet<String>) -> f64 {
    if a.is_empty() && b.is_empty() {
        return 1.0;
    }
    let inter = a.intersection(b).count() as f64;
    let union = a.union(b).count() as f64;
    if union == 0.0 { 0.0 } else { inter / union }
}

/// Greedy clustering: assign queries to existing clusters if Jaccard ≥ 0.5, otherwise create new cluster
fn greedy_cluster(queries: &[&str]) -> Vec<Vec<usize>> {
    let ngrams: Vec<HashSet<String>> = queries.iter().map(|q| extract_ngrams(q)).collect();
    let mut clusters: Vec<Vec<usize>> = vec![];
    // Each cluster uses the first query's ngram as representative
    let mut cluster_repr: Vec<HashSet<String>> = vec![];

    for (i, ng) in ngrams.iter().enumerate() {
        let mut best_cluster = None;
        let mut best_j = 0.0_f64;
        for (ci, repr) in cluster_repr.iter().enumerate() {
            let j = jaccard(ng, repr);
            if j >= 0.5 && j > best_j {
                best_j = j;
                best_cluster = Some(ci);
            }
        }
        match best_cluster {
            Some(ci) => {
                clusters[ci].push(i);
                // Update representative ngram to union (converge cluster centroid)
                for g in ng.iter() {
                    cluster_repr[ci].insert(g.clone());
                }
            }
            None => {
                clusters.push(vec![i]);
                cluster_repr.push(ng.clone());
            }
        }
    }
    clusters
}

/// Extract keywords from cluster: take top 3 most frequent 2-grams across all queries
fn extract_cluster_keywords(queries: &[&str]) -> Vec<String> {
    let mut freq: HashMap<String, usize> = HashMap::new();
    for q in queries {
        for gram in extract_ngrams(q) {
            *freq.entry(gram).or_default() += 1;
        }
    }
    let mut pairs: Vec<(usize, String)> = freq.into_iter().map(|(k, v)| (v, k)).collect();
    pairs.sort_by(|a, b| b.0.cmp(&a.0));
    pairs.into_iter().take(3).map(|(_, k)| k).collect()
}

fn cluster_queries(
    queries: &[&str],
    with_followup: &[(String, bool)], // (query, has_followup)
) -> Vec<QueryCluster> {
    if queries.is_empty() {
        return vec![];
    }
    let clusters = greedy_cluster(queries);
    let followup_map: HashMap<&str, bool> = with_followup
        .iter()
        .map(|(q, f)| (q.as_str(), *f))
        .collect();

    clusters
        .into_iter()
        .filter(|c| !c.is_empty())
        .map(|indices| {
            let qs: Vec<&str> = indices.iter().map(|&i| queries[i]).collect();
            let keywords = extract_cluster_keywords(&qs);
            let followup_count = qs.iter().filter(|&&q| *followup_map.get(q).unwrap_or(&false)).count();
            let adoption_rate = if qs.is_empty() {
                0.0
            } else {
                followup_count as f64 / qs.len() as f64
            };
            let representative_queries: Vec<String> = qs.iter().take(3).map(|&q| q.to_string()).collect();
            QueryCluster {
                cluster_keywords: keywords,
                query_count: qs.len(),
                representative_queries,
                adoption_rate,
            }
        })
        .collect()
}

fn cluster_blind_spots(queries: &[&str]) -> Vec<BlindSpot> {
    if queries.is_empty() {
        return vec![];
    }
    let clusters = greedy_cluster(queries);
    clusters
        .into_iter()
        .filter(|c| !c.is_empty())
        .map(|indices| {
            let qs: Vec<&str> = indices.iter().map(|&i| queries[i]).collect();
            let keywords = extract_cluster_keywords(&qs);
            BlindSpot {
                cluster_keywords: keywords,
                empty_count: qs.len(),
                sample_queries: qs.iter().take(3).map(|&q| q.to_string()).collect(),
            }
        })
        .collect()
}

// ─── global_stats ─────────────────────────────────────────────────

fn compute_global_stats(entries: &[HistoryEntry]) -> GlobalStats {
    let total_searches = entries
        .iter()
        .filter(|e| e.cmd == "keyword_search" || e.cmd == "semantic_search")
        .count() as u64;
    let total_reads = entries.iter().filter(|e| e.cmd == "read_chunk").count() as u64;

    let searches_with_followup = entries
        .iter()
        .filter(|e| (e.cmd == "keyword_search" || e.cmd == "semantic_search") && e.followup_to_query.is_some())
        .count() as u64;

    let adoption_rate = if total_searches == 0 {
        0.0
    } else {
        searches_with_followup as f64 / total_searches as f64
    };

    // followup average delay: mean elapsed_ms for read_chunk entries with followup=true
    let followup_delays: Vec<u64> = entries
        .iter()
        .filter(|e| e.cmd == "read_chunk" && e.followup_to_query.is_some())
        .map(|e| e.elapsed_ms)
        .collect();
    let avg_followup_delay_ms = if followup_delays.is_empty() {
        0
    } else {
        followup_delays.iter().sum::<u64>() / followup_delays.len() as u64
    };

    GlobalStats {
        total_searches,
        total_reads,
        adoption_rate,
        avg_followup_delay_ms,
    }
}

// ─── Persistence & helpers ────────────────────────────────────────────────

fn try_load_cache(path: &Path) -> Option<UserProfile> {
    if !path.exists() {
        return None;
    }
    let content = std::fs::read_to_string(path).ok()?;
    serde_json::from_str(&content).ok()
}

fn save_cache(kb_dir: &str, profile: &UserProfile) {
    let path = profile_cache_path(kb_dir);
    let json = match serde_json::to_string_pretty(profile) {
        Ok(j) => j,
        Err(_) => return,
    };
    let tmp = path.with_extension("json.tmp");
    if std::fs::write(&tmp, json.as_bytes()).is_ok() {
        let _ = std::fs::rename(&tmp, &path);
    }
}

fn load_history(path: &Path) -> Vec<HistoryEntry> {
    if !path.exists() {
        return vec![];
    }
    let file = match std::fs::File::open(path) {
        Ok(f) => f,
        Err(_) => return vec![],
    };
    BufReader::new(file)
        .lines()
        .flatten()
        .filter(|l| !l.trim().is_empty())
        .filter_map(|l| serde_json::from_str::<HistoryEntry>(&l).ok())
        .collect()
}

fn count_lines(path: &Path) -> usize {
    if !path.exists() {
        return 0;
    }
    let file = match std::fs::File::open(path) {
        Ok(f) => f,
        Err(_) => return 0,
    };
    BufReader::new(file).lines().flatten().filter(|l| !l.trim().is_empty()).count()
}

/// Convert RFC3339 string ("YYYY-MM-DDTHH:MM:SSZ") to days since today
fn days_since(rfc: &str) -> f64 {
    let now = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .unwrap_or_default()
        .as_secs();

    // Simple parse of generated_at (consistent with now_rfc3339() format)
    let s = rfc.trim_end_matches('Z');
    let (date_str, time_str) = match s.split_once('T') {
        Some(p) => p,
        None => return 0.0,
    };
    let mut dp = date_str.splitn(3, '-');
    let y: u64 = dp.next().and_then(|x| x.parse().ok()).unwrap_or(0);
    let mo: u64 = dp.next().and_then(|x| x.parse().ok()).unwrap_or(0);
    let d: u64 = dp.next().and_then(|x| x.parse().ok()).unwrap_or(0);
    let mut tp = time_str.splitn(3, ':');
    let h: u64 = tp.next().and_then(|x| x.parse().ok()).unwrap_or(0);
    let mi: u64 = tp.next().and_then(|x| x.parse().ok()).unwrap_or(0);
    let sec: u64 = tp.next().and_then(|x| x.parse().ok()).unwrap_or(0);
    // Rough epoch (ignoring leap years/leap seconds)
    let days_from_epoch = (y.saturating_sub(1970)) * 365
        + [0u64, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
            .get(mo.saturating_sub(1) as usize)
            .copied()
            .unwrap_or(0)
        + d.saturating_sub(1);
    let ts = days_from_epoch * 86400 + h * 3600 + mi * 60 + sec;
    if ts >= now {
        0.0
    } else {
        (now - ts) as f64 / 86400.0
    }
}
