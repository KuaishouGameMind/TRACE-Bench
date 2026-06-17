//! markitdown integration: converts arbitrary files to Markdown via markitdown CLI subprocess.
//!
//! markitdown supported formats (requires `pip install 'markitdown[all]'`):
//!   PDF, DOCX, XLSX, PPTX, HTML, XML, JSON, JSONL, EPUB, RTF, ODT,
//!   ZIP, images (OCR), audio (speech transcription), etc.

use std::io::Read;
use std::path::Path;
use std::process::{Command, Stdio};
use std::time::Duration;

// ---- Extension classification ----

/// Extensions handled by native Rust reader (skip markitdown, avoid subprocess overhead)
pub const NATIVE_EXTENSIONS: &[&str] = &[".md", ".markdown", ".txt", ".text"];

/// Extensions handled by read_csv_as_text
pub const CSV_EXTENSIONS: &[&str] = &[".csv", ".tsv"];

/// Extensions to hard-skip (binary/unparseable formats)
pub const HARD_SKIP_EXTENSIONS: &[&str] = &[
    // Executables and build artifacts
    ".exe", ".dll", ".so", ".dylib", ".bin", ".o", ".a", ".lib", ".pyc", ".class", ".wasm",
    // Non-ZIP archives (markitdown unsupported)
    ".rar", ".7z", ".tar", ".bz2", ".xz", ".zst", ".gz",     // Disk images
    ".iso", ".img", ".dmg", ".vhd", ".vmdk",     // Video (markitdown unsupported)
    ".mp4", ".avi", ".mkv", ".mov", ".flv", ".wmv", ".webm", ".ts",     // Databases
    ".db", ".sqlite", ".sqlite3", ".mdb",     // Miscellaneous binary
    ".lock", ".dat", ".pak", ".cache",
];

// ---- MarkitdownConverter ----

/// markitdown subprocess converter. CLI availability verified at construction time.
pub struct MarkitdownConverter {
    bin: String,
    timeout_secs: u64,
}

impl MarkitdownConverter {
    /// Probe whether markitdown CLI is available.
    /// Returns Ok(converter) or an error description with install hint.
    pub fn detect(timeout_secs: u64) -> Result<Self, String> {
        let result = Command::new("markitdown")
            .arg("--version")
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status();

        match result {
            Ok(_) => Ok(Self {
                bin: "markitdown".to_string(),
                timeout_secs,
            }),
            Err(_) => Err(concat!(
                "markitdown is not installed or not in PATH.\n",
                "Run: pip install 'markitdown[all]'\n",
                "Or use uvx: uvx markitdown <file>"
            )
            .to_string()),
        }
    }

    /// Get markitdown version string (for health check).
    pub fn version() -> Option<String> {
        let out = Command::new("markitdown").arg("--version").output().ok()?;
        let s = String::from_utf8_lossy(&out.stdout).trim().to_string();
        if !s.is_empty() {
            Some(s)
        } else {
            let s2 = String::from_utf8_lossy(&out.stderr).trim().to_string();
            if !s2.is_empty() {
                Some(s2)
            } else {
                None
            }
        }
    }

    /// Check if markitdown is available (without constructing a converter).
    pub fn is_available() -> bool {
        Command::new("markitdown")
            .arg("--version")
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status()
            .is_ok()
    }

    /// Convert a file to Markdown string, with timeout protection.
    /// Returns Err(short error description) on failure, never panics.
    pub fn convert(&self, path: &Path) -> Result<String, String> {
        let mut child = Command::new(&self.bin)
            .arg(path)
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn()
            .map_err(|e| format!("Failed to start markitdown: {e}"))?;

        // Threads to read stdout/stderr, avoiding pipe buffer deadlock
        let mut stdout_pipe = child.stdout.take().expect("piped stdout");
        let mut stderr_pipe = child.stderr.take().expect("piped stderr");

        let stdout_thread = std::thread::spawn(move || -> String {
            let mut buf = String::new();
            stdout_pipe.read_to_string(&mut buf).ok();
            buf
        });
        let stderr_thread = std::thread::spawn(move || -> String {
            let mut buf = String::new();
            stderr_pipe.read_to_string(&mut buf).ok();
            buf
        });

        // Polling wait with timeout support
        let deadline = std::time::Instant::now() + Duration::from_secs(self.timeout_secs);
        loop {
            match child.try_wait() {
                Ok(Some(status)) => {
                    let stdout_text = stdout_thread.join().unwrap_or_default();
                    let stderr_text = stderr_thread.join().unwrap_or_default();

                    if !status.success() {
                        let msg: String = stderr_text.trim().chars().take(300).collect();
                        return Err(if msg.is_empty() {
                            format!("markitdown returned exit code {:?}", status.code())
                        } else {
                            msg
                        });
                    }
                    return Ok(stdout_text);
                }
                Ok(None) => {
                    if std::time::Instant::now() > deadline {
                        let _ = child.kill();
                        let _ = child.wait();
                        return Err(format!("Conversion timed out ({}s)", self.timeout_secs));
                    }
                    std::thread::sleep(Duration::from_millis(50));
                }
                Err(e) => {
                    return Err(format!("Failed to wait for subprocess: {e}"));
                }
            }
        }
    }
}

// ---- Utility functions ----

/// Get file extension (lowercase, with dot)
pub fn file_ext(path: &Path) -> String {
    path.extension()
        .map(|e| format!(".{}", e.to_string_lossy().to_lowercase()))
        .unwrap_or_default()
}

/// Check if extension should be handled by native reader (md/txt)
pub fn is_native_ext(ext: &str) -> bool {
    NATIVE_EXTENSIONS.contains(&ext)
}

/// Check if extension should be handled by CSV reader
pub fn is_csv_ext(ext: &str) -> bool {
    CSV_EXTENSIONS.contains(&ext)
}

/// Check if extension should be hard-skipped
pub fn is_hard_skip(ext: &str) -> bool {
    HARD_SKIP_EXTENSIONS.contains(&ext)
}
