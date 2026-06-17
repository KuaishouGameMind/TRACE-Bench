use clap::Args;
use serde::Serialize;
use std::time::Instant;

use crate::cache::{get_index_mtime, semantic_key, QueryCache};
use crate::config::EmbeddingConfig;
use crate::error::{CliError, ErrorCode};
use crate::history::{self, HistoryEntry};
use crate::index::{rust_index_exists, LoadedIndex};
use crate::manifest::now_rfc3339;
use crate::neighbors::{self, build_neighbor_json, DEFAULT_NEIGHBOR_MAX_TOKENS};
use crate::output::output_json;
use crate::session;

#[derive(Debug, Args)]
pub struct SemanticSearchArgs {
    /// Natural language query
    #[arg(required = true)]
    pub query: String,

    /// Number of results to return (1-20)
    #[arg(short = 'k', long, default_value_t = 5)]
    pub top_k: usize,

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

#[derive(Serialize)]
struct SemanticSearchOutput {
    tool: &'static str,
    query: SemanticQuery,
    results: Vec<serde_json::Value>,
    meta: SearchMeta,
}

#[derive(Serialize)]
struct SemanticQuery {
    query: String,
    top_k: usize,
}

#[derive(Serialize)]
struct SearchMeta {
    total_results: usize,
    search_time_ms: u128,
    retrieved_tokens: u64,
    #[serde(skip_serializing_if = "Option::is_none")]
    cache_hit: Option<bool>,
}

pub fn execute(args: &SemanticSearchArgs, index_dir: &str, session_path: Option<&str>) {
    let top_k = args.top_k.clamp(1, 20);

    if !rust_index_exists(index_dir) {
        CliError::new(
            ErrorCode::IndexNotFound,
            format!("Rust index not found: {index_dir}/arag_index.json"),
        )
        .with_hint(
            "Please run arag-cli build-index first to build the index",
        )
        .exit();
    }

    let start = Instant::now();
    let index_mtime = get_index_mtime(index_dir);
    let cfg = EmbeddingConfig::from_env();
    let model = cfg.model.clone();

    // ── Cache lookup ────────────────────────────────────────────
    let use_cache = !args.no_cache;
    let cache_key = semantic_key(&args.query, top_k, &model, index_mtime);
    let mut qcache = QueryCache::open(index_dir);

    if use_cache && !args.refresh_cache {
        if let Some(cached) = qcache.get(&cache_key, index_mtime, Some(&model)) {
            let elapsed_ms = start.elapsed().as_millis();
            write_sem_history(index_dir, &args.query, top_k, &cached, elapsed_ms, true);
            update_session(session_path, &args.query, &cached);
            println!("{}", serde_json::to_string_pretty(&cached).unwrap_or_default());
            return;
        }
    }

    // ── Load full index ─────────────────────────────────────────
    let index = match LoadedIndex::load(index_dir) {
        Ok(idx) => idx,
        Err(e) => {
            CliError::new(ErrorCode::ToolExecutionError, format!("Failed to load index: {e}")).exit();
        }
    };

    if index.embeddings.is_empty() {
        CliError::new(ErrorCode::IndexNotFound, "Embeddings file not found or empty")
            .with_hint("Please ensure arag_embeddings.bin has been generated")
            .exit();
    }

    // ── Compute query embedding ─────────────────────────────────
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

    // ── Semantic search ─────────────────────────────────────────
    let search_results = crate::embedding::semantic_search(&query_embedding, &index, top_k);

    let total_tokens: u64 = search_results.iter().map(|r| r.retrieved_tokens).sum();

    // ── Neighbor expansion ────────────────────────────────────────────────
    let resolver = if args.expand_neighbors > 0 {
        Some(neighbors::load_resolver(index_dir, &index.meta))
    } else {
        None
    };

    let results: Vec<serde_json::Value> = search_results
        .iter()
        .map(|r| {
            let sentences: Vec<serde_json::Value> = r
                .matched_sentences
                .iter()
                .map(|s| {
                    serde_json::json!({
                        "text": s.text,
                        "similarity": s.similarity,
                    })
                })
                .collect();
            let mut obj = serde_json::json!({
                "chunk_id": r.chunk_id,
                "score": r.score,
                "matched_sentences": sentences,
            });
            if let Some(res) = &resolver {
                let (prev_ids, next_ids) = res.neighbors(&r.chunk_id, args.expand_neighbors);
                if !prev_ids.is_empty() || !next_ids.is_empty() {
                    obj["neighbors"] = serde_json::json!({
                        "prev": build_neighbor_json(&prev_ids, -1, &index.meta, args.neighbor_max_tokens),
                        "next": build_neighbor_json(&next_ids, 1, &index.meta, args.neighbor_max_tokens),
                    });
                }
            }
            obj
        })
        .collect();

    let elapsed_ms = start.elapsed().as_millis();

    let output = SemanticSearchOutput {
        tool: "semantic_search",
        query: SemanticQuery {
            query: args.query.clone(),
            top_k,
        },
        results: results.clone(),
        meta: SearchMeta {
            total_results: results.len(),
            search_time_ms: elapsed_ms,
            retrieved_tokens: total_tokens,
            cache_hit: Some(false),
        },
    };

    let output_val = serde_json::to_value(&output).unwrap_or_default();

    // ── Write cache ─────────────────────────────────────────────
    if use_cache {
        qcache.put(
            cache_key,
            "semantic_search",
            index_mtime,
            Some(model),
            &output_val,
        );
    }

    // ── Write history ───────────────────────────────────────────
    write_sem_history(index_dir, &args.query, top_k, &output_val, elapsed_ms, false);

    // ── Update session ──────────────────────────────────────────
    update_session(session_path, &args.query, &output_val);

    output_json(&output, args.output.as_deref());
}

fn write_sem_history(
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
    let empty = hit_count == 0;

    let entry = HistoryEntry {
        ts: now_rfc3339(),
        cmd: "semantic_search".to_string(),
        query: Some(query.to_string()),
        top_k: Some(top_k),
        hit_chunk_ids: Some(hit_chunk_ids),
        hit_count: Some(hit_count),
        empty: Some(empty),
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
        let total_tokens: u64 = result_val
            .get("meta")
            .and_then(|m| m.get("retrieved_tokens"))
            .and_then(|v| v.as_u64())
            .unwrap_or(0);
        let mut ctx = session::load_context(sp);
        ctx.add_retrieval_log(
            "semantic_search",
            total_tokens,
            [("query".to_string(), serde_json::json!(query))]
                .into_iter()
                .collect(),
        );
        session::save_context(sp, &ctx);
    }
}
