/// Lint KB health check (Phase 4b)
///
/// 7 checks:
/// 1. Orphan chunks (cold_chunks that have never been hit)
/// 2. High recall low adoption (followup_count / hit_count < 0.1)
/// 3. High-duplicate chunks (cosine > 0.95)
/// 4. Stale files (manifest mtime exceeds N months)
/// 5. Manifest drift (manifest-recorded files no longer exist)
/// 6. Oversized chunks (token > chunk_size × 1.5)
/// 7. KB blind spots (profile.blind_spots)
use clap::Args;
use serde::Serialize;
use std::collections::HashSet;
use std::path::Path;

use crate::error::{CliError, ErrorCode};
use crate::index::AragIndex;
use crate::manifest::Manifest;
use crate::output::output_json;
use crate::profile;
use crate::tokenizer::estimate_tokens;

#[derive(Debug, Args)]
pub struct LintArgs {
    /// Oversized chunk judgment factor (chunk_size × this factor = threshold, default 1.5)
    #[arg(long, default_value_t = 1.5)]
    pub chunk_size_factor: f64,

    /// Baseline chunk size (tokens), default 500
    #[arg(long, default_value_t = 500)]
    pub chunk_size: usize,

    /// Stale file threshold (months), default 6
    #[arg(long, default_value_t = 6)]
    pub stale_months: u64,

    /// High-duplicate detection cosine threshold, default 0.95
    #[arg(long, default_value_t = 0.95)]
    pub duplicate_threshold: f32,

    /// Only output checks with issues (skip passed items)
    #[arg(long)]
    pub issues_only: bool,

    /// Output file path
    #[arg(short, long)]
    pub output: Option<String>,
}

#[derive(Serialize)]
struct LintOutput {
    tool: &'static str,
    version: &'static str,
    checks: Vec<CheckResult>,
    summary: LintSummary,
}

#[derive(Serialize)]
struct CheckResult {
    id: &'static str,
    name: String,
    status: &'static str,
    count: Option<usize>,
    items: Vec<serde_json::Value>,
    #[serde(skip_serializing_if = "Option::is_none")]
    hint: Option<String>,
}

#[derive(Serialize)]
struct LintSummary {
    total: usize,
    passed: usize,
    issues: usize,
}

pub fn execute(args: &LintArgs, index_dir: &str) {
    // Load index
    let index = match AragIndex::load(index_dir) {
        Ok(idx) => idx,
        Err(e) => {
            CliError::new(ErrorCode::IndexNotFound, format!("Failed to load index: {e}"))
                .with_hint("Please run arag-cli build-index first to build the index")
                .exit();
        }
    };

    // Load manifest (optional)
    let manifest = Manifest::load(Path::new(index_dir)).ok();

    // Load profile
    let prof = profile::load(index_dir, Some(&index));

    let mut checks: Vec<CheckResult> = Vec::new();

    // 1. Orphan chunks
    checks.push(check_orphan_chunks(&prof));

    // 2. High recall low adoption
    checks.push(check_low_adoption(&prof));

    // 3. High-duplicate chunks (text-based Jaccard, avoids loading embeddings)
    checks.push(check_duplicate_chunks(&index, args.duplicate_threshold));

    // 4. Stale files
    if let Some(ref m) = manifest {
        checks.push(check_stale_files(m, args.stale_months));
    } else {
        checks.push(CheckResult {
            id: "stale_files",
            name: "Stale file".to_string(),
            status: "skipped",
            count: None,
            items: vec![],
            hint: Some("manifest.json not found, skipping".to_string()),
        });
    }

    // 5. Manifest drift
    if let Some(ref m) = manifest {
        checks.push(check_manifest_drift(m, index_dir));
    } else {
        checks.push(CheckResult {
            id: "manifest_drift",
            name: "Manifest drift".to_string(),
            status: "skipped",
            count: None,
            items: vec![],
            hint: Some("manifest.json not found, skipping".to_string()),
        });
    }

    // 6. Oversized chunks
    checks.push(check_oversized_chunks(&index, args.chunk_size, args.chunk_size_factor));

    // 7. KB blind spots
    checks.push(check_blind_spots(&prof));

    // Summary
    let passed = checks.iter().filter(|c| c.status == "passed").count();
    let issues = checks.iter().filter(|c| c.status == "issue").count();

    let output = LintOutput {
        tool: "lint",
        version: "0.11.0",
        checks: if args.issues_only {
            checks.into_iter().filter(|c| c.status != "passed").collect()
        } else {
            checks
        },
        summary: LintSummary {
            total: passed + issues + 0, // skipped not counted in total
            passed,
            issues,
        },
    };

    output_json(&output, args.output.as_deref());
}

