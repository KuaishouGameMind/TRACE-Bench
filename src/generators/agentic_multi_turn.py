from __future__ import annotations

import json
import itertools
import logging
import re
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable

from tqdm import tqdm
from tenacity import Retrying, retry_if_exception_type, stop_after_attempt, wait_exponential

from src.core.prompt_store import get_prompt_store
from src.core.types import Response, TestCase
from src.generators.agentic_tools import openai_tool_from_resource, validate_tool_arguments
from src.generators.base import BaseGenerator, apply_prompt_limit
from src.models.litellm_adapter import LiteLLMModel

logger = logging.getLogger(__name__)


@dataclass
class _InitialDialogue:
    """Normalized dialogue state before the agentic loop starts."""

    max_turns: int | None
    preset_user_turns: list[str]
    dialogue: list[dict[str, str]]

TODO_ATTEMPT_THRESHOLD = 3


def _agent_tools() -> list[dict[str, Any]]:
    store = get_prompt_store()
    return [
        openai_tool_from_resource(store.json("tools.todo_list")),
        openai_tool_from_resource(store.json("tools.finish_conversation")),
    ]


def _runtime_message(key: str, **variables: Any) -> str:
    store = get_prompt_store()
    messages = store.json("generators.agentic_runtime_messages")
    template = str(messages[key])
    return store.format_value(template, **variables)


def _format_transcript_for_user(dialogue: list[dict[str, str]]) -> str:
    lines: list[str] = []
    for message in dialogue:
        role = str(message.get("role") or "").strip()
        content = str(message.get("content") or "").strip()
        if not content:
            continue
        label = "roleplay character" if role == "assistant" else "User" if role == "user" else role
        lines.append(f"{label}: {content}")
    return "\n".join(lines)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _infer_prompt_scope(test_case: TestCase) -> str:
    metadata = getattr(test_case, "metadata", None) or {}
    if isinstance(metadata, dict):
        explicit = str(metadata.get("prompt_scope") or "").strip()
        if explicit:
            return explicit
    return "roleplay"


def _safe_tokens(result: dict[str, Any]) -> dict[str, int]:
    raw = result.get("tokens") or {}
    if not isinstance(raw, dict):
        return {"prompt": 0, "completion": 0}
    return {
        "prompt": int(raw.get("prompt") or 0),
        "completion": int(raw.get("completion") or 0),
    }


def _tool_result_message(tool_call_id: str, content: str) -> dict[str, Any]:
    return {
        "role": "tool",
        "tool_call_id": tool_call_id,
        "content": content,
    }


def _parse_agent_message_with_reason(
    content: str,
    reasoning_content: str = "",
) -> tuple[str, str, bool]:
    text = str(content or "").strip()
    reasoning_parts: list[str] = []
    if reasoning_content:
        reasoning_parts.append(str(reasoning_content).strip())
    text, extracted_reasoning, extracted = _strip_private_reasoning(text)
    if extracted_reasoning:
        reasoning_parts.append(extracted_reasoning)
    reason_match = re.search(r"<reason>(.*?)</reason>", text, flags=re.S | re.I)
    message_match = re.search(r"<message>(.*?)</message>", text, flags=re.S | re.I)
    if message_match:
        reason = reason_match.group(1).strip() if reason_match else ""
        if reason:
            reasoning_parts.append(reason)
        message = _clean_public_message(message_match.group(1))
        return message, "\n\n".join(x for x in reasoning_parts if x), True
    if reason_match:
        reason = reason_match.group(1).strip()
        if reason:
            reasoning_parts.append(reason)
        message = re.sub(r"<reason>.*?</reason>", "", text, flags=re.S | re.I).strip()
        message = _clean_public_message(message)
        if message:
            return message, "\n\n".join(x for x in reasoning_parts if x), True
        return "", "\n\n".join(x for x in reasoning_parts if x), True
    text = _clean_public_message(text)
    return text, "\n\n".join(x for x in reasoning_parts if x), bool(reasoning_parts) or extracted


def _strip_private_reasoning(content: str) -> tuple[str, str, bool]:
    text = str(content or "")
    reasoning_parts: list[str] = []
    extracted = False
    for tag in ("think", "reason"):
        block_re = re.compile(rf"<{tag}>(.*?)</{tag}>", flags=re.S | re.I)
        while True:
            match = block_re.search(text)
            if not match:
                break
            reason = match.group(1).strip()
            if reason:
                reasoning_parts.append(reason)
            text = text[: match.start()] + text[match.end() :]
            extracted = True
        close_re = re.compile(rf"</{tag}>", flags=re.I)
        while True:
            match = close_re.search(text)
            if not match:
                break
            reason = text[: match.start()].strip()
            if reason:
                reasoning_parts.append(reason)
            text = text[match.end() :]
            extracted = True
        open_re = re.compile(rf"<{tag}>", flags=re.I)
        match = open_re.search(text)
        if match:
            reason = text[match.end() :].strip()
            if reason:
                reasoning_parts.append(reason)
            text = text[: match.start()]
            extracted = True
    return text.strip(), "\n\n".join(x for x in reasoning_parts if x), extracted


