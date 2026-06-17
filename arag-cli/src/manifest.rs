/// KB file manifest (manifest.json), tracks mtime/size of files and their corresponding chunk IDs.
/// Used for build-index append/update incremental modes.
use anyhow::{Context, Result};
use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::path::Path;

/// Auto-update config (stored in manifest.json, read by daemon command)
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct AutoUpdateMeta {
    /// Whether auto-update is enabled
    pub enabled: bool,
    /// Update interval (minutes, min 5)
    pub interval_min: u64,
    /// Source document directory (absolute path)
    pub input_dir: String,
    /// Unix timestamp of last successful run (0 means never run)
    pub last_run_ts: u64,
    /// Last run status: "never" / "ok" / "error: <msg>"
    pub last_status: String,
}

/// KB file manifest
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Manifest {
    pub format_version: u32, // Always 2
    pub model_name: String,
    pub embedding_dim: usize,
    /// Source directory at index build time (absolute path), used for update mode file location
    #[serde(skip_serializing_if = "Option::is_none")]
    pub source_dir: Option<String>,
    /// rel_path (relative to source_dir) → file entry
    pub files: HashMap<String, FileEntry>,
    /// Next available "u_N" chunk ID sequence number
    pub next_chunk_id: u64,
    /// Last updated time (RFC3339)
    pub updated_at: String,
    /// Auto-update config (optional, written by build-index --auto-update)
    #[serde(skip_serializing_if = "Option::is_none")]
    pub auto_update: Option<AutoUpdateMeta>,
}

/// Per-file metadata record
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct FileEntry {
    pub mtime: u64, // Unix epoch seconds
    pub size: u64,  // bytes
    pub chunk_ids: Vec<String>,
}

impl Manifest {
    pub fn new(model_name: String, embedding_dim: usize, source_dir: Option<String>) -> Self {
        Self {
            format_version: 2,
            model_name,
            embedding_dim,
            source_dir,
            files: HashMap::new(),
            next_chunk_id: 0,
            updated_at: now_rfc3339(),
            auto_update: None,
        }
    }

    /// Load from kb_dir/manifest.json
    pub fn load(kb_dir: &Path) -> Result<Self> {
        let path = kb_dir.join("manifest.json");
        let content = std::fs::read_to_string(&path)
            .with_context(|| format!("Failed to read manifest: {}", path.display()))?;
        let m: Manifest =
            serde_json::from_str(&content).with_context(|| "Invalid manifest.json format")?;
        Ok(m)
    }

    /// Atomic write (write to .tmp then rename, prevents corruption on crash)
    pub fn save(&mut self, kb_dir: &Path) -> Result<()> {
        self.updated_at = now_rfc3339();
        std::fs::create_dir_all(kb_dir)
            .with_context(|| format!("Failed to create directory: {}", kb_dir.display()))?;
        let tmp = kb_dir.join("manifest.json.tmp");
        let path = kb_dir.join("manifest.json");
        let s = serde_json::to_string_pretty(self)?;
        std::fs::write(&tmp, &s).with_context(|| format!("Failed to write: {}", tmp.display()))?;
        std::fs::rename(&tmp, &path).with_context(|| "manifest rename Failed")?;
        Ok(())
    }

    /// Check if manifest.json exists
    pub fn exists(kb_dir: &Path) -> bool {
        kb_dir.join("manifest.json").exists()
    }

    /// Allocate new chunk ID ("u_<n>" format, no conflict with numeric IDs)
    pub fn alloc_chunk_id(&mut self) -> String {
        let id = format!("u_{}", self.next_chunk_id);
        self.next_chunk_id += 1;
        id
    }
}

/// Get (mtime_secs, size_bytes) for a file; returns (0, 0) on stat failure
pub fn file_fingerprint(path: &Path) -> (u64, u64) {
    match std::fs::metadata(path) {
        Ok(m) => {
            let mtime = m
                .modified()
                .ok()
                .and_then(|t| t.duration_since(std::time::UNIX_EPOCH).ok())
                .map(|d| d.as_secs())
                .unwrap_or(0);
            (mtime, m.len())
        }
        Err(_) => (0, 0),
    }
}

/// RFC3339 string of current UTC time (no chrono dependency)
pub fn now_rfc3339() -> String {
    let secs = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .unwrap_or_default()
        .as_secs();
    epoch_to_rfc3339(secs)
}

pub fn epoch_to_rfc3339(epoch: u64) -> String {
    let sec = epoch % 60;
    let min = (epoch / 60) % 60;
    let hour = (epoch / 3600) % 24;
    let mut days = epoch / 86400;

    // Calculate year (including leap years)
    let mut year = 1970u64;
    loop {
        let days_in_year = if is_leap(year) { 366 } else { 365 };
        if days < days_in_year {
            break;
        }
        days -= days_in_year;
        year += 1;
    }

    let month_days: [u64; 12] = [
        31,
        if is_leap(year) { 29 } else { 28 },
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
    for &md in &month_days {
        if days < md {
            break;
        }
        days -= md;
        month += 1;
    }
    let day = days + 1;

    format!(
        "{:04}-{:02}-{:02}T{:02}:{:02}:{:02}Z",
        year, month, day, hour, min, sec
    )
}

pub fn is_leap(year: u64) -> bool {
    year % 4 == 0 && (year % 100 != 0 || year % 400 == 0)
}

