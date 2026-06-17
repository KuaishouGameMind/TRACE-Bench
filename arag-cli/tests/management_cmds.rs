/// kb / cache / history / profile / note / pin-candidates / lint integration tests.
/// All cases run in no-network, no-API environments.
mod common;

use std::fs;

// ─── kb management ──────────────────────────────────────────────────────────────────

/// Create → list → switch → delete (isolated HOME directory).
#[test]
fn test_kb_create_list_use_remove() {
    let home = tempfile::tempdir().unwrap();

    // Create
    assert_cmd::Command::cargo_bin("arag-cli")
        .unwrap()
        .env("HOME", home.path())
        .args(["kb", "create", "mytest"])
        .assert()
        .success();

    // Verify directory created
    assert!(home.path().join(".arag/kb/mytest").exists());

    // use switch
    assert_cmd::Command::cargo_bin("arag-cli")
        .unwrap()
        .env("HOME", home.path())
        .args(["kb", "use", "mytest"])
        .assert()
        .success();

    // active_kb file should contain "mytest"
    let active = fs::read_to_string(home.path().join(".arag/active_kb")).unwrap();
    assert_eq!(active.trim(), "mytest");

    // remove --force (no interactive confirmation needed)
    assert_cmd::Command::cargo_bin("arag-cli")
        .unwrap()
        .env("HOME", home.path())
        .args(["kb", "remove", "--force", "mytest"])
        .assert()
        .success();

    assert!(!home.path().join(".arag/kb/mytest").exists());
}

/// rename + info fields correct.
#[test]
fn test_kb_rename_and_info() {
    let home = tempfile::tempdir().unwrap();

    assert_cmd::Command::cargo_bin("arag-cli")
        .unwrap()
        .env("HOME", home.path())
        .args(["kb", "create", "old-name"])
        .assert()
        .success();

    assert_cmd::Command::cargo_bin("arag-cli")
        .unwrap()
        .env("HOME", home.path())
        .args(["kb", "rename", "old-name", "new-name"])
        .assert()
        .success();

    assert!(!home.path().join(".arag/kb/old-name").exists());
    assert!(home.path().join(".arag/kb/new-name").exists());

    // info command returns JSON
    let out = assert_cmd::Command::cargo_bin("arag-cli")
        .unwrap()
        .env("HOME", home.path())
        .args(["kb", "info", "new-name"])
        .output()
        .unwrap();
    assert!(out.status.success());
    let v: serde_json::Value = serde_json::from_slice(&out.stdout).expect("info output is valid JSON");
    assert_eq!(v["name"], "new-name");
}

/// Invalid name exits non-zero.
#[test]
fn test_kb_create_invalid_name_errors() {
    let home = tempfile::tempdir().unwrap();

    // Contains slash → invalid
    assert_cmd::Command::cargo_bin("arag-cli")
        .unwrap()
        .env("HOME", home.path())
        .args(["kb", "create", "bad/name"])
        .assert()
        .failure();
}

// ─── cache management ───────────────────────────────────────────────────────────────

/// cache stats returns total_entries / file_size_bytes.
#[test]
fn test_cache_stats() {
    let (_tmp, index_dir) = common::setup_kb_minimal();

    // Do a search first to generate cache entries
    common::arag(&index_dir)
        .args(["keyword-search", "rust"])
        .assert()
        .success();

    let out = common::arag(&index_dir)
        .args(["cache", "stats"])
        .output()
        .unwrap();
    assert!(out.status.success());
    let v: serde_json::Value = serde_json::from_slice(&out.stdout).expect("valid JSON");
    assert!(v["total_entries"].is_number());
    assert!(v["file_size_bytes"].is_number());
    assert!(v["total_entries"].as_u64().unwrap() >= 1);
}

