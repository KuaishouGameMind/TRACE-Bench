/// CLI basic usability smoke tests (5 cases, all no-network, no-API).
mod common;

use assert_cmd::Command;
use predicates::str::contains;

fn arag_cli() -> Command {
    Command::cargo_bin("arag-cli").unwrap()
}

/// --help succeeds, output contains subcommand list.
#[test]
fn test_help_flag() {
    arag_cli()
        .arg("--help")
        .assert()
        .success()
        .stdout(contains("arag-cli"))
        .stdout(contains("keyword-search"));
}

/// schema without specifying tool returns all 7 tools.
#[test]
fn test_schema_lists_all_tools() {
    let output = arag_cli()
        .arg("schema")
        .output()
        .unwrap();
    assert!(output.status.success());
    let stdout = String::from_utf8_lossy(&output.stdout);
    let v: serde_json::Value = serde_json::from_str(&stdout).expect("schema output is valid JSON");
    let tools = v["tools"].as_array().expect("tools is array");
    assert_eq!(tools.len(), 7, "expected 7 tools, actual {}", tools.len());
}

/// schema --tool with non-existent tool exits non-zero.
#[test]
fn test_schema_invalid_tool_errors() {
    arag_cli()
        .args(["schema", "--tool", "nonexistent_tool"])
        .assert()
        .failure();
}

/// With index, health returns "ready"; without index, returns "degraded".
#[test]
fn test_health_ready_and_degraded() {
    let (_tmp, index_dir) = common::setup_kb_minimal();

    // With index: ready
    let out = common::arag(&index_dir)
        .arg("health")
        .output()
        .unwrap();
    assert!(out.status.success());
    let v: serde_json::Value =
        serde_json::from_slice(&out.stdout).expect("health output is valid JSON");
    assert_eq!(v["status"], "ready");

    // Without index (empty directory): degraded
    let empty = tempfile::tempdir().unwrap();
    let out2 = common::arag(empty.path().to_str().unwrap())
        .arg("health")
        .output()
        .unwrap();
    assert!(out2.status.success());
    let v2: serde_json::Value =
        serde_json::from_slice(&out2.stdout).expect("health output is valid JSON");
    assert_eq!(v2["status"], "degraded");
}

/// Invalid subcommand exits non-zero.
#[test]
fn test_invalid_subcommand_errors() {
    arag_cli()
        .arg("totally-nonexistent-subcommand-xyz")
        .assert()
        .failure();
}
