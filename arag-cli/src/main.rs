mod bm25;
mod cache;
mod chunker;
mod commands;
mod config;
mod embedding;
mod embedding_api;
mod error;
mod history;
mod index;
mod kb;
mod manifest;
mod markitdown;
mod neighbors;
mod notes;
mod output;
mod profile;
mod search;
mod session;
mod tokenizer;

use clap::{Parser, Subcommand};

use commands::build_index::BuildIndexArgs;
use commands::cache::CacheArgs;
use commands::config::ConfigArgs;
use commands::daemon::DaemonArgs;
use commands::health::HealthArgs;
use commands::history::HistoryArgs;
use commands::inspect_index::InspectIndexArgs;
use commands::kb::KbArgs;
use commands::keyword_search::KeywordSearchArgs;
use commands::lint::LintArgs;
use commands::note::NoteArgs;
use commands::pin::{PinArgs, PinCandidatesArgs};
use commands::profile::ProfileArgs;
use commands::search::SearchArgs;
use commands::read_chunk::ReadChunkArgs;
use commands::schema::SchemaArgs;
use commands::semantic_search::SemanticSearchArgs;
use commands::update::UpdateArgs;

/// ARAG CLI - Agent RAG search tool
#[derive(Debug, Parser)]
#[command(name = "arag-cli", version, after_help = "")]
struct Cli {
    /// Global index directory path (highest priority, overrides --kb)
    #[arg(short = 'i', long, env = "ARAG_INDEX_DIR", global = true)]
    index_dir: Option<String>,

    /// Specify knowledge base name (~/.arag/kb/<name>/)
    #[arg(long, env = "ARAG_KB", global = true)]
    kb: Option<String>,

    /// Output format
    #[arg(long, default_value = "json", value_parser = ["json", "text"], global = true)]
    format: String,

    /// Session file path
    #[arg(long, env = "ARAG_SESSION", global = true)]
    session: Option<String>,

    #[command(subcommand)]
    command: Option<Commands>,
}

#[derive(Debug, Subcommand)]
enum Commands {
    /// Keyword search
    #[command(name = "keyword-search")]
    KeywordSearch(KeywordSearchArgs),

    /// Semantic search
    #[command(name = "semantic-search")]
    SemanticSearch(SemanticSearchArgs),

    /// Read chunk
    #[command(name = "read-chunk")]
    ReadChunk(ReadChunkArgs),

    /// Build index
    #[command(name = "build-index")]
    BuildIndex(BuildIndexArgs),

    /// Inspect index
    #[command(name = "inspect-index")]
    InspectIndex(InspectIndexArgs),

    /// Health check
    Health(HealthArgs),

    /// Output tool schema
    Schema(SchemaArgs),

    /// Auto-update to latest version
    Update(UpdateArgs),

    /// Manage multiple knowledge bases (list/use/create/remove/info/rename)
    Kb(KbArgs),

    /// Scheduled auto-update daemon
    Daemon(DaemonArgs),

    /// Query cache management (stats/clear/compact)
    Cache(CacheArgs),

    /// Query history
    History(HistoryArgs),

    /// User profile aggregation (hot chunks / blind spots / adoption rate)
    Profile(ProfileArgs),

    /// Chunk annotation management (add/show/list/remove/export)
    Note(NoteArgs),

    /// Pin high-quality answers into the knowledge base
    Pin(PinArgs),

    /// View pin candidates (query_count≥3 and adoption_rate≥0.5)
    #[command(name = "pin-candidates")]
    PinCandidates(PinCandidatesArgs),

    /// Hybrid search (BM25 + semantic RRF fusion + personalized ranking)
    Search(SearchArgs),

    /// Knowledge base health check (7 lint checks)
    Lint(LintArgs),

    /// Manage persistent config (~/.arag/.env)
    Config(ConfigArgs),
}

fn main() {
    // Load persistent config (~/.arag/.env) before project-local .env
    // so ~/.arag/.env takes precedence
    dotenv::from_path(
        dirs::home_dir()
            .unwrap_or_else(|| std::path::PathBuf::from("."))
            .join(".arag")
            .join(".env"),
    )
    .ok();
    // Load .env from current directory (won't override existing vars)
    dotenv::dotenv().ok();

    // Migrate legacy index on first run
    kb::migrate_legacy();

    let cli = Cli::parse();

    // Resolve final index_dir: --index-dir > --kb > active_kb > "default"
    let index_dir = kb::resolve_index_dir(cli.kb.as_deref(), cli.index_dir.as_deref());

    let session_path = cli.session.as_deref();

    match cli.command {
        Some(Commands::KeywordSearch(ref args)) => {
            commands::keyword_search::execute(args, &index_dir, session_path);
        }
        Some(Commands::SemanticSearch(ref args)) => {
            commands::semantic_search::execute(args, &index_dir, session_path);
        }
        Some(Commands::ReadChunk(ref args)) => {
            commands::read_chunk::execute(args, &index_dir, session_path);
        }
        Some(Commands::BuildIndex(ref args)) => {
            commands::build_index::execute(args, &index_dir);
        }
        Some(Commands::InspectIndex(ref args)) => {
            commands::inspect_index::execute(args, &index_dir);
        }
        Some(Commands::Health(ref args)) => {
            commands::health::execute(args, &index_dir, session_path, &cli.format);
        }
        Some(Commands::Schema(ref args)) => {
            commands::schema::execute(args);
        }
        Some(Commands::Update(ref args)) => {
            commands::update::execute(args);
        }
        Some(Commands::Kb(ref args)) => {
            commands::kb::execute(args);
        }
        Some(Commands::Daemon(ref args)) => {
            commands::daemon::execute(args);
        }
        Some(Commands::Cache(ref args)) => {
            commands::cache::execute(args, &index_dir);
        }
        Some(Commands::History(ref args)) => {
            commands::history::execute(args, &index_dir);
        }
        Some(Commands::Profile(ref args)) => {
            commands::profile::execute(args, &index_dir);
        }
        Some(Commands::Note(ref args)) => {
            commands::note::execute(args, &index_dir);
        }
        Some(Commands::Pin(ref args)) => {
            commands::pin::execute_pin(args, &index_dir);
        }
        Some(Commands::PinCandidates(ref args)) => {
            commands::pin::execute_pin_candidates(args, &index_dir);
        }
        Some(Commands::Search(ref args)) => {
            commands::search::execute(args, &index_dir, session_path);
        }
        Some(Commands::Lint(ref args)) => {
            commands::lint::execute(args, &index_dir);
        }
        Some(Commands::Config(ref args)) => {
            commands::config::execute(args);
        }
        None => {
            // Print help when no subcommand
            use clap::CommandFactory;
            Cli::command().print_help().ok();
            println!();
        }
    }
}