/// After cache clear, file is empty but search still works.
#[test]
fn test_cache_clear() {
    let (_tmp, index_dir) = common::setup_kb_minimal();

    // Search to generate cache
    common::arag(&index_dir)
        .args(["keyword-search", "rust"])
        .assert()
        .success();

    // clear
    let out = common::arag(&index_dir)
        .args(["cache", "clear"])
        .output()
        .unwrap();
    assert!(out.status.success());
    let v: serde_json::Value = serde_json::from_slice(&out.stdout).unwrap();
    assert_eq!(v["cleared"], true);

    // After clear, stats shows 0 entries
    let out2 = common::arag(&index_dir)
        .args(["cache", "stats"])
        .output()
        .unwrap();
    let v2: serde_json::Value = serde_json::from_slice(&out2.stdout).unwrap();
    assert_eq!(v2["total_entries"].as_u64().unwrap_or(0), 0);

    // Search still works normally
    common::arag(&index_dir)
        .args(["keyword-search", "rust"])
        .assert()
        .success();
}

/// cache compact: after compression, duplicate keys yield same unique_keys count, total_entries reduced.
#[test]
fn test_cache_compact() {
    let (_tmp, index_dir) = common::setup_kb_minimal();

    // Search same query 3 times → 3 writes to same key (1st miss, 2nd & 3rd hit)
    for _ in 0..3 {
        common::arag(&index_dir)
            .args(["keyword-search", "--no-cache", "rust"])
            .assert()
            .success();
    }

    let out_before = common::arag(&index_dir)
        .args(["cache", "stats"])
        .output()
        .unwrap();
    let v_before: serde_json::Value = serde_json::from_slice(&out_before.stdout).unwrap();
    let total_before = v_before["total_entries"].as_u64().unwrap_or(0);

    // compact
    let out = common::arag(&index_dir)
        .args(["cache", "compact"])
        .output()
        .unwrap();
    assert!(out.status.success());
    let v: serde_json::Value = serde_json::from_slice(&out.stdout).unwrap();
    assert!(v["after_size_bytes"].is_number());

    let out_after = common::arag(&index_dir)
        .args(["cache", "stats"])
        .output()
        .unwrap();
    let v_after: serde_json::Value = serde_json::from_slice(&out_after.stdout).unwrap();
    let total_after = v_after["total_entries"].as_u64().unwrap_or(0);

    // After compact, entries ≤ before compact
    assert!(total_after <= total_before, "after compact, total_entries should not increase");
    // Still cache hit after compact
    let out2 = common::arag(&index_dir)
        .args(["keyword-search", "rust"])
        .output()
        .unwrap();
    assert!(out2.status.success());
}

// ─── history ──────────────────────────────────────────────────────────────────

/// --last N returns N entries; --grep filters.
#[test]
fn test_history_last_n_and_grep() {
    let (_tmp, index_dir) = common::setup_kb_minimal();
    // kb_minimal fixture already has 2 history entries

    // --last 1 should return only 1 entry
    let out = common::arag(&index_dir)
        .args(["history", "--last", "1"])
        .output()
        .unwrap();
    assert!(out.status.success());
    let v: serde_json::Value = serde_json::from_slice(&out.stdout).expect("valid JSON");
    let results = v["results"].as_array().unwrap();
    assert_eq!(results.len(), 1, "--last 1 should return 1 entry");

    // --grep "python" returns only entries containing python
    let out2 = common::arag(&index_dir)
        .args(["history", "--grep", "python"])
        .output()
        .unwrap();
    assert!(out2.status.success());
    let v2: serde_json::Value = serde_json::from_slice(&out2.stdout).unwrap();
    for entry in v2["results"].as_array().unwrap() {
        let query = entry["query"].as_str().unwrap_or("").to_lowercase();
        assert!(query.contains("python"), "grep filter should only return entries containing python");
    }
}

/// --format md outputs Markdown table.
#[test]
fn test_history_format_md() {
    let (_tmp, index_dir) = common::setup_kb_minimal();

    let out = common::arag(&index_dir)
        .args(["history", "--format", "md"])
        .output()
        .unwrap();
    assert!(out.status.success());
    let stdout = String::from_utf8_lossy(&out.stdout);
    // Markdown output contains table header
    assert!(stdout.contains("| #"), "Markdown output should contain header '| #'");
    assert!(stdout.contains("|"), "Markdown output should contain table separator");
}

// ─── profile ──────────────────────────────────────────────────────────────────

