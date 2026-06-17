use clap::Args;
use indicatif::{MultiProgress, ProgressBar, ProgressStyle};
use regex::Regex;
use serde::Serialize;
use std::collections::{HashMap, HashSet};
use std::path::{Path, PathBuf};
use std::time::{Duration, Instant};

use crate::chunker::{self, Chunk, ChunkerConfig, ProgressCallback};
use crate::error::{CliError, ErrorCode};
use crate::manifest::{file_fingerprint, Manifest};
use crate::output::output_json;

#[derive(Debug, Args)]
pub struct BuildIndexArgs {
    /// Input directory path (contains files in any format, auto-converted via markitdown)
    #[arg(short = 'd', long = "input-dir")]
    pub input_dir: Option<String>,

    /// Chunks JSON file path (mutually exclusive with --input-dir, only supported in replace mode)
    #[arg(short, long)]
    pub chunks: Option<String>,

    /// Build mode: replace (full rebuild) / append (add new) / update (incremental update)
    #[arg(long, default_value = "replace", value_parser = ["replace", "append", "update"])]
    pub mode: String,

    /// Embedding encoding batch size (number of sentences sent to the API per batch)
    #[arg(short, long, default_value_t = 64)]
    pub batch_size: usize,

    /// Chunk size (in characters)
    #[arg(long, default_value_t = 800)]
    pub chunk_size: usize,

    /// Chunk overlap (in characters)
    #[arg(long, default_value_t = 100)]
    pub chunk_overlap: usize,

    /// markitdown per-file conversion timeout (seconds)
    #[arg(long, default_value_t = 120)]
    pub markitdown_timeout: u64,

    /// markitdown max concurrency (default 8)
    #[arg(long, default_value_t = 8)]
    pub jobs: usize,

    /// Output file path
    #[arg(short, long)]
    pub output: Option<String>,

    /// Enable auto-update (write config to manifest.json for `arag-cli daemon` to trigger periodically)
    #[arg(long)]
    pub auto_update: bool,

    /// Disable auto-update (clear auto-update config from manifest)
    #[arg(long, conflicts_with = "auto_update")]
    pub no_auto_update: bool,

    /// Auto-update interval (minutes, minimum 5, only effective with --auto-update)
    #[arg(long, default_value_t = 60)]
    pub auto_update_interval: u64,
}

// ---- Output structure ----

#[derive(Serialize)]
struct BuildIndexOutput {
    tool: &'static str,
    status: &'static str,
    mode: String,
    stats: BuildStats,
    meta: BuildMeta,
}

#[derive(Serialize)]
struct BuildStats {
    total_chunks: usize,
    total_sentences: usize,
    embedding_dim: usize,
    model_name: String,
    index_path: String,
    index_size_mb: f64,
    #[serde(skip_serializing_if = "Option::is_none")]
    native_files: Option<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    converted_files: Option<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    failed_files: Option<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    skipped_files: Option<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    kept_chunks: Option<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    new_chunks: Option<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    removed_chunks: Option<usize>,
}

#[derive(Serialize)]
struct BuildMeta {
    elapsed_ms: u128,
    phase_times: PhaseTimes,
}

#[derive(Serialize)]
struct PhaseTimes {
    scan_ms: u128,
    convert_ms: u128,
    chunk_ms: u128,
    sentence_split_ms: u128,
    embedding_ms: u128,
    save_ms: u128,
}

// ---- Progress bars ----

struct IndicatifProgress {
    multi: MultiProgress,
    scan_bar: ProgressBar,
    chunk_bar: ProgressBar,
    convert_bar: ProgressBar,
}

impl IndicatifProgress {
    fn new() -> Self {
        let multi = MultiProgress::new();
        let style_spinner = ProgressStyle::with_template(
            "  {spinner:.cyan} {prefix:.bold} {msg} [{elapsed_precise}]",
        )
        .unwrap()
        .tick_chars("⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏");

        let style_bar = ProgressStyle::with_template(
            "  {prefix:.bold} [{bar:40.cyan/dim}] {pos}/{len} {msg} [{elapsed_precise}]",
        )
        .unwrap()
        .progress_chars("█▉▊▋▌▍▎▏ ");

        let scan_bar = multi.add(ProgressBar::new(0));
        scan_bar.set_style(style_spinner.clone());
        scan_bar.set_prefix("Scanning files");
        scan_bar.enable_steady_tick(Duration::from_millis(100));

        let convert_bar = multi.add(ProgressBar::new(0));
        convert_bar.set_style(style_bar.clone());
        convert_bar.set_prefix("Converting files");

        let chunk_bar = multi.add(ProgressBar::new(0));
        chunk_bar.set_style(style_bar);
        chunk_bar.set_prefix("Chunking documents");

        Self {
            multi,
            scan_bar,
            chunk_bar,
            convert_bar,
        }
    }
}

impl ProgressCallback for IndicatifProgress {
    fn on_scan_start(&self, total_files: usize) {
        self.scan_bar.set_length(total_files as u64);
        self.scan_bar
            .set_message(format!("Found {} files", total_files));
    }
    fn on_file_processed(&self, path: &str) {
        self.scan_bar.inc(1);
        let name = Path::new(path)
            .file_name()
            .unwrap_or_default()
            .to_string_lossy();
        self.scan_bar.set_message(name.to_string());
    }
    fn on_scan_done(&self, total_docs: usize) {
        self.scan_bar
            .finish_with_message(format!("Done, {} processable files", total_docs));
    }
    fn on_chunk_start(&self, total_docs: usize) {
        self.chunk_bar.set_length(total_docs as u64);
    }
    fn on_chunk_progress(&self, done: usize) {
        self.chunk_bar.set_position(done as u64);
    }
    fn on_chunk_done(&self, total_chunks: usize) {
        self.chunk_bar
            .finish_with_message(format!("Done, {} chunks generated", total_chunks));
    }
    fn on_convert_start(&self, total: usize) {
        self.convert_bar.set_length(total as u64);
        if total == 0 {
            self.convert_bar.finish_with_message("No conversion needed");
        }
    }
    fn on_convert_progress(&self, _done: usize, path: &str) {
        self.convert_bar.inc(1);
        let name = Path::new(path)
            .file_name()
            .unwrap_or_default()
            .to_string_lossy();
        self.convert_bar.set_message(name.to_string());
    }
    fn on_convert_failed(&self, path: &str, err: &str) {
        let short_err: String = err.chars().take(80).collect();
        self.multi
            .println(format!(
                "  ⚠ Conversion failed: {} — {}",
                Path::new(path)
                    .file_name()
                    .unwrap_or_default()
                    .to_string_lossy(),
                short_err
            ))
            .ok();
    }
}

