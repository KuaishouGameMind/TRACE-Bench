from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import jsonlines
import orjson


def _loads(raw: str | bytes) -> Any:
    return orjson.loads(raw)


def _dumps(obj: Any) -> str:
    return orjson.dumps(obj).decode("utf-8")


def _dumps_pretty(obj: Any) -> str:
    return orjson.dumps(obj, option=orjson.OPT_INDENT_2).decode("utf-8")


def read_jsonl_records(path: Path, *, skip_invalid: bool = True) -> list[dict[str, Any]]:
    if not path.exists():
        raise FileNotFoundError(path)
    records: list[dict[str, Any]] = []
    with jsonlines.open(path, mode="r", loads=_loads) as reader:
        for obj in reader.iter(type=dict, skip_invalid=skip_invalid):
            records.append(obj)
    return records


def write_jsonl_records(path: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with jsonlines.open(path, mode="w", dumps=_dumps) as writer:
        writer.write_all(records)


def read_json_records(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise FileNotFoundError(path)
    data = _loads(path.read_bytes())
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    if isinstance(data, dict):
        for key in ("responses", "records", "cases"):
            value = data.get(key)
            if isinstance(value, list):
                return [x for x in value if isinstance(x, dict)]
    raise ValueError(f"Unsupported records format: {path}")


def read_records(path: Path, *, skip_invalid_jsonl: bool = True) -> list[dict[str, Any]]:
    if path.suffix.lower() == ".jsonl":
        return read_jsonl_records(path, skip_invalid=skip_invalid_jsonl)
    return read_json_records(path)


def write_json_records(path: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_dumps_pretty(records), encoding="utf-8")


class BufferedJsonlWriter:
    """Thread-safe buffered JSONL writer."""

    def __init__(self, path: Path, flush_every: int = 50) -> None:
        self._path = path
        self._flush_every = max(1, flush_every)
        self._buf: list[dict[str, Any]] = []
        self._lock = threading.Lock()
        path.parent.mkdir(parents=True, exist_ok=True)

    def append(self, record: dict[str, Any]) -> None:
        flush = False
        with self._lock:
            self._buf.append(record)
            if len(self._buf) >= self._flush_every:
                flush = True
        if flush:
            self.flush()

    def append_many(self, records: list[dict[str, Any]]) -> None:
        if not records:
            return
        flush = False
        with self._lock:
            self._buf.extend(records)
            if len(self._buf) >= self._flush_every:
                flush = True
        if flush:
            self.flush()

    def flush(self) -> None:
        with self._lock:
            if not self._buf:
                return
            records = self._buf
            self._buf = []
        with jsonlines.open(self._path, mode="a", dumps=_dumps) as writer:
            writer.write_all(records)

    def close(self) -> None:
        self.flush()
