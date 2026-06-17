/// Hybrid search command (Phase 3a)
///
/// Usage: arag-cli search "query" -k 10
///       arag-cli search "query" -k 10 --no-personalize
///       arag-cli search "query" -k 10 --bm25-weight 0.4 --sem-weight 0.6
use clap::Args;
use std::time::Instant;

use crate::cache::{get_index_mtime, hybrid_key, QueryCache};
use crate::config::EmbeddingConfig;
use crate::error::{CliError, ErrorCode};
use crate::history::{self, HistoryEntry};
use crate::index::{rust_index_exists, AragIndex, LoadedIndex};
use crate::manifest::now_rfc3339;
use crate::neighbors::{self, build_neighbor_json, DEFAULT_NEIGHBOR_MAX_TOKENS};
use crate::output::output_json;
use crate::profile;
use crate::search::adaptive;
use crate::search::hybrid::hybrid_search;
use crate::session;
use crate::tokenizer::estimate_tokens;

#[derive(Debug, Args)]
pub struct SearchArgs {
    /// Natural language query (used for both BM25 and semantic search)
    #[arg(required = true)]
    pub query: String,

    /// Number of results to return (1-20)
    #[arg(short = 'k', long, default_value_t = 10)]
    pub top_k: usize,

    /// Disable personalized ranking (fall back to pure RRF scores)
    #[arg(long)]
    pub no_personalize: bool,

    /// Override BM25 fusion weight (0.0-1.0)
    #[arg(long)]
    pub bm25_weight: Option<f64>,

    /// Override semantic search fusion weight (0.0-1.0)
    #[arg(long)]
    pub sem_weight: Option<f64>,

    /// Expand N neighbor chunks before and after (0=no expansion)
    #[arg(long, default_value_t = 0)]
    pub expand_neighbors: usize,

    /// Neighbor chunk max token count
    #[arg(long, default_value_t = DEFAULT_NEIGHBOR_MAX_TOKENS)]
    pub neighbor_max_tokens: usize,

    /// Skip cache (force fresh query)
    #[arg(long)]
    pub no_cache: bool,

    /// Force refresh cache (re-query and update cache)
    #[arg(long)]
    pub refresh_cache: bool,

    /// Output file path
    #[arg(short, long)]
    pub output: Option<String>,
}

