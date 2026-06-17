use regex::Regex;
use std::collections::HashMap;

use crate::index::AragIndex;
use crate::tokenizer::{estimate_tokens, truncate_to_tokens};

// BM25 hyperparameters (consistent with Python side)
const BM25_K1: f64 = 1.5;
const BM25_B: f64 = 0.75;

// Snippet extraction parameters
const MAX_SENTENCES_PER_CHUNK: usize = 4;
const MAX_TOKENS_PER_SENTENCE: usize = 150;
const CONTEXT_WINDOW: usize = 1;

/// Keyword normalization (consistent with Python normalize_keywords)
pub fn normalize_keywords(raw: &[String]) -> Vec<String> {
    let mut result = Vec::new();
    for kw in raw {
        // Strip leading/trailing whitespace and quotes
        let trimmed = kw.trim().trim_matches('"').trim_matches('\'').trim();
        if trimmed.is_empty() {
            continue;
        }
        // Split keywords containing spaces
        if trimmed.contains(' ') || trimmed.contains('\t') {
            for part in trimmed.split_whitespace() {
                if !part.is_empty() {
                    result.push(part.to_string());
                }
            }
        } else {
            result.push(trimmed.to_string());
        }
    }
    result
}

/// BM25 search result
#[derive(Debug, Clone)]
pub struct Bm25Result {
    pub chunk_id: String,
    pub score: f64,
    pub snippet: String,
    pub matched_keywords: Vec<String>,
    pub retrieved_tokens: u64,
}

/// BM25 search engine
pub struct Bm25Engine {
    /// chunk_id → text
    chunk_texts: HashMap<String, String>,
    /// chunk_id → word count (text.split_whitespace)
    doc_lengths: HashMap<String, usize>,
    /// Average document length
    avg_dl: f64,
    /// Total document count
    n: usize,
    /// chunk_id list (maintains sort order)
    chunk_ids: Vec<String>,
}

impl Bm25Engine {
    /// Build BM25 engine from index
    pub fn from_index(index: &AragIndex) -> Self {
        let chunk_texts = index.all_chunk_texts();
        let mut doc_lengths = HashMap::new();
        let mut total_dl: usize = 0;

        for (id, text) in &chunk_texts {
            // Consistent with Python: text.split() for word count
            let dl = text.split_whitespace().count();
            doc_lengths.insert(id.clone(), dl);
            total_dl += dl;
        }

        let n = chunk_texts.len();
        let avg_dl = if n > 0 {
            total_dl as f64 / n as f64
        } else {
            1.0
        };
        let chunk_ids = index.chunk_ids();

        Self {
            chunk_texts,
            doc_lengths,
            avg_dl,
            n,
            chunk_ids,
        }
    }

    /// Execute BM25 search
    pub fn search(&self, keywords: &[String], top_k: usize) -> Vec<Bm25Result> {
        if keywords.is_empty() || self.n == 0 {
            return vec![];
        }

        let keywords_lower: Vec<String> = keywords.iter().map(|k| k.to_lowercase()).collect();

        // Calculate df for each keyword
        let mut df_map: HashMap<&str, usize> = HashMap::new();
        for kw in &keywords_lower {
            let df = self
                .chunk_texts
                .values()
                .filter(|text| text.to_lowercase().contains(kw.as_str()))
                .count();
            df_map.insert(kw, df);
        }

        // Calculate BM25 score for each chunk
        let mut scores: Vec<(String, f64, Vec<String>)> = Vec::new();

        for chunk_id in &self.chunk_ids {
            let text = match self.chunk_texts.get(chunk_id) {
                Some(t) => t,
                None => continue,
            };
            let text_lower = text.to_lowercase();
            let dl = *self.doc_lengths.get(chunk_id).unwrap_or(&0) as f64;

            let mut total_score = 0.0;
            let mut matched = Vec::new();

            for kw in &keywords_lower {
                let tf = text_lower.matches(kw.as_str()).count() as f64;
                if tf == 0.0 {
                    continue;
                }

                let df = *df_map.get(kw.as_str()).unwrap_or(&0) as f64;
                let n = self.n as f64;

                // IDF: Robertson IDF with +1 to prevent negative
                let idf = ((n - df + 0.5) / (df + 0.5) + 1.0).ln();

                // TF normalization
                let tf_norm = (tf * (BM25_K1 + 1.0))
                    / (tf + BM25_K1 * (1.0 - BM25_B + BM25_B * dl / self.avg_dl));

                total_score += idf * tf_norm;
                matched.push(kw.clone());
            }

            if total_score > 0.0 {
                scores.push((chunk_id.clone(), total_score, matched));
            }
        }

        // Sort by score descending
        scores.sort_by(|a, b| b.1.partial_cmp(&a.1).unwrap_or(std::cmp::Ordering::Equal));
        scores.truncate(top_k);

        // Generate results (with snippet)
        scores
            .into_iter()
            .map(|(chunk_id, score, matched)| {
                let text = self.chunk_texts.get(&chunk_id).unwrap();
                let snippet = extract_snippet(text, &matched);
                let retrieved_tokens = estimate_tokens(&snippet) as u64;
                Bm25Result {
                    chunk_id,
                    score,
                    snippet,
                    matched_keywords: matched,
                    retrieved_tokens,
                }
            })
            .collect()
    }
}

/// Extract snippet from chunk text (consistent with Python _extract_evidence_snippet)
pub fn extract_snippet(text: &str, keywords: &[String]) -> String {
    let re = Regex::new(r"[.!?\n]+").unwrap();
    let sentences: Vec<&str> = re
        .split(text)
        .map(|s| s.trim())
        .filter(|s| !s.is_empty())
        .collect();

    if sentences.is_empty() {
        return truncate_to_tokens(text, MAX_TOKENS_PER_SENTENCE);
    }

    // Find hit sentences
    let mut hit_indices: Vec<usize> = Vec::new();
    for (i, sent) in sentences.iter().enumerate() {
        let sent_lower = sent.to_lowercase();
        if keywords.iter().any(|kw| sent_lower.contains(kw.as_str())) {
            hit_indices.push(i);
        }
    }

    if hit_indices.is_empty() {
        // No hits, return beginning
        let combined: String = sentences
            .iter()
            .take(MAX_SENTENCES_PER_CHUNK)
            .map(|s| truncate_to_tokens(s, MAX_TOKENS_PER_SENTENCE))
            .collect::<Vec<_>>()
            .join(" | ");
        return combined;
    }

    // Expand context window
    let mut expanded: Vec<usize> = Vec::new();
    for &idx in &hit_indices {
        let start = idx.saturating_sub(CONTEXT_WINDOW);
        let end = (idx + CONTEXT_WINDOW + 1).min(sentences.len());
        for i in start..end {
            if !expanded.contains(&i) {
                expanded.push(i);
            }
        }
    }
    expanded.sort();
    expanded.truncate(MAX_SENTENCES_PER_CHUNK);

    // Truncate and join
    expanded
        .iter()
        .map(|&i| truncate_to_tokens(sentences[i], MAX_TOKENS_PER_SENTENCE))
        .collect::<Vec<_>>()
        .join(" | ")
}