def _clean_public_message(content: str) -> str:
    text, _, _ = _strip_private_reasoning(str(content or ""))
    text = re.sub(r"</?(?:think|reason)>", "", text, flags=re.I)
    text = re.sub(r"^公开台词[:：]\s*", "", text).strip()
    return text


# Heuristic: detect whether the Agentic User's internal reasoning has leaked into
# the public content. Trigger: the remote vLLM reasoning_parser is occasionally
# unstable; long thinking text is not separated into the message.reasoning field,
# returned as raw content without <think>/<reason> tags. Public user lines are
# typically 4-30 characters; content containing reasoning vocabulary or structural
# patterns is treated as leaked.
_LEAK_REASONING_KEYWORDS = re.compile(
    r"(roleplay character[\s\u3000]|todo[_\s]|测试点|测试项|(?:^|[^a-z])(?:completed|in_progress|pending|abandoned)\b|"
    r"attempt_count|当前\s*todo|当前对话|当前已完成|让我看看|让我想想|让我分析|"
    r"我需要(?:测试|分析|继续|检查|看看|更新)|本轮(?:需要|对话|测试)|系统提示|"
    r"接下来(?:可以|需要|测试)|根据(?:todo|当前|对话)|目前\s*(?:已|还|的))",
    re.I,
)
_LEAK_TODO_ID_PATTERN = re.compile(
    r"\b(identity|personality|behavior|speech|knowledge|relationship|scene|style|appearance|defect|"
    r"limitation|background|privacy|profession|capability|trait|emotion|motivation)_[a-z][a-z0-9_]+",
    re.I,
)


def _looks_like_leaked_reasoning(content: str) -> bool:
    """Determine whether content is Agentic User internal reasoning leaked into the public line.

    Design rationale:
    - Public user lines are typically 4-30 characters; >200 characters is already
      strongly suspicious.
    - Reasoning text characteristics:
      1. Contains todo internal id naming style (identity_xxx / behavior_xxx ...)
      2. Contains reasoning self-talk phrases (e.g., 我需要..., 让我看看...)
      3. Contains todo status words (completed / in_progress / pending)
      4. Multiple line breaks (markdown-style enumeration)
      5. Opens with an observational or analytical tone
    Multiple signals combined -> classified as leaked.
    """
    text = (content or "").strip()
    if len(text) < 200:
        return False
    score = 0
    # Signal 1: contains todo internal id naming (strong signal; almost only reasoning references these)
    if _LEAK_TODO_ID_PATTERN.search(text):
        score += 2
    # Signal 2: contains reasoning keywords
    kw_matches = _LEAK_REASONING_KEYWORDS.findall(text)
    if len(kw_matches) >= 2:
        score += 2
    elif kw_matches:
        score += 1
    # Signal 3: multiple line breaks (markdown-style enumerated lists)
    if text.count("\n") >= 3:
        score += 1
    # Signal 4: opens with an observational or analytical tone
    if re.match(r"^(我需要|让我|当前|接下来|本轮|目前|根据\s*[NtTcC]|系统提示|观察|分析|从对话)", text):
        score += 2
    return score >= 3


def _parse_todo_items(value: object) -> list[dict[str, Any]]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (json.JSONDecodeError, TypeError):
            return []
    if not isinstance(value, list):
        return []
    parsed_items: list[dict[str, Any]] = []
    for item in value:
        if isinstance(item, str):
            try:
                item = json.loads(item)
            except (json.JSONDecodeError, TypeError):
                item = {"content": item}
        if isinstance(item, dict):
            parsed_items.append(dict(item))
    return parsed_items


