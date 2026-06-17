from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv


def load_config(config_path: str) -> dict[str, Any]:
    """Load YAML, replace ${VAR} / ${VAR:default}, and load .env."""
    cfg_path = Path(config_path).resolve()
    env_path = cfg_path.parent / ".env"
    if env_path.exists():
        load_dotenv(env_path)
    else:
        load_dotenv()

    raw = cfg_path.read_text(encoding="utf-8")

    def replace_env_var(match: re.Match[str]) -> str:
        var_expr = match.group(1)
        if ":" in var_expr:
            var_name, default = var_expr.split(":", 1)
            var_name, default = var_name.strip(), default.strip()
        else:
            var_name, default = var_expr.strip(), None
        value = os.environ.get(var_name)
        if value is None:
            if default is not None:
                return default
            raise ValueError(
                f"Environment variable '{var_name}' not found. "
                "Set it in .env or system environment."
            )
        return value

    resolved = re.sub(r"\$\{([^}]+)\}", replace_env_var, raw)
    data = yaml.safe_load(resolved)
    if data is None:
        return {}
    return data


def config_dir(config_path: str) -> Path:
    return Path(config_path).resolve().parent