// ---- Utility functions ----

/// Parse chunks JSON (supports List[Dict] and List[str] formats)
fn load_chunks(path: &str) -> Result<Vec<(String, String, serde_json::Value)>, String> {
    let content =
        std::fs::read_to_string(path).map_err(|e| format!("Failed to read chunks file: {e}"))?;
    let raw: serde_json::Value =
        serde_json::from_str(&content).map_err(|e| format!("Invalid chunks JSON format: {e}"))?;
    let arr = raw.as_array().ok_or("Chunks must be a JSON array")?;
    if arr.is_empty() {
        return Err("Chunks file is empty".to_string());
    }
    let mut chunks = Vec::new();
    for item in arr {
        if let Some(obj) = item.as_object() {
            let id: String = obj
                .get("id")
                .and_then(|v| {
                    v.as_str()
                        .map(|s| s.to_string())
                        .or_else(|| Some(v.to_string()))
                })
                .ok_or("Chunk missing id field")?;
            let text = obj
                .get("text")
                .and_then(|v| v.as_str())
                .ok_or("Chunk missing text field")?;
            chunks.push((id, text.to_string(), item.clone()));
        } else if let Some(s) = item.as_str() {
            if let Some(pos) = s.find(':') {
                let id = s[..pos].to_string();
                let text = s[pos + 1..].to_string();
                let val = serde_json::json!({"id": id, "text": text});
                chunks.push((id, text, val));
            }
        }
    }
    Ok(chunks)
}

/// Split sentences
fn split_sentences(text: &str) -> Vec<String> {
    let re = Regex::new(r"[.!?\n]+").unwrap();
    re.split(text)
        .map(|s| s.trim().to_string())
        .filter(|s| s.chars().count() > 10)
        .map(|s| {
            let char_count = s.chars().count();
            if char_count > 2000 {
                s.chars().take(2000).collect::<String>()
            } else {
                s
            }
        })
        .collect()
}

/// Convert chunks to (sentences, sentence_to_chunk) and display progress
fn chunks_to_sentences(
    chunks: &[(String, String, serde_json::Value)],
    multi: &MultiProgress,
) -> (Vec<String>, Vec<String>) {
    let sentence_bar = multi.add(ProgressBar::new(chunks.len() as u64));
    sentence_bar.set_style(
        ProgressStyle::with_template(
            "  {prefix:.bold} [{bar:40.cyan/dim}] {pos}/{len} [{elapsed_precise}]",
        )
        .unwrap()
        .progress_chars("█▉▊▋▌▍▎▏ "),
    );
    sentence_bar.set_prefix("Sentence splitting");

    let mut sentences: Vec<String> = Vec::new();
    let mut sentence_to_chunk: Vec<String> = Vec::new();

    for (idx, (id, text, _)) in chunks.iter().enumerate() {
        let sents = split_sentences(text);
        for sent in sents {
            sentences.push(sent);
            sentence_to_chunk.push(id.clone());
        }
        sentence_bar.set_position((idx + 1) as u64);
    }
    sentence_bar.finish_with_message(format!("Done, {} sentences", sentences.len()));
    (sentences, sentence_to_chunk)
}

/// Run Embedding, return (embeddings, embedding_dim)
fn embed_sentences(
    sentences: &[String],
    batch_size: usize,
    model_name: &str,
    multi: &MultiProgress,
) -> (Vec<f32>, usize) {
    let emb_bar = multi.add(ProgressBar::new(sentences.len() as u64));
    emb_bar.set_style(
        ProgressStyle::with_template(
            "  {prefix:.bold} [{bar:40.cyan/dim}] {pos}/{len} sentences [{elapsed_precise}]",
        )
        .unwrap()
        .progress_chars("█▉▊▋▌▍▎▏ "),
    );
    emb_bar.set_prefix("Embedding");
    eprintln!("  Model: {}", model_name);

    let emb_bar_ref = &emb_bar;
    let progress_cb = move |done: usize, _total: usize| {
        emb_bar_ref.set_position(done as u64);
    };

    match crate::embedding::encode_sentences(sentences, batch_size, Some(&progress_cb)) {
        Ok((embeddings, dim)) => {
            emb_bar.finish_with_message(format!("Done, dim={}", dim));
            (embeddings, dim)
        }
        Err(e) => {
            emb_bar.finish_with_message("Failed");
            CliError::new(
                ErrorCode::ToolExecutionError,
                format!("Embedding encoding failed: {e}"),
            )
            .with_hint("Please check ARAG_EMBEDDING_BASE_URL / ARAG_EMBEDDING_MODEL environment variable configuration")
            .exit();
        }
    }
}

