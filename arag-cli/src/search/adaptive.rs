/// Personalization config and adaptive scoring (Phase 3a)
use serde::{Deserialize, Serialize};
use std::path::Path;

const PERSONALIZATION_FILE: &str = "personalization.json";

/// Configuration stored in `~/.arag/kb/<name>/personalization.json`
#[derive(Serialize, Deserialize, Clone)]
pub struct PersonalizationConfig {
    pub enabled: bool,
    /// Hot chunk boost coefficient
    pub alpha_hot: f64,
    /// Stale penalty coefficient
    pub beta_stale: f64,
    /// RRF smoothing parameter
    pub k_rrf: f64,
    /// BM25 fusion weight
    pub bm25_weight: f64,
    /// Semantic fusion weight
    pub sem_weight: f64,
}

impl Default for PersonalizationConfig {
    fn default() -> Self {
        Self {
            enabled: true,
            alpha_hot: 0.1,
            beta_stale: 0.05,
            k_rrf: 60.0,
            bm25_weight: 0.4,
            sem_weight: 0.6,
        }
    }
}

/// Load config from kb_dir; silently fall back to defaults if not found or parse fails
pub fn load_config(kb_dir: &str) -> PersonalizationConfig {
    let path = Path::new(kb_dir).join(PERSONALIZATION_FILE);
    if !path.exists() {
        return PersonalizationConfig::default();
    }
    let content = match std::fs::read_to_string(&path) {
        Ok(c) => c,
        Err(_) => return PersonalizationConfig::default(),
    };
    serde_json::from_str(&content).unwrap_or_default()
}

/// Personalization bonus/penalty coefficients (for output display)
pub struct PersonalizationFactors {
    pub hot_boost: f64,
    pub staleness_penalty: f64,
}

/// Calculate personalization coefficients based on hot score and staleness days
pub fn compute_factors(
    cfg: &PersonalizationConfig,
    hot_score: f64,
    staleness_days: f64,
) -> PersonalizationFactors {
    let hot_boost = 1.0 + cfg.alpha_hot * (1.0 + hot_score).ln();

    let staleness_factor = (staleness_days / 180.0).min(1.0);
    let staleness_penalty = 1.0 - cfg.beta_stale * staleness_factor;

    PersonalizationFactors {
        hot_boost,
        staleness_penalty,
    }
}

/// Apply personalized score
pub fn apply_personalization(base_score: f64, factors: &PersonalizationFactors) -> f64 {
    base_score * factors.hot_boost * factors.staleness_penalty
}

