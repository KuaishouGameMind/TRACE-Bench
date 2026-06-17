use arag_cli::manifest::{FileEntry, Manifest};
use arag_cli::neighbors::NeighborResolver;
use std::collections::HashMap;

fn make_resolver_from_manifest(file_chunks: HashMap<String, Vec<String>>) -> NeighborResolver {
    let mut m = Manifest::new("test".to_string(), 4, None);
    for (file, ids) in file_chunks {
        m.files.insert(
            file,
            FileEntry {
                mtime: 0,
                size: 0,
                chunk_ids: ids,
            },
        );
    }
    NeighborResolver::from_manifest(&m)
}

#[test]
fn test_neighbors_middle() {
    let resolver = make_resolver_from_manifest(HashMap::from([(
        "file.md".to_string(),
        vec![
            "1".to_string(),
            "2".to_string(),
            "3".to_string(),
            "4".to_string(),
            "5".to_string(),
        ],
    )]));
    let (prev, next) = resolver.neighbors("3", 1);
    assert_eq!(prev, vec!["2"]);
    assert_eq!(next, vec!["4"]);
}

#[test]
fn test_neighbors_first_chunk() {
    let resolver = make_resolver_from_manifest(HashMap::from([(
        "file.md".to_string(),
        vec!["1".to_string(), "2".to_string(), "3".to_string()],
    )]));
    let (prev, next) = resolver.neighbors("1", 1);
    assert!(prev.is_empty());
    assert_eq!(next, vec!["2"]);
}

#[test]
fn test_neighbors_last_chunk() {
    let resolver = make_resolver_from_manifest(HashMap::from([(
        "file.md".to_string(),
        vec!["1".to_string(), "2".to_string(), "3".to_string()],
    )]));
    let (prev, next) = resolver.neighbors("3", 1);
    assert_eq!(prev, vec!["2"]);
    assert!(next.is_empty());
}

#[test]
fn test_neighbors_n2() {
    let resolver = make_resolver_from_manifest(HashMap::from([(
        "file.md".to_string(),
        vec![
            "1".to_string(),
            "2".to_string(),
            "3".to_string(),
            "4".to_string(),
            "5".to_string(),
        ],
    )]));
    let (prev, next) = resolver.neighbors("3", 2);
    assert_eq!(prev, vec!["2", "1"]); // from nearest to furthest
    assert_eq!(next, vec!["4", "5"]);
}

#[test]
fn test_cross_file_boundary() {
    let resolver = make_resolver_from_manifest(HashMap::from([
        ("a.md".to_string(), vec!["1".to_string(), "2".to_string()]),
        ("b.md".to_string(), vec!["3".to_string(), "4".to_string()]),
    ]));
    // chunk "2" is the last of a.md, should not cross to b.md "3"
    let (_, next) = resolver.neighbors("2", 1);
    assert!(next.is_empty(), "should not cross files: got {:?}", next);
}

#[test]
fn test_n0_returns_empty() {
    let resolver = make_resolver_from_manifest(HashMap::from([(
        "file.md".to_string(),
        vec!["1".to_string(), "2".to_string(), "3".to_string()],
    )]));
    let (prev, next) = resolver.neighbors("2", 0);
    assert!(prev.is_empty());
    assert!(next.is_empty());
}
