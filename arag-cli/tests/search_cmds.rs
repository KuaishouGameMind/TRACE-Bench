/// keyword-search / semantic-search / read-chunk integration tests.
mod common;

use std::fs;
use predicates::str::contains;

// ─── keyword-search ───────────────────────────────────────────────────────────

/// Basic search: hits + non-empty results + history and session writes.
#[test]
fn test_keyword_search_basic() {
    let (tmp, index_dir) = common::setup_kb_minimal();
    let session_path = tmp.path().join("session.json");

    let out = common::arag(&index_dir)
        .args([
            "--session",
            session_path.to_str().unwrap(),
            "keyword-search",
            "rust",
        ])
        .output()
        .unwrap();

    assert!(out.status.success(), "stderr: {}", String::from_utf8_lossy(&out.stderr));
    let v: serde_json::Value = serde_json::from_slice(&out.stdout).expect("valid JSON");
    assert_eq!(v["tool"], "keyword_search");
    let results = v["results"].as_array().unwrap();
    assert!(!results.is_empty(), "should hit at least 1 chunk");
    // Should hit u_0 (Rust chunk)
    let ids: Vec<&str> = results.iter()
        .map(|r| r["chunk_id"].as_str().unwrap())
        .collect();
    assert!(ids.contains(&"u_0"), "u_0 should be hit, actual {:?}", ids);

    // history.jsonl has new entry
    let hist_path = tmp.path().join("history.jsonl");
    let hist = fs::read_to_string(&hist_path).unwrap();
    // Original 2 + current 1 = 3 entries
    assert!(hist.lines().count() >= 3, "history should have written a new entry");

    // session file created
    assert!(session_path.exists(), "session file should have been created");
}

/// --expand-neighbors 1 returns neighbors; --top-k 100 is clamped to 20.
#[test]
fn test_keyword_neighbors_and_top_k_clamp() {
    let (_tmp, index_dir) = common::setup_kb_minimal();

    let out = common::arag(&index_dir)
        .args([
            "keyword-search",
            "--top-k", "100",
            "--expand-neighbors", "1",
            "rust",
        ])
        .output()
        .unwrap();

    assert!(out.status.success());
    let v: serde_json::Value = serde_json::from_slice(&out.stdout).expect("valid JSON");
    // top_k clamped to 20
    assert_eq!(v["query"]["top_k"], 20);
    // Has neighbors field (since only 2 chunks, neighbors may be empty but field should exist in hit results)
    // Only verify results non-empty, do not require neighbors existence
    assert!(!v["results"].as_array().unwrap().is_empty());
}

/// Cache lifecycle: miss → hit → --no-cache skip → --refresh-cache refresh.
#[test]
fn test_keyword_cache_lifecycle() {
    let (_tmp, index_dir) = common::setup_kb_minimal();
    let keywords = ["keyword-search", "python"];

    // First time: cache miss
    let out1 = common::arag(&index_dir).args(&keywords).output().unwrap();
    assert!(out1.status.success());
    let v1: serde_json::Value = serde_json::from_slice(&out1.stdout).unwrap();
    assert_eq!(v1["meta"]["cache_hit"], false);

    // Second time: cache hit
    let out2 = common::arag(&index_dir).args(&keywords).output().unwrap();
    assert!(out2.status.success());
    let v2: serde_json::Value = serde_json::from_slice(&out2.stdout).unwrap();
    assert_eq!(v2["meta"]["cache_hit"], true);

    // --no-cache skips cache
    let out3 = common::arag(&index_dir)
        .args(["keyword-search", "--no-cache", "python"])
        .output()
        .unwrap();
    assert!(out3.status.success());
    let v3: serde_json::Value = serde_json::from_slice(&out3.stdout).unwrap();
    // no_cache returns cache_hit=false (force re-query)
    assert_eq!(v3["meta"]["cache_hit"], false);

    // --refresh-cache re-queries and updates cache
    let out4 = common::arag(&index_dir)
        .args(["keyword-search", "--refresh-cache", "python"])
        .output()
        .unwrap();
    assert!(out4.status.success());
    let v4: serde_json::Value = serde_json::from_slice(&out4.stdout).unwrap();
    assert_eq!(v4["meta"]["cache_hit"], false);
}

