use serde::Serialize;
use std::fmt;

/// Unified error codes, consistent with Python CLI
#[derive(Debug, Clone, Copy, Serialize)]
pub enum ErrorCode {
    #[serde(rename = "INDEX_NOT_FOUND")]
    IndexNotFound,
    #[serde(rename = "TOOL_EXECUTION_ERROR")]
    ToolExecutionError,
    #[serde(rename = "CHUNK_ID_NOT_FOUND")]
    ChunkIdNotFound,
    #[serde(rename = "DEPENDENCY_MISSING")]
    DependencyMissing,
    #[serde(rename = "CHUNKS_FILE_NOT_FOUND")]
    ChunksFileNotFound,
    #[serde(rename = "INVALID_CHUNKS")]
    InvalidChunks,
    #[serde(rename = "TOOL_NOT_FOUND")]
    ToolNotFound,
    #[serde(rename = "OUTPUT_WRITE_ERROR")]
    OutputWriteError,
}

impl fmt::Display for ErrorCode {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::IndexNotFound => write!(f, "INDEX_NOT_FOUND"),
            Self::ToolExecutionError => write!(f, "TOOL_EXECUTION_ERROR"),
            Self::ChunkIdNotFound => write!(f, "CHUNK_ID_NOT_FOUND"),
            Self::DependencyMissing => write!(f, "DEPENDENCY_MISSING"),
            Self::ChunksFileNotFound => write!(f, "CHUNKS_FILE_NOT_FOUND"),
            Self::InvalidChunks => write!(f, "INVALID_CHUNKS"),
            Self::ToolNotFound => write!(f, "TOOL_NOT_FOUND"),
            Self::OutputWriteError => write!(f, "OUTPUT_WRITE_ERROR"),
        }
    }
}

/// CLI error struct
#[derive(Debug)]
pub struct CliError {
    pub message: String,
    pub code: ErrorCode,
    pub hint: Option<String>,
    pub details: Option<serde_json::Value>,
}

impl CliError {
    pub fn new(code: ErrorCode, message: impl Into<String>) -> Self {
        Self {
            message: message.into(),
            code,
            hint: None,
            details: None,
        }
    }

    pub fn with_hint(mut self, hint: impl Into<String>) -> Self {
        self.hint = Some(hint.into());
        self
    }

    #[allow(dead_code)]
    pub fn with_details(mut self, details: serde_json::Value) -> Self {
        self.details = Some(details);
        self
    }

    /// Output error JSON to stderr and exit
    pub fn exit(&self) -> ! {
        let mut obj = serde_json::json!({
            "error": self.message,
            "code": self.code.to_string(),
        });
        if let Some(hint) = &self.hint {
            obj["hint"] = serde_json::json!(hint);
        }
        if let Some(details) = &self.details {
            obj["details"] = details.clone();
        }
        eprintln!("{}", serde_json::to_string_pretty(&obj).unwrap());
        std::process::exit(1);
    }
}
