use anyhow::{Context, Result};
use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::path::Path;

/// Rust native index format (arag_index.json)
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct AragIndex {
    pub format_version: u32,
    pub model_name: String,
    pub embedding_dim: usize,
    pub sentences: Vec<String>,
    pub sentence_to_chunk: Vec<String>,
    pub chunks: HashMap<String, serde_json::Value>,
}

/// Complete index (including embeddings)
pub struct LoadedIndex {
    pub meta: AragIndex,
    /// Flat f32 array, shape = (n_sentences, embedding_dim)
    pub embeddings: Vec<f32>,
}

impl AragIndex {
    /// Load index metadata from JSON file
    pub fn load(index_dir: &str) -> Result<Self> {
        let json_path = Path::new(index_dir).join("arag_index.json");
        let content = std::fs::read_to_string(&json_path)
            .with_context(|| format!("Cannot read index: {}", json_path.display()))?;
        let index: AragIndex =
            serde_json::from_str(&content).with_context(|| "Index JSON format is invalid")?;
        Ok(index)
    }

    /// Get chunk text
    pub fn get_chunk_text(&self, chunk_id: &str) -> Option<String> {
        self.chunks.get(chunk_id).and_then(|v| {
            // Support two formats: {"text": "..."} or plain string
            v.get("text")
                .and_then(|t| t.as_str())
                .or_else(|| v.as_str())
                .map(|s| s.to_string())
        })
    }

    /// Get all chunk IDs (preserving order)
    pub fn chunk_ids(&self) -> Vec<String> {
        let mut ids: Vec<String> = self.chunks.keys().cloned().collect();
        // Try numeric sort
        ids.sort_by(|a, b| match (a.parse::<u64>(), b.parse::<u64>()) {
            (Ok(na), Ok(nb)) => na.cmp(&nb),
            _ => a.cmp(b),
        });
        ids
    }

    /// Get all chunk texts, mapped by chunk_id
    pub fn all_chunk_texts(&self) -> HashMap<String, String> {
        self.chunks
            .iter()
            .filter_map(|(id, v)| {
                let text = v
                    .get("text")
                    .and_then(|t| t.as_str())
                    .or_else(|| v.as_str())?;
                Some((id.clone(), text.to_string()))
            })
            .collect()
    }
}

impl LoadedIndex {
    /// Load complete index (including embeddings), validate model_name matches current config
    pub fn load(index_dir: &str) -> Result<Self> {
        let meta = AragIndex::load(index_dir)?;

        // Validate that the index's model_name matches the current embedding config
        let current_model = crate::embedding::model_name();
        if meta.model_name != current_model {
            anyhow::bail!(
                "Index model mismatch: index uses \"{}\", current config is \"{}\".\n\
                 Semantic search results will be unreliable. Rebuild index with the same model: arag-cli build-index",
                meta.model_name,
                current_model
            );
        }

        let bin_path = Path::new(index_dir).join("arag_embeddings.bin");
        let embeddings = if bin_path.exists() {
            load_embeddings(&bin_path, meta.sentences.len(), meta.embedding_dim)?
        } else {
            vec![]
        };

        Ok(Self { meta, embeddings })
    }

    /// Compute cosine similarity between query vector and all sentences (embeddings are L2-normalized, dot product = cosine)
    pub fn cosine_similarities(&self, query_embedding: &[f32]) -> Vec<f32> {
        let d = self.meta.embedding_dim;
        let n = self.meta.sentences.len();
        let mut sims = vec![0.0f32; n];
        for i in 0..n {
            let emb = &self.embeddings[i * d..(i + 1) * d];
            sims[i] = dot_product(emb, query_embedding);
        }
        sims
    }
}

/// Load f32 embeddings from binary file
fn load_embeddings(path: &Path, n: usize, d: usize) -> Result<Vec<f32>> {
    let bytes =
        std::fs::read(path).with_context(|| format!("Cannot read embeddings: {}", path.display()))?;
    let expected = n * d * 4;
    anyhow::ensure!(
        bytes.len() == expected,
        "Embeddings file size mismatch: expected {} bytes, got {} bytes",
        expected,
        bytes.len()
    );
    let mut embeddings = vec![0.0f32; n * d];
    for i in 0..n * d {
        embeddings[i] = f32::from_le_bytes([
            bytes[i * 4],
            bytes[i * 4 + 1],
            bytes[i * 4 + 2],
            bytes[i * 4 + 3],
        ]);
    }
    Ok(embeddings)
}

/// Vector dot product
pub fn dot_product(a: &[f32], b: &[f32]) -> f32 {
    a.iter().zip(b.iter()).map(|(x, y)| x * y).sum()
}

/// Check if Rust native index exists
pub fn rust_index_exists(index_dir: &str) -> bool {
    Path::new(index_dir).join("arag_index.json").exists()
}

/// Check if legacy pickle index exists
pub fn pickle_index_exists(index_dir: &str) -> bool {
    Path::new(index_dir).join("sentence_index.pkl").exists()
}

