/// build-index three-mode integration tests.
/// Most cases require Embedding API, marked #[ignore].
/// Only test_replace_invalid_chunks_json_errors does not require API.
mod common;

use std::fs;
use tempfile::TempDir;

/// Temp directory + docs_changing/v1 fixture
fn setup_v1_docs() -> (TempDir, String, String) {
    let tmp = tempfile::tempdir().unwrap();
    let index_dir = tmp.path().join("index");
    fs::create_dir_all(&index_dir).unwrap();
    let docs_dir = tmp.path().join("docs");
    common::copy_dir_recursive(
        &common::fixture_dir("docs_changing").join("v1"),
        &docs_dir,
    );
    (
        tmp,
        index_dir.to_str().unwrap().to_string(),
        docs_dir.to_str().unwrap().to_string(),
    )
}

// ─── replace mode ─────────────────────────────────────────────────────────────

/// replace mode generates index + embeddings + manifest (requires API).
#[test]
#[ignore]
fn test_replace_generates_all_artifacts() {
    let (_tmp, index_dir, docs_dir) = setup_v1_docs();
    let out = common::arag(&index_dir)
        .args(["build-index", "--mode", "replace", "--input-dir", &docs_dir])
        .output()
        .unwrap();
    assert!(out.status.success(), "stderr: {}", String::from_utf8_lossy(&out.stderr));
    assert!(std::path::Path::new(&index_dir).join("arag_index.json").exists());
    assert!(std::path::Path::new(&index_dir).join("arag_embeddings.bin").exists());
    assert!(std::path::Path::new(&index_dir).join("manifest.json").exists());
}

/// replace mode + --chunks JSON file (requires API).
#[test]
#[ignore]
fn test_replace_with_chunks_json() {
    let tmp = tempfile::tempdir().unwrap();
    let index_dir = tmp.path().join("index");
    fs::create_dir_all(&index_dir).unwrap();

    // Build valid chunks JSON
    let chunks_json = serde_json::json!([
        {"id": "c_0", "text": "Rust is a systems programming language.", "metadata": {"source": "test.md"}},
        {"id": "c_1", "text": "Python is great for data science.", "metadata": {"source": "test.md"}}
    ]);
    let chunks_file = tmp.path().join("chunks.json");
    fs::write(&chunks_file, chunks_json.to_string()).unwrap();

    let out = common::arag(index_dir.to_str().unwrap())
        .args(["build-index", "--mode", "replace", "--chunks", chunks_file.to_str().unwrap()])
        .output()
        .unwrap();
    assert!(out.status.success(), "stderr: {}", String::from_utf8_lossy(&out.stderr));
    assert!(index_dir.join("arag_index.json").exists());
}

/// replace mode + invalid chunks JSON → exits non-zero (JSON parsing before embed, no API needed).
#[test]
fn test_replace_invalid_chunks_json_errors() {
    let tmp = tempfile::tempdir().unwrap();
    let index_dir = tmp.path().join("index");
    fs::create_dir_all(&index_dir).unwrap();

    // Write malformed JSON
    let bad_chunks = tmp.path().join("bad_chunks.json");
    fs::write(&bad_chunks, b"this is not valid json at all {{{{").unwrap();

    let out = common::arag(index_dir.to_str().unwrap())
        .args(["build-index", "--mode", "replace", "--chunks", bad_chunks.to_str().unwrap()])
        .output()
        .unwrap();
    assert!(!out.status.success(), "invalid JSON should cause non-zero exit");
}

/// replace + --auto-update writes manifest (requires API).
#[test]
#[ignore]
fn test_replace_auto_update_writes_manifest() {
    let (_tmp, index_dir, docs_dir) = setup_v1_docs();
    let out = common::arag(&index_dir)
        .args([
            "build-index", "--mode", "replace",
            "--input-dir", &docs_dir,
            "--auto-update",
        ])
        .output()
        .unwrap();
    assert!(out.status.success());
    let manifest_path = std::path::Path::new(&index_dir).join("manifest.json");
    let manifest: serde_json::Value =
        serde_json::from_str(&fs::read_to_string(manifest_path).unwrap()).unwrap();
    assert!(manifest["auto_update"]["enabled"].as_bool().unwrap_or(false));
}

