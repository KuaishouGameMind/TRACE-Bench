/// note subcommand: add/view/list/remove/export manual annotations for chunks (Phase 2a)
use clap::{Args, Subcommand};

use crate::notes;
use crate::output::output_json;

#[derive(Debug, Args)]
pub struct NoteArgs {
    #[command(subcommand)]
    pub subcommand: NoteSubcommand,
}

#[derive(Debug, Subcommand)]
pub enum NoteSubcommand {
    /// Add or update chunk annotation
    #[command(name = "add")]
    Add(NoteAddArgs),
    /// View chunk annotation
    #[command(name = "show")]
    Show(NoteShowArgs),
    /// List all chunks with annotations
    #[command(name = "list")]
    List,
    /// Remove chunk annotation
    #[command(name = "remove")]
    Remove(NoteRemoveArgs),
    /// Export all annotations as JSON
    #[command(name = "export")]
    Export,
}

#[derive(Debug, Args)]
pub struct NoteAddArgs {
    /// Chunk ID
    pub chunk_id: String,
    /// Annotation text (mutually exclusive with --file)
    #[arg(long)]
    pub text: Option<String>,
    /// Read annotation from file (mutually exclusive with --text)
    #[arg(long)]
    pub file: Option<String>,
}

#[derive(Debug, Args)]
pub struct NoteShowArgs {
    /// Chunk ID
    pub chunk_id: String,
}

#[derive(Debug, Args)]
pub struct NoteRemoveArgs {
    /// Chunk ID
    pub chunk_id: String,
}

pub fn execute(args: &NoteArgs, index_dir: &str) {
    match &args.subcommand {
        NoteSubcommand::Add(a) => execute_add(a, index_dir),
        NoteSubcommand::Show(a) => execute_show(a, index_dir),
        NoteSubcommand::List => execute_list(index_dir),
        NoteSubcommand::Remove(a) => execute_remove(a, index_dir),
        NoteSubcommand::Export => execute_export(index_dir),
    }
}

fn execute_add(args: &NoteAddArgs, index_dir: &str) {
    let content = if let Some(text) = &args.text {
        let header = notes::default_note_content(&args.chunk_id);
        format!("{header}{text}\n")
    } else if let Some(file) = &args.file {
        match std::fs::read_to_string(file) {
            Ok(c) => c,
            Err(e) => {
                output_json(
                    &serde_json::json!({"error": format!("Cannot read file: {e}")}),
                    None,
                );
                return;
            }
        }
    } else {
        // Write empty template when no args
        notes::default_note_content(&args.chunk_id)
    };

    match notes::write_note(index_dir, &args.chunk_id, &content) {
        Ok(_) => output_json(
            &serde_json::json!({
                "tool": "note_add",
                "chunk_id": args.chunk_id,
                "status": "ok",
                "path": notes::note_path(index_dir, &args.chunk_id).to_string_lossy(),
            }),
            None,
        ),
        Err(e) => output_json(
            &serde_json::json!({"error": format!("Write failed: {e}")}),
            None,
        ),
    }
}

fn execute_show(args: &NoteShowArgs, index_dir: &str) {
    match notes::read_note(index_dir, &args.chunk_id) {
        Some(content) => output_json(
            &serde_json::json!({
                "tool": "note_show",
                "chunk_id": args.chunk_id,
                "content": content,
            }),
            None,
        ),
        None => output_json(
            &serde_json::json!({
                "tool": "note_show",
                "chunk_id": args.chunk_id,
                "content": null,
                "message": "No annotation found"
            }),
            None,
        ),
    }
}

fn execute_list(index_dir: &str) {
    let ids = notes::list_notes(index_dir);
    output_json(
        &serde_json::json!({
            "tool": "note_list",
            "count": ids.len(),
            "chunk_ids": ids,
        }),
        None,
    );
}

fn execute_remove(args: &NoteRemoveArgs, index_dir: &str) {
    let removed = notes::delete_note(index_dir, &args.chunk_id);
    output_json(
        &serde_json::json!({
            "tool": "note_remove",
            "chunk_id": args.chunk_id,
            "removed": removed,
        }),
        None,
    );
}

fn execute_export(index_dir: &str) {
    let ids = notes::list_notes(index_dir);
    let note_list: Vec<serde_json::Value> = ids
        .iter()
        .map(|id| {
            // Note: id is safe_chunk_id, read directly from file
            let content = notes::read_note(index_dir, id).unwrap_or_default();
            serde_json::json!({"chunk_id": id, "content": content})
        })
        .collect();
    output_json(
        &serde_json::json!({
            "tool": "note_export",
            "count": note_list.len(),
            "notes": note_list,
        }),
        None,
    );
}
