/// Embedding API configuration (base_url and model, both excluding key)
pub struct EmbeddingConfig {
    pub base_url: String,
    pub model: String,
}

// Default values consistent with .env, overridable via environment variables
const DEFAULT_BASE_URL: &str = "";
const DEFAULT_MODEL: &str = "QWEN_3_Embedding_4B";

impl EmbeddingConfig {
    pub fn from_env() -> Self {
        let base_url = std::env::var("ARAG_EMBEDDING_BASE_URL")
            .unwrap_or_else(|_| DEFAULT_BASE_URL.to_string());
        if base_url.is_empty() {
            eprintln!(
                "✗ ARAG_EMBEDDING_BASE_URL not set. Run 'arag-cli config set --base-url <url>' \
                 or edit ~/.arag/.env"
            );
        }
        Self {
            base_url,
            model: std::env::var("ARAG_EMBEDDING_MODEL")
                .unwrap_or_else(|_| DEFAULT_MODEL.to_string()),
        }
    }
}
