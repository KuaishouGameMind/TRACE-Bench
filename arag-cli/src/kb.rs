/// KB lifecycle management: multi-knowledge-base directory structure, activation state, migration.
///
/// Directory structure:
/// ```text
/// ~/.arag/
/// ├── kb/
/// │   ├── default/          # Default KB (legacy ~/.arag/index/ migrated here)
/// │   │   ├── arag_index.json
/// │   │   ├── arag_embeddings.bin
/// │   │   └── manifest.json  # Optional, auto-generated after build-index
/// │   └── <name>/
/// └── active_kb             # Currently active KB name (plain text)
/// ```
use anyhow::{Context, Result};
use serde::Serialize;
use std::path::PathBuf;

/// KB root directory: ~/.arag/kb
pub fn kb_root() -> PathBuf {
    dirs::home_dir()
        .unwrap_or_else(|| PathBuf::from("."))
        .join(".arag")
        .join("kb")
}

/// active_kb file path: ~/.arag/active_kb
fn active_kb_file() -> PathBuf {
    dirs::home_dir()
        .unwrap_or_else(|| PathBuf::from("."))
        .join(".arag")
        .join("active_kb")
}

/// Currently active KB name, defaults to "default"
pub fn active_kb() -> String {
    std::fs::read_to_string(active_kb_file())
        .ok()
        .map(|s| s.trim().to_string())
        .filter(|s| !s.is_empty())
        .unwrap_or_else(|| "default".to_string())
}

/// Write active KB
pub fn set_active_kb(name: &str) -> Result<()> {
    let p = active_kb_file();
    std::fs::create_dir_all(p.parent().unwrap_or(&p)).ok();
    std::fs::write(&p, name).with_context(|| format!("Cannot write active_kb: {}", p.display()))
}

/// Resolve final index directory path.
/// Priority: index_dir_override > kb_name > active_kb > "default"
pub fn resolve_index_dir(kb_name: Option<&str>, index_dir_override: Option<&str>) -> String {
    if let Some(dir) = index_dir_override {
        return dir.to_string();
    }
    let name = kb_name.map(|s| s.to_string()).unwrap_or_else(active_kb);
    kb_root().join(&name).display().to_string()
}

/// KB overview info (for kb list)
#[derive(Serialize)]
pub struct KbInfo {
    pub name: String,
    pub path: String,
    pub active: bool,
    pub index_exists: bool,
    pub total_chunks: Option<usize>,
    pub total_sentences: Option<usize>,
    pub embedding_model: Option<String>,
    pub size_mb: f64,
    pub updated_at: Option<String>,
}

/// List all KBs under kb_root, active first, rest sorted by name ascending
pub fn list_kbs() -> Vec<KbInfo> {
    let root = kb_root();
    let current = active_kb();
    if !root.exists() {
        return vec![];
    }
    let mut infos = Vec::new();
    if let Ok(entries) = std::fs::read_dir(&root) {
        for entry in entries.flatten() {
            let path = entry.path();
            if !path.is_dir() {
                continue;
            }
            let name = path
                .file_name()
                .unwrap_or_default()
                .to_string_lossy()
                .to_string();
            let index_exists = path.join("arag_index.json").exists();

            let (total_chunks, total_sentences, embedding_model) = if index_exists {
                match crate::index::AragIndex::load(path.to_str().unwrap_or("")) {
                    Ok(idx) => (
                        Some(idx.chunks.len()),
                        Some(idx.sentences.len()),
                        Some(idx.model_name),
                    ),
                    Err(_) => (None, None, None),
                }
            } else {
                (None, None, None)
            };

            let j = path
                .join("arag_index.json")
                .metadata()
                .map(|m| m.len())
                .unwrap_or(0);
            let b = path
                .join("arag_embeddings.bin")
                .metadata()
                .map(|m| m.len())
                .unwrap_or(0);
            let size_mb = (j + b) as f64 / 1024.0 / 1024.0;

            let updated_at = if crate::manifest::Manifest::exists(&path) {
                crate::manifest::Manifest::load(&path)
                    .ok()
                    .map(|m| m.updated_at)
            } else {
                None
            };

            infos.push(KbInfo {
                active: name == current,
                name,
                path: path.display().to_string(),
                index_exists,
                total_chunks,
                total_sentences,
                embedding_model,
                size_mb,
                updated_at,
            });
        }
    }
    infos.sort_by(|a, b| {
        if a.active != b.active {
            b.active.cmp(&a.active)
        } else {
            a.name.cmp(&b.name)
        }
    });
    infos
}

/// On first launch, auto-migrate legacy ~/.arag/index/ to ~/.arag/kb/default/
pub fn migrate_legacy() {
    let home = match dirs::home_dir() {
        Some(h) => h,
        None => return,
    };
    let old_index = home.join(".arag").join("index");
    let new_default = kb_root().join("default");

    // Only execute when old index exists and new directory hasn't been created yet
    if !old_index.join("arag_index.json").exists() || new_default.exists() {
        return;
    }
    if std::fs::create_dir_all(&new_default).is_err() {
        return;
    }
    let mut migrated = 0usize;
    for name in &["arag_index.json", "arag_embeddings.bin"] {
        let src = old_index.join(name);
        let dst = new_default.join(name);
        if src.exists() && std::fs::copy(&src, &dst).is_ok() {
            migrated += 1;
        }
    }
    if migrated > 0 {
        let _ = set_active_kb("default");
        eprintln!("  ℹ Detected legacy index, auto-migrated to ~/.arag/kb/default/");
        eprintln!("    Use arag-cli kb list to view all knowledge bases");
    }
}