/// Save index files (json + bin), return (json_path, total_size_mb)
fn save_index_files(
    index_dir: &str,
    index_data: &crate::index::AragIndex,
    embeddings: &[f32],
    multi: &MultiProgress,
) -> (PathBuf, f64) {
    let save_bar = multi.add(
        ProgressBar::new_spinner().with_style(
            ProgressStyle::with_template(
                "  {spinner:.cyan} {prefix:.bold} {msg} [{elapsed_precise}]",
            )
            .unwrap()
            .tick_chars("⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"),
        ),
    );
    save_bar.set_prefix("Saving index");
    save_bar.set_message("Writing...");
    save_bar.enable_steady_tick(Duration::from_millis(100));

    let json_path = Path::new(index_dir).join("arag_index.json");
    std::fs::create_dir_all(index_dir).ok();

    let json_str = match serde_json::to_string(index_data) {
        Ok(s) => s,
        Err(e) => {
            save_bar.finish_with_message("Failed");
            CliError::new(ErrorCode::ToolExecutionError, format!("Serialization failed: {e}")).exit();
        }
    };
    if let Err(e) = std::fs::write(&json_path, &json_str) {
        save_bar.finish_with_message("Failed");
        CliError::new(ErrorCode::ToolExecutionError, format!("Failed to write index: {e}")).exit();
    }

    let bin_path = Path::new(index_dir).join("arag_embeddings.bin");
    let emb_bytes: Vec<u8> = embeddings.iter().flat_map(|f| f.to_le_bytes()).collect();
    if let Err(e) = std::fs::write(&bin_path, &emb_bytes) {
        save_bar.finish_with_message("Failed");
        CliError::new(
            ErrorCode::ToolExecutionError,
            format!("Failed to write embeddings: {e}"),
        )
        .exit();
    }

    let json_size = json_path.metadata().map(|m| m.len()).unwrap_or(0);
    let bin_size = bin_path.metadata().map(|m| m.len()).unwrap_or(0);
    let total_size_mb = (json_size + bin_size) as f64 / 1024.0 / 1024.0;

    save_bar.finish_with_message(format!("{:.2} MB", total_size_mb));
    (json_path, total_size_mb)
}

/// Print build summary
fn print_summary(
    total_chunks: usize,
    total_sentences: usize,
    embedding_dim: usize,
    model_name: &str,
    total_size_mb: f64,
    json_path: &Path,
    stat_native: Option<usize>,
    stat_converted: Option<usize>,
    stat_failed: Option<usize>,
    stat_skipped: Option<usize>,
    elapsed_ms: u128,
    extra_lines: &[String],
) {
    eprintln!();
    eprintln!("  ✅ Index build complete");
    eprintln!("  ├─ Chunks:     {}", total_chunks);
    eprintln!("  ├─ Sentences:  {}", total_sentences);
    eprintln!("  ├─ Dim:        {}", embedding_dim);
    eprintln!("  ├─ Model:      {}", model_name);
    eprintln!("  ├─ Size:       {:.2} MB", total_size_mb);
    eprintln!("  ├─ Path:       {}", json_path.display());
    for line in extra_lines {
        eprintln!("  ├─ {}", line);
    }
    if let (Some(nat), Some(cvt), Some(fail), Some(skip)) =
        (stat_native, stat_converted, stat_failed, stat_skipped)
    {
        eprintln!("  ├─ Native read:   {} files", nat);
        eprintln!("  ├─ markitdown: {} files", cvt);
        if fail > 0 {
            eprintln!("  ├─ Conversion failed:   {} files", fail);
        }
        eprintln!("  ├─ Skipped files:   {}", skip);
    }
    eprintln!("  └─ Time:       {:.1}s", elapsed_ms as f64 / 1000.0);
    eprintln!();
}

// ---- process_directory wrapper (with statistics collection) ----

#[allow(dead_code)]
struct ScanResult {
    chunks: Vec<(String, String, serde_json::Value)>,
    raw_chunks: Vec<Chunk>,
    stat_native: usize,
    stat_converted: usize,
    stat_failed: usize,
    stat_skipped: usize,
    failed_file_details: Vec<crate::chunker::FailedFile>,
    scan_ms: u128,
}

fn scan_input_dir(args: &BuildIndexArgs, progress: &IndicatifProgress) -> ScanResult {
    let dir_path = args.input_dir.as_deref().unwrap();
    let dir = Path::new(dir_path);
    if !dir.exists() {
        CliError::new(
            ErrorCode::ChunksFileNotFound,
            format!("Input directory does not exist: {}", dir_path),
        )
        .exit();
    }
    let converter = match crate::markitdown::MarkitdownConverter::detect(args.markitdown_timeout) {
        Ok(c) => c,
        Err(e) => CliError::new(ErrorCode::DependencyMissing, e).exit(),
    };
    let config = ChunkerConfig {
        chunk_size: args.chunk_size,
        chunk_overlap: args.chunk_overlap,
    };
    let t0 = Instant::now();
    let result = chunker::process_directory(dir, &config, progress, &converter, args.jobs);
    let scan_ms = t0.elapsed().as_millis();

    let raw_chunks = result.chunks.clone();
    let chunks: Vec<(String, String, serde_json::Value)> = result
        .chunks
        .into_iter()
        .map(|c| {
            let val = serde_json::json!({
                "id": c.id,
                "text": c.text,
                "source": c.source,
            });
            (c.id, c.text, val)
        })
        .collect();

    ScanResult {
        chunks,
        raw_chunks,
        stat_native: result.native_files,
        stat_converted: result.converted_files,
        stat_failed: result.failed_files.len(),
        stat_skipped: result.skipped_files,
        failed_file_details: result.failed_files,
        scan_ms,
    }
}

// ---- Replace mode ----

