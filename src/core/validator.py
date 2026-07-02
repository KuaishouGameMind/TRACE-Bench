from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.core.config_loader import config_dir, load_config
from src.core.model_env import apply_model_env_to_config
from src.core.prompt_resource_verifier import verify_prompt_resources
from src.core.prompt_store import DEFAULT_PROMPT_ROOT


class ConfigValidator:
    def validate(self, config_path: str) -> list[str]:
        try:
            config = load_config(config_path)
        except Exception as exc:  # noqa: BLE001
            return [f"load_config failed: {exc}"]

        root = config_dir(config_path)
        errors: list[str] = []
        resolved_models = self._resolved_model_configs(config)
        errors.extend(self._check_required_fields(config))
        errors.extend(self._check_target_model(resolved_models[0][1]))
        errors.extend(self._check_agentic_model(resolved_models[1][1]))
        errors.extend(self._check_evolution_model(config, resolved_models[2][1]))
        errors.extend(self._check_paths(config, root))
        errors.extend(self._check_prompt_resources(config, root))
        errors.extend(self._check_agentic_config(config))
        errors.extend(self._check_agentic_cases(config, root))
        return errors

    def endpoint_diagnostics(self, config_path: str) -> tuple[list[str], list[str]]:
        config = load_config(config_path)
        rows: list[str] = ["endpoint checks skipped: validate-config only checks local structure and resources"]
        conc = config.get("concurrency") or {}
        rows.append(
            "concurrency: "
            f"agentic_multi_turn_workers={conc.get('agentic_multi_turn_workers', 4)}, "
            f"lq_workers={conc.get('lq_workers', 1)}, "
            f"evolution_workers={conc.get('evolution_workers', 1)}, "
            f"timeout={conc.get('timeout', 60)}, retry={conc.get('retry', 3)}"
        )
        for label, cfg in self._resolved_model_configs(config):
            provider = str(cfg.get("litellm_provider") or "").strip() or "<default>"
            model = str(cfg.get("model") or "").strip() or "<empty>"
            base_url = str(cfg.get("base_url") or "").strip() or "<provider default>"
            rows.append(f"{label}: provider={provider}, model={model}, base_url={base_url}")
        return rows, []

    def _resolved_model_configs(
        self,
        config: dict[str, Any],
    ) -> list[tuple[str, dict[str, Any]]]:
        timeout = float((config.get("concurrency") or {}).get("timeout", 60))
        target_cfg = dict(config.get("target_model") or {})
        user_cfg = dict(config.get("agentic_user_model") or {})
        evolution_cfg = dict(config.get("evolution_model") or user_cfg)
        target = apply_model_env_to_config({**target_cfg, "timeout": timeout}, "target", "target")
        user = apply_model_env_to_config({**user_cfg, "timeout": timeout}, "user", "agentic_user")
        evolution = apply_model_env_to_config({**evolution_cfg, "timeout": timeout}, "user", "evolution")
        return [
            ("target", target),
            ("agentic_user", user),
            ("evolution", evolution),
        ]

    def _check_required_fields(self, config: dict[str, Any]) -> list[str]:
        errors: list[str] = []
        for key in ("target_model", "agentic_user_model"):
            if key not in config:
                errors.append(f"Missing top-level config key: {key}")
        return errors

    def _check_target_model(self, config: dict[str, Any]) -> list[str]:
        errors: list[str] = []
        if not isinstance(config, dict) or not config:
            return ["target_model must be a non-empty object"]
        if not str(config.get("model") or "").strip():
            errors.append("target_model.model must be set explicitly or via TARGET_MODEL / MODEL_NAME")
        prompt_limit = config.get("prompt_limit")
        if prompt_limit is not None and not isinstance(prompt_limit, bool):
            errors.append("target_model.prompt_limit must be bool")
        return errors

    def _check_agentic_model(self, config: dict[str, Any]) -> list[str]:
        if not isinstance(config, dict) or not config:
            return ["agentic_user_model must be a non-empty object"]
        if not str(config.get("model") or "").strip():
            return ["agentic_user_model.model must be set explicitly or via AGENTIC_USER_MODEL / EVOLUTION_MODEL / MODEL_NAME"]
        return []

    def _check_evolution_model(self, config: dict[str, Any], resolved: dict[str, Any]) -> list[str]:
        if "evolution_model" not in config:
            return []
        model_cfg = config.get("evolution_model") or {}
        if not isinstance(model_cfg, dict) or not model_cfg:
            return ["evolution_model must be a non-empty object when set"]
        if not str(resolved.get("model") or "").strip():
            return ["evolution_model.model must be set explicitly or inherited from agentic_user_model"]
        return []

    def _check_paths(self, config: dict[str, Any], root: Path) -> list[str]:
        paths = config.get("paths") or {}
        rel = paths.get("agentic_cases") or "data/agentic/agentic_200.jsonl"
        path = root / rel
        if not (path.is_file() or path.is_dir()):
            return [f"paths.agentic_cases missing: {path}"]
        return []

    def _prompt_root(self, config: dict[str, Any], root: Path) -> Path:
        prompts = config.get("prompts") or {}
        if not isinstance(prompts, dict):
            prompts = {}
        prompt_root_raw = str(prompts.get("root") or DEFAULT_PROMPT_ROOT).strip()
        prompt_root = Path(prompt_root_raw)
        if not prompt_root.is_absolute():
            if prompt_root_raw == DEFAULT_PROMPT_ROOT:
                return Path(DEFAULT_PROMPT_ROOT)
            return root / prompt_root
        return prompt_root

    def _check_prompt_resources(self, config: dict[str, Any], root: Path) -> list[str]:
        prompt_root = self._prompt_root(config, root)
        _, errors = verify_prompt_resources(prompt_root)
        return errors

    def _check_agentic_config(self, config: dict[str, Any]) -> list[str]:
        errors: list[str] = []
        agentic_cfg = config.get("agentic") or {}
        if agentic_cfg and not isinstance(agentic_cfg, dict):
            return ["agentic must be an object"]
        max_turns = agentic_cfg.get("max_turns")
        if max_turns is not None:
            try:
                if int(max_turns) < 1:
                    errors.append("agentic.max_turns must be >= 1")
            except (TypeError, ValueError):
                errors.append("agentic.max_turns must be integer >= 1")
        if "target_response_truncation" in agentic_cfg:
            errors.append("agentic.target_response_truncation is not supported")
        if "multi_turn" in config:
            errors.append("multi_turn config is legacy and should be removed")
        if "target_models" in config:
            errors.append("target_models is legacy; use target_model")
        if "benchmark_batch" in config:
            errors.append("benchmark_batch is not supported in the single-target config")
        if "target_model_key" in agentic_cfg:
            errors.append("agentic.target_model_key is not supported in the single-target config")
        return errors

    def _check_agentic_cases(self, config: dict[str, Any], root: Path) -> list[str]:
        paths = config.get("paths") or {}
        rel = paths.get("agentic_cases") or "data/agentic/agentic_200.jsonl"
        agentic_path = root / rel
        files = sorted(agentic_path.glob("*.jsonl")) if agentic_path.is_dir() else [agentic_path]
        errors: list[str] = []
        for file_path in files:
            if not file_path.is_file():
                errors.append(f"Agentic cases missing: {file_path}")
                continue
            for i, line in enumerate(file_path.read_text(encoding="utf-8").splitlines(), 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError as exc:
                    errors.append(f"{file_path} line {i} invalid JSON: {exc}")
                    continue
                for field in ("id", "source", "character_system_prompt", "user_system_prompt"):
                    if not str(obj.get(field) or "").strip():
                        errors.append(f"{file_path} line {i} missing field: {field}")
                if not str(obj.get("category") or obj.get("dimension") or "").strip():
                    errors.append(f"{file_path} line {i} missing field: category")
                metadata = obj.get("metadata")
                plan = metadata.get("prebuilt_test_plan") if isinstance(metadata, dict) else None
                if not isinstance(plan, list) or not plan:
                    errors.append(f"{file_path} line {i} missing non-empty metadata.prebuilt_test_plan")
        return errors
