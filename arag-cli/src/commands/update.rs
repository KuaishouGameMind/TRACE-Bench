/// `arag-cli update` — Discover and install new version from OSS manifest
use clap::Args;
use std::fs;
use std::path::PathBuf;
use std::process::Command;

use super::common::{
    download_with_progress, extract_tar_gz, fetch_content_length, fetch_text, make_spinner,
    parse_version, temp_work_dir,
};

const CURRENT_VERSION: &str = env!("CARGO_PKG_VERSION");
const ENV_MANIFEST_URL: &str = "ARAG_MANIFEST_URL";

#[derive(Debug, Args)]
pub struct UpdateArgs {
    /// Force reinstall (even if same version)
    #[arg(short, long)]
    pub force: bool,
}

pub fn execute(args: &UpdateArgs) {
    println!("Current version: v{}", CURRENT_VERSION);

    // ---- 1. Fetch manifest ----
    let sp = make_spinner("Checking latest version...");
    let manifest_url = std::env::var(ENV_MANIFEST_URL).unwrap_or_default();
    if manifest_url.is_empty() {
        eprintln!("✗ ARAG_MANIFEST_URL environment variable not set, cannot check for updates");
        std::process::exit(1);
    }
    let manifest_text = match fetch_text(&manifest_url) {
        Some(t) => {
            sp.finish_and_clear();
            t
        }
        None => {
            sp.finish_and_clear();
            eprintln!("✗ Cannot connect to OSS, please check network");
            std::process::exit(1);
        }
    };

    let manifest: serde_json::Value = match serde_json::from_str(&manifest_text) {
        Ok(v) => v,
        Err(e) => {
            eprintln!("✗ Invalid manifest.json format: {}", e);
            std::process::exit(1);
        }
    };

    let latest = manifest
        .get("latest")
        .and_then(|v| v.as_str())
        .unwrap_or_else(|| {
            eprintln!("✗ manifest.json missing 'latest' field");
            std::process::exit(1);
        });

    let src_url = manifest
        .get("src_url")
        .and_then(|v| v.as_str())
        .unwrap_or_else(|| {
            eprintln!("✗ manifest.json missing 'src_url' field");
            std::process::exit(1);
        })
        .to_string();

    // Prefer update_url (source-only package, no index/, smaller); fall back to src_url
    let download_url = manifest
        .get("update_url")
        .and_then(|v| v.as_str())
        .unwrap_or(&src_url)
        .to_string();

    println!("Latest version: v{}", latest);

    // ---- 2. Version comparison ----
    if !args.force && parse_version(latest) <= parse_version(CURRENT_VERSION) {
        println!("✓ Already up to date, no update needed");
        return;
    }

    if args.force {
        println!("(--force mode, forced reinstall)");
    }

    // ---- 3. Download source package ----
    println!();
    // Query file size first, give clear hint to user
    let expected_bytes = fetch_content_length(&download_url).unwrap_or(0);
    if expected_bytes > 0 {
        let mb = expected_bytes / 1_048_576;
        println!("Downloading v{} source package ({} MB)...", latest, mb);
    } else {
        println!("Downloading v{} source package...", latest);
    }
    let tmp = temp_work_dir("update");
    let tarball = tmp.join("arag-cli-src.tar.gz");
    download_with_progress(&download_url, &tarball, expected_bytes);

    // ---- 4. Extract ----
    let src_dir = tmp.join("src");
    extract_tar_gz(&tarball, &src_dir);
    let _ = fs::remove_file(&tarball);

    // May be in a subdirectory after extraction
    let build_dir = find_cargo_toml_dir(&src_dir).unwrap_or_else(|| src_dir.clone());

    // ---- 5. cargo build --release ----
    println!();
    let sp = make_spinner("Compiling (first time may take a few minutes)...");
    // Prefer absolute path (ensures cargo is found even in non-login shell environments)
    let cargo_bin = find_cargo_bin();
    let build_status = Command::new(&cargo_bin)
        .args(["build", "--release"])
        .current_dir(&build_dir)
        .status();

    match build_status {
        Ok(s) if s.success() => sp.finish_with_message("✓ Compilation complete"),
        Ok(s) => {
            sp.finish_and_clear();
            eprintln!("✗ cargo build Failed (exit {})", s);
            let _ = fs::remove_dir_all(&tmp);
            std::process::exit(1);
        }
        Err(e) => {
            sp.finish_and_clear();
            eprintln!("✗ cargo unavailable: {}", e);
            let _ = fs::remove_dir_all(&tmp);
            std::process::exit(1);
        }
    }

    // ---- 6. Replace binary ----
    let binary_name = if cfg!(windows) {
        "arag-cli.exe"
    } else {
        "arag-cli"
    };
    let new_bin = build_dir.join("target").join("release").join(binary_name);
    if !new_bin.exists() {
        eprintln!("✗ Build artifact not found: {}", new_bin.display());
        let _ = fs::remove_dir_all(&tmp);
        std::process::exit(1);
    }

    let current_bin = current_exe_path();
    replace_binary(&new_bin, &current_bin);

    // ---- 7. Sync SKILL.md to global path ----
    sync_skill_md(&build_dir);

    let _ = fs::remove_dir_all(&tmp);

    println!();
    println!("✅ Update successful! Current version: v{}", latest);
    println!("   Path: {}", current_bin.display());
}