// ─── 1. Orphan chunks ─────────────────────────────────────────────

fn check_orphan_chunks(prof: &profile::UserProfile) -> CheckResult {
    let orphans: Vec<serde_json::Value> = prof
        .cold_chunks
        .iter()
        .filter(|c| c.never_hit)
        .map(|c| serde_json::json!({"chunk_id": c.chunk_id}))
        .collect();
    let count = orphans.len();
    if count == 0 {
        CheckResult {
            id: "orphan_chunks",
            name: "Orphan chunk".to_string(),
            status: "passed",
            count: Some(0),
            items: vec![],
            hint: None,
        }
    } else {
        CheckResult {
            id: "orphan_chunks",
            name: "Orphan chunk".to_string(),
            status: "issue",
            count: Some(count),
            items: orphans,
            hint: Some("Chunk never hit by search; consider removing or enriching content".to_string()),
        }
    }
}

// ─── 2. High recall low adoption ──────────────────────────────────

fn check_low_adoption(prof: &profile::UserProfile) -> CheckResult {
    let low: Vec<serde_json::Value> = prof
        .hot_chunks
        .iter()
        .filter(|c| {
            c.hit_count > 0 && (c.followup_count as f64 / c.hit_count as f64) < 0.1
        })
        .map(|c| {
            serde_json::json!({
                "chunk_id": c.chunk_id,
                "hit_count": c.hit_count,
                "followup_count": c.followup_count,
                "adoption_rate": if c.hit_count > 0 {
                    format!("{:.2}", c.followup_count as f64 / c.hit_count as f64)
                } else {
                    "N/A".to_string()
                },
            })
        })
        .collect();
    let count = low.len();
    if count == 0 {
        CheckResult {
            id: "low_adoption",
            name: "High recall low adoption".to_string(),
            status: "passed",
            count: Some(0),
            items: vec![],
            hint: None,
        }
    } else {
        CheckResult {
            id: "low_adoption",
            name: "High recall low adoption".to_string(),
            status: "issue",
            count: Some(count),
            items: low,
            hint: Some("Chunk with high hits but low followup; content may not be useful enough".to_string()),
        }
    }
}

// ─── 3. High-duplicate chunks ─────────────────────────────────────

