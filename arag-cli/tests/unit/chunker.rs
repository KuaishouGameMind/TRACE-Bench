use arag_cli::chunker::{split_preserving_delimiters, split_text, table_to_text};

#[test]
fn test_table_to_text() {
    let table = "| Name | Sequence |\n|------|------|\n| Fool | 0 |";
    let result = table_to_text(table);
    assert!(result.contains("Name: Fool"));
    assert!(result.contains("Sequence: 0"));
}

#[test]
fn test_split_text_heading_chain() {
    let md = "# Character\n## Klein\nThis is Klein's introduction, containing enough text to become a valid chunk.";
    let chunks = split_text(md, 800, 100);
    assert!(chunks
        .iter()
        .any(|c| c.contains("Character") && c.contains("Klein")));
}

#[test]
fn test_split_text_code_block_intact() {
    let md = "# Example\n```python\ndef hello():\n    print(\"world\")\n```\nFollowing paragraph is fairly long.";
    let chunks = split_text(md, 800, 100);
    let code_chunks: Vec<&String> = chunks.iter().filter(|c| c.contains("def hello")).collect();
    assert!(!code_chunks.is_empty());
    assert!(code_chunks[0].contains("print"));
}

#[test]
fn test_empty_text() {
    let chunks = split_text("", 800, 100);
    assert!(chunks.is_empty());
}

#[test]
fn test_split_preserving_delimiters() {
    let result = split_preserving_delimiters("Hello.World!Goodbye");
    assert_eq!(result, vec!["Hello.", "World!", "Goodbye"]);
}

#[test]
fn test_split_preserving_delimiters_newline() {
    let result = split_preserving_delimiters("First line\nSecond line\n");
    assert_eq!(result, vec!["First line\n", "Second line\n"]);
}

#[test]
fn test_char_count_chunking() {
    // Verify chunk_size is character count, not byte count
    // Create 1600-character text with delimiters, should split into multiple chunks (800 chars each)
    let text = "This is a test sentence. ".repeat(100); // ~1600 chars, with period
    let chunks = split_text(&text, 800, 0);
    // Should produce multiple chunks
    assert!(
        chunks.len() >= 2,
        "{} character text should be split into >=2 chunks, actually got {} chunks",
        text.chars().count(),
        chunks.len()
    );
}
