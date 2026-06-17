/// Chunk Notes (Phase 2a): attach manual notes to specified chunks.
///
/// Storage: `~/.arag/kb/<name>/notes/<chunk_id>.md`
/// Supports frontmatter YAML, editable in any text editor, silently degrades on failure.
use std::fs;
use std::path::{Path, PathBuf};

pub fn notes_dir(kb_dir: &str) -> PathBuf {
    Path::new(kb_dir).join("notes")
}

/// Sanitize chunk_id to prevent path injection (/ \ . : ~ → _)
pub fn safe_chunk_id(chunk_id: &str) -> String {
    chunk_id
        .chars()
        .map(|c| match c {
            '/' | '\\' | '.' | ':' | '~' => '_',
            c => c,
        })
        .collect()
}

pub fn note_path(kb_dir: &str, chunk_id: &str) -> PathBuf {
    notes_dir(kb_dir).join(format!("{}.md", safe_chunk_id(chunk_id)))
}

/// Read note content, return None if not found
pub fn read_note(kb_dir: &str, chunk_id: &str) -> Option<String> {
    fs::read_to_string(note_path(kb_dir, chunk_id)).ok()
}

/// Write note (auto-create directory)
pub fn write_note(kb_dir: &str, chunk_id: &str, content: &str) -> std::io::Result<()> {
    fs::create_dir_all(notes_dir(kb_dir))?;
    fs::write(note_path(kb_dir, chunk_id), content)
}

/// Delete note, silently skip if not found, return whether actually deleted
pub fn delete_note(kb_dir: &str, chunk_id: &str) -> bool {
    fs::remove_file(note_path(kb_dir, chunk_id)).is_ok()
}

/// List all chunk_ids with notes (strip .md suffix from filenames)
pub fn list_notes(kb_dir: &str) -> Vec<String> {
    let dir = notes_dir(kb_dir);
    if !dir.exists() {
        return vec![];
    }
    let mut ids: Vec<String> = fs::read_dir(&dir)
        .into_iter()
        .flatten()
        .flatten()
        .filter_map(|entry| {
            let name = entry.file_name().to_string_lossy().to_string();
            if name.ends_with(".md") {
                Some(name.trim_end_matches(".md").to_string())
            } else {
                None
            }
        })
        .collect();
    ids.sort();
    ids
}

/// Generate default frontmatter template (chunk_id + date)
pub fn default_note_content(chunk_id: &str) -> String {
    use crate::manifest::now_rfc3339;
    let today = &now_rfc3339()[..10]; // YYYY-MM-DD
    format!(
        "---\nchunk_id: {chunk_id}\ncreated: {today}\nupdated: {today}\ntags: []\n---\n\n"
    )
}