fn execute_replace(args: &BuildIndexArgs, index_dir: &str) {
    let model_name = crate::embedding::model_name();
    let start = Instant::now();
    let progress = IndicatifProgress::new();

    let (
        chunks,
        stat_native,
        stat_converted,
        stat_failed,
        stat_skipped,
        scan_ms,
        raw_chunks,
        source_dir,
    ) = if let Some(_) = &args.input_dir {
        let sr = scan_input_dir(args, &progress);
        let source_dir = args
            .input_dir
            .as_ref()
            .map(|p| std::fs::canonicalize(p).unwrap_or_else(|_| PathBuf::from(p)));
        (
            sr.chunks,
            Some(sr.stat_native),
            Some(sr.stat_converted),
            Some(sr.stat_failed),
            Some(sr.stat_skipped),
            sr.scan_ms,
            Some(sr.raw_chunks),
            source_dir,
        )
    } else if let Some(ref chunks_path) = args.chunks {
        if !Path::new(chunks_path).exists() {
            CliError::new(
                ErrorCode::ChunksFileNotFound,
                format!("Chunks file does not exist: {}", chunks_path),
            )
            .exit();
        }
        let t0 = Instant::now();
        let chunks = match load_chunks(chunks_path) {
            Ok(c) => c,
            Err(e) => CliError::new(ErrorCode::InvalidChunks, e).exit(),
        };
        (
            chunks,
            None,
            None,
            None,
            None,
            t0.elapsed().as_millis(),
            None,
            None,
        )
    } else {
        unreachable!()
    };

    let total_chunks = chunks.len();
    let sentence_split_start = Instant::now();
    let (sentences, sentence_to_chunk) = chunks_to_sentences(&chunks, &progress.multi);
    let total_sentences = sentences.len();
    let sentence_ms = sentence_split_start.elapsed().as_millis();

    let emb_start = Instant::now();
    let (embeddings, embedding_dim) =
        embed_sentences(&sentences, args.batch_size, &model_name, &progress.multi);
    let embedding_ms = emb_start.elapsed().as_millis();

    let save_start = Instant::now();
    let mut chunks_map = serde_json::Map::new();
    for (id, _text, val) in &chunks {
        chunks_map.insert(id.clone(), val.clone());
    }
    let index_data = crate::index::AragIndex {
        format_version: 1,
        model_name: model_name.clone(),
        embedding_dim,
        sentences: sentences.clone(),
        sentence_to_chunk,
        chunks: chunks_map.into_iter().collect(),
    };
    let (json_path, total_size_mb) =
        save_index_files(index_dir, &index_data, &embeddings, &progress.multi);

    // Save manifest.json (--input-dir mode only)
    if let (Some(raws), Some(src_dir)) = (raw_chunks, source_dir) {
        save_manifest_for_replace(index_dir, &src_dir, &raws, &model_name, embedding_dim);
    }

    let save_ms = save_start.elapsed().as_millis();
    let elapsed_ms = start.elapsed().as_millis();

    print_summary(
        total_chunks,
        total_sentences,
        embedding_dim,
        &model_name,
        total_size_mb,
        &json_path,
        stat_native,
        stat_converted,
        stat_failed,
        stat_skipped,
        elapsed_ms,
        &[],
    );

    output_json(
        &BuildIndexOutput {
            tool: "build_index",
            status: "success",
            mode: "replace".to_string(),
            stats: BuildStats {
                total_chunks,
                total_sentences,
                embedding_dim,
                model_name,
                index_path: json_path.display().to_string(),
                index_size_mb: total_size_mb,
                native_files: stat_native,
                converted_files: stat_converted,
                failed_files: stat_failed,
                skipped_files: stat_skipped,
                kept_chunks: None,
                new_chunks: None,
                removed_chunks: None,
            },
            meta: BuildMeta {
                elapsed_ms,
                phase_times: PhaseTimes {
                    scan_ms,
                    convert_ms: scan_ms,
                    chunk_ms: scan_ms,
                    sentence_split_ms: sentence_ms,
                    embedding_ms,
                    save_ms,
                },
            },
        },
        args.output.as_deref(),
    );
}

/// Generate manifest.json for replace mode
fn save_manifest_for_replace(
    index_dir: &str,
    source_dir: &Path,
    raw_chunks: &[Chunk],
    model_name: &str,
    embedding_dim: usize,
) {
    let mut manifest = Manifest::new(
        model_name.to_string(),
        embedding_dim,
        Some(source_dir.display().to_string()),
    );
    // Group chunk_ids by source
    let mut file_chunks: HashMap<String, Vec<String>> = HashMap::new();
    for chunk in raw_chunks {
        file_chunks
            .entry(chunk.source.clone())
            .or_default()
            .push(chunk.id.clone());
    }
    for (abs_path, chunk_ids) in &file_chunks {
        let path = Path::new(abs_path);
        let rel = path
            .strip_prefix(source_dir)
            .map(|r| r.to_string_lossy().to_string())
            .unwrap_or_else(|_| abs_path.clone());
        // chunk.source is a relative path, need source_dir prefix to build absolute path for fingerprint
        let (mtime, size) = file_fingerprint(&source_dir.join(&rel));
        manifest.files.insert(
            rel,
            crate::manifest::FileEntry {
                mtime,
                size,
                chunk_ids: chunk_ids.clone(),
            },
        );
    }
    // Set next_chunk_id to current max numeric chunk id + 1 (for subsequent append/update allocation)
    let max_num: u64 = raw_chunks
        .iter()
        .filter_map(|c| c.id.parse::<u64>().ok())
        .max()
        .map(|n| n + 1)
        .unwrap_or(0);
    manifest.next_chunk_id = max_num;

    let kb_dir = Path::new(index_dir);
    if let Err(e) = manifest.save(kb_dir) {
        eprintln!("  ⚠ Failed to write manifest.json: {}", e);
    }
}

// ---- Append mode ----

