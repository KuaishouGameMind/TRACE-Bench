use arag_cli::bm25::{extract_snippet, normalize_keywords};

#[test]
fn test_normalize_keywords() {
    let raw = vec!["  \"deep learning neural network\"  ".to_string(), "CNN".to_string()];
    let norm = normalize_keywords(&raw);
    assert_eq!(norm, vec!["deep learning", "neural network", "CNN"]);
}

#[test]
fn test_normalize_empty() {
    let raw = vec!["  ".to_string(), "".to_string()];
    let norm = normalize_keywords(&raw);
    assert!(norm.is_empty());
}

#[test]
fn test_extract_snippet() {
    let text = "First sentence. Second has keyword. Third sentence. Fourth is fine.";
    let kws = vec!["keyword".to_string()];
    let snippet = extract_snippet(text, &kws);
    assert!(snippet.contains("keyword"));
}
