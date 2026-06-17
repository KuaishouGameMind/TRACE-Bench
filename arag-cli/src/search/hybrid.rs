/// Hybrid search: BM25 + semantic RRF fusion + adaptive personalization (Phase 3a)
use std::collections::HashMap;

use crate::bm25::{normalize_keywords, Bm25Engine};
use crate::embedding::semantic_search;
use crate::index::{AragIndex, LoadedIndex};
use crate::profile::UserProfile;

use super::adaptive::{apply_personalization, compute_factors, PersonalizationConfig};

/// Single hybrid search result
#[derive(Debug, Clone)]
pub struct HybridResult {
    pub chunk_id: String,
    /// RRF fusion base score
    pub base_score: f64,
    /// Personalization-adjusted score
    pub personalized_score: f64,
    /// Hot boost coefficient (for display)
    pub hot_boost: f64,
    /// Stale penalty coefficient (for display)
    pub staleness_penalty: f64,
    /// BM25 match snippet
    pub snippet: String,
    /// BM25 match keywords
    pub matched_keywords: Vec<String>,
}

/// Execute hybrid search and return top_k results (sorted by personalized_score descending)
pub fn hybrid_search(
    query: &str,
    index: &AragIndex,
    loaded_index: &LoadedIndex,
    query_embedding: &[f32],
    top_k: usize,
    cfg: &PersonalizationConfig,
    profile: Option<&UserProfile>,
) -> Vec<HybridResult> {
    // Internal search magnification factor to ensure enough fusion candidates
    let search_k = (top_k * 5).max(20);

    // BM25: split query into keyword list
    let raw_keywords: Vec<String> = query
        .split_whitespace()
        .map(|w| w.to_string())
        .collect();
    let keywords = normalize_keywords(&raw_keywords);

    let engine = Bm25Engine::from_index(index);
    let bm25_results = engine.search(&keywords, search_k);

    // Semantic search
    let sem_results = semantic_search(query_embedding, loaded_index, search_k);

    // Build rank map (chunk_id → 1-based rank)
    let bm25_ranks: HashMap<String, usize> = bm25_results
        .iter()
        .enumerate()
        .map(|(i, r)| (r.chunk_id.clone(), i + 1))
        .collect();
    let sem_ranks: HashMap<String, usize> = sem_results
        .iter()
        .enumerate()
        .map(|(i, r)| (r.chunk_id.clone(), i + 1))
        .collect();

    // Collect all candidate chunk_ids (dedup)
    let mut all_ids: Vec<String> = bm25_ranks.keys().cloned().collect();
    for id in sem_ranks.keys() {
        if !bm25_ranks.contains_key(id) {
            all_ids.push(id.clone());
        }
    }

    // RRF fusion: base_score = bm25_weight/(k+rank_bm25) + sem_weight/(k+rank_sem)
    let k_rrf = cfg.k_rrf;
    let mut rrf_scores: Vec<(String, f64)> = all_ids
        .iter()
        .map(|id| {
            let bm25_contrib = bm25_ranks
                .get(id)
                .map(|&r| 1.0 / (k_rrf + r as f64))
                .unwrap_or(0.0);
            let sem_contrib = sem_ranks
                .get(id)
                .map(|&r| 1.0 / (k_rrf + r as f64))
                .unwrap_or(0.0);
            let score = cfg.bm25_weight * bm25_contrib + cfg.sem_weight * sem_contrib;
            (id.clone(), score)
        })
        .collect();

    rrf_scores.sort_by(|a, b| b.1.partial_cmp(&a.1).unwrap_or(std::cmp::Ordering::Equal));

    // Build BM25 result map (for snippet/keyword lookup)
    let bm25_map: HashMap<&str, (String, Vec<String>)> = bm25_results
        .iter()
        .map(|r| {
            (
                r.chunk_id.as_str(),
                (r.snippet.clone(), r.matched_keywords.clone()),
            )
        })
        .collect();

    // Apply personalization and re-sort
    let mut results: Vec<HybridResult> = rrf_scores
        .into_iter()
        .map(|(chunk_id, base_score)| {
            let hot_score = profile
                .map(|p| p.hot_score(&chunk_id))
                .unwrap_or(0.0);
            let staleness_days = profile
                .map(|p| p.staleness_days(&chunk_id))
                .unwrap_or(0.0);

            let factors = compute_factors(cfg, hot_score, staleness_days);
            let personalized_score = if cfg.enabled && profile.is_some() {
                apply_personalization(base_score, &factors)
            } else {
                base_score
            };

            let (snippet, matched_keywords) = bm25_map
                .get(chunk_id.as_str())
                .map(|(s, kw)| (s.clone(), kw.clone()))
                .unwrap_or_default();

            HybridResult {
                chunk_id,
                base_score,
                personalized_score,
                hot_boost: factors.hot_boost,
                staleness_penalty: factors.staleness_penalty,
                snippet,
                matched_keywords,
            }
        })
        .collect();

    // Sort by personalized_score descending, take top_k
    results.sort_by(|a, b| {
        b.personalized_score
            .partial_cmp(&a.personalized_score)
            .unwrap_or(std::cmp::Ordering::Equal)
    });
    results.truncate(top_k);
    results
}
