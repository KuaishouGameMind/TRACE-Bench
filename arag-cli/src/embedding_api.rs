use anyhow::{Context, Result};
use serde::Deserialize;

use crate::config::EmbeddingConfig;

/// HTTP embedding client (OpenAI-compatible /embeddings endpoint)
pub struct EmbeddingClient {
    config: EmbeddingConfig,
    agent: ureq::Agent,
}

#[derive(Deserialize)]
struct EmbeddingResponse {
    data: Vec<EmbeddingData>,
}

#[derive(Deserialize)]
struct EmbeddingData {
    embedding: Vec<f32>,
    index: usize,
}

impl EmbeddingClient {
    pub fn new() -> Self {
        let agent = ureq::AgentBuilder::new()
            .timeout_connect(std::time::Duration::from_secs(10))
            .timeout_read(std::time::Duration::from_secs(120))
            .build();
        Self {
            config: EmbeddingConfig::from_env(),
            agent,
        }
    }

    /// Currently configured model name (for writing index metadata)
    pub fn model_name(&self) -> &str {
        &self.config.model
    }

    /// Encode a batch of texts, return L2-normalized vector list (consistent order with input)
    pub fn embed_batch(&self, texts: &[&str]) -> Result<Vec<Vec<f32>>> {
        if texts.is_empty() {
            return Ok(vec![]);
        }

        let key = std::env::var("ARAG_EMBEDDING_API_KEY").unwrap_or_default();
        if key.is_empty() {
            anyhow::bail!(
                "ARAG_EMBEDDING_API_KEY not set. Run 'arag-cli config set --api-key <key>' \
                 or edit ~/.arag/.env"
            );
        }

        let url = format!("{}/embeddings", self.config.base_url.trim_end_matches('/'));
        let body = serde_json::json!({
            "model": self.config.model,
            "input": texts,
        });

        let resp = retry_request(3, || {
            self.agent
                .post(&url)
                .set("Authorization", &format!("Bearer {}", key))
                .set("Content-Type", "application/json")
                .send_json(&body)
        })
        .context("Embedding API request failed")?;

        let mut parsed: EmbeddingResponse =
            resp.into_json().context("Failed to parse Embedding API response")?;

        // Sort by index to ensure consistent order with input
        parsed.data.sort_by_key(|d| d.index);

        let embeddings = parsed
            .data
            .into_iter()
            .map(|d| l2_normalize(d.embedding))
            .collect();

        Ok(embeddings)
    }
}

/// Exponential backoff retry (429 / 5xx)
fn retry_request<F>(max: usize, mut f: F) -> Result<ureq::Response>
where
    F: FnMut() -> Result<ureq::Response, ureq::Error>,
{
    let mut last_err = String::from("unknown");
    for attempt in 0..max {
        match f() {
            Ok(r) => return Ok(r),
            Err(ureq::Error::Status(code, _)) if code == 429 || code >= 500 => {
                last_err = format!("HTTP {}", code);
                if attempt + 1 < max {
                    let wait = 1u64 << attempt; // 1s, 2s, 4s
                    std::thread::sleep(std::time::Duration::from_secs(wait));
                }
            }
            Err(e) => return Err(anyhow::anyhow!("API request error: {}", e)),
        }
    }
    Err(anyhow::anyhow!("API failed after {} retries: {}", max, last_err))
}

/// L2 normalization (so cosine_similarity = dot_product)
fn l2_normalize(mut v: Vec<f32>) -> Vec<f32> {
    let norm: f32 = v.iter().map(|x| x * x).sum::<f32>().sqrt();
    if norm > 1e-8 {
        for x in &mut v {
            *x /= norm;
        }
    }
    v
}