/// Find the topmost directory containing Cargo.toml in the tree
fn find_cargo_toml_dir(root: &PathBuf) -> Option<PathBuf> {
    // Try root itself first
    if root.join("Cargo.toml").exists() {
        return Some(root.clone());
    }
    // Then traverse one level of subdirectories
    if let Ok(entries) = fs::read_dir(root) {
        for entry in entries.flatten() {
            let p = entry.path();
            if p.is_dir() && p.join("Cargo.toml").exists() {
                return Some(p);
            }
        }
    }
    None
}

/// Get current executable file path
fn current_exe_path() -> PathBuf {
    std::env::current_exe().unwrap_or_else(|e| {
        eprintln!("✗ Cannot get current executable path: {}", e);
        std::process::exit(1);
    })
}

/// Find cargo executable path (prefer absolute path, fall back to PATH)
fn find_cargo_bin() -> String {
    // Common installation locations
    let candidates = [
        dirs_for_home().map(|h| h.join(".cargo/bin/cargo")),
        Some(PathBuf::from("/root/.cargo/bin/cargo")),
        Some(PathBuf::from("/usr/local/cargo/bin/cargo")), // Docker common path
    ];
    for opt in candidates.into_iter().flatten() {
        if opt.exists() {
            return opt.to_string_lossy().into_owned();
        }
    }
    // Fallback: use "cargo" directly, relying on PATH
    "cargo".to_string()
}

/// Get current user home directory (for finding ~/.cargo/bin/cargo)
fn dirs_for_home() -> Option<PathBuf> {
    std::env::var("HOME").ok().map(PathBuf::from)
}

/// Sync SKILL.md from extracted source package to user's global skill path
fn sync_skill_md(build_dir: &PathBuf) {
    let skill_src = build_dir.join("skill").join("arag-cli").join("SKILL.md");
    if !skill_src.exists() {
        eprintln!("  ⚠ SKILL.md not found in source package, skipping Skill sync");
        return;
    }
    let skill_dst_dir = dirs_for_home()
        .unwrap_or_else(|| PathBuf::from("/tmp"))
        .join(".agents")
        .join("skills")
        .join("arag-cli");
    if let Err(e) = fs::create_dir_all(&skill_dst_dir) {
        eprintln!("  ⚠ Failed to create Skill directory: {}", e);
        return;
    }
    let skill_dst = skill_dst_dir.join("SKILL.md");
    match fs::copy(&skill_src, &skill_dst) {
        Ok(_) => println!("  ✓ SKILL.md synced to {}", skill_dst.display()),
        Err(e) => eprintln!("  ⚠ SKILL.md sync failed: {}", e),
    }
}

/// Replace current binary with new one (Linux/macOS: direct overwrite; Windows: rename then copy)
fn replace_binary(new_bin: &PathBuf, current_bin: &PathBuf) {
    let sp = make_spinner("Replacing binary...");

    #[cfg(windows)]
    {
        // On Windows, a running exe cannot be directly overwritten, rename old file first
        let old_backup = current_bin.with_extension("exe.old");
        let _ = fs::remove_file(&old_backup);
        if let Err(e) = fs::rename(current_bin, &old_backup) {
            sp.finish_and_clear();
            eprintln!("✗ Cannot backup old binary (permission denied?): {}", e);
            std::process::exit(1);
        }
        if let Err(e) = fs::copy(new_bin, current_bin) {
            sp.finish_and_clear();
            // Rollback
            let _ = fs::rename(&old_backup, current_bin);
            eprintln!("✗ Failed to copy new binary: {}", e);
            std::process::exit(1);
        }
        let _ = fs::remove_file(&old_backup);
    }

    #[cfg(not(windows))]
    {
        // Linux/macOS: direct overwrite of running exe will fail with ETXTBSY.
        // First remove_file to unlink directory entry (current process keeps the inode), then copy new file.
        if let Err(e) = fs::remove_file(current_bin) {
            sp.finish_and_clear();
            eprintln!("✗ Cannot remove old binary (permission denied?): {}", e);
            eprintln!("  Tip: sudo may be required");
            std::process::exit(1);
        }
        if let Err(e) = fs::copy(new_bin, current_bin) {
            sp.finish_and_clear();
            eprintln!("✗ Failed to copy new binary: {}", e);
            std::process::exit(1);
        }
        // Ensure execute permission
        use std::os::unix::fs::PermissionsExt;
        let mut perms = fs::metadata(current_bin)
            .map(|m| m.permissions())
            .unwrap_or_else(|_| fs::Permissions::from_mode(0o755));
        perms.set_mode(0o755);
        let _ = fs::set_permissions(current_bin, perms);
    }

    sp.finish_with_message("✓ Replacement complete");
}
