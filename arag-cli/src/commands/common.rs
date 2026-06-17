/// Shared download and extract utilities (used by update.rs)
use indicatif::{ProgressBar, ProgressStyle};
use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::Duration;

/// Download file to specified path with progress bar
pub fn download_with_progress(url: &str, dest: &Path, expected_bytes: u64) {
    let pb = ProgressBar::new(expected_bytes);
    pb.set_style(
        ProgressStyle::with_template(
            "  {prefix:.bold} [{bar:40.cyan/dim}] {bytes}/{total_bytes} [{elapsed_precise}]",
        )
        .unwrap()
        .progress_chars("█▉▊▋▌▍▎▏ "),
    );
    pb.set_prefix("Download");
    pb.enable_steady_tick(Duration::from_millis(300));

    if let Some(parent) = dest.parent() {
        if let Err(e) = fs::create_dir_all(parent) {
            pb.finish_and_clear();
            eprintln!("✗ Failed to create directory: {}", e);
            std::process::exit(1);
        }
    }

    let mut child = match Command::new("curl")
        .args([
            "-L",
            "-o",
            dest.to_str().unwrap(),
            "--progress-bar",
            "--connect-timeout",
            "30", // Connection timeout 30s
            "--speed-limit",
            "1024", // If speed drops below 1KB/s …
            "--speed-time",
            "30", // … for 30s then abort (prevent network stall)
            "--retry",
            "3",
            "--retry-delay",
            "5",
            url,
        ])
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
    {
        Ok(c) => c,
        Err(e) => {
            pb.finish_and_clear();
            eprintln!("✗ curl unavailable: {}", e);
            std::process::exit(1);
        }
    };

    loop {
        if let Ok(meta) = fs::metadata(dest) {
            pb.set_position(meta.len().min(expected_bytes));
        }
        match child.try_wait() {
            Ok(Some(status)) => {
                if status.success() {
                    pb.set_position(expected_bytes);
                    pb.finish_and_clear();
                    println!("  ✓ Download complete");
                } else {
                    pb.finish_and_clear();
                    eprintln!("✗ Download failed, please check network connection");
                    std::process::exit(1);
                }
                break;
            }
            Ok(None) => std::thread::sleep(Duration::from_millis(300)),
            Err(e) => {
                pb.finish_and_clear();
                eprintln!("✗ Process wait failed: {}", e);
                std::process::exit(1);
            }
        }
    }
}

/// Extract tar.gz archive to specified directory, print error and exit on failure
pub fn extract_tar_gz(tarball: &Path, dest_dir: &Path) {
    let sp = make_spinner("Extracting...");
    fs::create_dir_all(dest_dir).unwrap_or_else(|e| {
        sp.finish_and_clear();
        eprintln!("✗ Failed to create directory {}: {}", dest_dir.display(), e);
        std::process::exit(1);
    });

    let out = Command::new("tar")
        .args([
            "-xzf",
            tarball.to_str().unwrap(),
            "-C",
            dest_dir.to_str().unwrap(),
        ])
        .stdout(Stdio::null())
        .stderr(Stdio::piped())
        .output();

    match out {
        Ok(o) if o.status.success() => sp.finish_with_message("✓ Extraction complete"),
        Ok(o) => {
            sp.finish_and_clear();
            eprintln!("✗ Extraction failed: {}", String::from_utf8_lossy(&o.stderr));
            std::process::exit(1);
        }
        Err(e) => {
            sp.finish_and_clear();
            eprintln!("✗ tar command unavailable: {}", e);
            std::process::exit(1);
        }
    }
}

/// Fetch text content via curl GET (returns None on failure)
pub fn fetch_text(url: &str) -> Option<String> {
    let out = Command::new("curl")
        .args(["-L", "-s", "--max-time", "15", url])
        .output()
        .ok()?;
    if out.status.success() {
        String::from_utf8(out.stdout).ok()
    } else {
        None
    }
}

/// Get file size via HEAD request (Content-Length), returns None on failure
pub fn fetch_content_length(url: &str) -> Option<u64> {
    let out = Command::new("curl")
        .args(["-L", "-sI", "--max-time", "15", url])
        .output()
        .ok()?;
    let text = String::from_utf8(out.stdout).ok()?;
    for line in text.lines() {
        let lower = line.to_lowercase();
        if lower.starts_with("content-length:") {
            let val = lower.trim_start_matches("content-length:").trim();
            return val.parse::<u64>().ok();
        }
    }
    None
}

/// Parse simple semver "major.minor.patch" into tuple
pub fn parse_version(v: &str) -> (u32, u32, u32) {
    let parts: Vec<u32> = v.split('.').filter_map(|s| s.parse().ok()).collect();
    (
        parts.first().copied().unwrap_or(0),
        parts.get(1).copied().unwrap_or(0),
        parts.get(2).copied().unwrap_or(0),
    )
}

pub fn make_spinner(msg: &str) -> ProgressBar {
    let pb = ProgressBar::new_spinner();
    pb.set_style(
        ProgressStyle::with_template("  {spinner:.cyan} {msg}")
            .unwrap()
            .tick_chars("⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"),
    );
    pb.set_message(msg.to_string());
    pb.enable_steady_tick(Duration::from_millis(80));
    pb
}

/// Create temporary directory (exit on failure)
pub fn temp_work_dir(prefix: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!("arag-{}-{}", prefix, std::process::id()));
    if dir.exists() {
        let _ = fs::remove_dir_all(&dir);
    }
    fs::create_dir_all(&dir).unwrap_or_else(|e| {
        eprintln!("✗ Failed to create temporary directory: {}", e);
        std::process::exit(1);
    });
    dir
}
