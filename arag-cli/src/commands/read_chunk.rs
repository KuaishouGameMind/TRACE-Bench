use clap::Args;
use serde::Serialize;
use std::time::Instant;

use crate::cache::{get_index_mtime, read_chunk_key, QueryCache};
use crate::error::{CliError, ErrorCode};
use crate::history::{self, infer_followup, HistoryEntry};
use crate::index::{rust_index_exists, AragIndex};
use crate::manifest::now_rfc3339;
use crate::neighbors::{self, build_neighbor_json, DEFAULT_NEIGHBOR_MAX_TOKENS};
use crate::notes;
use crate::output::output_json;
use crate::session;
use crate::tokenizer::estimate_tokens;

#[derive(Debug, Args)]
pub struct ReadChunkArgs {
    /// Chunk ID (supports multiple)
    #[arg(required = true, num_args = 1..)]
    pub chunk_ids: Vec<String>,

    /// Expand N neighbor chunks before and after (0=no expansion)
    #[arg(long, default_value_t = 0)]
    pub expand_neighbors: usize,

    /// Neighbor chunk max token count
    #[arg(long, default_value_t = DEFAULT_NEIGHBOR_MAX_TOKENS)]
    pub neighbor_max_tokens: usize,

    /// Skip cache
    #[arg(long)]
    pub no_cache: bool,

    /// Force refresh cache
    #[arg(long)]
    pub refresh_cache: bool,

    /// Output file path
    #[arg(short, long)]
    pub output: Option<String>,
}

#[derive(Serialize)]
struct ReadChunkOutput {
    tool: &'static str,
    query: ReadChunkQuery,
    results: Vec<serde_json::Value>,
    meta: ReadChunkMeta,
}

#[derive(Serialize)]
struct ReadChunkQuery {
    chunk_ids: Vec<String>,
}

#[derive(Serialize)]
struct ReadChunkMeta {
    total_tokens: u64,
    read_time_ms: u128,
    #[serde(skip_serializing_if = "Option::is_none")]
    cache_hit: Option<bool>,
}

pub fn execute(args: &ReadChunkArgs, index_dir: &str, session_path: Option<&str>) {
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

    // ── Cache lookup ────────────────────────────────────────────
    let use_cache = !args.no_cache;
    let cache_key = read_chunk_key(&args.chunk_ids, index_mtime);
    let mut qcache = QueryCache::open(index_dir);

    if use_cache && !args.refresh_cache {
        if let Some(cached) = qcache.get(&cache_key, index_mtime, None) {
            let elapsed_ms = start.elapsed().as_millis();
            write_rc_history(index_dir, &args.chunk_ids, elapsed_ms, true, args.expand_neighbors > 0);
            update_session(session_path, &args.chunk_ids, &cached);
            println!("{}", serde_json::to_string_pretty(&cached).unwrap_or_default());
            return;
        }
    }

    // ── Load index ──────────────────────────────────────────────
    let index = match AragIndex::load(index_dir) {
        Ok(idx) => idx,
        Err(e) => {
            CliError::new(ErrorCode::ToolExecutionError, format!("Failed to load index: {e}")).exit();
        }
    };

    // ── Neighbor expansion ──────────────────────────────────────
    let resolver = if args.expand_neighbors > 0 {
        Some(neighbors::load_resolver(index_dir, &index))
    } else {
        None
    };

    let mut total_tokens: u64 = 0;

    let results: Vec<serde_json::Value> = args
        .chunk_ids
        .iter()
        .map(|chunk_id| {
            let text = match index.get_chunk_text(chunk_id) {
                Some(t) => t,
                None => {
                    CliError::new(
                        ErrorCode::ChunkIdNotFound,
                        format!("Chunk ID not found: {chunk_id}"),
                    )
                    .with_hint(format!(
                        "Available chunk ID examples: {:?}",
                        index.chunk_ids().into_iter().take(5).collect::<Vec<_>>()
                    ))
                    .exit();
                }
            };
            let tokens = estimate_tokens(&text) as u64;
            total_tokens += tokens;

            let metadata = index
                .chunks
                .get(chunk_id)
                .cloned()
                .unwrap_or(serde_json::json!({}));

            let mut obj = serde_json::json!({
                "chunk_id": chunk_id,
                "text": text,
                "metadata": metadata,
                "tokens": tokens,
            });

            // Attach note (if exists)
            if let Some(note_content) = notes::read_note(index_dir, chunk_id) {
                obj["note"] = serde_json::json!(note_content);
            }

            // Neighbor expansion
            if let Some(res) = &resolver {
                let (prev_ids, next_ids) = res.neighbors(chunk_id, args.expand_neighbors);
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

    let elapsed_ms = start.elapsed().as_millis();

    let output = ReadChunkOutput {
        tool: "read_chunk",
        query: ReadChunkQuery {
            chunk_ids: args.chunk_ids.clone(),
        },
        results: results.clone(),
        meta: ReadChunkMeta {
            total_tokens,
            read_time_ms: elapsed_ms,
            cache_hit: Some(false),
        },
    };

    let output_val = serde_json::to_value(&output).unwrap_or_default();

    // ── Write cache ─────────────────────────────────────────────
    if use_cache {
        qcache.put(cache_key, "read_chunk", index_mtime, None, &output_val);
    }

    // ── Write history ───────────────────────────────────────────
    write_rc_history(
        index_dir,
        &args.chunk_ids,
        elapsed_ms,
        false,
        args.expand_neighbors > 0,
    );

    // ── Update session ──────────────────────────────────────────
    update_session(session_path, &args.chunk_ids, &output_val);

    output_json(&output, args.output.as_deref());
}

fn write_rc_history(
    index_dir: &str,
    chunk_ids: &[String],
    elapsed_ms: u128,
    cache_hit: bool,
    expand: bool,
) {
    let path = history::history_path(index_dir);
    let current_epoch = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .unwrap_or_default()
        .as_secs();

    // Infer followup
    let (followup_to_query, followup_delay_ms) =
        match infer_followup(&path, chunk_ids, current_epoch) {
            Some((q, d)) => (Some(q), Some(d)),
            None => (None, None),
        };

    let entry = HistoryEntry {
        ts: now_rfc3339(),
        cmd: "read_chunk".to_string(),
        query: None,
        top_k: None,
        hit_chunk_ids: None,
        hit_count: None,
        empty: None,
        cache_hit: Some(cache_hit),
        chunk_ids: Some(chunk_ids.to_vec()),
        expand: Some(expand),
        followup_to_query,
        followup_delay_ms,
        elapsed_ms: elapsed_ms as u64,
    };
    history::append(&path, &entry);
}

fn update_session(
    session_path: Option<&str>,
    chunk_ids: &[String],
    result_val: &serde_json::Value,
) {
    if let Some(sp) = session_path {
        let total_tokens: u64 = result_val
            .get("meta")
            .and_then(|m| m.get("total_tokens"))
            .and_then(|v| v.as_u64())
            .unwrap_or(0);
        let mut ctx = session::load_context(sp);
        for id in chunk_ids {
            ctx.mark_chunk_as_read(id);
        }
        ctx.add_retrieval_log(
            "read_chunk",
            total_tokens,
            [("chunk_ids".to_string(), serde_json::json!(chunk_ids))]
                .into_iter()
                .collect(),
        );
        session::save_context(sp, &ctx);
    }
}
