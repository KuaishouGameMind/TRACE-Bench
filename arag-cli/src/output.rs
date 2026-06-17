use crate::error::{CliError, ErrorCode};
use serde::Serialize;
use std::io::Write;
use std::path::Path;

/// Output JSON to stdout or file
pub fn output_json<T: Serialize>(data: &T, output_path: Option<&str>) {
    let json = serde_json::to_string_pretty(data).expect("JSON serialization failed");

    match output_path {
        Some(path) => {
            if let Err(e) = write_to_file(path, &json) {
                CliError::new(ErrorCode::OutputWriteError, format!("Cannot write file: {e}"))
                    .with_hint(format!("Check path permissions: {path}"))
                    .exit();
            }
        }
        None => {
            println!("{json}");
        }
    }
}

fn write_to_file(path: &str, content: &str) -> std::io::Result<()> {
    if let Some(parent) = Path::new(path).parent() {
        std::fs::create_dir_all(parent)?;
    }
    let mut file = std::fs::File::create(path)?;
    file.write_all(content.as_bytes())?;
    Ok(())
}
