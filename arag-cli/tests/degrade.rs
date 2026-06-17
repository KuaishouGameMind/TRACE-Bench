/// Local degradation scenario tests (no API, no markitdown required).
mod common;

use std::fs;

/// On model mismatch, semantic-search exits non-zero (equivalent to early interception before API unreachable).
#[test]
fn test_embedding_config_mismatch_errors() {
    let (_tmp, index_dir) = common::setup_kb_minimal();
    // fixture model_name = "test-model", default model = "QWEN_3_Embedding_4B" → mismatch
    let out = common::arag(&index_dir)
        .env_remove("ARAG_EMBEDDING_MODEL")
        .args(["semantic-search", "rust programming"])
        .output()
        .unwrap();
    assert!(
        !out.status.success(),
        "semantic-search should exit non-zero on model mismatch (early interception, no API needed)"
    );
}

/// Wrong embeddings file size → semantic-search exits non-zero with error.
#[test]
fn test_embeddings_wrong_size_errors() {
    let (tmp, index_dir) = common::setup_kb_minimal();
    // Override with mismatched-size bin file (4 bytes short)
    common::fixture::write_embeddings_wrong_size(tmp.path(), 4);

    let out = common::arag(&index_dir)
        .env("ARAG_EMBEDDING_MODEL", "test-model")
        .args(["semantic-search", "rust programming"])
        .output()
        .unwrap();
    assert!(!out.status.success(), "size mismatch should exit non-zero");
    let stderr = String::from_utf8_lossy(&out.stderr);
    assert!(
        stderr.contains("bytes") || stderr.contains("size"),
        "stderr should contain size mismatch info: {stderr}"
    );
}

/// When manifest.json is missing, health still runs and returns JSON (degraded status corresponds to no-index scenario).
#[test]
fn test_manifest_missing_health_degraded() {
    let (tmp, index_dir) = common::setup_kb_minimal();
    // Delete manifest.json
    fs::remove_file(tmp.path().join("manifest.json")).ok();

    // health should still run normally (manifest is optional)
    let out = common::arag(&index_dir)
        .arg("health")
        .output()
        .unwrap();
    assert!(out.status.success(), "health should still succeed without manifest");
    let v: serde_json::Value = serde_json::from_slice(&out.stdout).expect("valid JSON");
    // Still ready when arag_index.json exists
    assert!(v["status"].is_string(), "status field should exist");
}

/// When session file is corrupted, search silently degrades without panic.
#[test]
fn test_session_corrupted_silent_load() {
    let (tmp, index_dir) = common::setup_kb_minimal();
    let session_path = tmp.path().join("session.json");

    // Write invalid JSON
    fs::write(&session_path, b"this is corrupted json {{{").unwrap();

    // keyword-search with corrupted session should silently degrade without panic
    let out = common::arag(&index_dir)
        .args([
            "--session",
            session_path.to_str().unwrap(),
            "keyword-search",
            "rust",
        ])
        .output()
        .unwrap();
    // Expected success (session corruption handled silently)
    assert!(
        out.status.success(),
        "keyword-search with corrupted session should silently degrade, not exit non-zero\nstderr: {}",
        String::from_utf8_lossy(&out.stderr)
    );
    let v: serde_json::Value = serde_json::from_slice(&out.stdout).expect("valid JSON");
    assert_eq!(v["tool"], "keyword_search");
}
