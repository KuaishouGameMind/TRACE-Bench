use clap::{Args, Subcommand};
use std::collections::BTreeMap;
use std::path::PathBuf;

/// Config file path: ~/.arag/.env
fn config_path() -> PathBuf {
    dirs::home_dir()
        .unwrap_or_else(|| PathBuf::from("."))
        .join(".arag")
        .join(".env")
}

fn create_parent_dir(path: &std::path::Path) {
    if let Some(parent) = path.parent() {
        std::fs::create_dir_all(parent).ok();
    }
}

fn read_existing() -> BTreeMap<String, String> {
    let path = config_path();
    if !path.exists() {
        return BTreeMap::new();
    }
    let content = std::fs::read_to_string(&path).unwrap_or_default();
    content
        .lines()
        .filter_map(|line| {
            let line = line.trim();
            if line.is_empty() || line.starts_with('#') {
                return None;
            }
            let mut parts = line.splitn(2, '=');
            let key = parts.next()?.trim().to_string();
            let value = parts.next()?.trim().to_string();
            Some((key, value))
        })
        .collect()
}

fn write_all(map: &BTreeMap<String, String>) -> Result<(), String> {
    let path = config_path();
    create_parent_dir(&path);
    let lines: Vec<String> = map
        .iter()
        .map(|(k, v)| format!("{k}={v}"))
        .collect();
    let content = lines.join("\n") + "\n";
    std::fs::write(&path, &content)
        .map_err(|e| format!("Cannot write {}: {e}", path.display()))
}

#[derive(Debug, Args)]
pub struct ConfigSetArgs {
    /// Embedding API key
    #[arg(long)]
    pub api_key: Option<String>,
    /// Embedding API base URL
    #[arg(long)]
    pub base_url: Option<String>,
    /// Embedding model name
    #[arg(long)]
    pub model: Option<String>,
}

#[derive(Debug, Args)]
pub struct ConfigShowArgs;

#[derive(Debug, Subcommand)]
pub enum ConfigCommands {
    /// Set config values (saves to ~/.arag/.env)
    Set(ConfigSetArgs),
    /// Show current config
    Show(ConfigShowArgs),
}

#[derive(Debug, Args)]
pub struct ConfigArgs {
    #[command(subcommand)]
    pub command: Option<ConfigCommands>,
}

pub fn execute(args: &ConfigArgs) {
    match &args.command {
        Some(ConfigCommands::Set(set_args)) => execute_set(set_args),
        Some(ConfigCommands::Show(_)) => execute_show(),
        None => {
            execute_show();
        }
    }
}

fn execute_set(args: &ConfigSetArgs) {
    let mut map = read_existing();

    if let Some(v) = &args.api_key {
        map.insert("ARAG_EMBEDDING_API_KEY".to_string(), v.clone());
    }
    if let Some(v) = &args.base_url {
        map.insert("ARAG_EMBEDDING_BASE_URL".to_string(), v.clone());
    }
    if let Some(v) = &args.model {
        map.insert("ARAG_EMBEDDING_MODEL".to_string(), v.clone());
    }

    if let Err(e) = write_all(&map) {
        eprintln!("✗ {e}");
        std::process::exit(1);
    }

    let path = config_path();
    eprintln!("✓ Config saved to {}", path.display());
}

fn execute_show() {
    let path = config_path();
    let map = read_existing();

    if map.is_empty() {
        println!("No config file at {}", path.display());
        println!("Run 'arag-cli config set --api-key <key>' to configure.");
        return;
    }

    println!("# Config: {}", path.display());
    for (key, value) in &map {
        println!("{key}={value}");
    }
}
