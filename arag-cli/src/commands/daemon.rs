/// arag-cli daemon — Auto-update daemon
///
/// Scan manifest.json for all knowledge bases under the KB root directory,
/// Periodically invoke for knowledge bases with auto_update.enabled=true at their configured interval
/// `arag-cli build-index --mode update` subprocess for incremental updates.
///
/// Signal handling: Ctrl+C immediately interrupts wait and exits gracefully (Condvar implementation, no per-second polling).
use clap::Args;
use std::path::{Path, PathBuf};
use std::sync::{Arc, Condvar, Mutex};
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use crate::manifest::{AutoUpdateMeta, Manifest};

#[derive(Debug, Args)]
pub struct DaemonArgs {
    /// Knowledge base root directory (default ~/.arag/kb)
    #[arg(long, default_value = "")]
    pub index_root: String,

    /// Scan interval per round (seconds, controls upper bound of daemon check frequency, default 60)
    #[arg(long, default_value_t = 60)]
    pub scan_interval: u64,
}

// ---- Internal structure ----

struct KbEntry {
    kb_dir: PathBuf,
    meta: AutoUpdateMeta,
}

// ---- Main entry point ----

pub fn execute(args: &DaemonArgs) {
    let index_root = if args.index_root.is_empty() {
        crate::kb::kb_root()
    } else {
        PathBuf::from(&args.index_root)
    };

    eprintln!("[daemon] Starting, scan directory: {}", index_root.display());
    eprintln!("[daemon] Press Ctrl+C to stop");

    // Use Condvar for interruptible sleep
    let stop_pair: Arc<(Mutex<bool>, Condvar)> = Arc::new((Mutex::new(false), Condvar::new()));
    let sp = stop_pair.clone();

    if let Err(e) = ctrlc::set_handler(move || {
        let (lock, cv) = &*sp;
        *lock.lock().unwrap() = true;
        cv.notify_all();
        eprintln!("\n[daemon] Stop signal received, exiting...");
    }) {
        eprintln!("[daemon] Warning: cannot register Ctrl+C handler: {}", e);
    }

    loop {
        if is_stopped(&stop_pair) {
            break;
        }

        let entries = scan_kb_root(&index_root);
        let now = unix_ts();

        // Calculate shortest wait time for this round (next expiring KB)
        let mut min_wait_secs = args.scan_interval;

        for entry in &entries {
            if !entry.meta.enabled {
                continue;
            }
            let elapsed = now.saturating_sub(entry.meta.last_run_ts);
            let interval_secs = entry.meta.interval_min * 60;

            if elapsed >= interval_secs {
                if is_stopped(&stop_pair) {
                    break;
                }
                eprintln!(
                    "[daemon] Triggered update: {} (last: {}s ago)",
                    entry.kb_dir.display(),
                    elapsed
                );
                run_update_subprocess(&entry.kb_dir, &entry.meta);
            } else {
                let remaining = interval_secs - elapsed;
                if remaining < min_wait_secs {
                    min_wait_secs = remaining;
                }
            }
        }

        if is_stopped(&stop_pair) {
            break;
        }

        if entries.iter().filter(|e| e.meta.enabled).count() == 0 {
            eprintln!(
                "[daemon] No auto-update enabled KBs found, rescanning in {}s",
                min_wait_secs
            );
        }

        // Interruptible wait (Ctrl+C wakes immediately)
        let (lock, cv) = &*stop_pair;
        let guard = lock.lock().unwrap();
        let (guard, _) = cv
            .wait_timeout(guard, Duration::from_secs(min_wait_secs))
            .unwrap();
        if *guard {
            break;
        }
        drop(guard);
    }

    eprintln!("[daemon] Stopped");
}

// ---- Helper functions ----

fn is_stopped(stop_pair: &Arc<(Mutex<bool>, Condvar)>) -> bool {
    *stop_pair.0.lock().unwrap()
}

fn unix_ts() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_secs()
}

/// Scan all subdirectories under index_root, collect KB entries with auto_update enabled
fn scan_kb_root(index_root: &Path) -> Vec<KbEntry> {
    let mut entries = Vec::new();
    let read_dir = match std::fs::read_dir(index_root) {
        Ok(d) => d,
        Err(e) => {
            eprintln!("[daemon] Cannot read directory {}: {}", index_root.display(), e);
            return entries;
        }
    };

    for item in read_dir.flatten() {
        let kb_dir = item.path();
        if !kb_dir.is_dir() {
            continue;
        }
        let manifest_path = kb_dir.join("manifest.json");
        if !manifest_path.exists() {
            continue;
        }
        match Manifest::load(&kb_dir) {
            Ok(m) => {
                if let Some(au) = m.auto_update {
                    entries.push(KbEntry { kb_dir, meta: au });
                }
            }
            Err(e) => {
                eprintln!(
                    "[daemon] Skipping {} (manifest read failed: {})",
                    kb_dir.display(),
                    e
                );
            }
        }
    }
    entries
}

/// Invoke arag-cli build-index --mode update as a subprocess, then update status in manifest
fn run_update_subprocess(kb_dir: &Path, meta: &AutoUpdateMeta) {
    let binary = match std::env::current_exe() {
        Ok(p) => p,
        Err(e) => {
            eprintln!("[daemon] Cannot get current executable path: {}", e);
            write_last_status(kb_dir, format!("error: Failed to get executable path: {}", e));
            return;
        }
    };

    let index_dir = kb_dir.display().to_string();
    let mut cmd = std::process::Command::new(&binary);
    cmd.args(["--index-dir", &index_dir, "build-index", "--mode", "update"]);
    if !meta.input_dir.is_empty() {
        cmd.args(["--input-dir", &meta.input_dir]);
    }

    let last_status = match cmd.status() {
        Ok(s) if s.success() => {
            eprintln!("[daemon] Update successful: {}", kb_dir.display());
            "ok".to_string()
        }
        Ok(s) => {
            let msg = format!("error: exit code {}", s.code().unwrap_or(-1));
            eprintln!("[daemon] Update failed {}: {}", kb_dir.display(), msg);
            msg
        }
        Err(e) => {
            let msg = format!("error: {}", e);
            eprintln!("[daemon] Execution failed {}: {}", kb_dir.display(), msg);
            msg
        }
    };

    write_last_status(kb_dir, last_status);
}

/// Update last_run_ts and last_status in manifest.json (preserve other fields)
fn write_last_status(kb_dir: &Path, status: String) {
    let mut manifest = match Manifest::load(kb_dir) {
        Ok(m) => m,
        Err(e) => {
            eprintln!("[daemon] Cannot write back manifest {}: {}", kb_dir.display(), e);
            return;
        }
    };
    if let Some(ref mut au) = manifest.auto_update {
        au.last_run_ts = unix_ts();
        au.last_status = status;
    }
    if let Err(e) = manifest.save(kb_dir) {
        eprintln!("[daemon] Manifest save failed {}: {}", kb_dir.display(), e);
    }
}
