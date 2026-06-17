/// pin subcommand (Phase 2b): pin high-quality answers into the KB; pin-candidates outputs candidates.
///
/// pin: append a manually-written answer file into the knowledge base (append build-index).
/// pin-candidates: filter based on profile query_clusters, output query candidates worth pinning.
use clap::Args;
use std::path::{Path, PathBuf};
use std::process::Command;

use crate::history::{self, HistoryEntry};
use crate::manifest::{now_rfc3339, Manifest};
use crate::output::output_json;
use crate::profile;

// ─── pin ────────────────────────────────────────────────────────────────────

#[derive(Debug, Args)]
pub struct PinArgs {
    /// User query that triggered the pin (for history recording and file naming)
    #[arg(long)]
    pub query: String,

    /// Answer file to pin (Markdown)
    #[arg(long = "answer-md")]
    pub answer_md: String,

    /// Knowledge base name (optional, consistent with global --kb)
    #[arg(long)]
    pub kb: Option<String>,
}

pub fn execute_pin(args: &PinArgs, index_dir: &str) {
    let start = std::time::Instant::now();

    // 1. Read manifest.source_dir
    let manifest_path = Path::new(index_dir).join("manifest.json");
    let source_dir = match read_source_dir(&manifest_path) {
        Some(d) => d,
        None => {
            output_json(
                &serde_json::json!({
                    "error": "source_dir not recorded in manifest; please specify --input-dir when building the index"
                }),
                None,
            );
            return;
        }
    };

    // 2. Verify answer file exists
    let answer_path = Path::new(&args.answer_md);
    if !answer_path.exists() {
        output_json(
            &serde_json::json!({"error": format!("Answer file not found: {}", args.answer_md)}),
            None,
        );
        return;
    }

    // 3. Build target path: <source_dir>/pinned/<ts>-<slug>.md
    let pinned_dir = Path::new(&source_dir).join("pinned");
    if let Err(e) = std::fs::create_dir_all(&pinned_dir) {
        output_json(
            &serde_json::json!({"error": format!("Failed to create pinned directory: {e}")}),
            None,
        );
        return;
    }

    let ts = chrono_ts();
    let slug = slug_from_query(&args.query, 20);
    let dest_filename = format!("{ts}-{slug}.md");
    let dest_path = pinned_dir.join(&dest_filename);

    // 4. Copy answer file
    if let Err(e) = std::fs::copy(answer_path, &dest_path) {
        output_json(
            &serde_json::json!({"error": format!("Failed to copy answer file: {e}")}),
            None,
        );
        return;
    }

    // 5. Call build-index --mode append --input-dir <pinned_dir>
    let exe = std::env::current_exe()
        .unwrap_or_else(|_| PathBuf::from("arag-cli"));

    let build_status = Command::new(&exe)
        .args([
            "build-index",
            "--mode",
            "append",
            "--input-dir",
            &pinned_dir.to_string_lossy(),
            "-i",
            index_dir,
        ])
        .status();

    let build_ok = match build_status {
        Ok(s) => s.success(),
        Err(_) => false,
    };

    // 6. Write history (cmd="pin")
    let history_path = Path::new(index_dir).join("history.jsonl");
    let entry = HistoryEntry {
        ts: now_rfc3339(),
        cmd: "pin".to_string(),
        query: Some(args.query.clone()),
        elapsed_ms: start.elapsed().as_millis() as u64,
        top_k: None,
        hit_chunk_ids: None,
        hit_count: None,
        empty: None,
        cache_hit: None,
        chunk_ids: None,
        expand: None,
        followup_to_query: None,
        followup_delay_ms: None,
    };
    history::append(&history_path, &entry);

    // 7. Output result
    output_json(
        &serde_json::json!({
            "tool": "pin",
            "query": args.query,
            "pinned_file": dest_path.to_string_lossy(),
            "build_index_ok": build_ok,
            "status": if build_ok { "ok" } else { "warn: build-index execution failed; file copied but index not updated" },
        }),
        None,
    );
}

// ─── pin-candidates ──────────────────────────────────────────────────────────

