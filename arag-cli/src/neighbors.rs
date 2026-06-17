/// Snippet neighbor expansion (Phase 4a): context expansion based on adjacent chunk relationships within the same file.
///
/// Prioritize ordered list from manifest.json FileEntry.chunk_ids;
/// If manifest not available, fallback to numeric ID ascending + source_file filter inference.
use crate::index::AragIndex;
use crate::manifest::Manifest;
use crate::tokenizer::truncate_to_tokens;
use std::collections::HashMap;
use std::path::Path;

/// Default max token count per neighbor chunk
pub const DEFAULT_NEIGHBOR_MAX_TOKENS: usize = 800;

/// Neighbor resolver: maintains file → ordered chunk list and chunk → file reverse index
pub struct NeighborResolver {
    /// file_path → ordered chunk_id list for this file
    file_chunks: HashMap<String, Vec<String>>,
    /// chunk_id → file_path
    chunk_file: HashMap<String, String>,
}

impl NeighborResolver {
    /// Build from manifest.json (recommended, most reliable ordering)
    pub fn from_manifest(manifest: &Manifest) -> Self {
        let mut file_chunks: HashMap<String, Vec<String>> = HashMap::new();
        let mut chunk_file: HashMap<String, String> = HashMap::new();
        for (rel_path, entry) in &manifest.files {
            let chunks = entry.chunk_ids.clone();
            for id in &chunks {
                chunk_file.insert(id.clone(), rel_path.clone());
            }
            file_chunks.insert(rel_path.clone(), chunks);
        }
        Self {
            file_chunks,
            chunk_file,
        }
    }

    /// Fallback: infer from AragIndex (group by source_file, sort numeric IDs ascending)
    pub fn from_index(index: &AragIndex) -> Self {
        let mut file_chunks: HashMap<String, Vec<String>> = HashMap::new();
        let mut chunk_file: HashMap<String, String> = HashMap::new();

        for (id, chunk_val) in &index.chunks {
            // Try to extract source_file field
            let src = chunk_val
                .get("source_file")
                .and_then(|v| v.as_str())
                .unwrap_or("__unknown__")
                .to_string();
            chunk_file.insert(id.clone(), src.clone());
            file_chunks.entry(src).or_default().push(id.clone());
        }
        // Sort within each file by numeric ID ascending (u_N sort by N value)
        for chunks in file_chunks.values_mut() {
            chunks.sort_by(|a, b| parse_chunk_num(a).cmp(&parse_chunk_num(b)));
        }
        Self {
            file_chunks,
            chunk_file,
        }
    }

    /// Get n previous and n next neighbor chunk IDs for chunk_id
    /// Returns (prev_ids, next_ids), prev from nearest to furthest, next from nearest to furthest
    pub fn neighbors(&self, chunk_id: &str, n: usize) -> (Vec<String>, Vec<String>) {
        if n == 0 {
            return (vec![], vec![]);
        }
        let file = match self.chunk_file.get(chunk_id) {
            Some(f) => f,
            None => return (vec![], vec![]),
        };
        let chunks = match self.file_chunks.get(file) {
            Some(c) => c,
            None => return (vec![], vec![]),
        };
        let pos = match chunks.iter().position(|id| id == chunk_id) {
            Some(p) => p,
            None => return (vec![], vec![]),
        };
        // prev: [pos-n, pos-1], from nearest to furthest (pos-1 first)
        let prev_start = pos.saturating_sub(n);
        let prev: Vec<String> = chunks[prev_start..pos].iter().rev().cloned().collect();
        // next: [pos+1, pos+n], from nearest to furthest
        let next_end = (pos + 1 + n).min(chunks.len());
        let next: Vec<String> = chunks[pos + 1..next_end].iter().cloned().collect();
        (prev, next)
    }
}

/// Convert neighbor chunk_id list to JSON Value array (with content, distance)
pub fn build_neighbor_json(
    ids: &[String],
    base_distance: i32, // +1 or -1 (direction)
    index: &AragIndex,
    max_tokens: usize,
) -> Vec<serde_json::Value> {
    ids.iter()
        .enumerate()
        .map(|(i, id)| {
            let distance = base_distance * (i as i32 + 1);
            let raw_content = index.get_chunk_text(id).unwrap_or_default();
            let content = truncate_to_tokens(&raw_content, max_tokens);
            serde_json::json!({
                "chunk_id": id,
                "content": content,
                "distance": distance,
            })
        })
        .collect()
}

/// Try to load NeighborResolver from manifest, fallback to index on failure
pub fn load_resolver(index_dir: &str, index: &AragIndex) -> NeighborResolver {
    let kb_path = Path::new(index_dir);
    if Manifest::exists(kb_path) {
        if let Ok(manifest) = Manifest::load(kb_path) {
            return NeighborResolver::from_manifest(&manifest);
        }
    }
    NeighborResolver::from_index(index)
}

/// Parse numeric part of chunk ID for sorting
fn parse_chunk_num(id: &str) -> (u64, &str) {
    if let Some(rest) = id.strip_prefix("u_") {
        (rest.parse::<u64>().unwrap_or(u64::MAX), id)
    } else if let Ok(n) = id.parse::<u64>() {
        (n, id)
    } else {
        (u64::MAX, id)
    }
}

