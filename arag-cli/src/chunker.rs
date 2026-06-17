//! Structure-aware chunking module
//!
//! Processes generic file directories into chunks, supporting:
//! - Markdown structure-aware splitting: heading/paragraph/table/code_block/list
//! - markitdown subprocess conversion (PDF/DOCX/XLSX/PPTX/HTML/XML/EPUB, etc.)
//! - Native reading of md/txt/csv (no subprocess overhead)

use rayon::prelude::*;
use regex::Regex;
use std::collections::HashMap;
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};

use crate::markitdown::MarkitdownConverter;

// ---- Configuration ----
const DEFAULT_CHUNK_SIZE: usize = 800;
const DEFAULT_CHUNK_OVERLAP: usize = 100;

/// Directory names to skip
const SKIP_DIR_NAMES: &[&str] = &[
    "__pycache__",
    ".git",
    ".svn",
    ".hg",
    "node_modules",
    ".idea",
    ".vscode",
    "target",
    "dist",
    "build",
];

// ---- Block types ----

#[derive(Debug, Clone)]
enum BlockType {
    Heading,
    Paragraph,
    Table,
    CodeBlock,
    List,
}

#[derive(Debug, Clone)]
struct Block {
    btype: BlockType,
    content: String,
    level: usize,
}

// ---- Document ----

#[derive(Debug, Clone)]
struct RawDoc {
    source: String,
    text: String,
}

/// Final output chunk
#[derive(Debug, Clone, serde::Serialize)]
pub struct Chunk {
    pub id: String,
    pub text: String,
    pub source: String,
}

/// Chunker configuration
pub struct ChunkerConfig {
    pub chunk_size: usize,
    pub chunk_overlap: usize,
}

impl Default for ChunkerConfig {
    fn default() -> Self {
        Self {
            chunk_size: DEFAULT_CHUNK_SIZE,
            chunk_overlap: DEFAULT_CHUNK_OVERLAP,
        }
    }
}

/// Progress callback (must be Send + Sync for rayon parallel invocation)
pub trait ProgressCallback: Send + Sync {
    fn on_scan_start(&self, total_files: usize);
    fn on_file_processed(&self, path: &str);
    fn on_scan_done(&self, total_docs: usize);
    fn on_chunk_start(&self, total_docs: usize);
    fn on_chunk_progress(&self, done: usize);
    fn on_chunk_done(&self, total_chunks: usize);
    /// markitdown conversion started (total file count)
    fn on_convert_start(&self, _total: usize) {}
    /// markitdown conversion progress (current completed count + file relative path)
    fn on_convert_progress(&self, _done: usize, _path: &str) {}
    /// markitdown single file conversion failed
    fn on_convert_failed(&self, _path: &str, _err: &str) {}
}

/// Empty progress callback
#[allow(dead_code)]
pub struct NoopProgress;
impl ProgressCallback for NoopProgress {
    fn on_scan_start(&self, _: usize) {}
    fn on_file_processed(&self, _: &str) {}
    fn on_scan_done(&self, _: usize) {}
    fn on_chunk_start(&self, _: usize) {}
    fn on_chunk_progress(&self, _: usize) {}
    fn on_chunk_done(&self, _: usize) {}
}

// ---- Public result types ----

/// Single file conversion failure record
#[derive(Debug, Clone, serde::Serialize)]
pub struct FailedFile {
    pub path: String,
    pub error: String,
}

/// process_directory return result
pub struct ProcessResult {
    pub chunks: Vec<Chunk>,
    pub failed_files: Vec<FailedFile>,
    pub native_files: usize,    // md/txt/csv native processing
    pub converted_files: usize, // markitdown conversion succeeded
    pub skipped_files: usize,   // hard-skipped (binary, etc.)
}

// ---- Table to text ----

