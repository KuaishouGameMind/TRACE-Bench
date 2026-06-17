use std::path::Path;

/// Write n sentences of 4D one-hot f32 LE embeddings.
/// Sentence i is 1.0 at dimension (i % 4), 0.0 elsewhere.
pub fn write_embeddings_4d(dir: &Path, n: usize) {
    let dim: usize = 4;
    let mut buf = vec![0u8; n * dim * 4];
    for i in 0..n {
        let offset = i * dim * 4;
        let pos = i % dim;
        buf[offset + pos * 4..offset + pos * 4 + 4]
            .copy_from_slice(&1.0f32.to_le_bytes());
    }
    std::fs::write(dir.join("arag_embeddings.bin"), &buf).unwrap();
}

/// Write n sentences of 4D embeddings, but intentionally wrong size (4 bytes short).
pub fn write_embeddings_wrong_size(dir: &Path, n: usize) {
    let dim: usize = 4;
    // Short 4 bytes → trigger size validation error
    let buf = vec![0u8; n * dim * 4 - 4];
    std::fs::write(dir.join("arag_embeddings.bin"), &buf).unwrap();
}
