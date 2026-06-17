/// KB management subcommands: list / use / create / remove / info / rename
use clap::{Args, Subcommand};
use std::fs;
use std::path::Path;

use crate::kb::{active_kb, kb_root, list_kbs, set_active_kb};
use crate::output::output_json;

#[derive(Debug, Args)]
pub struct KbArgs {
    #[command(subcommand)]
    pub action: KbAction,
}

#[derive(Debug, Subcommand)]
pub enum KbAction {
    /// List all knowledge bases
    List,

    /// Switch the currently active knowledge base
    Use {
        /// Knowledge base name
        name: String,
    },

    /// Create a new knowledge base (empty directory)
    Create {
        /// Knowledge base name
        name: String,
    },

    /// Remove a knowledge base (confirmation required)
    Remove {
        /// Knowledge base name
        name: String,

        /// Skip confirmation prompt
        #[arg(short, long)]
        force: bool,
    },

    /// Show detailed information for a knowledge base
    Info {
        /// Knowledge base name (default: currently active)
        name: Option<String>,
    },

    /// Rename a knowledge base
    Rename {
        /// Original name
        from: String,
        /// New name
        to: String,
    },
}

pub fn execute(args: &KbArgs) {
    match &args.action {
        KbAction::List => cmd_list(),
        KbAction::Use { name } => cmd_use(name),
        KbAction::Create { name } => cmd_create(name),
        KbAction::Remove { name, force } => cmd_remove(name, *force),
        KbAction::Info { name } => cmd_info(name.as_deref()),
        KbAction::Rename { from, to } => cmd_rename(from, to),
    }
}

fn cmd_list() {
    let infos = list_kbs();
    if infos.is_empty() {
        eprintln!("No knowledge bases yet. Use 'arag-cli kb create <name>' to create one.");
        return;
    }
    output_json(&infos, None);
}

fn cmd_use(name: &str) {
    let kb_path = kb_root().join(name);
    if !kb_path.exists() {
        eprintln!(
            "Knowledge base '{}' does not exist. Use 'arag-cli kb list' to see available knowledge bases.",
            name
        );
        std::process::exit(1);
    }
    if let Err(e) = set_active_kb(name) {
        eprintln!("Switch failed: {}", e);
        std::process::exit(1);
    }
    eprintln!("Switched to knowledge base: {}", name);
}

fn cmd_create(name: &str) {
    if !is_valid_kb_name(name) {
        eprintln!(
            "Invalid knowledge base name '{}' (only letters, numbers, hyphens, underscores allowed)",
            name
        );
        std::process::exit(1);
    }
    let kb_path = kb_root().join(name);
    if kb_path.exists() {
        eprintln!("Knowledge base '{}' already exists.", name);
        std::process::exit(1);
    }
    if let Err(e) = fs::create_dir_all(&kb_path) {
        eprintln!("Failed to create knowledge base directory: {}", e);
        std::process::exit(1);
    }
    eprintln!("Knowledge base created: {} ({})", name, kb_path.display());
    eprintln!(
        "Use 'arag-cli build-index --kb {} --input-dir <directory>' to build the index",
        name
    );
}

fn cmd_remove(name: &str, force: bool) {
    let kb_path = kb_root().join(name);
    if !kb_path.exists() {
        eprintln!("Knowledge base '{}' does not exist.", name);
        std::process::exit(1);
    }
    if !force {
        use std::io::Write;
        print!(
            "Confirm removal of knowledge base '{}' ({})? This action cannot be undone [y/N] ",
            name,
            kb_path.display()
        );
        std::io::stdout().flush().ok();
        let mut s = String::new();
        std::io::stdin().read_line(&mut s).ok();
        if !matches!(s.trim().to_lowercase().as_str(), "y" | "yes") {
            println!("Cancelled.");
            return;
        }
    }
    if let Err(e) = fs::remove_dir_all(&kb_path) {
        eprintln!("Remove failed: {}", e);
        std::process::exit(1);
    }
    // If the removed KB is currently active, reset to default
    if active_kb() == name {
        let _ = set_active_kb("default");
        eprintln!("Knowledge base removed: {} (active KB reset to 'default')", name);
    } else {
        eprintln!("Knowledge base removed: {}", name);
    }
}

fn cmd_info(name: Option<&str>) {
    let target = name.map(|s| s.to_string()).unwrap_or_else(active_kb);
    let kb_path = kb_root().join(&target);
    if !kb_path.exists() {
        eprintln!("Knowledge base '{}' does not exist.", target);
        std::process::exit(1);
    }

    let infos = list_kbs();
    if let Some(info) = infos.iter().find(|i| i.name == target) {
        output_json(info, None);
    } else {
        // Directory exists but no index
        #[derive(serde::Serialize)]
        struct EmptyInfo<'a> {
            name: &'a str,
            path: String,
            active: bool,
            index_exists: bool,
        }
        let info = EmptyInfo {
            name: &target,
            path: kb_path.display().to_string(),
            active: active_kb() == target,
            index_exists: false,
        };
        output_json(&info, None);
    }
}

fn cmd_rename(from: &str, to: &str) {
    if !is_valid_kb_name(to) {
        eprintln!(
            "Invalid target name '{}' (only letters, numbers, hyphens, underscores allowed)",
            to
        );
        std::process::exit(1);
    }
    let src = kb_root().join(from);
    let dst = kb_root().join(to);
    if !src.exists() {
        eprintln!("Knowledge base '{}' does not exist.", from);
        std::process::exit(1);
    }
    if dst.exists() {
        eprintln!("Target knowledge base '{}' already exists.", to);
        std::process::exit(1);
    }
    if let Err(e) = fs::rename(&src, &dst) {
        eprintln!("Rename failed: {}", e);
        std::process::exit(1);
    }
    // If renaming the currently active KB, update active_kb
    if active_kb() == from {
        let _ = set_active_kb(to);
        eprintln!(
            "Knowledge base '{}' renamed to '{}' (active KB synchronized)",
            from, to
        );
    } else {
        eprintln!("Knowledge base '{}' renamed to '{}'", from, to);
    }
}

/// KB names allow only letters, numbers, hyphens, underscores
fn is_valid_kb_name(name: &str) -> bool {
    !name.is_empty()
        && name
            .chars()
            .all(|c| c.is_alphanumeric() || c == '-' || c == '_')
}

/// Check if path is under kb_root (prevent path traversal)
#[allow(dead_code)]
fn is_under_kb_root(path: &Path) -> bool {
    path.starts_with(kb_root())
}