fn check_duplicate_chunks(index: &AragIndex, threshold: f32) -> CheckResult {
    let chunk_texts = index.all_chunk_texts();
    let ids: Vec<String> = {
        let mut v: Vec<String> = chunk_texts.keys().cloned().collect();
        v.sort_by(|a, b| match (a.parse::<u64>(), b.parse::<u64>()) {
            (Ok(na), Ok(nb)) => na.cmp(&nb),
            _ => a.cmp(b),
        });
        v
    };

    // For large indices, only sample first 500 chunks (avoid O(n²) slowness)
    let max_compare = 500;
    let sampled: Vec<&str> = if ids.len() > max_compare {
        ids.iter().take(max_compare).map(|id| id.as_str()).collect()
    } else {
        ids.iter().map(|id| id.as_str()).collect()
    };

    let mut duplicates: Vec<serde_json::Value> = Vec::new();
    for i in 0..sampled.len() {
        let text_i = chunk_texts.get(sampled[i]).map(|s| s.as_str()).unwrap_or("");
        let chars_i: Vec<char> = text_i.chars().collect();
        let ngrams_i = char_ngrams(&chars_i, 3);
        for j in (i + 1)..sampled.len() {
            let text_j = chunk_texts.get(sampled[j]).map(|s| s.as_str()).unwrap_or("");
            let chars_j: Vec<char> = text_j.chars().collect();
            let ngrams_j = char_ngrams(&chars_j, 3);
            let sim = jaccard_similarity(&ngrams_i, &ngrams_j);
            // Approximate Jaccard as cosine threshold detection
            if sim > threshold as f64 {
                duplicates.push(serde_json::json!({
                    "chunk_a": sampled[i],
                    "chunk_b": sampled[j],
                    "similarity": format!("{:.3}", sim),
                }));
            }
        }
        // Truncate if too many found
        if duplicates.len() >= 20 {
            break;
        }
    }

    let truncated = duplicates.len() >= 20;
    let count = duplicates.len();
    if count == 0 {
        CheckResult {
            id: "duplicate_chunks",
            name: "High-duplicate chunk".to_string(),
            status: "passed",
            count: Some(0),
            items: vec![],
            hint: None,
        }
    } else {
        CheckResult {
            id: "duplicate_chunks",
            name: "High-duplicate chunk".to_string(),
            status: "issue",
            count: Some(count),
            items: duplicates,
            hint: if truncated {
                Some("Results truncated to first 20 pairs; consider merging or deduplication".to_string())
            } else {
                Some("Chunk pairs with highly duplicate content; consider merging or deduplication".to_string())
            },
        }
    }
}

/// Character-level n-gram set (for Jaccard approximation of cosine)
fn char_ngrams(chars: &[char], n: usize) -> HashSet<String> {
    if chars.len() < n {
        let s: String = chars.iter().collect();
        if s.is_empty() {
            HashSet::new()
        } else {
            [s].into_iter().collect()
        }
    } else {
        chars.windows(n).map(|w| w.iter().collect::<String>()).collect()
    }
}

fn jaccard_similarity(a: &HashSet<String>, b: &HashSet<String>) -> f64 {
    if a.is_empty() && b.is_empty() {
        return 1.0;
    }
    let inter = a.intersection(b).count() as f64;
    let union = a.union(b).count() as f64;
    if union == 0.0 { 0.0 } else { inter / union }
}

// ─── 4. Stale files ───────────────────────────────────────────────

fn check_stale_files(manifest: &Manifest, stale_months: u64) -> CheckResult {
    let now_secs = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .unwrap_or_default()
        .as_secs();
    let threshold_secs = stale_months * 30 * 24 * 3600; // Rough: 30 days per month

    let stale: Vec<serde_json::Value> = manifest
        .files
        .iter()
        .filter(|(_, entry)| {
            let age = now_secs.saturating_sub(entry.mtime);
            age > threshold_secs
        })
        .map(|(path, entry)| {
            let age_months = if entry.mtime > 0 {
                (now_secs.saturating_sub(entry.mtime)) as f64 / (30.0 * 24.0 * 3600.0)
            } else {
                0.0
            };
            serde_json::json!({
                "file": path,
                "mtime": entry.mtime,
                "age_months": format!("{:.1}", age_months),
            })
        })
        .collect();
    let count = stale.len();
    if count == 0 {
        CheckResult {
            id: "stale_files",
            name: "Stale file".to_string(),
            status: "passed",
            count: Some(0),
            items: vec![],
            hint: None,
        }
    } else {
        CheckResult {
            id: "stale_files",
            name: "Stale file".to_string(),
            status: "issue",
            count: Some(count),
            items: stale,
            hint: Some(format!(
                "Source files not updated for over {stale_months} months; consider rebuilding index"
            )),
        }
    }
}