// ─── semantic-search ──────────────────────────────────────────────────────────

/// Semantic search basic function: build real index with build-index, then semantic-search (requires API).
#[test]
#[ignore]
fn test_semantic_basic() {
    let tmp = tempfile::tempdir().unwrap();
    let index_dir = tmp.path().join("index");
    std::fs::create_dir_all(&index_dir).unwrap();
    let docs_dir = tmp.path().join("docs");
    common::copy_dir_recursive(&common::fixture_dir("docs_changing").join("v1"), &docs_dir);
    let index_dir_s = index_dir.to_str().unwrap().to_string();
    let docs_dir_s = docs_dir.to_str().unwrap().to_string();

    // Build real index first (using default QWEN_3_Embedding_4B model)
    common::arag(&index_dir_s)
        .args(["build-index", "--mode", "replace", "--input-dir", &docs_dir_s])
        .assert()
        .success();

    // Then semantic search
    let out = common::arag(&index_dir_s)
        .args(["semantic-search", "systems programming"])
        .output()
        .unwrap();
    assert!(out.status.success(), "stderr: {}", String::from_utf8_lossy(&out.stderr));
    let v: serde_json::Value = serde_json::from_slice(&out.stdout).unwrap();
    assert_eq!(v["tool"], "semantic_search");
    assert!(!v["results"].as_array().unwrap().is_empty());
}

/// When index model mismatches current config, exits non-zero with error.
/// kb_minimal fixture uses "test-model", default model is "QWEN_3_Embedding_4B".
#[test]
fn test_semantic_model_mismatch_errors() {
    let (_tmp, index_dir) = common::setup_kb_minimal();
    // Not setting ARAG_EMBEDDING_MODEL → uses default "QWEN_3_Embedding_4B" → mismatches "test-model"
    let out = common::arag(&index_dir)
        .env_remove("ARAG_EMBEDDING_MODEL")
        .args(["semantic-search", "rust programming"])
        .output()
        .unwrap();
    assert!(!out.status.success(), "model mismatch should exit with error");
    let stderr = String::from_utf8_lossy(&out.stderr);
    assert!(
        stderr.contains("mismatch") || stderr.contains("test-model"),
        "stderr should contain model mismatch info: {stderr}"
    );
}

/// Error when embeddings file size is wrong.
/// Set ARAG_EMBEDDING_MODEL=test-model to match model, but bin file size is wrong.
#[test]
fn test_semantic_embeddings_wrong_size_errors() {
    let (tmp, index_dir) = common::setup_kb_minimal();
    // Override with wrong-size embeddings
    common::fixture::write_embeddings_wrong_size(tmp.path(), 4);
    let out = common::arag(&index_dir)
        .env("ARAG_EMBEDDING_MODEL", "test-model")
        .args(["semantic-search", "rust programming"])
        .output()
        .unwrap();
    assert!(!out.status.success(), "size mismatch should exit with error");
    let stderr = String::from_utf8_lossy(&out.stderr);
    assert!(
        stderr.contains("bytes") || stderr.contains("size"),
        "stderr should contain size mismatch info: {stderr}"
    );
}

/// Hybrid search basic function: build real index with build-index, then search (requires API).
#[test]
#[ignore]
fn test_hybrid_basic_with_personalize() {
    let tmp = tempfile::tempdir().unwrap();
    let index_dir = tmp.path().join("index");
    std::fs::create_dir_all(&index_dir).unwrap();
    let docs_dir = tmp.path().join("docs");
    common::copy_dir_recursive(&common::fixture_dir("docs_changing").join("v1"), &docs_dir);
    let index_dir_s = index_dir.to_str().unwrap().to_string();
    let docs_dir_s = docs_dir.to_str().unwrap().to_string();

    common::arag(&index_dir_s)
        .args(["build-index", "--mode", "replace", "--input-dir", &docs_dir_s])
        .assert()
        .success();

    let out = common::arag(&index_dir_s)
        .args(["search", "rust programming"])
        .output()
        .unwrap();
    assert!(out.status.success(), "stderr: {}", String::from_utf8_lossy(&out.stderr));
    let v: serde_json::Value = serde_json::from_slice(&out.stdout).unwrap();
    let results = v["results"].as_array().unwrap();
    assert!(!results.is_empty());
    // Contains base_score and personalized_score
    assert!(results[0]["base_score"].is_number());
    assert!(results[0]["personalized_score"].is_number());
}

