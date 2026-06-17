use arag_cli::manifest::{
    epoch_to_rfc3339, file_fingerprint, is_leap, now_rfc3339, FileEntry, Manifest,
};
use std::path::PathBuf;

fn temp_dir(suffix: &str) -> PathBuf {
    use std::sync::atomic::{AtomicU64, Ordering};
    static COUNTER: AtomicU64 = AtomicU64::new(0);
    let counter = COUNTER.fetch_add(1, Ordering::SeqCst);
    std::env::temp_dir().join(format!(
        "arag_unit_manifest_test_{}_{}_{suffix}",
        std::process::id(),
        counter
    ))
}

#[test]
fn test_alloc_chunk_id() {
    let mut m = Manifest::new("test-model".to_string(), 768, None);
    let id0 = m.alloc_chunk_id();
    let id1 = m.alloc_chunk_id();
    let id2 = m.alloc_chunk_id();
    assert_eq!(id0, "u_0");
    assert_eq!(id1, "u_1");
    assert_eq!(id2, "u_2");
    assert_eq!(m.next_chunk_id, 3);
}

#[test]
fn test_is_leap() {
    assert!(is_leap(2000));
    assert!(is_leap(2024));
    assert!(!is_leap(1900));
    assert!(!is_leap(2023));
}

#[test]
fn test_epoch_to_rfc3339_known_dates() {
    assert_eq!(epoch_to_rfc3339(0), "1970-01-01T00:00:00Z");
    assert_eq!(epoch_to_rfc3339(86400), "1970-01-02T00:00:00Z");
    assert_eq!(epoch_to_rfc3339(1744963200), "2025-04-18T08:00:00Z");
}

#[test]
fn test_now_rfc3339_format() {
    let s = now_rfc3339();
    assert!(s.starts_with("20"), "should be 20xx year");
    assert_eq!(s.len(), 20, "RFC3339 format length");
    assert!(s.ends_with('Z'));
}

#[test]
fn test_manifest_save_load_roundtrip() {
    let dir = temp_dir("roundtrip");
    std::fs::create_dir_all(&dir).unwrap();
    let mut m = Manifest::new("test-model".to_string(), 768, Some("/tmp/src".to_string()));
    m.files.insert(
        "doc.md".to_string(),
        FileEntry {
            mtime: 1000,
            size: 42,
            chunk_ids: vec!["0".to_string(), "1".to_string()],
        },
    );
    let _ = m.alloc_chunk_id();
    m.save(&dir).unwrap();

    let loaded = Manifest::load(&dir).unwrap();
    assert_eq!(loaded.model_name, "test-model");
    assert_eq!(loaded.embedding_dim, 768);
    assert_eq!(loaded.source_dir, Some("/tmp/src".to_string()));
    assert!(loaded.files.contains_key("doc.md"));
    assert_eq!(loaded.next_chunk_id, 1);

    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn test_file_fingerprint() {
    let dir = temp_dir("fingerprint");
    std::fs::create_dir_all(&dir).unwrap();
    let test_file = dir.join("fingerprint_test.txt");
    std::fs::write(&test_file, "hello").unwrap();
    let (mtime, size) = file_fingerprint(&test_file);
    assert_eq!(size, 5);
    assert!(mtime > 0);
    let _ = std::fs::remove_dir_all(&dir);
}
