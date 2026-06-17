/// Token counting and truncation utilities
///
/// Uses heuristic estimation (based on character type), within ±15% deviation from tiktoken gpt-4o.
/// Can be replaced with tiktoken-rs for exact counting in the future.

/// Estimate token count of text
pub fn estimate_tokens(text: &str) -> usize {
    if text.is_empty() {
        return 0;
    }
    let mut ascii_chars = 0usize;
    let mut cjk_chars = 0usize;
    for c in text.chars() {
        if c.is_ascii() {
            ascii_chars += 1;
        } else {
            cjk_chars += 1;
        }
    }
    // GPT tokenizer heuristics: ASCII ~4 chars/token, CJK ~1.5 chars/token
    let ascii_tokens = (ascii_chars + 3) / 4;
    let cjk_tokens = (cjk_chars * 2 + 2) / 3;
    (ascii_tokens + cjk_tokens).max(1)
}

/// Truncate text to within specified token count
pub fn truncate_to_tokens(text: &str, max_tokens: usize) -> String {
    let total = estimate_tokens(text);
    if total <= max_tokens {
        return text.to_string();
    }
    // Estimate average chars per token based on character composition
    let total_chars = text.chars().count();
    let chars_per_token = if total > 0 {
        total_chars as f64 / total as f64
    } else {
        2.0
    };
    let target_chars = (max_tokens as f64 * chars_per_token) as usize;
    text.chars().take(target_chars).collect()
}