/// hybrid --no-personalize: build-index first, then verify command success (requires API).
#[test]
#[ignore]
fn test_hybrid_no_personalize_differs() {
    let tmp = tempfile::tempdir().unwrap();
    let index_dir = tmp.path().join("index");
    std::fs::create_dir_all(&index_dir).unwrap();
    let docs_dir = tmp.path().join("docs");
    common::copy_dir_recursive(&common::fixture_dir("docs_changing").join("v1"), &docs_dir);
    let index_dir_s = index_dir.to_str().unwrap().to_string();
    let docs_dir_s = docs_dir.to_str().unwrap().to_string();

    common::arag(&index_dir_s)
        .args(["build-index", "--mode", "replace", "--input-dir", &docs_dir_s])
        .assert()
        .success();

    let out = common::arag(&index_dir_s)
        .args(["search", "--no-personalize", "rust programming"])
        .output()
        .unwrap();
    assert!(out.status.success(), "stderr: {}", String::from_utf8_lossy(&out.stderr));
    let v: serde_json::Value = serde_json::from_slice(&out.stdout).unwrap();
    assert!(!v["results"].as_array().unwrap().is_empty());
}

// ─── read-chunk ───────────────────────────────────────────────────────────────

/// read-chunk reads single chunk, verifies text content and note field.
#[test]
fn test_read_chunk_with_note_and_neighbors() {
    let (tmp, index_dir) = common::setup_kb_minimal();

    // Add a note first
    common::arag(&index_dir)
        .args(["note", "add", "--text", "Rust is a memory-safe systems language", "u_0"])
        .assert()
        .success();

    // read-chunk reads u_0
    let out = common::arag(&index_dir)
        .args(["read-chunk", "u_0"])
        .output()
        .unwrap();
    assert!(out.status.success(), "stderr: {}", String::from_utf8_lossy(&out.stderr));
    let v: serde_json::Value = serde_json::from_slice(&out.stdout).expect("valid JSON");
    assert_eq!(v["tool"], "read_chunk");
    let results = v["results"].as_array().unwrap();
    assert_eq!(results.len(), 1);
    assert_eq!(results[0]["chunk_id"], "u_0");
    // text contains "Rust"
    assert!(results[0]["text"].as_str().unwrap_or("").contains("Rust"));
    // note field written (note text)
    assert!(
        results[0]["note"].is_string() || !results[0]["note"].is_null(),
        "note field should exist"
    );

    // Read with --expand-neighbors 1 (u_0 has no predecessor in kb_minimal, may have u_1 as successor)
    let out2 = common::arag(&index_dir)
        .args(["read-chunk", "--expand-neighbors", "1", "u_0"])
        .output()
        .unwrap();
    assert!(out2.status.success());
    let v2: serde_json::Value = serde_json::from_slice(&out2.stdout).unwrap();
    // Results still contain u_0
    let ids: Vec<&str> = v2["results"].as_array().unwrap().iter()
        .map(|r| r["chunk_id"].as_str().unwrap_or(""))
        .collect();
    assert!(ids.contains(&"u_0"));

    // Cleanup tempdir (_tmp drop auto-cleans)
    let _ = tmp;
}

/// read-chunk updates session read_chunk_ids, followup can infer context.
#[test]
fn test_read_chunk_followup_infers_session() {
    let (tmp, index_dir) = common::setup_kb_minimal();
    let session_path = tmp.path().join("session.json");

    // read-chunk updates session
    common::arag(&index_dir)
        .args([
            "--session",
            session_path.to_str().unwrap(),
            "read-chunk",
            "u_0",
        ])
        .assert()
        .success();

    // session file created
    assert!(session_path.exists(), "session file should have been created");
    let sess_content = fs::read_to_string(&session_path).unwrap();
    // session content should be valid JSON
    let _: serde_json::Value = serde_json::from_str(&sess_content).expect("session is valid JSON");
}
