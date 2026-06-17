use clap::Args;
use serde::Serialize;

use crate::history::{
    self, adoption_rate, export_md, followup_chains, query_history, total_count, HistoryQueryOpts,
};
use crate::output::output_json;

#[derive(Debug, Args)]
pub struct HistoryArgs {
    /// Show recent N entries (default 20)
    #[arg(long, default_value_t = 20)]
    pub last: usize,

    /// Keyword filter (match query field)
    #[arg(long)]
    pub grep: Option<String>,

    /// Start time filter (YYYY-MM-DD)
    #[arg(long)]
    pub since: Option<String>,

    /// End time filter (YYYY-MM-DD)
    #[arg(long)]
    pub until: Option<String>,

    /// Show only empty results (discover KB blind spots)
    #[arg(long)]
    pub empty_only: bool,

    /// Export format (json/md)
    #[arg(long, default_value = "json", value_parser = ["json", "md"])]
    pub format: String,

    /// Display search → read adoption chain
    #[arg(long)]
    pub followup_chains: bool,

    /// Statistics: adoption rate
    #[arg(long)]
    pub adoption_rate: bool,
}

#[derive(Serialize)]
struct HistoryOutput {
    tool: &'static str,
    kb: String,
    total: usize,
    results: Vec<serde_json::Value>,
}

pub fn execute(args: &HistoryArgs, index_dir: &str) {
    let path = history::history_path(index_dir);
    let kb_name = kb_name_from_dir(index_dir);

    // Adoption rate mode
    if args.adoption_rate {
        let (with_followup, total_searches, rate) = adoption_rate(&path);
        output_json(
            &serde_json::json!({
                "tool": "history_adoption_rate",
                "kb": kb_name,
                "searches_with_followup": with_followup,
                "total_searches": total_searches,
                "adoption_rate": rate,
            }),
            None,
        );
        return;
    }

    // Adoption chain mode
    if args.followup_chains {
        let chains = followup_chains(&path);
        let chain_json: Vec<serde_json::Value> = chains
            .into_iter()
            .map(|(search, read)| {
                serde_json::json!({
                    "search": search,
                    "read": read,
                })
            })
            .collect();
        output_json(
            &serde_json::json!({
                "tool": "history_followup_chains",
                "kb": kb_name,
                "count": chain_json.len(),
                "chains": chain_json,
            }),
            None,
        );
        return;
    }

    let opts = HistoryQueryOpts {
        last_n: Some(args.last),
        grep: args.grep.clone(),
        since: args.since.clone(),
        until: args.until.clone(),
        empty_only: args.empty_only,
        ..Default::default()
    };

    let total = total_count(&path);
    let entries = query_history(&path, &opts);

    // Markdown export mode
    if args.format == "md" {
        let md = export_md(&entries);
        println!("{}", md);
        return;
    }

    let results: Vec<serde_json::Value> = entries
        .iter()
        .map(|e| serde_json::to_value(e).unwrap_or(serde_json::json!({})))
        .collect();

    let output = HistoryOutput {
        tool: "history",
        kb: kb_name,
        total,
        results,
    };
    output_json(&output, None);
}

fn kb_name_from_dir(index_dir: &str) -> String {
    std::path::Path::new(index_dir)
        .file_name()
        .unwrap_or_default()
        .to_string_lossy()
        .to_string()
}
