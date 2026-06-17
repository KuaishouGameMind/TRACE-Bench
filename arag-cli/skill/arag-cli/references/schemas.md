# arag-cli Tool Schemas

## keyword_search

```json
{
  "name": "keyword_search",
  "description": "BM25 keyword search, exact keyword matching, returns relevant evidence snippets",
  "parameters": {
    "type": "object",
    "properties": {
      "keywords": {
        "type": "array",
        "items": {"type": "string"},
        "description": "List of search keywords"
      },
      "top_k": {
        "type": "integer",
        "description": "Number of results to return",
        "default": 5
      }
    },
    "required": ["keywords"]
  }
}
```

## semantic_search

```json
{
  "name": "semantic_search",
  "description": "Semantic vector search, finds related content via embedding similarity",
  "parameters": {
    "type": "object",
    "properties": {
      "query": {
        "type": "string",
        "description": "Search query string"
      },
      "top_k": {
        "type": "integer",
        "description": "Number of results to return",
        "default": 5
      }
    },
    "required": ["query"]
  }
}
```

## read_chunk

```json
{
  "name": "read_chunk",
  "description": "Read the full content of specified chunks",
  "parameters": {
    "type": "object",
    "properties": {
      "chunk_ids": {
        "type": "array",
        "items": {"type": "string"},
        "description": "List of chunk IDs"
      },
      "mode": {
        "type": "string",
        "enum": ["excerpt", "full"],
        "description": "Read mode: excerpt (summary) or full (complete)",
        "default": "excerpt"
      }
    },
    "required": ["chunk_ids"]
  }
}
```

## search

```json
{
  "name": "search",
  "description": "Hybrid search: BM25 + semantic vector RRF fusion + personalized ranking",
  "parameters": {
    "type": "object",
    "properties": {
      "query": {
        "type": "string",
        "description": "Natural language query (used for both keyword and semantic search)"
      },
      "top_k": {
        "type": "integer",
        "description": "Number of results to return (default 10, max 20)",
        "default": 10
      },
      "no_personalize": {
        "type": "boolean",
        "description": "Disable personalized ranking, fall back to pure RRF scores",
        "default": false
      }
    },
    "required": ["query"]
  }
}
```

## note

```json
{
  "name": "note",
  "description": "Chunk annotation management: add/show/list/remove/export",
  "parameters": {
    "type": "object",
    "properties": {
      "action": {
        "type": "string",
        "enum": ["add", "show", "list", "remove", "export"],
        "description": "Action type"
      },
      "chunk_id": {
        "type": "string",
        "description": "Chunk ID (required for add/show/remove)"
      },
      "text": {
        "type": "string",
        "description": "Annotation text content (for add action)"
      },
      "file": {
        "type": "string",
        "description": "Markdown file path (for add action)"
      }
    },
    "required": ["action"]
  }
}
```

## pin

```json
{
  "name": "pin",
  "description": "Pin high-quality answers into the knowledge base",
  "parameters": {
    "type": "object",
    "properties": {
      "query": {
        "type": "string",
        "description": "User query that triggered the pin"
      },
      "answer_md": {
        "type": "string",
        "description": "Path to the Markdown answer file"
      }
    },
    "required": ["query", "answer_md"]
  }
}
```

## lint

```json
{
  "name": "lint",
  "description": "Knowledge base health check (7 diagnostics: orphan chunks / low adoption / duplicates / stale / drift / oversized / blind spots)",
  "parameters": {
    "type": "object",
    "properties": {
      "chunk_size": {
        "type": "integer",
        "description": "Baseline chunk token count (default 500)",
        "default": 500
      },
      "chunk_size_factor": {
        "type": "number",
        "description": "Oversized multiplier threshold (default 1.5)",
        "default": 1.5
      },
      "stale_months": {
        "type": "integer",
        "description": "Stale file threshold in months (default 6)",
        "default": 6
      },
      "duplicate_threshold": {
        "type": "number",
        "description": "Duplicate detection Jaccard threshold (default 0.95)",
        "default": 0.95
      },
      "issues_only": {
        "type": "boolean",
        "description": "Only output checks with issues",
        "default": false
      }
    }
  }
}
```
