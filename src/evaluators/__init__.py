"""Dialogue and language-level evaluators (write to record metadata, do not produce final reports).

Compared with ``src/reporters/``:
- ``evaluators/``: **compute and write back metadata** (consumed downstream)
- ``reporters/``: **read metadata and produce HTML / leaderboard / reports** (final user output)

Language quality evaluation is a supplementary signal for Agentic scoring; it processes dialogue.jsonl directly and writes back to metadata.
"""
