use serde::{Deserialize, Serialize};
use std::collections::{HashMap, HashSet};
use std::path::Path;

/// Search log
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct RetrievalLog {
    pub tool_name: String,
    pub tokens: u64,
    #[serde(default)]
    pub metadata: HashMap<String, serde_json::Value>,
}

/// AgentContext: fully compatible with the Python-side JSON format
#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct AgentContext {
    #[serde(default)]
    pub total_retrieved_tokens: u64,
    #[serde(default)]
    pub retrieval_logs: Vec<RetrievalLog>,
    #[serde(default)]
    pub read_chunk_ids: HashSet<String>,
    #[serde(default)]
    pub search_history: Vec<serde_json::Value>,
}

impl AgentContext {
    pub fn add_retrieval_log(
        &mut self,
        tool_name: &str,
        tokens: u64,
        metadata: HashMap<String, serde_json::Value>,
    ) {
        self.total_retrieved_tokens += tokens;
        self.retrieval_logs.push(RetrievalLog {
            tool_name: tool_name.to_string(),
            tokens,
            metadata,
        });
    }

    pub fn mark_chunk_as_read(&mut self, chunk_id: &str) {
        self.read_chunk_ids.insert(chunk_id.to_string());
    }

    #[allow(dead_code)]
    pub fn is_chunk_read(&self, chunk_id: &str) -> bool {
        self.read_chunk_ids.contains(chunk_id)
    }
}

/// Load session from file (silently fall back to empty context on failure)
pub fn load_context(path: &str) -> AgentContext {
    let p = Path::new(path);
    if !p.exists() {
        return AgentContext::default();
    }
    match std::fs::read_to_string(p) {
        Ok(content) => serde_json::from_str(&content).unwrap_or_default(),
        Err(_) => AgentContext::default(),
    }
}

/// Save session to file (silently ignore on failure, consistent with Python behavior)
pub fn save_context(path: &str, ctx: &AgentContext) {
    let json = match serde_json::to_string_pretty(ctx) {
        Ok(j) => j,
        Err(_) => return,
    };
    if let Some(parent) = Path::new(path).parent() {
        let _ = std::fs::create_dir_all(parent);
    }
    let _ = std::fs::write(path, json);
}
