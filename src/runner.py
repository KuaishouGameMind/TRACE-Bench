from __future__ import annotations

import hashlib
import itertools
import json
import logging
import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from tqdm import tqdm

from src.core.config_loader import config_dir
from src.core.io import BufferedJsonlWriter, read_json_records, read_jsonl_records, write_json_records
from src.core.loaders import load_agentic_cases_jsonl
from src.core.prompt_store import configure_prompt_store
from src.core.types import Response
from src.generators.agentic_multi_turn import AgenticMultiTurnGenerator
from src.generators.base import apply_prompt_limit
from src.models.litellm_adapter import LiteLLMModel

logger = logging.getLogger(__name__)

_writer_lock = threading.Lock()
_writers: dict[str, BufferedJsonlWriter] = {}
_agentic_worker_local = threading.local()
_agentic_worker_counter = itertools.count(1)


def _get_writer(path: Path, flush_every: int = 50) -> BufferedJsonlWriter:
    key = str(path.resolve())
    with _writer_lock:
        if key not in _writers:
            _writers[key] = BufferedJsonlWriter(path, flush_every=flush_every)
        return _writers[key]


def _flush_all_writers() -> None:
    with _writer_lock:
        for writer in _writers.values():
            writer.flush()


def _append_jsonl(path: Path, obj: dict[str, Any]) -> None:
    _get_writer(path).append(obj)


def _load_jsonl_test_ids(path: Path) -> set[str]:
    if not path.is_file():
        return set()
    return {str(obj["test_id"]) for obj in read_jsonl_records(path) if obj.get("test_id")}


def _load_json_test_ids(path: Path) -> set[str]:
    if not path.is_file():
        return set()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return set()
    if not isinstance(data, list):
        return set()
    return {str(obj["test_id"]) for obj in data if isinstance(obj, dict) and obj.get("test_id")}


