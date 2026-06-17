/// Unit test main entry: includes all modules under tests/unit/ into a single test binary.
#[path = "unit/cache.rs"]
mod cache;

#[path = "unit/index.rs"]
mod index;

#[path = "unit/notes.rs"]
mod notes;

#[path = "unit/manifest.rs"]
mod manifest;

#[path = "unit/adaptive.rs"]
mod adaptive;

#[path = "unit/neighbors.rs"]
mod neighbors;

#[path = "unit/tokenizer.rs"]
mod tokenizer;

#[path = "unit/chunker.rs"]
mod chunker;

#[path = "unit/bm25.rs"]
mod bm25;

#[path = "unit/history.rs"]
mod history;
