use clap::Args;
use serde_json::json;

use crate::error::{CliError, ErrorCode};
use crate::output::output_json;

#[derive(Debug, Args)]
pub struct SchemaArgs {
    /// Output schema for the specified tool
    #[arg(short, long, value_parser = [
        "keyword_search", "semantic_search", "read_chunk",
        "search", "note", "pin", "lint"
    ])]
    pub tool: Option<String>,

    /// Output file path
    #[arg(short, long)]
    pub output: Option<String>,
}

pub fn execute(args: &SchemaArgs) {
    let tools = build_schemas();

    let output = match &args.tool {
        Some(name) => {
            let found = tools.iter().find(|t| {
                t.get("function")
                    .and_then(|f| f.get("name"))
                    .and_then(|n| n.as_str())
                    == Some(name)
            });
            match found {
                Some(tool) => json!({ "tools": [tool] }),
                None => {
                    CliError::new(ErrorCode::ToolNotFound, format!("Tool not found: {name}"))
                        .with_hint("Available tools: keyword_search, semantic_search, read_chunk, search, note, pin, lint")
                        .exit();
                }
            }
        }
        None => json!({ "tools": tools }),
    };

    output_json(&output, args.output.as_deref());
}

fn build_schemas() -> Vec<serde_json::Value> {
    vec![
        json!({
            "type": "function",
            "function": {
                "name": "keyword_search",
                "description": "Search for document chunks using keyword-based exact text matching (case-insensitive). Returns chunk IDs and evidence snippets with context.\n\nIMPORTANT: Use SHORT, SPECIFIC terms (1-3 words). Each keyword is matched independently.\n\nRETURNS: Evidence snippets (up to 4 sentences per chunk with surrounding context, ≤150 tokens each). If the snippet already contains the answer, you can answer directly WITHOUT calling read_chunk.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "keywords": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "List of keywords to search. Each keyword MUST be a SEPARATE array element (1-3 words). Do NOT wrap multiple keywords in quotes as one string. Good: ['warrior', 'sequence4']. Bad: ['\"warrior sequence4\"']."
                        },
                        "top_k": {
                            "type": "integer",
                            "description": "Number of top-ranked chunks to return (default: 5, max: 20)",
                            "default": 5
                        }
                    },
                    "required": ["keywords"]
                }
            }
        }),
        json!({
            "type": "function",
            "function": {
                "name": "semantic_search",
                "description": "Semantic search using embedding similarity. Matches your query against sentences in each chunk via vector similarity.\n\nWHEN TO USE:\n- When keyword search fails to find relevant information\n- When exact wording in documents is unknown\n- For conceptual/meaning-based matching\n\nRETURNS: Abbreviated snippets with matched sentences. Use read_chunk to get full text for answering.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "Natural language query describing what information you're looking for"
                        },
                        "top_k": {
                            "type": "integer",
                            "description": "Number of most relevant results to return (default: 5, max: 20)",
                            "default": 5
                        }
                    },
                    "required": ["query"]
                }
            }
        }),
        json!({
            "type": "function",
            "function": {
                "name": "read_chunk",
                "description": "Read the content of document chunks by their IDs.\n\nSupports two modes:\n- \"excerpt\" (default): Returns a focused evidence excerpt (up to 400 tokens).\n- \"full\": Returns the complete chunk text.\n\nIMPORTANT: Search results only show abbreviated snippets — they are NOT sufficient for answering questions. Use read_chunk to get the actual content.\n\nSTRATEGY:\n- Use excerpt mode with query_terms to quickly locate relevant evidence\n- Switch to full mode only when excerpt is insufficient\n- If information seems incomplete, read adjacent chunks (± 1)",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "chunk_ids": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "List of chunk IDs to retrieve (e.g., ['0', '24', '172'])"
                        },
                        "mode": {
                            "type": "string",
                            "description": "Reading mode: 'excerpt' (default, ≤400 tokens) or 'full' (complete text)",
                            "enum": ["excerpt", "full"]
                        },
                        "query_terms": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Keywords/terms to locate relevant sentences in excerpt mode (e.g., ['Einstein', 'relativity'])"
                        }
                    },
                    "required": ["chunk_ids"]
                }
            }
        }),
        json!({
            "type": "function",
            "function": {
                "name": "search",
                "description": "Hybrid search combining BM25 keyword search and semantic vector search via RRF (Reciprocal Rank Fusion). Applies personalized ranking based on user profile (hot chunks boost, stale chunks penalty).\n\nWHEN TO USE:\n- Best single search entry point — combines keyword precision with semantic understanding\n- When you want both exact matches and conceptual matches in one query\n- Results are ranked by personalized score (hot/popular chunks rank higher)\n\nRETURNS: chunk IDs with base_score, personalized_score, and matched keywords. Use read_chunk to get full content.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "Natural language query for both keyword and semantic search"
                        },
                        "top_k": {
                            "type": "integer",
                            "description": "Number of top results to return (default: 10, max: 20)",
                            "default": 10
                        },
                        "no_personalize": {
                            "type": "boolean",
                            "description": "Disable personalized ranking, use pure RRF scores",
                            "default": false
                        }
                    },
                    "required": ["query"]
                }
            }
        }),
        json!({
            "type": "function",
            "function": {
                "name": "note",
                "description": "Manage chunk annotations. Add, show, list, remove, or export notes attached to document chunks. Notes are stored as Markdown in ~/.arag/kb/<name>/notes/",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "action": {
                            "type": "string",
                            "description": "Action to perform: add, show, list, remove, export",
                            "enum": ["add", "show", "list", "remove", "export"]
                        },
                        "chunk_id": {
                            "type": "string",
                            "description": "Chunk ID (required for add, show, remove)"
                        },
                        "text": {
                            "type": "string",
                            "description": "Note text content (for add action)"
                        },
                        "file": {
                            "type": "string",
                            "description": "Path to Markdown file for note content (for add action)"
                        }
                    },
                    "required": ["action"]
                }
            }
        }),
        json!({
            "type": "function",
            "function": {
                "name": "pin",
                "description": "Pin a high-quality answer into the knowledge base. Copies a Markdown answer file into the source directory and rebuilds the index in append mode. Use pin-candidates first to identify queries worth pinning.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "The user query that triggered this pin (used for history and file naming)"
                        },
                        "answer_md": {
                            "type": "string",
                            "description": "Path to the Markdown answer file to pin"
                        }
                    },
                    "required": ["query", "answer_md"]
                }
            }
        }),
        json!({
            "type": "function",
            "function": {
                "name": "lint",
                "description": "Knowledge base health check. Runs 7 diagnostic checks: orphan chunks, low-adoption chunks, duplicate chunks, stale files, manifest drift, oversized chunks, and blind spots. Returns JSON with per-check status (passed/issue/skipped) and details for issues.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "chunk_size": {
                            "type": "integer",
                            "description": "Base chunk size in tokens for oversized check (default: 500)",
                            "default": 500
                        },
                        "chunk_size_factor": {
                            "type": "number",
                            "description": "Multiplier for oversized threshold: chunk_size × factor (default: 1.5)",
                            "default": 1.5
                        },
                        "stale_months": {
                            "type": "integer",
                            "description": "Stale file threshold in months (default: 6)",
                            "default": 6
                        },
                        "duplicate_threshold": {
                            "type": "number",
                            "description": "Jaccard similarity threshold for duplicate detection (default: 0.95)",
                            "default": 0.95
                        },
                        "issues_only": {
                            "type": "boolean",
                            "description": "Only output checks with issues (skip passed)",
                            "default": false
                        }
                    }
                }
            }
        }),
    ]
}
