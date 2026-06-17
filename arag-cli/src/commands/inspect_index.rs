use clap::Args;
use serde::Serialize;

use crate::index::{pickle_index_exists, rust_index_exists, AragIndex};
use crate::output::output_json;

#[derive(Debug, Args)]
pub struct InspectIndexArgs {
    /// Output file path
    #[arg(short, long)]
    pub output: Option<String>,
}

#[derive(Serialize)]
struct InspectOutput {
    tool: &'static str,
    index: IndexInfo,
}

#[derive(Serialize)]
struct IndexInfo {
    exists: bool,
    format: &'static str,
    path: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    total_sentences: Option<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    total_chunks: Option<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    embedding_dim: Option<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    embedding_model: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    sample_chunk_ids: Option<Vec<String>>,
    #[serde(skip_serializing_if = "Option::is_none")]
    has_embeddings: Option<bool>,
}

pub fn execute(args: &InspectIndexArgs, index_dir: &str) {
    let has_rust = rust_index_exists(index_dir);
    let has_pickle = pickle_index_exists(index_dir);

    let output = if has_rust {
        match AragIndex::load(index_dir) {
            Ok(index) => {
                let emb_path = std::path::Path::new(index_dir).join("arag_embeddings.bin");
                let has_emb = emb_path.exists();
                let sample_ids: Vec<String> = index.chunk_ids().into_iter().take(5).collect();

                InspectOutput {
                    tool: "inspect_index",
                    index: IndexInfo {
                        exists: true,
                        format: "rust_native",
                        path: std::path::Path::new(index_dir)
                            .join("arag_index.json")
                            .display()
                            .to_string(),
                        total_sentences: Some(index.sentences.len()),
                        total_chunks: Some(index.chunks.len()),
                        embedding_dim: Some(index.embedding_dim),
                        embedding_model: Some(index.model_name.clone()),
                        sample_chunk_ids: Some(sample_ids),
                        has_embeddings: Some(has_emb),
                    },
                }
            }
            Err(_) => not_found(index_dir),
        }
    } else if has_pickle {
        InspectOutput {
            tool: "inspect_index",
            index: IndexInfo {
                exists: true,
                format: "pickle",
                path: std::path::Path::new(index_dir)
                    .join("sentence_index.pkl")
                    .display()
                    .to_string(),
                total_sentences: None,
                total_chunks: None,
                embedding_dim: None,
                embedding_model: None,
                sample_chunk_ids: None,
                has_embeddings: None,
            },
        }
    } else {
        not_found(index_dir)
    };

    output_json(&output, args.output.as_deref());
}

fn not_found(index_dir: &str) -> InspectOutput {
    InspectOutput {
        tool: "inspect_index",
        index: IndexInfo {
            exists: false,
            format: "none",
            path: index_dir.to_string(),
            total_sentences: None,
            total_chunks: None,
            embedding_dim: None,
            embedding_model: None,
            sample_chunk_ids: None,
            has_embeddings: None,
        },
    }
}
