"""LiteLLM model environment resolution.

TRACE BENCH keeps provider-specific model options in ``config.yaml`` and
passes them through to LiteLLM. This module only applies project-level env
overrides when present; provider-native env vars remain LiteLLM's concern.
"""
from __future__ import annotations

import os
from typing import Any, Literal

Role = Literal["target", "user"]


def _slot_env_suffix(slot_key: str) -> str:
    return slot_key.replace("-", "_").upper()


def apply_model_env_to_config(
    cfg: dict[str, Any],
    role: Role,
    slot_key: str,
) -> dict[str, Any]:
    """Merge yaml config with optional TRACE BENCH env overrides.

    ``OPENAI_*`` names are kept for OpenAI-compatible endpoints. Generic
    ``LITELLM_*`` names are also accepted for provider-neutral configs.
    """
    out = dict(cfg)
    suf = _slot_env_suffix(slot_key)
    if role == "target":
        out["base_url"] = (
            os.environ.get(f"OPENAI_BASE_URL_{suf}")
            or os.environ.get("OPENAI_BASE_URL")
            or os.environ.get("LITELLM_BASE_URL")
            or out.get("base_url")
            or ""
        )
        out["model"] = (
            os.environ.get(f"TARGET_MODEL_{suf}")
            or os.environ.get("TARGET_MODEL")
            or os.environ.get(f"MODEL_NAME_{suf}")
            or os.environ.get("MODEL_NAME")
            or out.get("model")
        )
        out["api_key"] = (
            os.environ.get(f"OPENAI_API_KEY_{suf}")
            or os.environ.get("OPENAI_API_KEY")
            or os.environ.get("LITELLM_API_KEY")
            or out.get("api_key")
            or ""
        )
    elif role == "user":
        is_agentic_user = suf == "AGENTIC_USER"
        is_evolution = suf == "EVOLUTION"
        out["base_url"] = (
            os.environ.get("AGENTIC_USER_BASE_URL") if is_agentic_user else None
        ) or (
            os.environ.get("EVOLUTION_BASE_URL") if is_evolution else None
        ) or (
            os.environ.get(f"USER_BASE_URL_{suf}")
            or os.environ.get("USER_BASE_URL")
            or os.environ.get(f"OPENAI_BASE_URL_{suf}")
            or os.environ.get("OPENAI_BASE_URL")
            or os.environ.get("LITELLM_BASE_URL")
            or out.get("base_url")
            or ""
        )
        out["model"] = (
            os.environ.get("AGENTIC_USER_MODEL") if is_agentic_user else None
        ) or (
            os.environ.get("EVOLUTION_MODEL") if is_evolution else None
        ) or (
            os.environ.get(f"USER_MODEL_{suf}")
            or os.environ.get("USER_MODEL")
            or os.environ.get(f"TARGET_MODEL_{suf}")
            or os.environ.get("TARGET_MODEL")
            or os.environ.get(f"MODEL_NAME_{suf}")
            or os.environ.get("MODEL_NAME")
            or out.get("model")
        )
        out["api_key"] = (
            os.environ.get("AGENTIC_USER_API_KEY") if is_agentic_user else None
        ) or (
            os.environ.get("EVOLUTION_API_KEY") if is_evolution else None
        ) or (
            os.environ.get(f"USER_API_KEY_{suf}")
            or os.environ.get("USER_API_KEY")
            or os.environ.get(f"OPENAI_API_KEY_{suf}")
            or os.environ.get("OPENAI_API_KEY")
            or os.environ.get("LITELLM_API_KEY")
            or out.get("api_key")
            or ""
        )
    return out
