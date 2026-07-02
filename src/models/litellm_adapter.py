from __future__ import annotations

import json
import re
from typing import Any, Literal

from litellm import completion

from src.core.model_env import apply_model_env_to_config
from src.core.text_tags import strip_reasoning_tags

Role = Literal["target", "user"]


class LiteLLMModel:
    _THINKING_PATTERNS = (
        r"^\s*(思考|分析|推理|步骤|先|然后|最后)[:：]",
        r"(用户要求|我的任务|我需要|让我|先分析)",
        r"(\d+\.\s+\*\*|步骤\s*\d+|Step\s*\d+)",
    )
    _QWEN_TOOL_CALL_RE = re.compile(r"<tool_call>(.*?)</tool_call>", flags=re.S | re.I)
    _QWEN_FUNCTION_RE = re.compile(r"<function=([^>]+)>(.*?)</function>", flags=re.S | re.I)
    _QWEN_PARAMETER_RE = re.compile(r"<parameter=([^>]+)>(.*?)</parameter>", flags=re.S | re.I)
    # Covers both ```` and the Qwen3/HER ``<thinking>...</thinking>`` variant.
    _THINK_BLOCK_RE = re.compile(r"<think(?:ing)?>.*?</think(?:ing)?>", flags=re.S | re.I)
    _REASON_BLOCK_RE = re.compile(r"<reason>.*?</reason>", flags=re.S | re.I)

    @staticmethod
    def _normalize_content(raw: Any) -> str:
        """Support different gateway content formats (str / list[parts] / None)."""
        if isinstance(raw, str):
            return raw
        if isinstance(raw, list):
            parts: list[str] = []
            for item in raw:
                if isinstance(item, str):
                    parts.append(item)
                elif isinstance(item, dict):
                    txt = item.get("text")
                    if isinstance(txt, str) and txt:
                        parts.append(txt)
            return "\n".join(p for p in parts if p)
        return ""

    @classmethod
    def _looks_like_thinking_trace(cls, text: str) -> bool:
        t = (text or "").strip()
        if not t:
            return False
        for p in cls._THINKING_PATTERNS:
            if re.search(p, t, flags=re.I | re.M):
                return True
        # Long list-style explanations are usually thinking traces
        if t.count("\n") >= 3 and ("用户" in t or "任务" in t or "分析" in t):
            return True
        return False

    @staticmethod
    def _parse_jsonish_value(raw: str) -> Any:
        value = (raw or "").strip()
        if not value:
            return ""
        try:
            return json.loads(value)
        except (json.JSONDecodeError, TypeError):
            return value

    @classmethod
    def _parse_qwen_text_tool_calls(cls, content: str) -> tuple[str, list[dict[str, Any]]]:
        text = content or ""
        parsed: list[dict[str, Any]] = []
        for idx, tool_match in enumerate(cls._QWEN_TOOL_CALL_RE.finditer(text), start=1):
            tool_body = tool_match.group(1)
            fn_match = cls._QWEN_FUNCTION_RE.search(tool_body)
            if not fn_match:
                continue
            name = fn_match.group(1).strip()
            fn_body = fn_match.group(2)
            args: dict[str, Any] = {}
            for param_match in cls._QWEN_PARAMETER_RE.finditer(fn_body):
                key = param_match.group(1).strip()
                args[key] = cls._parse_jsonish_value(param_match.group(2))
            parsed.append({
                "id": f"qwen_text_tool_call_{idx}",
                "name": name,
                "arguments": args,
                "raw_text": tool_match.group(0),
            })
        if not parsed:
            return content, []
        visible = cls._QWEN_TOOL_CALL_RE.sub("", text)
        # Strip think/thinking/reason blocks (incl. orphan tags) via the shared
        # helper so the Qwen3/HER ``<thinking>`` variant is handled consistently.
        visible, _, _ = strip_reasoning_tags(visible)
        visible = visible.strip()
        return visible, parsed

    def __init__(
        self,
        config: dict[str, Any],
        *,
        role: Role = "target",
        slot_key: str = "",
    ):
        sk = slot_key or "default"
        cfg = apply_model_env_to_config(config, role, sk)
        self.api_base = str(cfg.get("base_url") or "").strip()
        self.api_key = str(cfg.get("api_key") or "").strip()
        self.timeout = float(cfg.get("timeout", 60))
        self.custom_llm_provider = str(cfg.get("litellm_provider") or "").strip()
        self.model = str(cfg.get("model") or "").strip()
        if not self.model:
            raise ValueError(
                f"Missing model for role={role}; set it in config or provide TARGET_MODEL / AGENTIC_USER_MODEL / EVOLUTION_MODEL / MODEL_NAME"
            )
        self.name = str(cfg.get("name") or self.model)
        self.default_params = dict(cfg.get("params") or {})

    def _completion(self, messages: list[dict[str, Any]], **kwargs: Any) -> Any:
        params = dict(self.default_params)
        params.update(kwargs)
        call_kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "timeout": self.timeout,
        }
        if self.api_base:
            call_kwargs["api_base"] = self.api_base
        if self.api_key:
            call_kwargs["api_key"] = self.api_key
        if self.custom_llm_provider:
            call_kwargs["custom_llm_provider"] = self.custom_llm_provider
        return completion(
            **call_kwargs,
            **params,
        )

    def chat(self, system_prompt: str, messages: list[dict[str, str]]) -> str:
        out = self.chat_with_meta(system_prompt, messages)
        return str(out["content"])

    def chat_with_tools(
        self,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict | None = "auto",
    ) -> dict[str, Any]:
        """Tool-calling chat interface. Returns content + tool_calls + tokens.

        Elements in messages can be in standard OpenAI message format (including tool_call / tool role).
        """
        full_messages: list[dict[str, Any]] = []
        if system_prompt is not None and str(system_prompt).strip():
            full_messages.append({"role": "system", "content": system_prompt})
        full_messages.extend(messages)

        kwargs: dict[str, Any] = {}
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = tool_choice

        response = self._completion(full_messages, **kwargs)
        choices = getattr(response, "choices", None)
        if not choices:
            raise ValueError("chat_with_tools returned empty choices")
        ch0 = choices[0]
        msg = getattr(ch0, "message", None)
        if msg is None:
            raise ValueError("chat_with_tools: first choice has no message")

        content = self._normalize_content(getattr(msg, "content", None))
        reasoning_content = self._normalize_content(
            getattr(msg, "reasoning_content", None) or getattr(msg, "reasoning", None)
        )
        # Some gateways put the actual text in reasoning_content
        if not str(content).strip():
            if reasoning_content and not self._looks_like_thinking_trace(reasoning_content):
                content = reasoning_content

        raw_tool_calls = getattr(msg, "tool_calls", None)
        parsed_tool_calls: list[dict[str, Any]] = []
        if raw_tool_calls:
            for tc in raw_tool_calls:
                fn = getattr(tc, "function", None)
                if fn is None:
                    continue
                args_str = getattr(fn, "arguments", "{}")
                try:
                    args_obj = json.loads(args_str)
                except (json.JSONDecodeError, TypeError):
                    args_obj = args_str
                parsed_tool_calls.append({
                    "id": getattr(tc, "id", ""),
                    "name": getattr(fn, "name", ""),
                    "arguments": args_obj,
                })
        if not parsed_tool_calls and "<tool_call>" in content:
            content, parsed_tool_calls = self._parse_qwen_text_tool_calls(content)

        usage = response.usage
        tokens = {
            "prompt": usage.prompt_tokens if usage else 0,
            "completion": usage.completion_tokens if usage else 0,
        }
        return {
            "content": content,
            "reasoning_content": reasoning_content,
            "tool_calls": parsed_tool_calls,
            "tokens": tokens,
            "finish_reason": getattr(ch0, "finish_reason", ""),
        }

    def chat_with_meta(
        self, system_prompt: str, messages: list[dict[str, str]]
    ) -> dict[str, Any]:
        full_messages: list[dict[str, str]] = []
        if system_prompt is not None and str(system_prompt).strip():
            full_messages.append({"role": "system", "content": system_prompt})
        full_messages.extend(messages)
        response = self._completion(full_messages)
        choices = getattr(response, "choices", None)
        if choices is None:
            raise ValueError("chat completion response.choices is None")
        if len(choices) == 0:
            raise ValueError("chat completion returned empty choices")
        ch0 = choices[0]
        msg = getattr(ch0, "message", None)
        reasoning_content = ""
        if msg is None:
            # Handle field differences across gateways to avoid NoneType subscript/attribute access
            content = (getattr(ch0, "text", None) or "") or ""
        else:
            content = self._normalize_content(getattr(msg, "content", None))
            reasoning_content = self._normalize_content(
                getattr(msg, "reasoning_content", None) or getattr(msg, "reasoning", None)
            )
            # If the actual content is empty, try to extract it from reasoning_content:
            # Some reasoning models/gateways put the final output inside reasoning_content
            # (especially when thinking_token_budget is insufficient and content gets truncated,
            # or the server doesn't separate the two fields).
            if not str(content).strip() and reasoning_content:
                # Prefer the JSON object at the end of reasoning_content (actual content is usually at the end)
                last_brace = reasoning_content.rfind("}")
                first_brace = reasoning_content.rfind("{", 0, last_brace + 1) if last_brace >= 0 else -1
                if first_brace >= 0 and last_brace > first_brace:
                    content = reasoning_content[first_brace:last_brace + 1].strip()
                elif not self._looks_like_thinking_trace(reasoning_content):
                    # No JSON structure but it doesn't look like a pure thinking trace, use the whole segment as content
                    content = reasoning_content
        usage = response.usage
        tokens = {
            "prompt": usage.prompt_tokens if usage else 0,
            "completion": usage.completion_tokens if usage else 0,
        }
        return {"content": content, "reasoning_content": reasoning_content, "tokens": tokens}