pub fn table_to_text(table_str: &str) -> String {
    let lines: Vec<&str> = table_str
        .lines()
        .map(|l| l.trim())
        .filter(|l| !l.is_empty())
        .collect();

    // Filter separator lines
    let sep_re = Regex::new(r"^[\|\s\-:]+$").unwrap();
    let data_lines: Vec<&str> = lines
        .iter()
        .filter(|l| !sep_re.is_match(l))
        .copied()
        .collect();

    if data_lines.is_empty() {
        return table_str.to_string();
    }

    let parse_row = |line: &str| -> Vec<String> {
        line.split('|')
            .map(|c| c.trim().to_string())
            .filter(|c| !c.is_empty())
            .collect()
    };

    let headers = parse_row(data_lines[0]);
    if headers.is_empty() {
        return table_str.to_string();
    }

    let col_count = headers.len();

    let mut sentences = Vec::new();
    for &row_line in &data_lines[1..] {
        let mut cells = parse_row(row_line);
        if cells.is_empty() {
            continue;
        }
        // Pad/truncate
        while cells.len() < col_count {
            cells.push("-".to_string());
        }
        cells.truncate(col_count);

        let pairs: Vec<String> = cells
            .iter()
            .enumerate()
            .filter_map(|(i, cell)| {
                if i < headers.len() {
                    Some(format!("{}：{}", headers[i], cell))
                } else {
                    Some(cell.clone())
                }
            })
            .collect();
        sentences.push(format!("{}。", pairs.join("，")));
    }

    sentences.join("\n")
}

// ---- Sentence splitting helper: preserve delimiters (aligns with Python re.split(r"(?<=[。！？；\n])")) ----

pub fn split_preserving_delimiters(content: &str) -> Vec<String> {
    let mut parts = Vec::new();
    let mut current = String::new();
    for ch in content.chars() {
        current.push(ch);
        if matches!(ch, '。' | '！' | '？' | '；' | '\n') {
            parts.push(current.clone());
            current.clear();
        }
    }
    if !current.is_empty() {
        parts.push(current);
    }
    parts
}

// ---- Markdown structure-aware parser ----

fn parse_markdown_blocks(text: &str) -> Vec<Block> {
    let mut blocks = Vec::new();
    let lines: Vec<&str> = text.lines().collect();
    let n = lines.len();
    let mut i = 0;

    let heading_re = Regex::new(r"^(#{1,6})\s+(.*)").unwrap();
    let list_re = Regex::new(r"^(\s*[-*+]|\s*\d+\.)\s+").unwrap();
    let sep_re = Regex::new(r"^[\|\s\-:]+$").unwrap();

    while i < n {
        let line = lines[i];

        // --- Code block ---
        if line.trim().starts_with("```") {
            let mut code_lines = vec![line];
            i += 1;
            while i < n {
                code_lines.push(lines[i]);
                if lines[i].trim().starts_with("```") && code_lines.len() > 1 {
                    i += 1;
                    break;
                }
                i += 1;
            }
            blocks.push(Block {
                btype: BlockType::CodeBlock,
                content: code_lines.join("\n").trim().to_string(),
                level: 0,
            });
            continue;
        }

        // --- Table ---
        if line.contains('|') && i + 1 < n && sep_re.is_match(lines[i + 1].trim()) {
            let mut table_lines = Vec::new();
            while i < n && lines[i].contains('|') {
                table_lines.push(lines[i]);
                i += 1;
            }
            if table_lines.len() >= 2 {
                blocks.push(Block {
                    btype: BlockType::Table,
                    content: table_lines.join("\n").trim().to_string(),
                    level: 0,
                });
                continue;
            } else {
                i -= table_lines.len();
            }
        }

        // --- Heading ---
        if let Some(caps) = heading_re.captures(line) {
            let level = caps.get(1).unwrap().as_str().len();
            let title = caps.get(2).unwrap().as_str().trim().to_string();
            blocks.push(Block {
                btype: BlockType::Heading,
                content: title,
                level,
            });
            i += 1;
            continue;
        }

        // --- List ---
        if list_re.is_match(line) {
            let mut list_lines = Vec::new();
            while i < n
                && (list_re.is_match(lines[i])
                    || (list_lines.len() > 0 && lines[i].starts_with("  ")))
            {
                list_lines.push(lines[i]);
                i += 1;
            }
            if !list_lines.is_empty() {
                blocks.push(Block {
                    btype: BlockType::List,
                    content: list_lines.join("\n").trim().to_string(),
                    level: 0,
                });
                continue;
            }
        }

        // --- Blank line ---
        if line.trim().is_empty() {
            i += 1;
            continue;
        }

        // --- Normal paragraph ---
        let mut para_lines = Vec::new();
        while i < n {
            let l = lines[i];
            if l.trim().is_empty() {
                break;
            }
            if heading_re.is_match(l) {
                break;
            }
            if l.contains('|') && i + 1 < n && sep_re.is_match(lines[i + 1].trim()) {
                break;
            }
            if l.trim().starts_with("```") {
                break;
            }
            if list_re.is_match(l) && para_lines.is_empty() {
                break;
            }
            para_lines.push(l);
            i += 1;
        }
        if !para_lines.is_empty() {
            blocks.push(Block {
                btype: BlockType::Paragraph,
                content: para_lines.join("\n").trim().to_string(),
                level: 0,
            });
        }
    }

    blocks
}