fn execute_append(args: &BuildIndexArgs, index_dir: &str) {
    let input_dir = match &args.input_dir {
        Some(d) => d.clone(),
        None => {
            CliError::new(
                ErrorCode::InvalidChunks,
                "append mode requires --input-dir argument".to_string(),
            )
            .exit();
        }
    };

    let model_name = crate::embedding::model_name();
    let start = Instant::now();
    let progress = IndicatifProgress::new();

    // 1. Load existing index (fall back to replace mode if not found)
    let old_index = crate::index::AragIndex::load(index_dir).ok();
    let old_bin = load_embeddings_raw(index_dir);

    // 2. Scan new input directory
    let sr = scan_input_dir(args, &progress);
    let scan_ms = sr.scan_ms;

    // 3. Load or create manifest, allocate u_N IDs
    let kb_dir = Path::new(index_dir);
    let mut manifest = if Manifest::exists(kb_dir) {
        Manifest::load(kb_dir)
            .unwrap_or_else(|_| Manifest::new(model_name.clone(), 0, Some(input_dir.clone())))
    } else {
        Manifest::new(model_name.clone(), 0, Some(input_dir.clone()))
    };

    // 4. Allocate u_N IDs for new chunks
    let new_chunks: Vec<(String, String, serde_json::Value)> = sr
        .raw_chunks
        .iter()
        .map(|c| {
            let new_id = manifest.alloc_chunk_id();
            let val = serde_json::json!({
                "id": new_id,
                "text": c.text,
                "source": c.source,
            });
            (new_id, c.text.clone(), val)
        })
        .collect();

    // 5. Split sentences + Embedding (new chunks only)
    let sent_start = Instant::now();
    let (new_sentences, new_s_to_chunk) = chunks_to_sentences(&new_chunks, &progress.multi);
    let sentence_ms = sent_start.elapsed().as_millis();

    let emb_start = Instant::now();
    let (new_embeddings, embedding_dim) = embed_sentences(
        &new_sentences,
        args.batch_size,
        &model_name,
        &progress.multi,
    );
    let embedding_ms = emb_start.elapsed().as_millis();

    // 6. Merge old index + new content
    let save_start = Instant::now();
    let (merged_index, merged_embeddings) = merge_append(
        old_index,
        old_bin,
        new_chunks.clone(),
        new_sentences,
        new_s_to_chunk,
        new_embeddings,
        embedding_dim,
        &model_name,
    );

    let total_chunks = merged_index.chunks.len();
    let total_sentences = merged_index.sentences.len();

    let (json_path, total_size_mb) = save_index_files(
        index_dir,
        &merged_index,
        &merged_embeddings,
        &progress.multi,
    );

    // 7. Update manifest
    let source_dir_abs =
        std::fs::canonicalize(&input_dir).unwrap_or_else(|_| PathBuf::from(&input_dir));
    update_manifest_append(
        &mut manifest,
        &sr.raw_chunks,
        &new_chunks,
        &source_dir_abs,
        embedding_dim,
        &model_name,
    );
    manifest.source_dir = Some(source_dir_abs.display().to_string());
    let _ = manifest.save(kb_dir);

    let save_ms = save_start.elapsed().as_millis();
    let elapsed_ms = start.elapsed().as_millis();
    let new_count = new_chunks.len();

    print_summary(
        total_chunks,
        total_sentences,
        embedding_dim,
        &model_name,
        total_size_mb,
        &json_path,
        Some(sr.stat_native),
        Some(sr.stat_converted),
        Some(sr.stat_failed),
        Some(sr.stat_skipped),
        elapsed_ms,
        &[format!("Appended chunks: {}", new_count)],
    );

    output_json(
        &BuildIndexOutput {
            tool: "build_index",
            status: "success",
            mode: "append".to_string(),
            stats: BuildStats {
                total_chunks,
                total_sentences,
                embedding_dim,
                model_name,
                index_path: json_path.display().to_string(),
                index_size_mb: total_size_mb,
                native_files: Some(sr.stat_native),
                converted_files: Some(sr.stat_converted),
                failed_files: Some(sr.stat_failed),
                skipped_files: Some(sr.stat_skipped),
                kept_chunks: Some(total_chunks - new_count),
                new_chunks: Some(new_count),
                removed_chunks: None,
            },
            meta: BuildMeta {
                elapsed_ms,
                phase_times: PhaseTimes {
                    scan_ms,
                    convert_ms: scan_ms,
                    chunk_ms: scan_ms,
                    sentence_split_ms: sentence_ms,
                    embedding_ms,
                    save_ms,
                },
            },
        },
        args.output.as_deref(),
    );
}

/// Merge old index + new content (append mode)
fn merge_append(
    old_index: Option<crate::index::AragIndex>,
    old_bin: Vec<f32>,
    new_chunks: Vec<(String, String, serde_json::Value)>,
    new_sentences: Vec<String>,
    new_s_to_chunk: Vec<String>,
    new_embeddings: Vec<f32>,
    embedding_dim: usize,
    model_name: &str,
) -> (crate::index::AragIndex, Vec<f32>) {
    if let Some(old) = old_index {
        let mut chunks_map = old.chunks.clone();
        for (id, _text, val) in &new_chunks {
            chunks_map.insert(id.clone(), val.clone());
        }
        let mut sentences = old.sentences.clone();
        sentences.extend(new_sentences);
        let mut s_to_chunk = old.sentence_to_chunk.clone();
        s_to_chunk.extend(new_s_to_chunk);
        let mut embeddings = old_bin;
        embeddings.extend(new_embeddings);
        let index = crate::index::AragIndex {
            format_version: 1,
            model_name: model_name.to_string(),
            embedding_dim,
            sentences,
            sentence_to_chunk: s_to_chunk,
            chunks: chunks_map,
        };
        (index, embeddings)
    } else {
        // No old index, use new content directly
        let chunks_map: HashMap<String, serde_json::Value> = new_chunks
            .iter()
            .map(|(id, _, val)| (id.clone(), val.clone()))
            .collect();
        let index = crate::index::AragIndex {
            format_version: 1,
            model_name: model_name.to_string(),
            embedding_dim,
            sentences: new_sentences,
            sentence_to_chunk: new_s_to_chunk,
            chunks: chunks_map,
        };
        (index, new_embeddings)
    }
}