// ─── 5. Manifest drift ────────────────────────────────────────────────

fn check_manifest_drift(manifest: &Manifest, index_dir: &str) -> CheckResult {
    // Cannot check when source_dir is None
    let source_dir = match &manifest.source_dir {
        Some(d) => d.clone(),
        None => {
            return CheckResult {
                id: "manifest_drift",
                name: "Manifest drift".to_string(),
                status: "skipped",
                count: None,
                items: vec![],
                hint: Some("manifest.source_dir not recorded; unable to check drift".to_string()),
            };
        }
    };

    let source_path = Path::new(&source_dir);
    let drifted: Vec<serde_json::Value> = manifest
        .files
        .keys()
        .filter(|rel_path| !source_path.join(rel_path).exists())
        .map(|rel_path| {
            serde_json::json!({
                "file": rel_path,
                "expected_at": source_path.join(rel_path).to_string_lossy(),
            })
        })
        .collect();
    let count = drifted.len();

    // Also check if there are residual index files under index_dir not recorded in manifest
    let _ = index_dir; // index_dir reserved for future expansion

    if count == 0 {
        CheckResult {
            id: "manifest_drift",
            name: "Manifest drift".to_string(),
            status: "passed",
            count: Some(0),
            items: vec![],
            hint: None,
        }
    } else {
        CheckResult {
            id: "manifest_drift",
            name: "Manifest drift".to_string(),
            status: "issue",
            count: Some(count),
            items: drifted,
            hint: Some("Source files recorded in manifest no longer exist; index may be stale".to_string()),
        }
    }
}

// ─── 6. Oversized chunks ───────────────────────────────────────────

fn check_oversized_chunks(index: &AragIndex, chunk_size: usize, factor: f64) -> CheckResult {
    let threshold = (chunk_size as f64 * factor) as usize;
    let oversized: Vec<serde_json::Value> = index
        .chunks
        .iter()
        .filter_map(|(id, v)| {
            let text = v.get("text").and_then(|t| t.as_str()).or_else(|| v.as_str())?;
            let tokens = estimate_tokens(text);
            if tokens > threshold {
                Some(serde_json::json!({
                    "chunk_id": id,
                    "tokens": tokens,
                    "threshold": threshold,
                    "exceed_ratio": format!("{:.2}", tokens as f64 / threshold as f64),
                }))
            } else {
                None
            }
        })
        .collect();
    let count = oversized.len();
    if count == 0 {
        CheckResult {
            id: "oversized_chunks",
            name: "Oversized chunk".to_string(),
            status: "passed",
            count: Some(0),
            items: vec![],
            hint: None,
        }
    } else {
        CheckResult {
            id: "oversized_chunks",
            name: "Oversized chunk".to_string(),
            status: "issue",
            count: Some(count),
            items: oversized,
            hint: Some(format!(
                "Token count exceeds chunk_size×{factor}={threshold}; consider re-chunking"
            )),
        }
    }
}

// ─── 7. KB blind spots ───────────────────────────────────────────

fn check_blind_spots(prof: &profile::UserProfile) -> CheckResult {
    let spots: Vec<serde_json::Value> = prof
        .blind_spots
        .iter()
        .map(|bs| {
            serde_json::json!({
                "keywords": bs.cluster_keywords,
                "empty_count": bs.empty_count,
                "sample_queries": bs.sample_queries,
            })
        })
        .collect();
    let count = spots.len();
    if count == 0 {
        CheckResult {
            id: "blind_spots",
            name: "KB blind spot".to_string(),
            status: "passed",
            count: Some(0),
            items: vec![],
            hint: None,
        }
    } else {
        CheckResult {
            id: "blind_spots",
            name: "KB blind spot".to_string(),
            status: "issue",
            count: Some(count),
            items: spots,
            hint: Some("Query clusters with no search results; KB may be missing relevant content".to_string()),
        }
    }
}