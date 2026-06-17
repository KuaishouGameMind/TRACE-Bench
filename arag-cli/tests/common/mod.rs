pub mod fixture;

use std::fs;
use std::path::{Path, PathBuf};

use assert_cmd::Command;
use tempfile::TempDir;

/// Return the absolute path to tests/fixtures/<name> directory.
pub fn fixture_dir(name: &str) -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("tests")
        .join("fixtures")
        .join(name)
}

/// Recursively copy src directory contents to dest directory.
pub fn copy_dir_recursive(src: &Path, dest: &Path) {
    fs::create_dir_all(dest).unwrap();
    for entry in fs::read_dir(src).unwrap() {
        let entry = entry.unwrap();
        let dst_path = dest.join(entry.file_name());
        if entry.file_type().unwrap().is_dir() {
            copy_dir_recursive(&entry.path(), &dst_path);
        } else {
            fs::copy(entry.path(), &dst_path).unwrap();
        }
    }
}

/// Copy kb_minimal fixture to tempdir and write 4D embeddings.
/// Return (TempDir, index_dir_string).
pub fn setup_kb_minimal() -> (TempDir, String) {
    let tmp = tempfile::tempdir().unwrap();
    let src = fixture_dir("kb_minimal");
    copy_dir_recursive(&src, tmp.path());
    // Write 4 sentences of 4D one-hot embeddings (4 * 4 * 4 = 64 bytes)
    fixture::write_embeddings_4d(tmp.path(), 4);
    let index_dir = tmp.path().to_str().unwrap().to_string();
    (tmp, index_dir)
}

/// Build an arag-cli Command with --index-dir.
pub fn arag(index_dir: &str) -> Command {
    let mut cmd = Command::cargo_bin("arag-cli").unwrap();
    cmd.arg("--index-dir").arg(index_dir);
    cmd
}