/// Update manifest for append mode
fn update_manifest_append(
    manifest: &mut Manifest,
    raw_chunks: &[Chunk],
    new_chunks: &[(String, String, serde_json::Value)],
    source_dir: &Path,
    embedding_dim: usize,
    model_name: &str,
) {
    manifest.embedding_dim = embedding_dim;
    manifest.model_name = model_name.to_string();
    // Build old_source → new_id mapping (raw_chunks index → new_chunk id)
    for (raw, (new_id, _, _)) in raw_chunks.iter().zip(new_chunks.iter()) {
        let path = Path::new(&raw.source);
        let rel = path
            .strip_prefix(source_dir)
            .map(|r| r.to_string_lossy().to_string())
            .unwrap_or_else(|_| raw.source.clone());
        // chunk.source is a relative path, need source_dir prefix to build absolute path for fingerprint
        let abs = source_dir.join(&rel);
        let (mtime, size) = file_fingerprint(&abs);
        manifest
            .files
            .entry(rel)
            .or_insert_with(|| crate::manifest::FileEntry {
                mtime,
                size,
                chunk_ids: vec![],
            })
            .chunk_ids
            .push(new_id.clone());
    }
}

// ---- Update mode ----

fn execute_update(args: &BuildIndexArgs, index_dir: &str) {
    let kb_dir = Path::new(index_dir);

    // 1. Check manifest exists
    if !Manifest::exists(kb_dir) {
        CliError::new(
            ErrorCode::ChunksFileNotFound,
            "update mode requires building the index once with replace mode first (manifest.json does not exist)".to_string(),
        )
        .with_hint("Please run first: arag-cli build-index --mode replace --input-dir <directory>")
        .exit();
    }

    let mut manifest = match Manifest::load(kb_dir) {
        Ok(m) => m,
        Err(e) => CliError::new(
            ErrorCode::ToolExecutionError,
            format!("Failed to load manifest: {e}"),
        )
        .exit(),
    };

    // 2. Determine source_dir
    let input_dir = args
        .input_dir
        .clone()
        .or_else(|| manifest.source_dir.clone());
    let input_dir = match input_dir {
        Some(d) => d,
        None => CliError::new(
            ErrorCode::InvalidChunks,
            "update mode requires --input-dir argument (no source_dir record in manifest)".to_string(),
        )
        .exit(),
    };
    let source_dir_abs =
        std::fs::canonicalize(&input_dir).unwrap_or_else(|_| PathBuf::from(&input_dir));

    let model_name = crate::embedding::model_name();
    let start = Instant::now();
    let progress = IndicatifProgress::new();

    // 3. Load old index (with embeddings)
    let old_loaded = match load_index_and_embeddings(index_dir) {
        Ok(li) => li,
        Err(e) => CliError::new(
            ErrorCode::ToolExecutionError,
            format!("Failed to load existing index: {e}"),
        )
        .exit(),
    };

    // 4. Scan all files
    let sr = scan_input_dir(args, &progress);
    let scan_ms = sr.scan_ms;

    // 5. Identify new/changed files (c.source is relative path)
    let changed_sources: HashSet<String> = sr
        .raw_chunks
        .iter()
        .filter(|c| {
            // c.source is a relative path (e.g. "rust.md"), need absolute path for correct fingerprint reading
            let rel = &c.source;
            let abs = source_dir_abs.join(rel);
            let (mtime, size) = file_fingerprint(&abs);
            match manifest.files.get(rel.as_str()) {
                Some(entry) => entry.mtime != mtime || entry.size != size,
                None => true, // New file
            }
        })
        .map(|c| c.source.clone())
        .collect::<HashSet<_>>();

    // 6. Identify chunk_ids for deleted files
    let current_sources: HashSet<String> = sr
        .raw_chunks
        .iter()
        .map(|c| {
            let path = Path::new(&c.source);
            path.strip_prefix(&source_dir_abs)
                .map(|r| r.to_string_lossy().to_string())
                .unwrap_or_else(|_| c.source.clone())
        })
        .collect();
    let _removed_chunk_ids: HashSet<String> = manifest
        .files
        .iter()
        .filter(|(rel, _)| !current_sources.contains(*rel))
        .flat_map(|(_, entry)| entry.chunk_ids.iter().cloned())
        .collect();

    // 7. Build keep set (chunk_ids belonging to unchanged files)
    let unchanged_chunk_ids: HashSet<String> = manifest
        .files
        .iter()
        .filter(|(rel, _)| {
            let abs = source_dir_abs.join(rel);
            let path = &abs;
            let (mtime, size) = file_fingerprint(path);
            manifest
                .files
                .get(*rel)
                .map_or(false, |e| e.mtime == mtime && e.size == size)
        })
        .flat_map(|(_, entry)| entry.chunk_ids.iter().cloned())
        .collect();

    // 8. Extract kept sentences/embeddings from old index
    let (kept_sentences, kept_s_to_chunk, kept_embeddings) =
        filter_kept_sentences(&old_loaded, &unchanged_chunk_ids, old_loaded.embedding_dim);

    // 9. Allocate u_N IDs for new/changed chunks and embed
    let new_raw_chunks: Vec<&Chunk> = sr
        .raw_chunks
        .iter()
        .filter(|c| changed_sources.contains(&c.source))
        .collect();

    let new_chunks: Vec<(String, String, serde_json::Value)> = new_raw_chunks
        .iter()
        .map(|c| {
            let new_id = manifest.alloc_chunk_id();
            let val = serde_json::json!({
                "id": new_id,
                "text": c.text,
                "source": c.source,
            });
            (new_id, c.text.clone(), val)
        })
        .collect();

    let sent_start = Instant::now();
    let (new_sentences, new_s_to_chunk) = chunks_to_sentences(&new_chunks, &progress.multi);
    let sentence_ms = sent_start.elapsed().as_millis();

    let emb_start = Instant::now();
    let (new_embeddings, embedding_dim) = if !new_sentences.is_empty() {
        embed_sentences(
            &new_sentences,
            args.batch_size,
            &model_name,
            &progress.multi,
        )
    } else {
        eprintln!("  No new/changed files, skipping Embedding");
        (vec![], old_loaded.embedding_dim)
    };
    let embedding_ms = emb_start.elapsed().as_millis();

    // 10. Build old chunk map (keep only unchanged)
    let kept_chunks_map: HashMap<String, serde_json::Value> = old_loaded
        .chunks
        .iter()
        .filter(|(id, _)| unchanged_chunk_ids.contains(*id))
        .map(|(id, val)| (id.clone(), val.clone()))
        .collect();

    // 11. Merge
    let save_start = Instant::now();
    let mut all_chunks: HashMap<String, serde_json::Value> = kept_chunks_map;
    for (id, _, val) in &new_chunks {
        all_chunks.insert(id.clone(), val.clone());
    }
    let mut all_sentences = kept_sentences;
    all_sentences.extend(new_sentences);
    let mut all_s_to_chunk = kept_s_to_chunk;
    all_s_to_chunk.extend(new_s_to_chunk);
    let mut all_embeddings = kept_embeddings;
    all_embeddings.extend(new_embeddings);

    let total_chunks = all_chunks.len();
    let total_sentences = all_sentences.len();
    // Chunks no longer retained from old index = old total - unchanged count
    let removed_count = old_loaded
        .chunks
        .len()
        .saturating_sub(unchanged_chunk_ids.len());

    let merged_index = crate::index::AragIndex {
        format_version: 1,
        model_name: model_name.clone(),
        embedding_dim,
        sentences: all_sentences,
        sentence_to_chunk: all_s_to_chunk,
        chunks: all_chunks,
    };

    let (json_path, total_size_mb) =
        save_index_files(index_dir, &merged_index, &all_embeddings, &progress.multi);

    // 12. Update manifest
    update_manifest_update(
        &mut manifest,
        &sr.raw_chunks,
        &new_chunks,
        &source_dir_abs,
        embedding_dim,
        &model_name,
    );
    // Remove manifest entries for deleted files
    manifest.files.retain(|rel, _| {
        let abs = source_dir_abs.join(rel);
        abs.exists()
    });
    manifest.source_dir = Some(source_dir_abs.display().to_string());
    let _ = manifest.save(kb_dir);

    let save_ms = save_start.elapsed().as_millis();
    let elapsed_ms = start.elapsed().as_millis();

    print_summary(
        total_chunks,
        total_sentences,
        embedding_dim,
        &model_name,
        total_size_mb,
        &json_path,
        Some(sr.stat_native),
        Some(sr.stat_converted),
        Some(sr.stat_failed),
        Some(sr.stat_skipped),
        elapsed_ms,
        &[
            format!("New/changed: {} chunks", new_chunks.len()),
            format!("Retained:   {} chunks", unchanged_chunk_ids.len()),
        ],
    );

    output_json(
        &BuildIndexOutput {
            tool: "build_index",
            status: "success",
            mode: "update".to_string(),
            stats: BuildStats {
                total_chunks,
                total_sentences,
                embedding_dim,
                model_name,
                index_path: json_path.display().to_string(),
                index_size_mb: total_size_mb,
                native_files: Some(sr.stat_native),
                converted_files: Some(sr.stat_converted),
                failed_files: Some(sr.stat_failed),
                skipped_files: Some(sr.stat_skipped),
                kept_chunks: Some(unchanged_chunk_ids.len()),
                new_chunks: Some(new_chunks.len()),
                removed_chunks: Some(removed_count),
            },
            meta: BuildMeta {
                elapsed_ms,
                phase_times: PhaseTimes {
                    scan_ms,
                    convert_ms: scan_ms,
                    chunk_ms: scan_ms,
                    sentence_split_ms: sentence_ms,
                    embedding_ms,
                    save_ms,
                },
            },
        },
        args.output.as_deref(),
    );
}

