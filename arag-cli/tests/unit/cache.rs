use arag_cli::cache::{hybrid_key, keyword_key, read_chunk_key, semantic_key, QueryCache};
use serde_json::json;
use std::path::PathBuf;

fn setup(name: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!(
        "arag_unit_cache_test_{}_{}",
        std::process::id(),
        name
    ));
    std::fs::create_dir_all(&dir).unwrap();
    dir
}

fn teardown(dir: &PathBuf) {
    let _ = std::fs::remove_dir_all(dir);
}

#[test]
fn test_semantic_key() {
    let key = semantic_key("hello world", 5, "model-A", 12345);
    assert_eq!(key, "sem|hello world|5|model-A|12345");
}

#[test]
fn test_keyword_key() {
    let key = keyword_key(&["z".to_string(), "a".to_string()], 10, 999);
    assert_eq!(key, "kw|a,z|10|999");
}

#[test]
fn test_read_chunk_key() {
    let key = read_chunk_key(&["3".to_string(), "1".to_string()], 100);
    assert_eq!(key, "rc|1,3|100");
}

#[test]
fn test_hybrid_key() {
    let key = hybrid_key("query", 5, "m", true, 0.4, 0.6, 50);
    assert_eq!(key, "hy|query|5|m|1|0.4|0.6|50");
    let key2 = hybrid_key("query", 5, "m", false, 0.4, 0.6, 50);
    assert_eq!(key2, "hy|query|5|m|0|0.4|0.6|50");
}

#[test]
fn test_cache_put_get_compact() {
    let dir = setup("put_get");
    let index_dir = dir.to_str().unwrap();

    let mut cache = QueryCache::open(index_dir);
    let result = json!({"results": [{"chunk_id": "1", "text": "hello"}]});

    cache.put(
        "sem|query|5|m|100".to_string(),
        "semantic_search",
        100,
        Some("m".to_string()),
        &result,
    );

    // Verify insert success via get
    let got = cache.get("sem|query|5|m|100", 100, Some("m"));
    assert!(got.is_some(), "cache should hit");
    let got_val = got.unwrap();
    assert_eq!(got_val["results"][0]["chunk_id"], "1");

    // mtime mismatch should miss
    let got_stale = cache.get("sem|query|5|m|100", 999, Some("m"));
    assert!(got_stale.is_none(), "mtime mismatch should miss");

    // model mismatch should miss
    let got_model = cache.get("sem|query|5|m|100", 100, Some("other"));
    assert!(got_model.is_none(), "model mismatch should miss");

    // After overwrite, query returns new value
    cache.put(
        "sem|query|5|m|100".to_string(),
        "semantic_search",
        100,
        Some("m".to_string()),
        &json!({"results": [{"chunk_id": "2", "text": "updated"}]}),
    );
    let got_updated = cache.get("sem|query|5|m|100", 100, Some("m"));
    assert!(got_updated.is_some(), "after update, query should hit");
    assert_eq!(got_updated.unwrap()["results"][0]["chunk_id"], "2");

    // Write another key
    cache.put(
        "kw|a,b|5|100".to_string(),
        "keyword_search",
        100,
        None,
        &json!({"results": [{"chunk_id": "3", "text": "kw"}]}),
    );

    // Verify via stats: 2 unique keys, 3 total_entries (one key written twice)
    let stats = cache.stats("test_kb");
    assert_eq!(stats.unique_keys, 2);
    assert_eq!(stats.total_entries, 3);

    // After compact, total_entries == unique_keys
    cache.compact();
    let stats_after = cache.stats("test_kb");
    assert_eq!(stats_after.unique_keys, 2);
    assert_eq!(stats_after.total_entries, 2);

    // Still hits updated value after compact
    let got_after_compact = cache.get("sem|query|5|m|100", 100, Some("m"));
    assert!(got_after_compact.is_some(), "after compact, should still hit updated value");

    // After clear, stats reset to zero
    cache.clear();
    let stats_cleared = cache.stats("test_kb");
    assert_eq!(stats_cleared.unique_keys, 0);
    assert_eq!(stats_cleared.file_size_bytes, 0);

    teardown(&dir);
}

#[test]
fn test_cache_stats() {
    let dir = setup("stats");
    let index_dir = dir.to_str().unwrap();

    let mut cache = QueryCache::open(index_dir);
    cache.put(
        "kw|a|5|100".to_string(),
        "keyword_search",
        100,
        None,
        &json!({"results": []}),
    );

    let stats = cache.stats("test_kb");
    assert_eq!(stats.kb, "test_kb");
    assert_eq!(stats.unique_keys, 1);
    assert_eq!(stats.total_entries, 1);

    teardown(&dir);
}