// ---- Block aggregator (all length calculations use chars().count() to align with Python len()) ----

fn aggregate_blocks(blocks: &[Block], chunk_size: usize, overlap: usize) -> Vec<String> {
    let mut chunks: Vec<String> = Vec::new();
    let mut current_parts: Vec<String> = Vec::new();
    let mut current_len: usize = 0;
    let mut heading_stack: HashMap<usize, String> = HashMap::new();
    let mut last_para_tail = String::new();

    let get_heading_prefix = |stack: &HashMap<usize, String>| -> String {
        if stack.is_empty() {
            return String::new();
        }
        let mut levels: Vec<usize> = stack.keys().copied().collect();
        levels.sort();
        let chain: Vec<&str> = levels
            .iter()
            .filter_map(|l| stack.get(l).map(|s| s.as_str()))
            .collect();
        format!("[{}]\n", chain.join(" > "))
    };

    let flush = |parts: &mut Vec<String>,
                 len: &mut usize,
                 tail: &mut String,
                 chunks: &mut Vec<String>,
                 stack: &HashMap<usize, String>,
                 overlap_size: usize| {
        if parts.is_empty() {
            return;
        }
        let content = parts.join("\n").trim().to_string();
        if !content.is_empty() {
            let prefix = get_heading_prefix(stack);
            if prefix.is_empty() {
                chunks.push(content);
            } else {
                chunks.push(format!("{}{}", prefix, content));
            }
        }
        // Take the tail of the last non-empty segment as overlap seed (aligns with Python part[-overlap:])
        for part in parts.iter().rev() {
            let trimmed = part.trim();
            if !trimmed.is_empty() {
                if overlap_size > 0 {
                    let char_count = trimmed.chars().count();
                    if char_count > overlap_size {
                        let skip_count = char_count - overlap_size;
                        *tail = trimmed.chars().skip(skip_count).collect::<String>();
                    } else {
                        *tail = trimmed.to_string();
                    }
                }
                break;
            }
        }
        parts.clear();
        *len = 0;
    };

    for block in blocks {
        match block.btype {
            BlockType::Heading => {
                let level = block.level;
                if !current_parts.is_empty() {
                    flush(
                        &mut current_parts,
                        &mut current_len,
                        &mut last_para_tail,
                        &mut chunks,
                        &heading_stack,
                        overlap,
                    );
                }
                heading_stack.retain(|&k, _| k < level);
                heading_stack.insert(level, block.content.clone());
            }
            BlockType::Table => {
                let content = table_to_text(&block.content);
                let content_chars = content.chars().count();
                if !current_parts.is_empty() && current_len + content_chars + 1 > chunk_size {
                    flush(
                        &mut current_parts,
                        &mut current_len,
                        &mut last_para_tail,
                        &mut chunks,
                        &heading_stack,
                        overlap,
                    );
                }
                if !last_para_tail.is_empty() && current_parts.is_empty() {
                    current_parts.push(last_para_tail.clone());
                    current_len += last_para_tail.chars().count();
                    last_para_tail.clear();
                }
                current_parts.push(content);
                current_len += content_chars;
                flush(
                    &mut current_parts,
                    &mut current_len,
                    &mut last_para_tail,
                    &mut chunks,
                    &heading_stack,
                    overlap,
                );
            }
            BlockType::CodeBlock => {
                if !current_parts.is_empty() {
                    flush(
                        &mut current_parts,
                        &mut current_len,
                        &mut last_para_tail,
                        &mut chunks,
                        &heading_stack,
                        overlap,
                    );
                }
                if !last_para_tail.is_empty() && current_parts.is_empty() {
                    current_parts.push(last_para_tail.clone());
                    current_len += last_para_tail.chars().count();
                    last_para_tail.clear();
                }
                let content_chars = block.content.chars().count();
                current_parts.push(block.content.clone());
                current_len += content_chars;
                flush(
                    &mut current_parts,
                    &mut current_len,
                    &mut last_para_tail,
                    &mut chunks,
                    &heading_stack,
                    overlap,
                );
            }
            BlockType::Paragraph | BlockType::List => {
                // Split long paragraphs by sentence-ending punctuation (preserve delimiters, align with Python lookbehind)
                let content_char_len = block.content.chars().count();
                let sub_parts: Vec<String> = if content_char_len > chunk_size {
                    split_preserving_delimiters(&block.content)
                        .into_iter()
                        .map(|s| s.trim().to_string())
                        .filter(|s| !s.is_empty())
                        .collect()
                } else {
                    vec![block.content.clone()]
                };

                for part in &sub_parts {
                    let part_chars = part.chars().count();
                    if !current_parts.is_empty() && current_len + part_chars + 1 > chunk_size {
                        flush(
                            &mut current_parts,
                            &mut current_len,
                            &mut last_para_tail,
                            &mut chunks,
                            &heading_stack,
                            overlap,
                        );
                        if !last_para_tail.is_empty() {
                            current_parts.push(last_para_tail.clone());
                            current_len += last_para_tail.chars().count();
                            last_para_tail.clear();
                        }
                    }
                    current_parts.push(part.clone());
                    current_len += part_chars;
                }
            }
        }
    }

    // Flush remaining
    flush(
        &mut current_parts,
        &mut current_len,
        &mut last_para_tail,
        &mut chunks,
        &heading_stack,
        overlap,
    );

    chunks
}

