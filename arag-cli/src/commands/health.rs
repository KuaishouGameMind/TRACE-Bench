use clap::Args;
use serde::Serialize;

use crate::config::EmbeddingConfig;
use crate::index::{rust_index_exists, AragIndex};
use crate::markitdown::MarkitdownConverter;
use crate::output::output_json;

const VERSION: &str = env!("CARGO_PKG_VERSION");

#[derive(Debug, Args)]
pub struct HealthArgs {
    /// Output file path
    #[arg(short, long)]
    pub output: Option<String>,
}

#[derive(Serialize)]
struct HealthOutput {
    version: String,
    status: &'static str,
    tools: Vec<&'static str>,
    index: HealthIndex,
    embedding_backend: HealthEmbedding,
    markitdown: HealthMarkitdown,
    config: HealthConfig,
}

#[derive(Serialize)]
struct HealthMarkitdown {
    available: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    version: Option<String>,
}

#[derive(Serialize)]
struct HealthIndex {
    exists: bool,
    format: &'static str,
    path: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    total_chunks: Option<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    total_sentences: Option<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    embedding_model: Option<String>,
}

#[derive(Serialize)]
struct HealthEmbedding {
    base_url: String,
    model: String,
}

#[derive(Serialize)]
struct HealthConfig {
    index_dir: String,
    session: Option<String>,
    output_format: String,
}

pub fn execute(
    args: &HealthArgs,
    index_dir: &str,
    session_path: Option<&str>,
    output_format: &str,
) {
    let has_rust_index = rust_index_exists(index_dir);

    let (status, index_info) = if has_rust_index {
        match AragIndex::load(index_dir) {
            Ok(idx) => (
                "ready",
                HealthIndex {
                    exists: true,
                    format: "rust_native",
                    path: std::path::Path::new(index_dir)
                        .join("arag_index.json")
                        .display()
                        .to_string(),
                    total_chunks: Some(idx.chunks.len()),
                    total_sentences: Some(idx.sentences.len()),
                    embedding_model: Some(idx.model_name),
                },
            ),
            Err(_) => (
                "degraded",
                HealthIndex {
                    exists: false,
                    format: "none",
                    path: index_dir.to_string(),
                    total_chunks: None,
                    total_sentences: None,
                    embedding_model: None,
                },
            ),
        }
    } else {
        let has_pickle = crate::index::pickle_index_exists(index_dir);
        if has_pickle {
            (
                "degraded",
                HealthIndex {
                    exists: true,
                    format: "pickle",
                    path: std::path::Path::new(index_dir)
                        .join("sentence_index.pkl")
                        .display()
                        .to_string(),
                    total_chunks: None,
                    total_sentences: None,
                    embedding_model: None,
                },
            )
        } else {
            (
                "degraded",
                HealthIndex {
                    exists: false,
                    format: "none",
                    path: index_dir.to_string(),
                    total_chunks: None,
                    total_sentences: None,
                    embedding_model: None,
                },
            )
        }
    };

    let emb_cfg = EmbeddingConfig::from_env();
    let md_available = MarkitdownConverter::is_available();
    let md_version = if md_available {
        MarkitdownConverter::version()
    } else {
        None
    };

    let output = HealthOutput {
        version: VERSION.to_string(),
        status,
        tools: vec!["keyword_search", "semantic_search", "read_chunk"],
        index: index_info,
        embedding_backend: HealthEmbedding {
            base_url: emb_cfg.base_url,
            model: emb_cfg.model,
        },
        markitdown: HealthMarkitdown {
            available: md_available,
            version: md_version,
        },
        config: HealthConfig {
            index_dir: index_dir.to_string(),
            session: session_path.map(|s| s.to_string()),
            output_format: output_format.to_string(),
        },
    };

    output_json(&output, args.output.as_deref());
}