/// Extract sentences + embeddings corresponding to unchanged chunk_ids from old LoadedIndex
fn filter_kept_sentences(
    old: &OldLoaded,
    keep_ids: &HashSet<String>,
    dim: usize,
) -> (Vec<String>, Vec<String>, Vec<f32>) {
    let mut sentences = Vec::new();
    let mut s_to_chunk = Vec::new();
    let mut embeddings = Vec::new();

    for (i, chunk_id) in old.sentence_to_chunk.iter().enumerate() {
        if keep_ids.contains(chunk_id) {
            sentences.push(old.sentences[i].clone());
            s_to_chunk.push(chunk_id.clone());
            if !old.embeddings.is_empty() && dim > 0 {
                let start = i * dim;
                let end = start + dim;
                if end <= old.embeddings.len() {
                    embeddings.extend_from_slice(&old.embeddings[start..end]);
                }
            }
        }
    }
    (sentences, s_to_chunk, embeddings)
}

/// Update manifest for update mode
fn update_manifest_update(
    manifest: &mut Manifest,
    raw_chunks: &[Chunk],
    new_chunks: &[(String, String, serde_json::Value)],
    source_dir: &Path,
    embedding_dim: usize,
    model_name: &str,
) {
    manifest.embedding_dim = embedding_dim;
    manifest.model_name = model_name.to_string();
    // Delete old entries for changed/new files, then write new entries
    let mut file_to_new_ids: HashMap<String, Vec<String>> = HashMap::new();
    for (raw, (new_id, _, _)) in raw_chunks.iter().zip(new_chunks.iter()) {
        let path = Path::new(&raw.source);
        let rel = path
            .strip_prefix(source_dir)
            .map(|r| r.to_string_lossy().to_string())
            .unwrap_or_else(|_| raw.source.clone());
        file_to_new_ids.entry(rel).or_default().push(new_id.clone());
    }
    for (rel, ids) in file_to_new_ids {
        let path = source_dir.join(&rel);
        let (mtime, size) = file_fingerprint(&path);
        manifest.files.insert(
            rel,
            crate::manifest::FileEntry {
                mtime,
                size,
                chunk_ids: ids,
            },
        );
    }
}