/// Structure-aware splitting entry point
pub fn split_text(text: &str, chunk_size: usize, overlap: usize) -> Vec<String> {
    let text = text.trim();
    if text.is_empty() {
        return Vec::new();
    }
    let blocks = parse_markdown_blocks(text);
    aggregate_blocks(&blocks, chunk_size, overlap)
}

// ---- File reading ----

/// Multi-encoding tolerant file reading
fn read_file_tolerant(path: &Path) -> String {
    // Try UTF-8 first
    if let Ok(content) = std::fs::read_to_string(path) {
        return content;
    }
    // Fallback: read bytes and try lossy conversion
    if let Ok(bytes) = std::fs::read(path) {
        return String::from_utf8_lossy(&bytes).to_string();
    }
    String::new()
}

/// Read CSV file, convert each row to natural language description
fn read_csv_as_text(path: &Path) -> String {
    let content = read_file_tolerant(path);
    if content.trim().is_empty() {
        return String::new();
    }
    let mut reader = csv::ReaderBuilder::new()
        .has_headers(true)
        .from_reader(content.as_bytes());

    let headers: Vec<String> = match reader.headers() {
        Ok(h) => h.iter().map(|s| s.to_string()).collect(),
        Err(_) => return content,
    };

    let mut rows = Vec::new();
    for result in reader.records() {
        if let Ok(record) = result {
            let pairs: Vec<String> = record
                .iter()
                .enumerate()
                .filter(|(_, v)| !v.trim().is_empty())
                .map(|(i, v)| {
                    if i < headers.len() {
                        format!("{}：{}", headers[i], v.trim())
                    } else {
                        v.trim().to_string()
                    }
                })
                .collect();
            if !pairs.is_empty() {
                rows.push(format!("{}。", pairs.join("，")));
            }
        }
    }
    rows.join("\n")
}

