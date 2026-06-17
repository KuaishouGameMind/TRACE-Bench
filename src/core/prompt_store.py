from __future__ import annotations

from pathlib import Path
from string import Formatter
from typing import Any

from src.core.bundled_prompts import bundled_prompt_value


DEFAULT_PROMPT_ROOT = "bundled"
DEFAULT_PROMPT_LANGUAGE = "en"

_GLOBAL_STORE: "PromptStore | None" = None


class PromptStore:
    def __init__(
        self,
        root: Path | None = None,
        language: str = DEFAULT_PROMPT_LANGUAGE,
        *,
        use_bundled: bool = True,
    ) -> None:
        self.root = root
        self.language = str(language or DEFAULT_PROMPT_LANGUAGE).strip() or DEFAULT_PROMPT_LANGUAGE
        self.use_bundled = bool(use_bundled)
        self.base_dir = self.root / self.language if self.root is not None else None
        self._text_cache: dict[Path, str] = {}
        self._json_cache: dict[Path, Any] = {}

    @classmethod
    def from_config(cls, config: dict[str, Any], config_root: Path) -> "PromptStore":
        prompt_cfg = config.get("prompts") or {}
        if not isinstance(prompt_cfg, dict):
            prompt_cfg = {}
        language = str(prompt_cfg.get("language") or DEFAULT_PROMPT_LANGUAGE).strip()
        if not prompt_cfg.get("root"):
            return cls(root=None, language=language, use_bundled=True)
        root_raw = str(prompt_cfg.get("root") or "").strip()
        if root_raw == DEFAULT_PROMPT_ROOT:
            return cls(root=None, language=language, use_bundled=True)
        root = Path(root_raw)
        if not root.is_absolute():
            root = config_root / root
        return cls(root=root, language=language, use_bundled=False)

    def text(self, key: str, **variables: Any) -> str:
        if self.use_bundled:
            template = str(bundled_prompt_value(self.language, key)).rstrip("\n")
            return _SafeFormatter().format(template, **variables)
        path = self._resolve_text_path(key)
        template = self._read_text(path)
        return _SafeFormatter().format(template, **variables)

    def json(self, key: str) -> Any:
        if self.use_bundled:
            return bundled_prompt_value(self.language, key)
        path = self._resolve_path(key, ".json")
        if path not in self._json_cache:
            import json

            self._json_cache[path] = json.loads(path.read_text(encoding="utf-8"))
        return self._json_cache[path]

    def format_value(self, template: str, **variables: Any) -> str:
        return _SafeFormatter().format(template, **variables)

    def _read_text(self, path: Path) -> str:
        if path not in self._text_cache:
            self._text_cache[path] = path.read_text(encoding="utf-8").rstrip("\n")
        return self._text_cache[path]

    def _resolve_text_path(self, key: str) -> Path:
        for suffix in (".md", ".txt"):
            path = self._resolve_path(key, suffix, must_exist=False)
            if path.exists():
                return path
        raise FileNotFoundError(
            f"Prompt text not found for key={key!r} under {self.base_dir}"
        )

    def _resolve_path(self, key: str, suffix: str, *, must_exist: bool = True) -> Path:
        rel = Path(*key.split("."))
        path = self.base_dir / rel.with_suffix(suffix)
        if must_exist and not path.is_file():
            raise FileNotFoundError(f"Prompt not found: {path}")
        return path


class _SafeFormatter(Formatter):
    def get_value(self, key: Any, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
        if isinstance(key, str):
            if key not in kwargs:
                raise KeyError(f"Missing prompt variable: {key}")
            return kwargs[key]
        return super().get_value(key, args, kwargs)


def set_prompt_store(store: PromptStore) -> None:
    global _GLOBAL_STORE
    _GLOBAL_STORE = store


def get_prompt_store() -> PromptStore:
    if _GLOBAL_STORE is None:
        return PromptStore(language=DEFAULT_PROMPT_LANGUAGE, use_bundled=True)
    return _GLOBAL_STORE


def configure_prompt_store(config: dict[str, Any], config_root: Path) -> PromptStore:
    store = PromptStore.from_config(config, config_root)
    set_prompt_store(store)
    return store