// ---- Old index loading (no model_name validation) ----

struct OldLoaded {
    sentences: Vec<String>,
    sentence_to_chunk: Vec<String>,
    chunks: HashMap<String, serde_json::Value>,
    embeddings: Vec<f32>,
    embedding_dim: usize,
}

fn load_index_and_embeddings(index_dir: &str) -> Result<OldLoaded, String> {
    let meta =
        crate::index::AragIndex::load(index_dir).map_err(|e| format!("Failed to load index metadata: {e}"))?;
    let embedding_dim = meta.embedding_dim;
    let bin_path = Path::new(index_dir).join("arag_embeddings.bin");
    let embeddings = if bin_path.exists() {
        let bytes = std::fs::read(&bin_path).map_err(|e| format!("Failed to read embeddings: {e}"))?;
        let n = bytes.len() / 4;
        let mut emb = vec![0.0f32; n];
        for i in 0..n {
            emb[i] = f32::from_le_bytes([
                bytes[i * 4],
                bytes[i * 4 + 1],
                bytes[i * 4 + 2],
                bytes[i * 4 + 3],
            ]);
        }
        emb
    } else {
        vec![]
    };
    Ok(OldLoaded {
        sentences: meta.sentences,
        sentence_to_chunk: meta.sentence_to_chunk,
        chunks: meta.chunks,
        embeddings,
        embedding_dim,
    })
}

/// Read old embeddings bin (no validation)
fn load_embeddings_raw(index_dir: &str) -> Vec<f32> {
    let bin_path = Path::new(index_dir).join("arag_embeddings.bin");
    if !bin_path.exists() {
        return vec![];
    }
    std::fs::read(&bin_path)
        .map(|bytes| {
            let n = bytes.len() / 4;
            let mut emb = vec![0.0f32; n];
            for i in 0..n {
                emb[i] = f32::from_le_bytes([
                    bytes[i * 4],
                    bytes[i * 4 + 1],
                    bytes[i * 4 + 2],
                    bytes[i * 4 + 3],
                ]);
            }
            emb
        })
        .unwrap_or_default()
}

// ---- Public entry point ----

pub fn execute(args: &BuildIndexArgs, index_dir: &str) {
    if args.input_dir.is_none() && args.chunks.is_none() {
        CliError::new(
            ErrorCode::InvalidChunks,
            "Must provide --input-dir or --chunks argument".to_string(),
        )
        .with_hint(
            "Use --input-dir <directory> to build from source files, or --chunks <file> to build from existing chunks.json",
        )
        .exit();
    }
    if args.mode != "replace" && args.chunks.is_some() {
        CliError::new(
            ErrorCode::InvalidChunks,
            "append/update mode does not support --chunks; please use --input-dir".to_string(),
        )
        .exit();
    }

    match args.mode.as_str() {
        "replace" => execute_replace(args, index_dir),
        "append" => execute_append(args, index_dir),
        "update" => execute_update(args, index_dir),
        _ => unreachable!(),
    }

    // Write auto-update config after build completes
    if args.auto_update || args.no_auto_update {
        write_auto_update_meta(args, index_dir);
    }
}

/// Persist auto-update config to manifest.json after successful build
fn write_auto_update_meta(args: &BuildIndexArgs, index_dir: &str) {
    let kb_dir = Path::new(index_dir);
    if !crate::manifest::Manifest::exists(kb_dir) {
        eprintln!("  ⚠ manifest.json does not exist, unable to write auto-update config");
        return;
    }
    let mut manifest = match crate::manifest::Manifest::load(kb_dir) {
        Ok(m) => m,
        Err(e) => {
            eprintln!("  ⚠ Failed to load manifest: {}", e);
            return;
        }
    };

    if args.no_auto_update {
        manifest.auto_update = None;
        eprintln!("  ✓ Auto-update config cleared");
    } else {
        let interval = args.auto_update_interval.max(5);
        // Prefer command-line input_dir, fall back to manifest.source_dir
        let raw_dir = args
            .input_dir
            .clone()
            .or_else(|| manifest.source_dir.clone())
            .unwrap_or_default();
        let input_dir_abs = std::fs::canonicalize(&raw_dir)
            .unwrap_or_else(|_| PathBuf::from(&raw_dir))
            .display()
            .to_string();

        // Keep old last_run_ts; set to current time on first setup (to avoid immediate duplicate build on daemon start)
        let now_ts = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap_or_default()
            .as_secs();
        let last_run_ts = manifest
            .auto_update
            .as_ref()
            .map(|a| a.last_run_ts)
            .unwrap_or(now_ts); // First time: mark as "just ran"
        let last_status = manifest
            .auto_update
            .as_ref()
            .map(|a| a.last_status.clone())
            .unwrap_or_else(|| "never".to_string());

        manifest.auto_update = Some(crate::manifest::AutoUpdateMeta {
            enabled: true,
            interval_min: interval,
            input_dir: input_dir_abs.clone(),
            last_run_ts,
            last_status,
        });
        eprintln!(
            "  ✓ Auto-update enabled: interval {} min, source directory {}",
            interval, input_dir_abs
        );
        eprintln!("  ℹ Run `arag-cli daemon` to start the background update service");
    }

    if let Err(e) = manifest.save(kb_dir) {
        eprintln!("  ⚠ Failed to write manifest: {}", e);
    }
}