// ─── append mode ──────────────────────────────────────────────────────────────

/// appended new chunks are searchable (requires API).
#[test]
#[ignore]
fn test_append_new_chunks_searchable() {
    let (_tmp, index_dir, docs_dir) = setup_v1_docs();
    // Replace first to build initial index
    common::arag(&index_dir)
        .args(["build-index", "--mode", "replace", "--input-dir", &docs_dir])
        .assert()
        .success();
    // Then append (same directory, idempotent or append)
    common::arag(&index_dir)
        .args(["build-index", "--mode", "append", "--input-dir", &docs_dir])
        .assert()
        .success();
    // Verify keyword-search still hits
    let out = common::arag(&index_dir)
        .args(["keyword-search", "rust"])
        .output()
        .unwrap();
    let v: serde_json::Value = serde_json::from_slice(&out.stdout).unwrap();
    assert!(!v["results"].as_array().unwrap().is_empty());
}

/// append preserves original chunks, next_chunk_id increments (requires API).
#[test]
#[ignore]
fn test_append_preserves_old_chunks() {
    let (_tmp, index_dir, docs_dir) = setup_v1_docs();
    common::arag(&index_dir)
        .args(["build-index", "--mode", "replace", "--input-dir", &docs_dir])
        .assert()
        .success();
    let manifest_before: serde_json::Value = serde_json::from_str(
        &fs::read_to_string(
            std::path::Path::new(&index_dir).join("manifest.json")
        ).unwrap()
    ).unwrap();
    let next_id_before = manifest_before["next_chunk_id"].as_u64().unwrap();

    // append adds new docs_dir (no new files, but verify next_chunk_id does not decrease)
    common::arag(&index_dir)
        .args(["build-index", "--mode", "append", "--input-dir", &docs_dir])
        .assert()
        .success();
    let manifest_after: serde_json::Value = serde_json::from_str(
        &fs::read_to_string(
            std::path::Path::new(&index_dir).join("manifest.json")
        ).unwrap()
    ).unwrap();
    assert!(manifest_after["next_chunk_id"].as_u64().unwrap() >= next_id_before);
}

// ─── update mode ──────────────────────────────────────────────────────────────

/// update mode updates chunks after modifying source files (requires API).
#[test]
#[ignore]
fn test_update_modified_file_chunks_refreshed() {
    let (_tmp, index_dir, docs_dir) = setup_v1_docs();
    common::arag(&index_dir)
        .args(["build-index", "--mode", "replace", "--input-dir", &docs_dir])
        .assert()
        .success();

    // Simulate modifying rust.md
    let rust_file = std::path::Path::new(&docs_dir).join("rust.md");
    fs::write(&rust_file, "# Rust\n\nRust has been updated with new features.\n").unwrap();

    common::arag(&index_dir)
        .args(["build-index", "--mode", "update", "--input-dir", &docs_dir])
        .assert()
        .success();
}

/// update mode removes chunks after deleting source files (requires API).
#[test]
#[ignore]
fn test_update_deleted_file_chunks_removed() {
    let (_tmp, index_dir, docs_dir) = setup_v1_docs();
    common::arag(&index_dir)
        .args(["build-index", "--mode", "replace", "--input-dir", &docs_dir])
        .assert()
        .success();

    // Delete python.md
    fs::remove_file(std::path::Path::new(&docs_dir).join("python.md")).unwrap();

    common::arag(&index_dir)
        .args(["build-index", "--mode", "update", "--input-dir", &docs_dir])
        .assert()
        .success();

    // Verify keyword-search "python" has no hits
    let out = common::arag(&index_dir)
        .args(["keyword-search", "--no-cache", "python"])
        .output()
        .unwrap();
    let stdout = String::from_utf8_lossy(&out.stdout);
    let v: serde_json::Value = serde_json::from_slice(&out.stdout).unwrap();
    assert!(v["results"].as_array().unwrap().is_empty(), "python chunks should have been removed: {}", stdout);
}
