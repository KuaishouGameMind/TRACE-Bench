use anyhow::Result;

use crate::embedding_api::EmbeddingClient;

/// Encode a single query (used during semantic search)
pub fn encode_query(query: &str) -> Result<Vec<f32>> {
    let client = EmbeddingClient::new();
    let results = client.embed_batch(&[query])?;
    results
        .into_iter()
        .next()
        .ok_or_else(|| anyhow::anyhow!("Embedding API returned empty result"))
}

/// Batch encode sentences, return (flattened f32 vector, embedding_dim)
///
/// Call API in batches of batch_size, progress_cb(done, total) for updating progress.
pub fn encode_sentences(
    sentences: &[String],
    batch_size: usize,
    progress_cb: Option<&dyn Fn(usize, usize)>,
) -> Result<(Vec<f32>, usize)> {
    let client = EmbeddingClient::new();
    let total = sentences.len();
    let mut all_flat: Vec<f32> = Vec::new();
    let mut embedding_dim: Option<usize> = None;
    let mut done = 0usize;

    for chunk in sentences.chunks(batch_size) {
        let texts: Vec<&str> = chunk.iter().map(|s| s.as_str()).collect();
        let batch = client.embed_batch(&texts)?;

        for emb in &batch {
            if embedding_dim.is_none() {
                embedding_dim = Some(emb.len());
            }
            all_flat.extend_from_slice(emb);
        }

        done += chunk.len();
        if let Some(cb) = progress_cb {
            cb(done, total);
        }
    }

    let dim = embedding_dim.ok_or_else(|| anyhow::anyhow!("Failed to obtain embedding dimension"))?;
    Ok((all_flat, dim))
}

/// Return the currently configured embedding model name
pub fn model_name() -> String {
    EmbeddingClient::new().model_name().to_string()
}

// ---- Semantic search structures (keep interface unchanged) ----

#[derive(Debug, Clone)]
pub struct SemanticResult {
    pub chunk_id: String,
    pub score: f32,
    pub matched_sentences: Vec<MatchedSentence>,
    pub retrieved_tokens: u64,
}

#[derive(Debug, Clone)]
pub struct MatchedSentence {
    pub text: String,
    pub similarity: f32,
}

/// Execute semantic search: query embedding → cosine similarity → chunk aggregation
pub fn semantic_search(
    query_embedding: &[f32],
    index: &crate::index::LoadedIndex,
    top_k: usize,
) -> Vec<SemanticResult> {
    use std::collections::HashMap;

    let sims = index.cosine_similarities(query_embedding);
    let n = sims.len();
    let top_n = top_k * 3;

    let mut indices: Vec<usize> = (0..n).collect();
    indices.sort_by(|&a, &b| {
        sims[b]
            .partial_cmp(&sims[a])
            .unwrap_or(std::cmp::Ordering::Equal)
    });
    indices.truncate(top_n);

    let mut chunk_groups: HashMap<String, Vec<(usize, f32)>> = HashMap::new();
    for &i in &indices {
        let chunk_id = &index.meta.sentence_to_chunk[i];
        chunk_groups
            .entry(chunk_id.clone())
            .or_default()
            .push((i, sims[i]));
    }

    let mut chunk_scores: Vec<(String, f32, Vec<(usize, f32)>)> = chunk_groups
        .into_iter()
        .map(|(cid, sents)| {
            let max_score = sents.iter().map(|s| s.1).fold(f32::NEG_INFINITY, f32::max);
            (cid, max_score, sents)
        })
        .collect();

    chunk_scores.sort_by(|a, b| b.1.partial_cmp(&a.1).unwrap_or(std::cmp::Ordering::Equal));
    chunk_scores.truncate(top_k);

    chunk_scores
        .into_iter()
        .map(|(chunk_id, score, mut sents)| {
            sents.sort_by_key(|s| s.0);

            let matched_sentences: Vec<MatchedSentence> = sents
                .iter()
                .map(|&(i, sim)| MatchedSentence {
                    text: index.meta.sentences[i].clone(),
                    similarity: sim,
                })
                .collect();

            let total_tokens: u64 = matched_sentences
                .iter()
                .map(|s| crate::tokenizer::estimate_tokens(&s.text) as u64)
                .sum();

            SemanticResult {
                chunk_id,
                score,
                matched_sentences,
                retrieved_tokens: total_tokens,
            }
        })
        .collect()
}
