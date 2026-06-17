use clap::Args;
use serde::Serialize;

use crate::index::AragIndex;
use crate::output::output_json;
use crate::profile::{self, profile_cache_path};

#[derive(Debug, Args)]
pub struct ProfileArgs {
    /// Only output hot chunks (top N, default 20)
    #[arg(long, value_name = "N")]
    pub hot_chunks: Option<usize>,

    /// Only output chunks that have never been hit
    #[arg(long)]
    pub cold_chunks: bool,

    /// Only output empty-result query clusters (blind spots)
    #[arg(long)]
    pub blind_spots: bool,

    /// Only output global adoption rate statistics
    #[arg(long)]
    pub adoption_rate: bool,

    /// Force rebuild profile cache (ignore lazy update)
    #[arg(long)]
    pub rebuild: bool,
}

#[derive(Serialize)]
struct ProfileOutput<'a> {
    tool: &'static str,
    kb: String,
    generated_at: &'a str,
    #[serde(skip_serializing_if = "Option::is_none")]
    hot_chunks: Option<serde_json::Value>,
    #[serde(skip_serializing_if = "Option::is_none")]
    cold_chunks: Option<serde_json::Value>,
    #[serde(skip_serializing_if = "Option::is_none")]
    query_clusters: Option<serde_json::Value>,
    #[serde(skip_serializing_if = "Option::is_none")]
    blind_spots: Option<serde_json::Value>,
    #[serde(skip_serializing_if = "Option::is_none")]
    global_stats: Option<serde_json::Value>,
}

pub fn execute(args: &ProfileArgs, index_dir: &str) {
    let kb_name = kb_name_from_dir(index_dir);

    // Try to load index (for cold_chunks), None on failure
    let index: Option<AragIndex> = AragIndex::load(index_dir).ok();

    // Load / rebuild profile
    let p = if args.rebuild {
        profile::rebuild(index_dir, index.as_ref())
    } else {
        profile::load(index_dir, index.as_ref())
    };

    // Check if any filter flag is set
    let any_filter = args.hot_chunks.is_some()
        || args.cold_chunks
        || args.blind_spots
        || args.adoption_rate;

    if any_filter {
        // Filter mode: only output specified fields
        let hot = args.hot_chunks.map(|n| {
            let chunks: Vec<_> = p.hot_chunks.iter().take(n).collect();
            serde_json::to_value(&chunks).unwrap_or(serde_json::json!([]))
        });
        let cold = if args.cold_chunks {
            Some(serde_json::to_value(&p.cold_chunks).unwrap_or(serde_json::json!([])))
        } else {
            None
        };
        let blind = if args.blind_spots {
            Some(serde_json::to_value(&p.blind_spots).unwrap_or(serde_json::json!([])))
        } else {
            None
        };
        let stats = if args.adoption_rate {
            Some(serde_json::to_value(&p.global_stats).unwrap_or(serde_json::json!({})))
        } else {
            None
        };

        let out = ProfileOutput {
            tool: "profile",
            kb: kb_name,
            generated_at: &p.generated_at,
            hot_chunks: hot,
            cold_chunks: cold,
            query_clusters: None,
            blind_spots: blind,
            global_stats: stats,
        };
        output_json(&out, None);
    } else {
        // Complete mode
        let out = ProfileOutput {
            tool: "profile",
            kb: kb_name,
            generated_at: &p.generated_at,
            hot_chunks: Some(
                serde_json::to_value(&p.hot_chunks).unwrap_or(serde_json::json!([])),
            ),
            cold_chunks: Some(
                serde_json::to_value(&p.cold_chunks).unwrap_or(serde_json::json!([])),
            ),
            query_clusters: Some(
                serde_json::to_value(&p.query_clusters).unwrap_or(serde_json::json!([])),
            ),
            blind_spots: Some(
                serde_json::to_value(&p.blind_spots).unwrap_or(serde_json::json!([])),
            ),
            global_stats: Some(
                serde_json::to_value(&p.global_stats).unwrap_or(serde_json::json!({})),
            ),
        };
        output_json(&out, None);
    }

    // Print cache path (to stderr, for debugging)
    let cache = profile_cache_path(index_dir);
    if cache.exists() {
        eprintln!("[profile] cache: {}", cache.display());
    }
}

fn kb_name_from_dir(index_dir: &str) -> String {
    std::path::Path::new(index_dir)
        .file_name()
        .unwrap_or_default()
        .to_string_lossy()
        .to_string()
}
