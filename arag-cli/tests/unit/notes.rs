use arag_cli::notes::{
    default_note_content, delete_note, list_notes, note_path, notes_dir, read_note, safe_chunk_id,
    write_note,
};

#[test]
fn test_safe_chunk_id() {
    assert_eq!(safe_chunk_id("abc/def"), "abc_def");
    assert_eq!(safe_chunk_id("a\\b"), "a_b");
    assert_eq!(safe_chunk_id("a.b"), "a_b");
    assert_eq!(safe_chunk_id("a:b"), "a_b");
    assert_eq!(safe_chunk_id("a~b"), "a_b");
    assert_eq!(safe_chunk_id("normal_id"), "normal_id");
    assert_eq!(safe_chunk_id("123"), "123");
}

#[test]
fn test_note_path() {
    let path = note_path("/tmp/kb", "abc/def");
    assert!(path.to_str().unwrap().contains("abc_def.md"));
    assert!(path.to_str().unwrap().contains("/notes/"));
}

#[test]
fn test_default_note_content_frontmatter() {
    let content = default_note_content("u_42");
    assert!(content.starts_with("---\n"));
    assert!(content.contains("chunk_id: u_42"));
    assert!(content.contains("created:"));
    assert!(content.contains("updated:"));
    assert!(content.contains("tags: []"));
    assert!(content.contains("---\n\n"));
}

#[test]
fn test_write_read_delete_note() {
    let dir = std::env::temp_dir().join(format!(
        "arag_unit_notes_test_{}",
        std::process::id()
    ));
    std::fs::create_dir_all(notes_dir(dir.to_str().unwrap())).unwrap();

    write_note(dir.to_str().unwrap(), "u_1", "hello world").unwrap();
    let content = read_note(dir.to_str().unwrap(), "u_1");
    assert_eq!(content, Some("hello world".to_string()));

    let deleted = delete_note(dir.to_str().unwrap(), "u_1");
    assert!(deleted);
    assert!(read_note(dir.to_str().unwrap(), "u_1").is_none());

    let deleted_again = delete_note(dir.to_str().unwrap(), "u_1");
    assert!(!deleted_again, "second delete should return false");

    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn test_list_notes() {
    let dir = std::env::temp_dir().join(format!(
        "arag_unit_notes_list_test_{}",
        std::process::id()
    ));
    std::fs::create_dir_all(notes_dir(dir.to_str().unwrap())).unwrap();

    write_note(dir.to_str().unwrap(), "u_1", "one").unwrap();
    write_note(dir.to_str().unwrap(), "u_2", "two").unwrap();

    let mut ids = list_notes(dir.to_str().unwrap());
    ids.sort();
    assert_eq!(ids, vec!["u_1", "u_2"]);

    let _ = std::fs::remove_dir_all(&dir);
}