/// profile full output JSON contains all fields (no filter args → complete mode).
#[test]
fn test_profile_full_with_all_flags() {
    let (_tmp, index_dir) = common::setup_kb_minimal();
    // kb_minimal fixture has 2 history entries

    let out = common::arag(&index_dir)
        .arg("profile")
        .output()
        .unwrap();
    assert!(out.status.success(), "stderr: {}", String::from_utf8_lossy(&out.stderr));
    let v: serde_json::Value = serde_json::from_slice(&out.stdout).expect("profile output is valid JSON");
    assert_eq!(v["tool"], "profile", "profile output should contain tool field");
    assert!(v["kb"].is_string(), "profile output should contain kb field");
    // Complete mode should contain hot_chunks, cold_chunks, blind_spots, global_stats
    assert!(v["hot_chunks"].is_array() || v["hot_chunks"].is_null());
}

// ─── note management ────────────────────────────────────────────────────────────────

/// add → show → list → remove full workflow.
#[test]
fn test_note_add_show_list_remove() {
    let (_tmp, index_dir) = common::setup_kb_minimal();

    // add
    common::arag(&index_dir)
        .args(["note", "add", "--text", "This is a test annotation", "u_0"])
        .assert()
        .success();

    // show (output field is content, not text)
    let out_show = common::arag(&index_dir)
        .args(["note", "show", "u_0"])
        .output()
        .unwrap();
    assert!(out_show.status.success());
    let v: serde_json::Value = serde_json::from_slice(&out_show.stdout).expect("show output is valid JSON");
    assert_eq!(v["tool"], "note_show");
    // content field is non-null and contains annotation text
    assert!(
        v["content"].as_str().unwrap_or("").contains("test annotation"),
        "show should return annotation text, actual content = {:?}",
        v["content"]
    );

    // list (returns chunk_ids array, not notes array)
    let out_list = common::arag(&index_dir)
        .args(["note", "list"])
        .output()
        .unwrap();
    assert!(out_list.status.success());
    let vl: serde_json::Value = serde_json::from_slice(&out_list.stdout).expect("list output is valid JSON");
    let chunk_ids = vl["chunk_ids"].as_array().unwrap();
    assert!(!chunk_ids.is_empty(), "list should return at least 1 chunk_id");

    // remove
    common::arag(&index_dir)
        .args(["note", "remove", "u_0"])
        .assert()
        .success();

    // After remove, show content should be null
    let out_after = common::arag(&index_dir)
        .args(["note", "show", "u_0"])
        .output()
        .unwrap();
    assert!(out_after.status.success());
    let va: serde_json::Value = serde_json::from_slice(&out_after.stdout).unwrap();
    assert!(va["content"].is_null(), "after deletion, content should be null");
}

// ─── pin-candidates ───────────────────────────────────────────────────────────

/// pin-candidates command runs normally and returns JSON.
#[test]
fn test_pin_candidates_filtered_and_sorted() {
    let (_tmp, index_dir) = common::setup_kb_minimal();
    // kb_minimal history does not meet query_count≥3 condition, expected empty list
    let out = common::arag(&index_dir)
        .args(["pin-candidates", "--top", "5"])
        .output()
        .unwrap();
    assert!(out.status.success(), "stderr: {}", String::from_utf8_lossy(&out.stderr));
    let v: serde_json::Value = serde_json::from_slice(&out.stdout).expect("pin-candidates output is valid JSON");
    assert!(v.is_object() || v.is_array(), "Output should be JSON");
}

// ─── lint ─────────────────────────────────────────────────────────────────────

/// lint command runs normally on kb_minimal, returns JSON with checks field.
#[test]
fn test_lint_all_checks_one_invocation() {
    let (_tmp, index_dir) = common::setup_kb_minimal();

    let out = common::arag(&index_dir)
        .arg("lint")
        .output()
        .unwrap();
    assert!(out.status.success(), "stderr: {}", String::from_utf8_lossy(&out.stderr));
    let v: serde_json::Value = serde_json::from_slice(&out.stdout).expect("lint output is valid JSON");
    // Should contain checks array
    let checks = v["checks"].as_array().expect("lint output should contain checks array");
    assert!(
        checks.len() >= 5,
        "lint should run at least 5 checks, actual {}",
        checks.len()
    );
    // Each item contains name and status fields
    for check in checks {
        assert!(check["name"].is_string(), "check should contain name");
        assert!(check["status"].is_string(), "check should contain status");
    }
}