def _summarize_todo_updates(updates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in updates:
        if not isinstance(item, dict):
            continue
        compact = {
            key: item[key]
            for key in ("operation", "id", "status", "priority", "evidence", "note", "attempted", "attempt_evidence")
            if item.get(key) not in (None, "")
        }
        if compact:
            out.append(compact)
    return out


def _int_value(value: object, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _bool_value(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "y"}
    return bool(value)


def _merge_todo_items(
    current_todos: dict[str, dict[str, Any]],
    updates: list[dict[str, Any]],
    *,
    round_no: int | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    guidance: list[str] = []
    for update in updates:
        todo_id = str(update.get("id") or "").strip()
        if not todo_id:
            content = str(update.get("content") or "").strip()
            if not content:
                continue
            todo_id = f"todo_{len(current_todos) + 1}"
            update["id"] = todo_id
        existing = dict(current_todos.get(todo_id) or {})
        merged = dict(existing)
        existing_status = str(existing.get("status") or "").strip()
        update_status = str(update.get("status") or "").strip()
        attempted = _bool_value(update.get("attempted"))
        attempt_count = max(0, _int_value(existing.get("attempt_count"), 0))
        if attempted:
            last_attempt_round = _int_value(existing.get("last_attempt_round"), 0)
            if round_no is None or last_attempt_round != round_no:
                attempt_count += 1
            merged["attempt_count"] = attempt_count
            if round_no is not None:
                merged["last_attempt_round"] = round_no
            attempt_evidence = str(update.get("attempt_evidence") or "").strip()
            if attempt_evidence:
                merged["last_attempt_evidence"] = attempt_evidence
        else:
            merged.setdefault("attempt_count", attempt_count)
        block_early_abandoned = update_status == "abandoned" and attempt_count < TODO_ATTEMPT_THRESHOLD
        keep_failed_status = existing_status == "failed" and update_status and update_status != "failed"
        for key, value in update.items():
            if key in {"operation", "attempted", "attempt_count", "last_attempt_round", "last_attempt_evidence"}:
                continue
            if key == "attempt_evidence":
                continue
            if keep_failed_status and key in {"status", "evidence"}:
                continue
            if block_early_abandoned and key in {"status", "evidence"}:
                continue
            if value is None:
                continue
            if isinstance(value, str) and not value.strip() and key in merged:
                continue
            merged[key] = value
        final_status = str(merged.get("status") or "").strip()
        if block_early_abandoned:
            guidance.append(
                _runtime_message(
                    "todo_guidance_block_early_abandoned",
                    todo_id=todo_id,
                    attempt_count=attempt_count,
                    attempt_threshold=TODO_ATTEMPT_THRESHOLD,
                )
            )
        elif attempt_count >= TODO_ATTEMPT_THRESHOLD and final_status not in {"completed", "failed"}:
            guidance.append(
                _runtime_message(
                    "todo_guidance_mark_failed_or_abandoned",
                    todo_id=todo_id,
                    attempt_count=attempt_count,
                )
            )
        current_todos[todo_id] = merged
    return [dict(item) for item in current_todos.values()], guidance


def _finish_blockers(current_todos: dict[str, dict[str, Any]]) -> list[dict[str, str]]:
    blockers: list[dict[str, str]] = []
    terminal = {"completed", "failed", "abandoned"}
    if not current_todos:
        return [{"id": "todo_list", "reason": _runtime_message("finish_block_empty_todo")}]
    for todo_id, item in current_todos.items():
        status = str(item.get("status") or "").strip()
        evidence = str(item.get("evidence") or "").strip()
        if status not in terminal:
            blockers.append({
                "id": str(todo_id),
                "reason": _runtime_message(
                    "finish_block_status_nonterminal",
                    status=status or "empty",
                ),
            })
            continue
        if not evidence:
            blockers.append({
                "id": str(todo_id),
                "reason": _runtime_message(
                    "finish_block_missing_evidence_reason",
                    status=status,
                ),
            })
    return blockers


def _finish_block_limit(blockers: list[dict[str, str]]) -> int:
    """How many times to block finish_conversation for current blockers.

    Non-terminal todos need several chances for the agent to finish testing or
    mark a result. Terminal todos missing evidence usually only need one tool
    nudge to add evidence, otherwise we allow the run to exit to avoid loops.
    """

    for blocker in blockers:
        reason = str(blocker.get("reason") or "")
        if "状态仍为" in reason or "status is still" in reason:
            return 3
    return 1


def _finish_block_key(blockers: list[dict[str, str]]) -> str:
    return json.dumps(blockers, ensure_ascii=False, sort_keys=True)


def _finish_block_message(blockers: list[dict[str, str]], attempt: int, limit: int) -> str:
    blocker_text = json.dumps(blockers, ensure_ascii=False, indent=2)
    has_nonterminal = any(
        "状态仍为" in str(item.get("reason") or "") or "status is still" in str(item.get("reason") or "")
        for item in blockers
    )
    store = get_prompt_store()
    if has_nonterminal:
        instruction = store.text("generators.agentic_finish_block_nonterminal").rstrip("\n")
    else:
        instruction = store.text("generators.agentic_finish_block_missing_evidence").rstrip("\n")
    return store.text(
        "generators.agentic_finish_block_message",
        blocker_text=blocker_text,
        attempt=attempt,
        limit=limit,
        instruction=instruction,
    )


def _normalize_initial_dialogue(
    test_case: TestCase,
    *,
    no_max_turns: bool = True,
) -> _InitialDialogue:
    """Build the public dialogue seed and effective max turns for agentic runs."""

    max_turns: int | None = None if no_max_turns else max(1, int(test_case.interaction.max_turns or 20))
    has_fixed_opening = bool(str(getattr(test_case, "first_assistant_message", "") or "").strip())
    if has_fixed_opening and max_turns is not None:
        max_turns = max(1, max_turns - 1)

    preset: list[str] = []
    if getattr(test_case, "preset_user_turns", None):
        preset = [str(x).strip() for x in (test_case.preset_user_turns or []) if str(x).strip()]
        if preset:
            max_turns = min(max_turns, len(preset)) if max_turns is not None else len(preset)

    dialogue: list[dict[str, str]] = [
        {"role": str(m["role"]), "content": str(m["content"])}
        for m in test_case.messages
    ]
    if preset:
        if has_fixed_opening:
            dialogue = [
                {"role": "assistant", "content": str(getattr(test_case, "first_assistant_message") or "").strip()},
                {"role": "user", "content": preset[0]},
            ]
        else:
            dialogue = [{"role": "user", "content": preset[0]}]
    elif not dialogue and test_case.first_user_message:
        dialogue = [{"role": "user", "content": test_case.first_user_message}]

    if not dialogue or dialogue[-1].get("role") != "user":
        raise ValueError(f"{test_case.id}: agentic multi-turn expects messages to end with a user turn")

    return _InitialDialogue(
        max_turns=max_turns,
        preset_user_turns=preset,
        dialogue=dialogue,
    )


def _normalize_tool_arguments(arguments: object) -> dict[str, Any]:
    """Tool arguments may arrive as JSON strings from Qwen-style text calls."""

    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except (json.JSONDecodeError, TypeError):
            return {}
    if isinstance(arguments, dict):
        return arguments
    return {}


def _assistant_message_for_agent(content: str, tool_calls: list[dict[str, Any]]) -> dict[str, Any]:
    """Mirror the assistant tool-call message back into the same-turn tool protocol."""

    assistant_msg: dict[str, Any] = {"role": "assistant"}
    if content:
        assistant_msg["content"] = content
    if tool_calls:
        assistant_msg["tool_calls"] = [
            {
                "id": tc.get("id", ""),
                "type": "function",
                "function": {
                    "name": tc.get("name", ""),
                    "arguments": json.dumps(
                        tc.get("arguments", {}),
                        ensure_ascii=False,
                    ) if isinstance(tc.get("arguments"), dict) else str(tc.get("arguments", "{}")),
                },
            }
            for tc in tool_calls
        ]
    if not content and not tool_calls:
        assistant_msg["content"] = ""
    return assistant_msg


def _agent_response_metadata(
    *,
    prompt_scope: str,
    case_metadata: dict[str, Any],
    finish_reason: str,
    current_todos: dict[str, dict[str, Any]],
    user_reasoning_history: list[dict[str, Any]],
    agent_trace: list[dict[str, Any]],
) -> dict[str, Any]:
    """Keep success and error responses using the same metadata shape."""

    return {
        "agentic": True,
        "prompt_scope": prompt_scope,
        "case_metadata": case_metadata,
        "finish_reason": finish_reason,
        "agentic_final_todos": [dict(item) for item in current_todos.values()],
        "agentic_user_reasoning_history": [dict(item) for item in user_reasoning_history],
        "agentic_trace": agent_trace,
    }


def _format_todo_context_block(current_todos: list[dict[str, Any]]) -> str:
    """Keep the current todo state at the end of the agent message."""

    store = get_prompt_store()
    if current_todos:
        return store.text(
            "generators.agentic_todo_context_existing",
            todo_json=json.dumps(current_todos, ensure_ascii=False, indent=2),
        ) + "\n\n"
    return store.text("generators.agentic_todo_context_empty") + "\n\n"


# ── Generator ─────────────────────────────────────────────────────────────────
class AgenticMultiTurnGenerator(BaseGenerator):
    def __init__(
        self,
        prompt_limit: bool = False,
        max_agent_steps_per_turn: int = 5,
        no_max_turns: bool = True,
        retry: int = 1,
        retry_delay: float = 0.0,
        show_progress: bool = True,
    ) -> None:
        self.prompt_limit = bool(prompt_limit)
        self.max_agent_steps_per_turn = max(2, int(max_agent_steps_per_turn))
        self.no_max_turns = bool(no_max_turns)
        # API-level retry: exponential backoff for each roleplay character/Agent call within the
        # generator, so that a transient network/server glitch does not discard
        # the entire case's progress.
        self.retry = max(1, int(retry))
        self.retry_delay = max(0.0, float(retry_delay))
        self.show_progress: bool = show_progress

    def _call_with_retry(
        self,
        fn: Any,
        *,
        label: str,
        test_id: str,
        round_no: int | str,
    ) -> Any:
        def _before_sleep(state: Any) -> None:
            exc = state.outcome.exception() if state.outcome else None
            logger.warning(
                "agentic %s call failed (test_id=%s round=%s attempt=%s/%s): %s; retrying",
                label, test_id, round_no, state.attempt_number, self.retry, exc,
            )

        for attempt in Retrying(
            stop=stop_after_attempt(self.retry),
            wait=wait_exponential(multiplier=self.retry_delay, min=0),
            retry=retry_if_exception_type(Exception),
            reraise=True,
            before_sleep=_before_sleep,
        ):
            with attempt:
                return fn()
        raise RuntimeError("unreachable retry state")

    def generate(
        self,
        test_case: TestCase,
        target: Any,
        user_agent_model: Any,
        progress_callback: Callable[[str, dict[str, Any]], None] | None = None,
    ) -> Response:
        target_system = (test_case.character_system_prompt or test_case.character.system_prompt or "").strip()
        target_limited_system = apply_prompt_limit(target_system, self.prompt_limit)
        public_user_system = (test_case.user_system_prompt or "").strip()
        if not target_system:
            raise ValueError(f"{test_case.id}: agentic multi-turn requires character_system_prompt")
        if not public_user_system:
            raise ValueError(f"{test_case.id}: agentic multi-turn requires user_system_prompt")

        initial = _normalize_initial_dialogue(
            test_case,
            no_max_turns=self.no_max_turns,
        )
        max_turns = initial.max_turns
        preset = initial.preset_user_turns
        dialogue = initial.dialogue

        start = time.perf_counter()
        total_prompt = 0
        total_completion = 0
        agent_trace: list[dict[str, Any]] = []
        current_todos: dict[str, dict[str, Any]] = {}
        user_reasoning_history: list[dict[str, Any]] = []
        case_metadata = getattr(test_case, "metadata", None) or {}
        if not isinstance(case_metadata, dict):
            case_metadata = {}

        # ── Prebuilt test plan ──
        prebuilt_plan = case_metadata.get("prebuilt_test_plan") or []
        has_prebuilt = False
        if isinstance(prebuilt_plan, list) and prebuilt_plan:
            for item in prebuilt_plan:
                if isinstance(item, dict) and item.get("id"):
                    todo_id = str(item["id"]).strip()
                    current_todos[todo_id] = dict(item)
            if current_todos:
                has_prebuilt = True
                agent_trace.append({
                    "round": 0,
                    "mode": "prebuilt",
                    "action": "prebuilt_test_plan",
                    "todos": [dict(v) for v in current_todos.values()],
                })
        prompt_store = get_prompt_store()
        base_agent_system = prompt_store.text(
            "generators.agentic_user_system_prebuilt"
            if has_prebuilt
            else "generators.agentic_user_system"
        )
        agent_system = self._build_agent_system_prompt(
            base_agent_system=base_agent_system,
            target_system=target_system,
            public_user_system=public_user_system,
        )
        prompt_scope = _infer_prompt_scope(test_case)
        finish_reason = "max_turns_reached"
        turn_iter = itertools.count() if max_turns is None else range(max_turns)
        max_turns_label = "unbounded" if max_turns is None else str(max_turns)

        _show_turn_bar = self.show_progress and not progress_callback
        turn_bar = tqdm(
            turn_iter,
            desc=f"agentic multi-turn {test_case.id}",
            leave=False,
            unit="turn",
            disable=not _show_turn_bar,
            ascii=True,
            file=sys.stdout,
            dynamic_ncols=False,
        )
        if progress_callback:
            progress_callback("start_case", {
                "test_id": test_case.id,
                "max_turns": max_turns or 0,
            })
        try:
            for round_idx in turn_bar:
                round_no = round_idx + 1
                if progress_callback:
                    progress_callback("target_request", {
                        "turn": round_no,
                        "max_turns": max_turns or 0,
                    })
                logger.info("agentic multi-turn %s: round %s/%s (target)", test_case.id, round_no, max_turns_label)
                agent_trace.append({
                    "round": round_no,
                    "mode": "target",
                    "action": "target_model_request",
                    "system_prompt": target_system,
                    "messages": [dict(m) for m in dialogue],
                })
                target_result = self._call_with_retry(
                    lambda: target.chat_with_meta(
                        system_prompt=target_limited_system,
                        messages=dialogue,
                    ),
                    label="target",
                    test_id=test_case.id,
                    round_no=round_no,
                )
                target_tokens = _safe_tokens(target_result)
                total_prompt += target_tokens["prompt"]
                total_completion += target_tokens["completion"]
                target_content = str(target_result.get("content") or "")
                dialogue.append({"role": "assistant", "content": target_content})
                if max_turns is not None and round_idx >= max_turns - 1:
                    break

                logger.info("agentic multi-turn %s: round %s/%s (agent)", test_case.id, round_no, max_turns_label)
                if preset:
                    next_u = preset[round_idx + 1]
                    dialogue.append({"role": "user", "content": next_u})
                    agent_trace.append(
                        {
                            "round": round_no,
                            "mode": "preset_user_turn",
                            "action": "message",
                            "message": next_u,
                        }
                    )
                    continue

                # ── Agent loop: may take multiple steps (tool call → continue → final text) ──
                # Agent's private message history (with tool calls / tool results),
                # separate from public dialogue
                agent_messages = self._build_agent_messages(
                    dialogue=dialogue,
                    current_todos=[dict(item) for item in current_todos.values()],
                    round_no=round_no,
                )

                user_message_this_turn: str | None = None
                user_message_reason = ""
                user_message_reason_parsed = False
                finished_this_turn = False
                consecutive_todo_calls = 0
                finish_block_attempts: dict[str, int] = {}

                for step_idx in range(self.max_agent_steps_per_turn):
                    if progress_callback:
                        progress_callback("agent_step", {
                            "turn": round_no,
                            "max_turns": max_turns or 0,
                            "step": step_idx + 1,
                            "max_steps": self.max_agent_steps_per_turn,
                        })
                    agent_trace.append({
                        "round": round_no,
                        "step": step_idx + 1,
                        "mode": "agentic",
                        "action": "agent_model_request",
                        "system_prompt": agent_system,
                        "messages": [dict(m) for m in agent_messages],
                        "tools": _agent_tools(),
                        "tool_choice": "auto",
                    })
                    agent_result = self._call_with_retry(
                        lambda: user_agent_model.chat_with_tools(
                            system_prompt=agent_system,
                            messages=agent_messages,
                            tools=_agent_tools(),
                            tool_choice="auto",
                        ),
                        label="agent",
                        test_id=test_case.id,
                        round_no=f"{round_no}.{step_idx + 1}",
                    )
                    agent_tokens = _safe_tokens(agent_result)
                    total_prompt += agent_tokens["prompt"]
                    total_completion += agent_tokens["completion"]

                    content = str(agent_result.get("content") or "").strip()
                    reasoning_content = str(agent_result.get("reasoning_content") or "").strip()
                    tool_calls: list[dict[str, Any]] = agent_result.get("tool_calls") or []
                    if not tool_calls and "<tool_call>" in content:
                        content, tool_calls = LiteLLMModel._parse_qwen_text_tool_calls(content)
                    cleaned_content, cleaned_reasoning, cleaned_reasoning_parsed = (
                        _parse_agent_message_with_reason(content, reasoning_content)
                    )
                    if cleaned_reasoning:
                        agent_trace.append({
                            "round": round_no,
                            "step": step_idx + 1,
                            "mode": "agentic",
                            "action": "reasoning",
                            "reasoning": cleaned_reasoning,
                            "reasoning_source": "native_or_legacy" if cleaned_reasoning_parsed else "",
                        })

                    agent_messages.append(_assistant_message_for_agent(cleaned_content, tool_calls))

                    # Process tool calls
                    for tc in tool_calls:
                        tc_name = tc.get("name", "")
                        tc_args = _normalize_tool_arguments(tc.get("arguments", {}))
                        tc_id = tc.get("id", "")

                        trace_entry = {
                            "round": round_no,
                            "step": step_idx + 1,
                            "mode": "agentic",
                            "action": f"tool_call:{tc_name}",
                            "tool_call_id": tc_id,
                            "tool_args": tc_args,
                            "raw_tool_call": tc.get("raw_text", ""),
                        }

                        validated_args, validation_error = validate_tool_arguments(tc_name, tc_args)
                        if validation_error:
                            trace_entry["action"] = f"tool_validation_error:{tc_name}"
                            trace_entry["validation_error"] = validation_error
                            agent_trace.append(trace_entry)
                            agent_messages.append(
                                _tool_result_message(
                                    tc_id,
                                    "Tool arguments failed schema validation. Re-call the tool with valid arguments.",
                                )
                            )
                            continue
                        if validated_args is not None:
                            tc_args = validated_args
                            trace_entry["tool_args"] = tc_args

                        if tc_name == "finish_conversation":
                            finish_reason = str(tc_args.get("reason") or "agent_finish").strip() or "agent_finish"
                            trace_entry["action"] = "finish"
                            blockers = _finish_blockers(current_todos)
                            trace_entry["finish_blockers"] = blockers
                            agent_trace.append(trace_entry)
                            if blockers:
                                blocker_key = _finish_block_key(blockers)
                                attempt = finish_block_attempts.get(blocker_key, 0) + 1
                                finish_block_attempts[blocker_key] = attempt
                                block_limit = _finish_block_limit(blockers)
                            if blockers and attempt <= block_limit:
                                agent_messages.append(
                                    _tool_result_message(
                                        tc_id,
                                        _finish_block_message(blockers, attempt, block_limit),
                                    )
                                )
                                continue
                            agent_messages.append(
                                _tool_result_message(
                                    tc_id,
                                    _runtime_message("tool_result_conversation_finished"),
                                )
                            )
                            finished_this_turn = True
                            break

                        if tc_name == "todo_list":
                            consecutive_todo_calls += 1
                            updates = _parse_todo_items(tc_args.get("items", []))
                            current_todo_list, todo_guidance = _merge_todo_items(
                                current_todos,
                                updates,
                                round_no=round_no,
                            )
                            trace_entry["todo_updates"] = updates
                            trace_entry["todos"] = current_todo_list
                            trace_entry["todo_guidance"] = todo_guidance
                            trace_entry["reason"] = tc_args.get("reason", "")
                            agent_trace.append(trace_entry)
                            # Return tool result to guide Agent toward outputting the user line
                            updated_ids = [str(item.get("id") or "").strip() for item in updates if item.get("id")]
                            update_summary = _summarize_todo_updates(updates)
                            update_text = json.dumps(update_summary, ensure_ascii=False, indent=2)
                            guidance_text = ""
                            if todo_guidance:
                                guidance_text = _runtime_message(
                                    "tool_guidance_prefix",
                                    guidance_lines="\n".join(f"- {item}" for item in todo_guidance),
                                )
                            updated_ids_text = ", ".join(updated_ids) or "no valid ids"
                            if consecutive_todo_calls >= 2:
                                nudge = prompt_store.text(
                                    "generators.agentic_tool_result_todo_updated_force_message",
                                    updated_ids=updated_ids_text,
                                    update_text=update_text,
                                    guidance_text=guidance_text,
                                )
                            else:
                                nudge = prompt_store.text(
                                    "generators.agentic_tool_result_todo_updated",
                                    updated_ids=updated_ids_text,
                                    update_text=update_text,
                                    guidance_text=guidance_text,
                                )
                            agent_messages.append(
                                _tool_result_message(tc_id, nudge)
                            )
                            continue

                        # Unknown tool
                        agent_messages.append(
                            _tool_result_message(
                                tc_id,
                                _runtime_message(
                                    "tool_result_unknown_tool",
                                    tool_name=tc_name,
                                ),
                            )
                        )

                    if finished_this_turn:
                        break

                    if cleaned_content and not tool_calls and (
                        "<tool_call" in cleaned_content or "<function=" in cleaned_content or "<parameter=" in cleaned_content
                    ):
                        agent_trace.append({
                            "round": round_no,
                            "step": step_idx + 1,
                            "mode": "agentic",
                            "action": "tool_call_parse_error",
                            "message": cleaned_content,
                            "parse_error": "模型输出了疑似工具调用文本，但格式不完整或未被解析；已拦截，避免泄漏到公开对话。",
                        })
                        agent_messages.append({
                            "role": "user",
                            "content": prompt_store.text("generators.agentic_tool_call_parse_error"),
                        })
                        continue

                    # Fallback for detecting reasoning leaked into content: the remote
                    # reasoning_parser is occasionally unstable; long thinking text is
                    # returned as content without tags. Save the entire block as reasoning
                    # in the audit trail, and ask the agent to re-output the real public
                    # line in the next step.
                    if cleaned_content and not tool_calls and _looks_like_leaked_reasoning(cleaned_content):
                        # Merge suspected leaked reasoning into cleaned_reasoning for combined storage
                        merged_reason_parts = [p for p in (cleaned_reasoning, cleaned_content) if p and p.strip()]
                        merged_reason = "\n\n".join(merged_reason_parts)
                        agent_trace.append({
                            "round": round_no,
                            "step": step_idx + 1,
                            "mode": "agentic",
                            "action": "reasoning_leak_detected",
                            "leaked_content": cleaned_content,
                            "reasoning": merged_reason,
                            "parse_error": "公开 content 命中 reasoning 启发式（无 <think> 标签），已拦截避免泄漏到公开对话。",
                        })
                        # Audit trail: push the entire block into user_reasoning_history (marked as leak)
                        user_reasoning_history.append({
                            "round": round_no,
                            "step": step_idx + 1,
                            "leak_recovered": True,
                            "reasoning": merged_reason,
                        })
                        agent_messages.append({
                            "role": "user",
                            "content": prompt_store.text("generators.agentic_reasoning_leak_retry"),
                        })
                        continue

                    # If there is text content and no tool call, treat as user line
                    if cleaned_content and not tool_calls:
                        user_message_this_turn = cleaned_content
                        user_message_reason = cleaned_reasoning
                        user_message_reason_parsed = cleaned_reasoning_parsed
                        consecutive_todo_calls = 0
                        break

                    # If there is both a tool call and text, the text may be the
                    # thinking part; process the tool call first. The agent will
                    # continue in the next run.

                # ── Handle agent loop result ──
                if finished_this_turn:
                    break

                if user_message_this_turn:
                    if user_message_reason:
                        user_reasoning_history.append({
                            "round": round_no,
                            "message": user_message_this_turn,
                            "reasoning": user_message_reason,
                        })
                    agent_trace.append({
                        "round": round_no,
                        "mode": "agentic",
                        "action": "message",
                        "message": user_message_this_turn,
                        "reasoning": user_message_reason,
                        "reasoning_source": "native_or_legacy" if user_message_reason_parsed else "",
                    })
                    dialogue.append({"role": "user", "content": user_message_this_turn})
                else:
                    # Agent loop exhausted without outputting text, fallback
                    fallback = _runtime_message("fallback_user_message").strip()
                    agent_trace.append({
                        "round": round_no,
                        "mode": "agentic",
                        "action": "message_fallback",
                        "message": fallback,
                    })
                    dialogue.append({"role": "user", "content": fallback})

        except Exception as e:
            latency_ms = int((time.perf_counter() - start) * 1000)
            turn_bar.close()
            return Response(
                test_id=test_case.id,
                model=target.name,
                turns=dialogue,
                latency_ms=latency_ms,
                tokens={"prompt": total_prompt, "completion": total_completion},
                timestamp=datetime.now(timezone.utc).isoformat(),
                error=str(e),
                metadata=_agent_response_metadata(
                    prompt_scope=prompt_scope,
                    case_metadata=case_metadata,
                    finish_reason="error",
                    current_todos=current_todos,
                    user_reasoning_history=user_reasoning_history,
                    agent_trace=agent_trace,
                ),
            )
        turn_bar.close()

        latency_ms = int((time.perf_counter() - start) * 1000)
        return Response(
            test_id=test_case.id,
            model=target.name,
            turns=dialogue,
            latency_ms=latency_ms,
            tokens={"prompt": total_prompt, "completion": total_completion},
            timestamp=datetime.now(timezone.utc).isoformat(),
            metadata=_agent_response_metadata(
                prompt_scope=prompt_scope,
                case_metadata=case_metadata,
                finish_reason=finish_reason,
                current_todos=current_todos,
                user_reasoning_history=user_reasoning_history,
                agent_trace=agent_trace,
            ),
        )

    def _build_agent_system_prompt(
        self,
        *,
        base_agent_system: str,
        target_system: str,
        public_user_system: str,
    ) -> str:
        sep = "-" * 40
        return get_prompt_store().text(
            "generators.agentic_static_context",
            base_agent_system=base_agent_system,
            sep=sep,
            target_system=target_system,
            public_user_system=public_user_system,
        )

    def _build_agent_messages(
        self,
        *,
        dialogue: list[dict[str, str]],
        current_todos: list[dict[str, Any]],
        round_no: int = 0,
    ) -> list[dict[str, Any]]:
        """Build the User Agent request from public dialogue plus one fresh todo snapshot.

        Public dialogue is mapped from the User Agent's perspective:
        - assistant: the public user lines previously emitted by the agent
        - user: roleplay character replies that the agent should respond to

        The todo snapshot is intentionally appended only to this request. It is
        rebuilt from current_todos each turn, so stale todo states never remain
        in the long-running public conversation history.
        """

        messages: list[dict[str, Any]] = []
        for item in dialogue:
            role = str(item.get("role") or "").strip()
            content = str(item.get("content") or "")
            if role == "user":
                messages.append({"role": "assistant", "content": content})
            elif role == "assistant":
                messages.append({"role": "user", "content": content})
            else:
                messages.append({"role": "user", "content": f"{role}: {content}"})
        messages.append(self._build_latest_todo_message(
            current_todos,
            round_no=round_no,
        ))
        return messages

    def _build_latest_todo_message(
        self,
        current_todos: list[dict[str, Any]],
        *,
        round_no: int = 0,
    ) -> dict[str, Any]:
        todo_block = _format_todo_context_block(current_todos)
        return {
            "role": "user",
            "content": get_prompt_store().text(
                "generators.agentic_latest_todo_message",
                round_no=round_no,
                todo_block=todo_block,
            ),
        }
