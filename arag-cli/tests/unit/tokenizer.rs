use arag_cli::tokenizer::{estimate_tokens, truncate_to_tokens};

#[test]
fn test_estimate_tokens_english() {
    let text = "Hello world, this is a test sentence for token estimation.";
    let tokens = estimate_tokens(text);
    // ~58 ASCII chars → ~14-15 tokens
    assert!(tokens > 10 && tokens < 20, "got {tokens}");
}

#[test]
fn test_estimate_tokens_chinese() {
    let text = "This is a test text to verify token estimation";
    let tokens = estimate_tokens(text);
    // 17 CJK chars → ~11-12 tokens
    assert!(tokens > 8 && tokens < 18, "got {tokens}");
}

#[test]
fn test_truncate() {
    let text = "a".repeat(400); // ~100 tokens
    let truncated = truncate_to_tokens(&text, 50);
    assert!(truncated.len() < text.len());
}

#[test]
fn test_empty() {
    assert_eq!(estimate_tokens(""), 0);
    assert_eq!(truncate_to_tokens("", 10), "");
}