// ---- Helper functions ----

/// Check if directory should be skipped
fn should_skip_dir(name: &str) -> bool {
    SKIP_DIR_NAMES.contains(&name)
}

/// sorted directory entries
#[allow(dead_code)]
fn sorted_dir_entries(dir: &Path) -> Vec<PathBuf> {
    let mut entries: Vec<PathBuf> = match std::fs::read_dir(dir) {
        Ok(rd) => rd.flatten().map(|e| e.path()).collect(),
        Err(_) => Vec::new(),
    };
    entries.sort();
    entries
}

/// Recursively collect all files (skip SKIP_DIR_NAMES directories, no file extension filtering)
fn rglob_all_files(dir: &Path) -> Vec<PathBuf> {
    let mut files = Vec::new();
    rglob_recursive(dir, &mut files);
    files.sort();
    files
}

fn rglob_recursive(dir: &Path, files: &mut Vec<PathBuf>) {
    let entries = match std::fs::read_dir(dir) {
        Ok(e) => e,
        Err(_) => return,
    };
    for entry in entries.flatten() {
        let path = entry.path();
        if path.is_dir() {
            let name = path.file_name().unwrap_or_default().to_string_lossy();
            if !should_skip_dir(&name) {
                rglob_recursive(&path, files);
            }
        } else if path.is_file() {
            files.push(path);
        }
    }
}

// ---- Generic directory scanning and markitdown integration ----

