use arag_cli::index::{dot_product, AragIndex};
use std::collections::HashMap;

fn make_index() -> AragIndex {
    let mut chunks = HashMap::new();
    chunks.insert(
        "1".to_string(),
        serde_json::json!({"text": "chunk one text", "metadata": {"source": "a.md"}}),
    );
    chunks.insert(
        "2".to_string(),
        serde_json::json!({"text": "chunk two text"}),
    );
    chunks.insert(
        "10".to_string(),
        serde_json::json!({"text": "chunk ten text"}),
    );
    AragIndex {
        format_version: 2,
        model_name: "test-model".to_string(),
        embedding_dim: 768,
        sentences: vec!["chunk one text".to_string(), "chunk two text".to_string()],
        sentence_to_chunk: vec!["1".to_string(), "2".to_string()],
        chunks,
    }
}

#[test]
fn test_get_chunk_text_object_format() {
    let idx = make_index();
    let text = idx.get_chunk_text("1");
    assert_eq!(text, Some("chunk one text".to_string()));
}

#[test]
fn test_get_chunk_text_missing_key() {
    let idx = make_index();
    let text = idx.get_chunk_text("999");
    assert!(text.is_none());
}

#[test]
fn test_chunk_ids_numeric_sort() {
    let idx = make_index();
    let ids = idx.chunk_ids();
    assert_eq!(ids, vec!["1", "2", "10"], "should sort numerically: 1, 2, 10 not 1, 10, 2");
}

#[test]
fn test_all_chunk_texts() {
    let idx = make_index();
    let texts = idx.all_chunk_texts();
    assert!(texts.contains_key("1"));
    assert!(texts.contains_key("2"));
    assert!(texts.contains_key("10"));
    assert_eq!(texts.len(), 3);
}

#[test]
fn test_dot_product() {
    let a = vec![1.0f32, 0.0, 0.0];
    let b = vec![0.0f32, 1.0, 0.0];
    assert!((dot_product(&a, &b) - 0.0).abs() < 1e-6);

    let c = vec![1.0f32, 1.0, 0.0];
    assert!((dot_product(&a, &c) - 1.0).abs() < 1e-6);
}