#[derive(Debug, Args)]
pub struct PinCandidatesArgs {
    /// Return at most N candidates (default 10)
    #[arg(long, default_value = "10")]
    pub top: usize,
}

pub fn execute_pin_candidates(args: &PinCandidatesArgs, index_dir: &str) {
    // Load profile (lazy load, no index needed)
    let prof = profile::load(index_dir, None);

    // Filter: query_count >= 3 && adoption_rate >= 0.5
    let mut candidates: Vec<serde_json::Value> = prof
        .query_clusters
        .iter()
        .filter(|c| c.query_count >= 3 && c.adoption_rate >= 0.5)
        .take(args.top)
        .map(|c| {
            serde_json::json!({
                "cluster_keywords": c.cluster_keywords,
                "query_count": c.query_count,
                "adoption_rate": c.adoption_rate,
                "representative_queries": c.representative_queries,
            })
        })
        .collect();

    // Sort by adoption_rate descending
    candidates.sort_by(|a, b| {
        b["adoption_rate"]
            .as_f64()
            .unwrap_or(0.0)
            .partial_cmp(&a["adoption_rate"].as_f64().unwrap_or(0.0))
            .unwrap_or(std::cmp::Ordering::Equal)
    });

    output_json(
        &serde_json::json!({
            "tool": "pin_candidates",
            "count": candidates.len(),
            "note": "Only outputs candidates for Agent decision-making, no write operations performed",
            "candidates": candidates,
        }),
        None,
    );
}

// ─── Helper functions ───────────────────────────────────────────────────────────

/// Read source_dir from manifest.json
fn read_source_dir(manifest_path: &Path) -> Option<String> {
    let content = std::fs::read_to_string(manifest_path).ok()?;
    let manifest: Manifest = serde_json::from_str(&content).ok()?;
    manifest.source_dir
}

/// Generate timestamp string (YYYYMMDDHHmmss)
fn chrono_ts() -> String {
    use std::time::{SystemTime, UNIX_EPOCH};
    let secs = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_secs();
    // Simple conversion: unix secs → YYYYMMDD_HHmmss (UTC)
    let s = secs;
    let sec = s % 60;
    let min = (s / 60) % 60;
    let hour = (s / 3600) % 24;
    let days = s / 86400; // Days since 1970-01-01
    // Simple date calculation (good enough, avoids chrono dependency)
    let (y, m, d) = days_to_ymd(days);
    format!("{y:04}{m:02}{d:02}{hour:02}{min:02}{sec:02}")
}

/// Convert query to filename-safe slug (max max_len bytes, spaces/special chars → `-`)
fn slug_from_query(query: &str, max_len: usize) -> String {
    let slug: String = query
        .chars()
        .map(|c| {
            if c.is_alphanumeric() {
                c
            } else {
                '-'
            }
        })
        .collect();
    // Truncate by bytes (UTF-8 safe)
    let bytes = slug.as_bytes();
    if bytes.len() <= max_len {
        slug
    } else {
        // Seek backward to valid UTF-8 boundary
        let mut end = max_len;
        while end > 0 && !slug.is_char_boundary(end) {
            end -= 1;
        }
        slug[..end].to_string()
    }
}

/// Simple Unix days → (year, month, day), UTC
fn days_to_ymd(mut days: u64) -> (u64, u64, u64) {
    // Gregorian calendar approximation
    let mut year = 1970u64;
    loop {
        let leap = is_leap(year);
        let days_in_year = if leap { 366 } else { 365 };
        if days < days_in_year {
            break;
        }
        days -= days_in_year;
        year += 1;
    }
    let leap = is_leap(year);
    let month_days = [
        31u64,
        if leap { 29 } else { 28 },
        31,
        30,
        31,
        30,
        31,
        31,
        30,
        31,
        30,
        31,
    ];
    let mut month = 1u64;
    for md in &month_days {
        if days < *md {
            break;
        }
        days -= md;
        month += 1;
    }
    (year, month, days + 1)
}

fn is_leap(y: u64) -> bool {
    (y % 4 == 0 && y % 100 != 0) || y % 400 == 0
}