/// Main entry point for processing a directory into chunks (generic version)
///
/// Flow:
/// 1. Recursively collect all files, classify by extension
/// 2. Native read md/txt/csv (no subprocess)
/// 3. rayon parallel markitdown conversion for remaining formats (limited to jobs concurrency)
/// 4. Structure-aware chunking for all documents
pub fn process_directory(
    input_dir: &Path,
    config: &ChunkerConfig,
    progress: &dyn ProgressCallback,
    converter: &MarkitdownConverter,
    jobs: usize,
) -> ProcessResult {
    // ── Phase 1: Scan files, classify by type ──────────────────────────────
    let all_files = rglob_all_files(input_dir);
    progress.on_scan_start(all_files.len());

    let mut native_paths: Vec<PathBuf> = Vec::new();
    let mut markitdown_paths: Vec<PathBuf> = Vec::new();
    let mut skipped: usize = 0;

    for fpath in &all_files {
        let ext = crate::markitdown::file_ext(fpath);
        progress.on_file_processed(&fpath.display().to_string());

        if crate::markitdown::is_hard_skip(&ext) {
            skipped += 1;
        } else if crate::markitdown::is_native_ext(&ext) || crate::markitdown::is_csv_ext(&ext) {
            native_paths.push(fpath.clone());
        } else {
            markitdown_paths.push(fpath.clone());
        }
    }

    progress.on_scan_done(native_paths.len() + markitdown_paths.len());

    // ── Phase 2: Native read md/txt/csv ────────────────────────────────
    let mut all_docs: Vec<RawDoc> = Vec::new();
    for fpath in &native_paths {
        let ext = crate::markitdown::file_ext(fpath);
        let text = if crate::markitdown::is_csv_ext(&ext) {
            read_csv_as_text(fpath)
        } else {
            read_file_tolerant(fpath)
        };
        if is_meaningful(&text) {
            all_docs.push(RawDoc {
                source: rel_source(fpath, input_dir),
                text,
            });
        }
    }

    // ── Phase 3: markitdown parallel conversion ────────────────────────────────
    let convert_total = markitdown_paths.len();
    progress.on_convert_start(convert_total);

    let done_count = Arc::new(std::sync::atomic::AtomicUsize::new(0));
    let failed_files = Arc::new(Mutex::new(Vec::<FailedFile>::new()));
    let converted_docs = Arc::new(Mutex::new(Vec::<RawDoc>::new()));

    let pool = rayon::ThreadPoolBuilder::new()
        .num_threads(jobs.max(1))
        .build()
        .expect("build rayon pool for markitdown");

    pool.install(|| {
        markitdown_paths.par_iter().for_each(|fpath| {
            let source = rel_source(fpath, input_dir);
            match converter.convert(fpath) {
                Ok(text) if is_meaningful(&text) => {
                    converted_docs.lock().unwrap().push(RawDoc {
                        source: source.clone(),
                        text,
                    });
                    let done = done_count.fetch_add(1, std::sync::atomic::Ordering::Relaxed) + 1;
                    progress.on_convert_progress(done, &source);
                }
                Ok(_) => {
                    // Conversion succeeded but content too short, silently skip
                    let done = done_count.fetch_add(1, std::sync::atomic::Ordering::Relaxed) + 1;
                    progress.on_convert_progress(done, &source);
                }
                Err(e) => {
                    let done = done_count.fetch_add(1, std::sync::atomic::Ordering::Relaxed) + 1;
                    progress.on_convert_progress(done, &source);
                    progress.on_convert_failed(&source, &e);
                    failed_files.lock().unwrap().push(FailedFile {
                        path: source,
                        error: e,
                    });
                }
            }
        });
    });

    let failed_files = Arc::try_unwrap(failed_files).unwrap().into_inner().unwrap();
    let converted_docs = Arc::try_unwrap(converted_docs)
        .unwrap()
        .into_inner()
        .unwrap();
    let converted_files = convert_total - failed_files.len();
    all_docs.extend(converted_docs);

    // ── Phase 4: Structure-aware chunking ────────────────────────────────────
    let total_docs = all_docs.len();
    progress.on_chunk_start(total_docs);

    let mut chunks = Vec::new();
    let mut chunk_id: usize = 0;

    for (idx, doc) in all_docs.iter().enumerate() {
        let text_chunks = split_text(&doc.text, config.chunk_size, config.chunk_overlap);
        for chunk_text in text_chunks {
            chunks.push(Chunk {
                id: chunk_id.to_string(),
                text: chunk_text,
                source: doc.source.clone(),
            });
            chunk_id += 1;
        }
        progress.on_chunk_progress(idx + 1);
    }

    progress.on_chunk_done(chunks.len());

    ProcessResult {
        chunks,
        failed_files,
        native_files: native_paths.len(),
        converted_files,
        skipped_files: skipped,
    }
}

// ── Internal helpers ────────────────────────────────────────────────────────────

/// Check if text has meaningful content (non-empty and sufficiently long)
#[inline]
fn is_meaningful(text: &str) -> bool {
    text.trim().chars().count() > 50
}

/// Compute the source path string relative to input_dir
fn rel_source(fpath: &Path, base: &Path) -> String {
    fpath
        .strip_prefix(base)
        .map(|p| p.display().to_string())
        .unwrap_or_else(|_| {
            fpath
                .file_name()
                .unwrap_or_default()
                .to_string_lossy()
                .to_string()
        })
}

