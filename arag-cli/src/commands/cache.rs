use clap::{Args, Subcommand};

use crate::cache::QueryCache;
use crate::kb;
use crate::output::output_json;

#[derive(Debug, Args)]
pub struct CacheArgs {
    #[command(subcommand)]
    pub subcommand: CacheSubcommand,
}

#[derive(Debug, Subcommand)]
pub enum CacheSubcommand {
    /// Show cache statistics
    Stats,
    /// Clear cache (delete queries.jsonl)
    Clear,
    /// Deduplicate and compact cache (remove duplicates, clean expired keys)
    Compact,
}

pub fn execute(args: &CacheArgs, index_dir: &str) {
    match &args.subcommand {
        CacheSubcommand::Stats => execute_stats(index_dir),
        CacheSubcommand::Clear => execute_clear(index_dir),
        CacheSubcommand::Compact => execute_compact(index_dir),
    }
}

fn execute_stats(index_dir: &str) {
    let cache = QueryCache::open(index_dir);
    // Infer kb name from index_dir
    let kb_name = kb_name_from_dir(index_dir);
    let stats = cache.stats(&kb_name);
    output_json(&stats, None);
}

fn execute_clear(index_dir: &str) {
    let mut cache = QueryCache::open(index_dir);
    cache.clear();
    let kb_name = kb_name_from_dir(index_dir);
    output_json(
        &serde_json::json!({
            "tool": "cache_clear",
            "kb": kb_name,
            "cleared": true,
        }),
        None,
    );
}

fn execute_compact(index_dir: &str) {
    let mut cache = QueryCache::open(index_dir);
    let kb_name = kb_name_from_dir(index_dir);
    let before_size = cache.stats(&kb_name).file_size_bytes;
    cache.compact();
    let after = cache.stats(&kb_name);
    output_json(
        &serde_json::json!({
            "tool": "cache_compact",
            "kb": kb_name,
            "before_size_bytes": before_size,
            "after_size_bytes": after.file_size_bytes,
            "unique_keys": after.unique_keys,
        }),
        None,
    );
}

/// Infer KB name from index_dir path (take last directory component)
fn kb_name_from_dir(index_dir: &str) -> String {
    std::path::Path::new(index_dir)
        .file_name()
        .unwrap_or_default()
        .to_string_lossy()
        .to_string()
        .or_else_str(|| kb::active_kb())
}

trait OrElseStr {
    fn or_else_str<F: FnOnce() -> String>(self, f: F) -> String;
}

impl OrElseStr for String {
    fn or_else_str<F: FnOnce() -> String>(self, f: F) -> String {
        if self.is_empty() { f() } else { self }
    }
}