pub fn execute(args: &SearchArgs, index_dir: &str, session_path: Option<&str>) {
    let top_k = args.top_k.clamp(1, 20);

    if !rust_index_exists(index_dir) {
        CliError::new(
            ErrorCode::IndexNotFound,
            format!("Rust index not found: {index_dir}/arag_index.json"),
        )
        .with_hint("Please run arag-cli build-index first to build the index")
        .exit();
    }

    let start = Instant::now();
    let index_mtime = get_index_mtime(index_dir);
    let cfg = EmbeddingConfig::from_env();
    let model = cfg.model.clone();

    // Load personalization config (silently fall back to defaults)
    let mut adaptive_cfg = adaptive::load_config(index_dir);
    if args.no_personalize {
        adaptive_cfg.enabled = false;
    }
    if let Some(bw) = args.bm25_weight {
        adaptive_cfg.bm25_weight = bw.clamp(0.0, 1.0);
    }
    if let Some(sw) = args.sem_weight {
        adaptive_cfg.sem_weight = sw.clamp(0.0, 1.0);
    }
    let personalized = adaptive_cfg.enabled;

    // Load user profile (only when personalization is enabled)
    let user_profile = if adaptive_cfg.enabled {
        Some(profile::load(index_dir, None))
    } else {
        None
    };

    // ── Cache lookup ────────────────────────────────────────────
    let use_cache = !args.no_cache;
    let cache_key = hybrid_key(
        &args.query,
        top_k,
        &model,
        personalized,
        adaptive_cfg.bm25_weight,
        adaptive_cfg.sem_weight,
        index_mtime,
    );
    let mut qcache = QueryCache::open(index_dir);

    if use_cache && !args.refresh_cache {
        if let Some(cached) = qcache.get(&cache_key, index_mtime, Some(&model)) {
            let elapsed_ms = start.elapsed().as_millis();
            write_history(index_dir, &args.query, top_k, &cached, elapsed_ms, true);
            update_session(session_path, &args.query, &cached);
            println!("{}", serde_json::to_string_pretty(&cached).unwrap_or_default());
            return;
        }
    }

    // Load lightweight metadata index (for BM25)
    let index = match AragIndex::load(index_dir) {
        Ok(idx) => idx,
        Err(e) => {
            CliError::new(ErrorCode::ToolExecutionError, format!("Failed to load index: {e}")).exit();
        }
    };

    // Load full index (for semantic search, includes embeddings)
    let loaded_index = match LoadedIndex::load(index_dir) {
        Ok(idx) => idx,
        Err(e) => {
            CliError::new(
                ErrorCode::ToolExecutionError,
                format!("Failed to load full index: {e}"),
            )
            .exit();
        }
    };

    if loaded_index.embeddings.is_empty() {
        CliError::new(ErrorCode::IndexNotFound, "Embeddings file not found or empty")
            .with_hint("Please ensure arag_embeddings.bin has been generated")
            .exit();
    }

    // Compute query embedding (semantic search)
    let query_embedding = match crate::embedding::encode_query(&args.query) {
        Ok(emb) => emb,
        Err(e) => {
            CliError::new(
                ErrorCode::ToolExecutionError,
                format!("Failed to compute query embedding: {e}"),
            )
            .with_hint("Please check ARAG_EMBEDDING_BASE_URL / ARAG_EMBEDDING_MODEL environment variable configuration")
            .exit();
        }
    };

    // Hybrid search
    let results = hybrid_search(
        &args.query,
        &index,
        &loaded_index,
        &query_embedding,
        top_k,
        &adaptive_cfg,
        user_profile.as_ref(),
    );

    // ── Neighbor expansion ────────────────────────────────────────────────
    let resolver = if args.expand_neighbors > 0 {
        Some(neighbors::load_resolver(index_dir, &index))
    } else {
        None
    };

    let result_values: Vec<serde_json::Value> = results
        .iter()
        .map(|r| {
            let mut obj = serde_json::json!({
                "chunk_id": r.chunk_id,
                "base_score": r.base_score,
                "personalized_score": r.personalized_score,
                "personalization_factors": {
                    "hot_boost": r.hot_boost,
                    "staleness_penalty": r.staleness_penalty,
                },
                "snippet": r.snippet,
                "matched_keywords": r.matched_keywords,
            });
            if let Some(res) = &resolver {
                let (prev_ids, next_ids) = res.neighbors(&r.chunk_id, args.expand_neighbors);
                if !prev_ids.is_empty() || !next_ids.is_empty() {
                    obj["neighbors"] = serde_json::json!({
                        "prev": build_neighbor_json(&prev_ids, -1, &index, args.neighbor_max_tokens),
                        "next": build_neighbor_json(&next_ids, 1, &index, args.neighbor_max_tokens),
                    });
                }
            }
            obj
        })
        .collect();

    let total_tokens: u64 = results
        .iter()
        .map(|r| estimate_tokens(&r.snippet) as u64)
        .sum();

    let output_val = serde_json::json!({
        "tool": "search",
        "search_type": "hybrid",
        "personalized": personalized,
        "query": args.query,
        "top_k": top_k,
        "results": result_values,
        "meta": {
            "total_results": results.len(),
            "search_time_ms": start.elapsed().as_millis(),
            "retrieved_tokens": total_tokens,
            "cache_hit": false,
        }
    });

    let elapsed_ms = start.elapsed().as_millis();

    // ── Write cache ─────────────────────────────────────────────
    if use_cache {
        qcache.put(
            cache_key,
            "search",
            index_mtime,
            Some(model),
            &output_val,
        );
    }

    // ── Write history ───────────────────────────────────────────
    write_history(index_dir, &args.query, top_k, &output_val, elapsed_ms, false);

    // ── Update session ──────────────────────────────────────────
    update_session(session_path, &args.query, &output_val);

    output_json(&output_val, args.output.as_deref());
}

fn write_history(
    index_dir: &str,
    query: &str,
    top_k: usize,
    result_val: &serde_json::Value,
    elapsed_ms: u128,
    cache_hit: bool,
) {
    let hit_chunk_ids: Vec<String> = result_val
        .get("results")
        .and_then(|r| r.as_array())
        .map(|arr| {
            arr.iter()
                .filter_map(|v| v.get("chunk_id").and_then(|id| id.as_str()).map(String::from))
                .collect()
        })
        .unwrap_or_default();
    let hit_count = hit_chunk_ids.len();

    let entry = HistoryEntry {
        ts: now_rfc3339(),
        cmd: "search".to_string(),
        query: Some(query.to_string()),
        top_k: Some(top_k),
        hit_chunk_ids: Some(hit_chunk_ids),
        hit_count: Some(hit_count),
        empty: Some(hit_count == 0),
        cache_hit: Some(cache_hit),
        chunk_ids: None,
        expand: None,
        followup_to_query: None,
        followup_delay_ms: None,
        elapsed_ms: elapsed_ms as u64,
    };
    let path = history::history_path(index_dir);
    history::append(&path, &entry);
}

fn update_session(session_path: Option<&str>, query: &str, result_val: &serde_json::Value) {
    if let Some(sp) = session_path {
        let total_tokens = result_val
            .get("meta")
            .and_then(|m| m.get("retrieved_tokens"))
            .and_then(|v| v.as_u64())
            .unwrap_or(0);
        let mut ctx = session::load_context(sp);
        ctx.add_retrieval_log(
            "search",
            total_tokens,
            [("query".to_string(), serde_json::json!(query))]
                .into_iter()
                .collect(),
        );
        session::save_context(sp, &ctx);
    }
}