def _load_json_records(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    try:
        return read_json_records(path)
    except (json.JSONDecodeError, ValueError):
        return []


def _write_json_records(path: Path, records: list[dict[str, Any]]) -> None:
    write_json_records(path, records)


def _ordered_records_by_remaining(
    remaining: list[Any], by_id: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    return [by_id[tc.id] for tc in remaining if tc.id in by_id]


def _response_to_dict(
    response: Response,
    tc: Optional[Any] = None,
    character_system_prompt: Optional[str] = None,
) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    if tc is not None:
        obj["prompt_id"] = str(getattr(tc, "id", response.test_id) or response.test_id).split("__", 1)[0]
        obj["category"] = getattr(tc, "category", None)
        obj["source"] = getattr(tc, "source", None)
        obj["tags"] = list(getattr(tc, "tags", []) or [])
        obj["messages"] = list(getattr(tc, "messages", []) or [])
        if character_system_prompt is not None:
            obj["character_system_prompt"] = character_system_prompt
        elif getattr(tc, "character_system_prompt", None):
            obj["character_system_prompt"] = getattr(tc, "character_system_prompt")
        if getattr(tc, "user_system_prompt", None):
            obj["user_system_prompt"] = getattr(tc, "user_system_prompt")
        if getattr(tc, "metadata", None):
            obj["case_metadata"] = getattr(tc, "metadata")

    if response.error:
        obj["error"] = response.error
    if response.turns:
        obj["turns"] = response.turns
    else:
        obj["response"] = response.response
    if response.metadata:
        obj["metadata"] = response.metadata

    obj["test_id"] = response.test_id
    obj["model"] = response.model
    obj["latency_ms"] = response.latency_ms
    obj["tokens"] = response.tokens
    obj["timestamp"] = response.timestamp
    return obj


class BenchmarkRunner:
    def __init__(self, config: dict[str, Any], config_path: str):
        self.config = config
        self.config_path = config_path
        self.root = config_dir(config_path)
        configure_prompt_store(config, self.root)

    @staticmethod
    def _sanitize_run_id(value: str) -> str:
        safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", value.strip())
        return safe or datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    def _resolve_paths(self) -> dict[str, Path]:
        paths = self.config.get("paths") or {}
        return {
            "agentic_cases": self.root / (paths.get("agentic_cases") or "data/agentic/agentic_200.jsonl"),
        }

    def _target_prompt_limit(self) -> bool:
        target_cfg = self.config.get("target_model") or {}
        raw = target_cfg.get("prompt_limit", True)
        if raw is None:
            return True
        if not isinstance(raw, bool):
            raise ValueError("target_model.prompt_limit must be a bool")
        return raw

    def _target_character_system_prompt(self, tc: Any) -> str:
        base_prompt = (
            getattr(tc, "character_system_prompt", None)
            or getattr(getattr(tc, "character", None), "system_prompt", "")
            or ""
        ).strip()
        return apply_prompt_limit(base_prompt, self._target_prompt_limit())

    def _max_turns(self, override: Optional[int] = None) -> int:
        agentic_cfg = self.config.get("agentic") or {}
        raw = override if override is not None else agentic_cfg.get("max_turns")
        try:
            value = 20 if raw is None else int(raw)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"invalid agentic.max_turns: {raw!r}") from exc
        if value < 1:
            raise ValueError("agentic.max_turns must be >= 1")
        return value

    def _agentic_case_paths(self, override: Optional[list[str] | str] = None) -> list[Path]:
        if override is None:
            raw_items = [str(self._resolve_paths()["agentic_cases"])]
        elif isinstance(override, list):
            raw_items = [str(x).strip() for x in override if str(x).strip()]
        else:
            raw_items = [str(override).strip()] if str(override).strip() else []

        paths: list[Path] = []
        for raw in raw_items:
            path = Path(raw)
            if not path.is_absolute():
                path = self.root / path
            if path.is_dir():
                paths.extend(sorted(path.glob("*.jsonl")))
            else:
                paths.append(path)
        return paths

    def _data_filter(self, overrides: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        data = dict(self.config.get("data") or {})
        if overrides:
            for key, value in overrides.items():
                if value is not None:
                    data[key] = value
        for key in ("test_ids", "categories", "sources"):
            raw = data.get(key)
            if raw is not None:
                data[key] = set(raw) if isinstance(raw, list) else raw
        return data

    def _load_agentic_test_cases(
        self,
        data_overrides: Optional[dict[str, Any]] = None,
        *,
        max_turns_enabled: bool = False,
    ) -> list[Any]:
        overrides = dict(data_overrides or {})
        cases_override = overrides.pop("agentic_cases_path", None)
        max_turns_override = overrides.pop("max_turns", None)
        case_paths = self._agentic_case_paths(cases_override)
        data_filter = self._data_filter(overrides)

        dedup: dict[str, Any] = {}
        for case_path in case_paths:
            for tc in load_agentic_cases_jsonl(
                case_path,
                data_filter,
                max_turns_override=self._max_turns(max_turns_override) if max_turns_enabled else None,
            ):
                dedup[tc.id] = tc
        return list(dedup.values())

    def _agentic_multi_turn_workers(self) -> int:
        conc = self.config.get("concurrency") or {}
        workers = int(conc.get("agentic_multi_turn_workers", 4))
        if workers < 1:
            raise ValueError("concurrency.agentic_multi_turn_workers must be >= 1")
        return workers

    def generate_agentic_multi_turn(
        self,
        output_path: str,
        data_overrides: Optional[dict[str, Any]] = None,
        agentic_no_max_turns: Optional[bool] = None,
        user_style: Optional[str] = None,
        user_style_seed: Optional[int] = None,
        show_progress: bool = True,
        progress_bar: Optional[tqdm] = None,
        progress_tracker: Any = None,
    ) -> None:
        no_max_turns = True if agentic_no_max_turns is None else bool(agentic_no_max_turns)
        test_cases = self._load_agentic_test_cases(
            data_overrides,
            max_turns_enabled=not no_max_turns,
        )
        if user_style and user_style != "original":
            from src.core.style_injector import inject_user_style_into_cases

            kwargs: dict[str, Any] = {"style": user_style}
            if user_style_seed is not None:
                kwargs["seed"] = user_style_seed
            inject_user_style_into_cases(test_cases, **kwargs)

        output = Path(output_path)
        if not output.is_absolute():
            output = self.root / output
        write_pretty_json = output.suffix.lower() == ".json"
        existing_json_records = _load_json_records(output) if write_pretty_json else []
        done = _load_json_test_ids(output) if write_pretty_json else _load_jsonl_test_ids(output)
        remaining = [tc for tc in test_cases if tc.id not in done]

        logger.info(
            "Generate agentic multi-turn: total=%s done=%s remaining=%s",
            len(test_cases),
            len(done),
            len(remaining),
        )
        if progress_tracker is not None:
            progress_tracker.add_total(len(remaining))
        elif progress_bar is not None:
            progress_bar.total += len(remaining)
            progress_bar.refresh()

        timeout = float((self.config.get("concurrency") or {}).get("timeout", 60))
        target_model = LiteLLMModel(
            {**self.config["target_model"], "timeout": timeout},
            role="target",
            slot_key="target",
        )
        user_cfg_raw = self.config.get("agentic_user_model") or {}
        if not user_cfg_raw:
            raise ValueError("agentic_user_model is required in config.yaml")
        user_model = LiteLLMModel(
            {**user_cfg_raw, "timeout": timeout},
            role="user",
            slot_key="agentic_user",
        )

        conc_cfg = self.config.get("concurrency") or {}
        generator = AgenticMultiTurnGenerator(
            prompt_limit=self._target_prompt_limit(),
            no_max_turns=no_max_turns,
            retry=int(conc_cfg.get("retry", 3)),
            show_progress=show_progress and progress_tracker is None,
            retry_delay=float(conc_cfg.get("retry_delay", 2.0)),
        )

        def one(tc: Any) -> dict[str, Any]:
            target_system_prompt = self._target_character_system_prompt(tc)
            worker_id = getattr(_agentic_worker_local, "worker_id", None)
            if worker_id is None:
                worker_id = next(_agentic_worker_counter)
                _agentic_worker_local.worker_id = worker_id
            worker_cb = progress_tracker.make_worker_callback(worker_id) if progress_tracker else None
            error: str | None = None
            try:
                response = generator.generate(tc, target_model, user_model, progress_callback=worker_cb)
                error = response.error
            except Exception as exc:  # noqa: BLE001
                logger.error("Generate agentic multi-turn failed %s: %s", tc.id, exc)
                error = str(exc)
                response = Response(
                    test_id=tc.id,
                    model=target_model.name,
                    response="",
                    error=error,
                    timestamp=datetime.now(timezone.utc).isoformat(),
                    metadata={"agentic": True, "finish_reason": "error"},
                )
            if progress_tracker:
                progress_tracker.finish_worker_case(worker_id, error=error)
            return _response_to_dict(response, tc=tc, character_system_prompt=target_system_prompt)

        new_records_by_id: dict[str, dict[str, Any]] = {}
        use_inner_bar = show_progress and progress_bar is None and progress_tracker is None
        with ThreadPoolExecutor(max_workers=self._agentic_multi_turn_workers()) as ex:
            futures = {ex.submit(one, tc): tc.id for tc in remaining}
            iterable = (
                tqdm(
                    as_completed(futures),
                    total=len(futures),
                    desc="generate-agentic-multi-turn",
                    disable=not use_inner_bar,
                    ascii=True,
                    file=sys.stdout,
                    dynamic_ncols=False,
                )
                if use_inner_bar
                else as_completed(futures)
            )
            for future in iterable:
                obj = future.result()
                new_records_by_id[obj["test_id"]] = obj
                if write_pretty_json:
                    ordered_partial = _ordered_records_by_remaining(remaining, new_records_by_id)
                    _write_json_records(output, [*existing_json_records, *ordered_partial])
                else:
                    _append_jsonl(output, obj)
        _flush_all_writers()

    def agentic_run_root(
        self,
        output_dir: str,
        run_id: Optional[str] = None,
    ) -> Path:
        if run_id and str(run_id).strip():
            rid = self._sanitize_run_id(str(run_id).strip())
        else:
            rid = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

        output_root = Path(output_dir)
        if not output_root.is_absolute():
            output_root = self.root / output_root
        run_root = output_root / rid
        run_root.mkdir(parents=True, exist_ok=True)
        return run_root.resolve()

    def evaluate_agentic(
        self,
        responses_path: str,
        output_path: str,
        cases_path: Optional[str] = None,
        skip_lq: bool = False,
        lq_raw_log_path: Optional[str] = None,
        show_lq_progress: bool = True,
    ) -> dict[str, Any]:
        from src.reporters import agentic_scoring

        responses = Path(responses_path)
        output = Path(output_path)
        if not skip_lq:
            from src.evaluators import dialogue_quality

            try:
                dialogue_quality.evaluate_dialogue_file(
                    responses,
                    enable_length=True,
                    enable_diversity=True,
                    enable_llm=False,
                    show_progress=show_lq_progress,
                )
            except Exception:  # noqa: BLE001
                logger.exception("language_quality code evaluation failed for %s", responses)

            try:
                self.evaluate_language_quality(
                    str(responses),
                    enable_length=False,
                    enable_diversity=False,
                    enable_llm=True,
                    raw_log_path=lq_raw_log_path,
                    show_progress=show_lq_progress,
                )
            except Exception:  # noqa: BLE001
                logger.exception("language_quality LLM evaluation failed for %s", responses)

        cases = Path(cases_path) if cases_path else None
        return agentic_scoring.score_responses_file(responses, output, cases)

    def evaluate_language_quality(
        self,
        responses_path: str,
        *,
        enable_length: bool = True,
        enable_diversity: bool = True,
        enable_llm: bool = True,
        low_threshold: Optional[float] = None,
        high_threshold: Optional[float] = None,
        similarity_threshold: Optional[float] = None,
        lq_workers: Optional[int] = None,
        raw_log_path: Optional[str] = None,
        show_progress: bool = True,
    ) -> dict[str, Any]:
        from src.evaluators import dialogue_quality

        judge_chat = None
        if enable_llm:
            judge_cfg = self.config.get("agentic_user_model") or {}
            if not judge_cfg:
                raise ValueError("evaluate_language_quality(enable_llm=True) requires agentic_user_model")
            timeout = float((self.config.get("concurrency") or {}).get("timeout", 60))
            judge_model = LiteLLMModel(
                {
                    **judge_cfg,
                    "name": judge_cfg.get("name") or "agentic_user",
                    "timeout": timeout,
                },
                role="user",
                slot_key="agentic_user",
            )
            judge_chat = judge_model.chat_with_meta

        if lq_workers is None:
            lq_workers = int((self.config.get("concurrency") or {}).get("lq_workers", 1))

        kwargs: dict[str, Any] = {
            "enable_length": enable_length,
            "enable_diversity": enable_diversity,
            "enable_llm": enable_llm,
            "judge_chat": judge_chat,
            "lq_workers": lq_workers,
            "concurrency_config": self.config.get("concurrency") or {},
            "show_progress": show_progress,
        }
        if low_threshold is not None:
            kwargs["low_threshold"] = float(low_threshold)
        if high_threshold is not None:
            kwargs["high_threshold"] = float(high_threshold)
        if similarity_threshold is not None:
            kwargs["similarity_threshold"] = float(similarity_threshold)
        if raw_log_path is not None:
            kwargs["raw_log_path"] = Path(raw_log_path)
        return dialogue_quality.evaluate_dialogue_file(Path(responses_path), **kwargs)

    def evolve_agentic(
        self,
        *,
        cases_file: str,
        output_dir: str,
        run_dirs: Optional[list[str]] = None,
        source_dir: Optional[str] = None,
        responses: Optional[list[str]] = None,
        scores: Optional[list[str]] = None,
        evolution_id: Optional[str] = None,
        parent_dataset: Optional[str] = None,
        dry_run: bool = False,
        sample_cases: Optional[int] = None,
        workers: Optional[int] = None,
    ) -> dict[str, Any]:
        from src.evolution import evolve_agentic_cases

        chat = None if dry_run else self._evolution_chat()
        concurrency = workers
        if concurrency is None:
            concurrency = int((self.config.get("concurrency") or {}).get("evolution_workers", 1))
        result = evolve_agentic_cases(
            cases_file=cases_file,
            output_dir=output_dir,
            run_dirs=run_dirs,
            source_dir=source_dir,
            responses=responses,
            scores=scores,
            evolution_id=evolution_id,
            parent_dataset=parent_dataset,
            dry_run=dry_run,
            sample_cases=sample_cases,
            workers=concurrency,
            chat=chat,
        )
        return {
            "output_dir": str(result.output_dir),
            "cases_file": str(result.cases_file) if result.cases_file else None,
            "manifest_file": str(result.manifest_file) if result.manifest_file else None,
            "lineage_file": str(result.lineage_file) if result.lineage_file else None,
            "bundles_file": str(result.bundles_file) if result.bundles_file else None,
            "summaries_file": str(result.summaries_file) if result.summaries_file else None,
            "updates_file": str(result.updates_file) if result.updates_file else None,
            "failures_file": str(result.failures_file) if result.failures_file else None,
            "report_file": str(result.report_file),
            "summary": result.summary,
        }

    def validate_evolved_data(self, cases_file: str, manifest_file: Optional[str] = None) -> list[str]:
        from src.evolution import validate_evolved_dataset

        return validate_evolved_dataset(cases_file, manifest_file)

    def _evolution_chat(self) -> Any:
        timeout = float((self.config.get("concurrency") or {}).get("timeout", 60))
        model_cfg = dict(self.config.get("evolution_model") or self.config.get("agentic_user_model") or {})
        if not model_cfg:
            raise ValueError("evolve-agentic requires evolution_model or agentic_user_model in config.yaml")
        model = LiteLLMModel(
            {**model_cfg, "timeout": timeout},
            role="user",
            slot_key="evolution",
        )

        def _chat(system_prompt: str, messages: list[dict[str, str]]) -> str:
            meta = model.chat_with_meta(system_prompt, messages)
            content = str(meta.get("content") or "").strip()
            if content:
                return content
            return str(meta.get("reasoning_content") or "")

        return _chat


def _hash_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
