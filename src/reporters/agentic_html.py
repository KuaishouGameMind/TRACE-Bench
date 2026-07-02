"""Render Agentic multi-turn dialogue results (dialogue.jsonl / dialogue.json) as HTML for browser viewing.

This module provides the public API used by ``scripts/build_agentic_html_view.py``
and ``view_dialogue.py`` in experiment scripts:

- :func:`render_record`: Render a single record (one dialogue) as a complete HTML string.
- :func:`render_index_page`: Render a list of ``record_summary`` as an index page HTML.
- :func:`load_records`: Unified loading of ``.jsonl`` / ``.json`` files into list[dict].
- :func:`record_summary`: Extract summary of a record (for index pages).
- :func:`sample_records`: Random sampling (supports stratification by finish_reason).
- :func:`build_view_directory`: One-stop interface, renders an entire ``dialogue.jsonl`` into
  ``<out_dir>/index.html`` plus one detail HTML per record, ideal for placing in each experiment directory.

Design highlights:

- Rendering logic (HTML/CSS/JS) is all self-contained; output is a standalone static HTML that depends on no external resources.
- Detail pages and index pages link to each other via file paths, viewable with plain ``file://``
  URLs or as an offline-shareable directory.
- The public API has no dependency on other framework modules, making it easy to import
  directly from ``scripts/`` thin entry points and experiment scripts.
"""

from __future__ import annotations

import html as html_mod
import json
import random
import re
import sys
from pathlib import Path
from typing import Any, Iterable, Optional

from src.core.prompt_store import get_prompt_store

# ─── Language helpers ──────────────────────────────────────────────────────

def _lang() -> str:
    return get_prompt_store().language


def _T(zh: str, en: str) -> str:
    return zh if _lang() == "zh" else en


def _font_stack() -> str:
    if _lang() == "zh":
        return 'system-ui, -apple-system, BlinkMacSystemFont, "Noto Sans SC", sans-serif'
    return 'system-ui, -apple-system, BlinkMacSystemFont, sans-serif'


# ─── CSS and JS (styles consistent with historical view_dialogue.py) ─────────

_DETAIL_CSS = """
:root { --bg:#f5f7fb; --panel:#fff; --line:#dfe5ef; --text:#1f2937; --muted:#667085; --blue:#2563eb; --purple:#7c3aed; --green:#16803c; --amber:#b7791f; --red:#c2410c; --teal:#0d9488; }
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--text); font-family: __FONT_STACK__; line-height: 1.55; }
.top-bar { position: sticky; top: 0; z-index: 5; background: rgba(255,255,255,.95); border-bottom: 1px solid var(--line); backdrop-filter: blur(8px); }
.top-bar header { padding: 14px 22px 8px; }
h1 { margin: 0 0 8px; font-size: 20px; }
h2 { margin: 0 0 12px; font-size: 17px; }
.meta { display: flex; flex-wrap: wrap; gap: 8px; color: var(--muted); font-size: 12px; }
.pill { display: inline-flex; align-items: center; border: 1px solid var(--line); border-radius: 999px; padding: 2px 8px; background: #fff; }
.sticky-nav { background: rgba(245,247,251,.97); border-top: 1px solid var(--line); padding: 8px 18px; }
nav { display: flex; gap: 8px; flex-wrap: wrap; margin: 0; }
main { max-width: 1800px; margin: 0 auto; padding: 18px; }
.tab-content { padding-top: 4px; }
.tab-button { color: var(--blue); border: 1px solid var(--line); background: #fff; padding: 6px 12px; border-radius: 999px; font-size: 13px; cursor: pointer; font-weight: 700; }
.tab-button.active { color: #fff; background: var(--blue); border-color: var(--blue); }
.tab-panel { display: none; }
.tab-panel.active { display: block; }
.panel { background: var(--panel); border: 1px solid var(--line); border-radius: 12px; padding: 14px; box-shadow: 0 1px 2px rgba(16,24,40,.04); }
.turn { border: 1px solid var(--line); border-radius: 12px; padding: 10px 12px; margin: 10px 0; white-space: pre-wrap; word-break: break-word; background: #fff; }
.user { background: #f8fbff; border-left: 5px solid var(--blue); }
.assistant { background: #fbf8ff; border-left: 5px solid var(--purple); }
.role { display: flex; justify-content: space-between; gap: 8px; color: var(--muted); font-weight: 700; font-size: 12px; margin-bottom: 6px; }
.agent-line { border-left: 3px solid var(--blue); padding-left: 9px; white-space: pre-wrap; word-break: break-word; margin: 8px 0; }
.reason-box { background: #fffbeb; border: 1px solid #fde68a; border-radius: 10px; padding: 9px 10px; margin: 8px 0; color: #713f12; white-space: pre-wrap; word-break: break-word; }
details { border: 1px solid var(--line); border-radius: 10px; margin: 10px 0; background: #fff; overflow: hidden; }
summary { cursor: pointer; padding: 9px 11px; font-weight: 750; background: #f8fafc; }
pre { margin: 0; padding: 11px; overflow-x: auto; white-space: pre-wrap; word-break: break-word; background: #fbfdff; border-top: 1px solid var(--line); font-size: 12px; }
.todo-item { border: 1px solid var(--line); border-radius: 10px; padding: 8px 10px; background: #fff; margin: 8px 0; }
.todo-list { display: grid; gap: 8px; }
.todo-main { display: flex; gap: 8px; align-items: baseline; flex-wrap: wrap; }
.todo-id { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-weight: 800; }
.todo-content { margin-top: 4px; }
.evidence { color: var(--muted); font-size: 12px; margin-top: 4px; }
.badge { display: inline-flex; align-items: center; border-radius: 999px; padding: 1px 8px; font-size: 12px; font-weight: 800; border: 1px solid currentColor; }
.pending { color: var(--amber); background: #fffbeb; }
.in_progress { color: var(--blue); background: #eff6ff; }
.completed { color: var(--green); background: #ecfdf3; }
.failed { color: var(--red); background: #fff7ed; }
.abandoned { color: #667085; background: #f2f4f7; }
.small { color: var(--muted); font-size: 12px; }
.copy-row { display: flex; justify-content: space-between; gap: 8px; align-items: center; color: var(--muted); font-size: 12px; margin: 8px 0 0; }
.copy-btn { color: var(--blue); border: 1px solid var(--line); background: #fff; border-radius: 999px; padding: 2px 8px; font-size: 12px; cursor: pointer; font-weight: 700; }
.error { background: #fff1f2; color: #9f1239; padding: 10px 12px; border: 1px solid #fecdd3; border-radius: 10px; margin-bottom: 12px; }
.finish-event { background: #f0fdf4; border: 1px solid #bbf7d0; border-left: 5px solid var(--green); border-radius: 12px; padding: 10px 12px; margin: 10px 0; white-space: pre-wrap; word-break: break-word; }
.finish-blocked { background: #fff7ed; border-color: #fed7aa; border-left-color: var(--amber); }
.exec-flow { border-left: 3px solid var(--teal); margin: 8px 0 8px 4px; padding-left: 12px; }
.exec-step { margin: 6px 0; padding: 6px 8px; border-radius: 8px; font-size: 13px; }
.exec-step-label { font-weight: 800; font-size: 11px; text-transform: uppercase; color: var(--teal); margin-bottom: 2px; }
.exec-reasoning { background: #fffbeb; border: 1px solid #fde68a; }
.exec-request { background: #eff6ff; border: 1px solid #bfdbfe; }
.exec-execution { background: #f0fdf4; border: 1px solid #bbf7d0; }
.exec-result { background: #fef3c7; border: 1px solid #fde68a; }
.exec-message { background: #f8fbff; border: 1px solid var(--blue); }
.exec-error { background: #fff1f2; border: 1px solid #fecdd3; }
.dialogue-grid { display: grid; grid-template-columns: 3fr 1fr; gap: 16px; align-items: start; }
.dialogue-side { position: sticky; top: 140px; max-height: calc(100vh - 160px); overflow-y: auto; background: var(--panel); border: 1px solid var(--line); border-radius: 12px; padding: 14px; }
.dialogue-side-placeholder { color: var(--muted); font-size: 13px; text-align: center; padding: 40px 10px; }
.dialogue-side .model-input-block { display: none; }
.dialogue-side .model-input-block.active { display: block; }
.input-summary { background: #f8fafc; border: 1px solid var(--line); border-radius: 10px; padding: 8px 10px; margin: 8px 0; }
.input-summary-title { font-weight: 800; font-size: 12px; color: var(--teal); margin-bottom: 4px; }
.peek-btn { color: var(--teal); border: 1px solid var(--line); background: #f0fdfa; border-radius: 999px; padding: 2px 10px; font-size: 11px; cursor: pointer; font-weight: 700; margin: 0 2px; }
.peek-btn.active { color: #fff; background: var(--teal); border-color: var(--teal); }
@media (max-width: 980px) { .panel { padding: 10px; } .dialogue-grid { grid-template-columns: 1fr; } .dialogue-side { position: static; max-height: none; } }
.lq-scores { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 8px; padding-top: 6px; border-top: 1px solid var(--line); align-items: flex-start; }
.lq-item { display: flex; flex-direction: column; gap: 2px; max-width: 260px; }
.lq-badge { display: inline-flex; align-items: center; gap: 4px; border-radius: 8px; padding: 2px 8px; font-size: 11px; font-weight: 700; border: 1px solid currentColor; cursor: default; align-self: flex-start; }
.lq-good { color: var(--green); background: #ecfdf3; }
.lq-bad { color: var(--red); background: #fff1f2; }
.lq-na { color: var(--muted); background: #f2f4f7; }
.lq-reason { font-size: 11px; color: var(--red); margin-top: 2px; max-width: 260px; word-break: break-word; line-height: 1.4; }
.lq-reason-ok { color: var(--muted); }
"""

_INDEX_CSS = """
body { font-family: __FONT_STACK__; background: #f5f7fb; margin: 0; padding: 24px; color: #1f2937; }
h1 { margin: 0 0 10px; font-size: 20px; }
.meta { color: #667085; font-size: 13px; margin-bottom: 16px; }
table { border-collapse: collapse; background: #fff; box-shadow: 0 1px 2px rgba(0,0,0,.05); border-radius: 8px; overflow: hidden; width: 100%; }
th, td { padding: 8px 12px; text-align: left; border-bottom: 1px solid #eef0f4; font-size: 13px; }
th { background: #f8fafc; color: #475467; font-weight: 700; }
tr:hover { background: #fafbfc; }
a { color: #2563eb; text-decoration: none; font-weight: 600; }
a:hover { text-decoration: underline; }
span[class^="finish-"] { padding: 1px 8px; border-radius: 999px; font-size: 12px; font-weight: 700; border: 1px solid; }
.finish-finish-conversation, .finish-finish-tool { color: #16803c; background: #ecfdf3; border-color: #16803c; }
.finish-max-turns { color: #b7791f; background: #fffbeb; border-color: #b7791f; }
.finish-error { color: #c2410c; background: #fff7ed; border-color: #c2410c; }
.finish-other { color: #667085; background: #f2f4f7; border-color: #667085; }
"""


def _detail_css() -> str:
    return _DETAIL_CSS.replace("__FONT_STACK__", _font_stack())


def _index_css() -> str:
    return _INDEX_CSS.replace("__FONT_STACK__", _font_stack())


# ─── Helpers ────────────────────────────────────────────────────────────────


def _esc(value: Any) -> str:
    return html_mod.escape(str(value or ""))


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2)


def _copyable_pre(label: str, value: Any) -> str:
    text = value if isinstance(value, str) else _json(value)
    return (
        '<div class="copy-row">'
        f'<span>{_esc(label)}</span>'
        f'<button class="copy-btn" type="button">{_T("复制", "Copy")}</button>'
        '</div>'
        f'<pre class="copy-source">{_esc(text)}</pre>'
    )


def _short(value: Any, limit: int = 120) -> str:
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def _render_todo_items(todos: Any, compact: bool = False) -> str:
    if not isinstance(todos, list) or not todos:
        return f'<div class="small">{_T("无 todo", "No todos")}</div>'
    parts: list[str] = ['<div class="todo-list">']
    for item in todos:
        if not isinstance(item, dict):
            parts.append(f'<div class="todo-item">{_esc(item)}</div>')
            continue
        status = str(item.get("status") or "?")
        tid = item.get("id", "")
        content = item.get("content", "")
        priority = item.get("priority", "")
        evidence = item.get("evidence", "")
        note = item.get("note", "")
        priority_html = f'<span class="small">priority: {_esc(priority)}</span>' if priority else ""
        evidence_html = "" if compact or not evidence else f'<div class="evidence">{_T("证据：", "Evidence: ")}{_esc(evidence)}</div>'
        note_html = "" if compact or not note else f'<div class="evidence">{_T("备注：", "Note: ")}{_esc(note)}</div>'
        content_html = "" if compact and evidence else f'<div class="todo-content">{_esc(content)}</div>'
        parts.append(
            '<div class="todo-item">'
            '<div class="todo-main">'
            f'<span class="badge {_esc(status)}">{_esc(status)}</span>'
            f'<span class="todo-id">{_esc(tid)}</span>'
            f'{priority_html}'
            '</div>'
            f'{content_html}'
            f'{evidence_html}'
            f'{note_html}'
            '</div>'
        )
    parts.append("</div>")
    return "".join(parts)


# ─── Trace utilities ────────────────────────────────────────────────────────


def _tool_results_by_call_id(trace: list[dict[str, Any]]) -> dict[str, str]:
    results: dict[str, str] = {}
    for step in trace:
        if step.get("action") != "agent_model_request":
            continue
        for message in step.get("messages") or []:
            if not isinstance(message, dict) or message.get("role") != "tool":
                continue
            call_id = str(message.get("tool_call_id") or "")
            if call_id and call_id not in results:
                results[call_id] = str(message.get("content") or "")
    return results


def _is_target_model_request(action: Any) -> bool:
    return str(action or "") in {"target_model_request", "npc_model_request"}


def _is_model_request(action: Any) -> bool:
    return _is_target_model_request(action) or str(action or "") == "agent_model_request"


def _trace_steps_by_round(trace: list[dict[str, Any]]) -> dict[int, list[dict[str, Any]]]:
    grouped: dict[int, list[dict[str, Any]]] = {}
    for step in trace:
        try:
            round_no = int(step.get("round") or 0)
        except (TypeError, ValueError):
            continue
        grouped.setdefault(round_no, []).append(step)
    return grouped


def _trace_by_public_message(trace: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    by_round = _trace_steps_by_round(trace)
    out: dict[str, list[dict[str, Any]]] = {}
    for steps in by_round.values():
        msg = ""
        for step in steps:
            if step.get("action") in ("message", "message_fallback"):
                msg = str(step.get("message") or "").strip()
        if msg:
            out.setdefault(msg, steps)
    return out


# ─── Execution flow card (timeline + tool I/O) ──────────────────────────────


def _render_exec_flow(steps: list[dict[str, Any]], result_by_id: dict[str, str]) -> str:
    parts: list[str] = ['<div class="exec-flow">']
    for step in steps:
        action = str(step.get("action") or "")
        if _is_model_request(action):
            continue
        if action == "reasoning":
            reasoning = str(step.get("reasoning") or "").strip()
            if reasoning:
                parts.append(
                    '<div class="exec-step exec-reasoning">'
                    f'<div class="exec-step-label">① Thinking / Reasoning (S{step.get("step", "?")})</div>'
                    f'<div>{_esc(_short(reasoning, 300))}</div>'
                    f'<details><summary>{_T("完整 reasoning", "Complete reasoning")}</summary><pre>{_esc(reasoning)}</pre></details>'
                    '</div>'
                )
        elif action.startswith("tool_call:") or action == "finish":
            tool_name = "finish_conversation" if action == "finish" else action.replace("tool_call:", "", 1)
            call_id = str(step.get("tool_call_id") or "")
            args = step.get("tool_args") or {}
            raw = step.get("raw_tool_call") or ""
            call_display = raw if raw else _json(args)
            inner_parts: list[str] = [
                '<div class="exec-step exec-request">'
                f'<div class="exec-step-label">{_T("② 工具调用", "Tool Call")}</div>'
                f'<pre>{_esc(call_display)}</pre>'
                '</div>'
            ]
            exec_parts: list[str] = []
            if step.get("todo_updates") is not None:
                exec_parts.append(
                    f'<div class="small">todo_updates:</div>'
                    f'{_render_todo_items(step.get("todo_updates") or [], compact=True)}'
                )
            if step.get("todos") is not None:
                exec_parts.append(
                    f'<details><summary>{_T("merge 后完整 todo", "Merged complete todos")}</summary>'
                    f'{_render_todo_items(step.get("todos") or [])}</details>'
                )
            blockers = step.get("finish_blockers")
            if blockers is not None:
                if blockers:
                    exec_parts.append(
                        f'<div class="small">{_T("finish_blockers: 未通过", "finish_blockers: Not passed")}</div>'
                        f'<pre>{_esc(_json(blockers))}</pre>'
                    )
                else:
                    exec_parts.append(f'<div class="small">{_T("finish_blockers: [] (放行)", "finish_blockers: [] (Passed)")}</div>')
            if exec_parts:
                inner_parts.append(
                    '<div class="exec-step exec-execution">'
                    f'<div class="exec-step-label">{_T("③ 框架执行", "Framework Execution")}</div>'
                    + "".join(exec_parts) +
                    '</div>'
                )
            tool_result = result_by_id.get(call_id)
            if tool_result is None and action == "finish":
                tool_result = _T("对话已结束。", "Dialogue ended.")
            if tool_result:
                inner_parts.append(
                    '<div class="exec-step exec-result">'
                    '<div class="exec-step-label">④ Tool Result</div>'
                    f'<pre>{_esc(tool_result)}</pre>'
                    '</div>'
                )
            parts.append(
                f'<details><summary>🔧 {_esc(tool_name)} (S{step.get("step", "?")})</summary>'
                + "".join(inner_parts) +
                '</details>'
            )
        elif action in ("message", "message_fallback"):
            # Final public lines are displayed separately in the timeline; skip here to avoid duplication
            continue
        elif action == "tool_call_parse_error":
            parts.append(
                '<div class="exec-step exec-error">'
                f'<div class="exec-step-label">Parse Error (S{step.get("step", "?")})</div>'
                f'<div>{_esc(step.get("parse_error", ""))}</div>'
                '</div>'
            )
    parts.append('</div>')
    return "\n".join(parts)


def _extract_public_messages(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Extract final public messages (message / message_fallback) from trace steps."""
    msgs: list[dict[str, Any]] = []
    for step in steps:
        action = str(step.get("action") or "")
        if action in ("message", "message_fallback"):
            text = str(step.get("message") or "").strip()
            if text:
                msgs.append({
                    "step": step.get("step", "?"),
                    "message": text,
                    "fallback": action == "message_fallback",
                })
    return msgs


def _render_public_messages(msgs: list[dict[str, Any]]) -> str:
    if not msgs:
        return ""
    parts: list[str] = []
    for m in msgs:
        label = _T("⑤ 最终公开台词", "Final Public Lines") + (" (fallback)" if m.get("fallback") else "")
        parts.append(
            '<div class="exec-step exec-message">'
            f'<div class="exec-step-label">{label} (S{m.get("step", "?")})</div>'
            f'<div>{_esc(m.get("message", ""))}</div>'
            '</div>'
        )
    return "\n".join(parts)


# ─── Tab: Condensed Dialogue ─────────────────────────────────────────────────


def _render_simple_dialogue(turns: list[dict[str, Any]]) -> str:
    if not turns:
        return f'<div class="small">{_T("无公开对话", "No public dialogue")}</div>'
    parts: list[str] = []
    target_round = 0
    for idx, turn in enumerate(turns):
        role = str(turn.get("role") or "?")
        content = str(turn.get("content") or "")
        cls = "user" if role == "user" else "assistant"
        if role == "assistant":
            target_round += 1
            label = _T(f"Roleplay · 第 {target_round} 回合", f"Roleplay Round {target_round}")
        elif target_round > 0:
            label = _T(f"User · 第 {target_round} 回合", f"User Round {target_round}")
        else:
            label = _T("User · 开场", "User · Opening")
        parts.append(
            f'<div class="turn {cls}">'
            f'<div class="role"><span>{_esc(label)}</span><span>#{idx + 1}</span></div>'
            f'<div>{_esc(content)}</div>'
            '</div>'
        )
    return "\n".join(parts)


# ─── Tab: Dialogue Timeline ──────────────────────────────────────────────────


def _model_requests_by_round(trace: list[dict[str, Any]]) -> dict[int, dict[str, list]]:
    out: dict[int, dict[str, list]] = {}
    for step in trace:
        action = step.get("action")
        if not _is_model_request(action):
            continue
        try:
            rn = int(step.get("round") or 0)
        except (TypeError, ValueError):
            continue
        bucket = out.setdefault(rn, {"target": [], "agent": []})
        key = "target" if _is_target_model_request(action) else "agent"
        bucket[key].append(step)
    return out


def _build_model_input_payload(step: dict[str, Any]) -> dict[str, Any]:
    payload: dict[str, Any] = {}
    if step.get("system_prompt"):
        payload["system_prompt"] = step["system_prompt"]
    payload["messages"] = step.get("messages") or []
    if step.get("tools") is not None:
        payload["tools"] = step["tools"]
        payload["tool_choice"] = step.get("tool_choice")
    if step.get("current_todos") is not None:
        payload["current_todos"] = step["current_todos"]
    return payload


def _is_latest_todo_snapshot_message(message: Any) -> bool:
    if not isinstance(message, dict):
        return False
    content = str(message.get("content") or "")
    return (
        "唯一最新 todo 快照" in content
        or "当前 todo 状态" in content
        or "latest and authoritative todo snapshot" in content
        or "Current todo state" in content
    )


def _is_legacy_flat_agent_context(message: Any) -> bool:
    if not isinstance(message, dict):
        return False
    content = str(message.get("content") or "")
    return (
        "当前公开对话记录" in content
        and "被测角色的 system prompt" in content
    ) or (
        "current public dialogue record" in content
        and "target role's system prompt" in content
    )


def _message_role_counts(messages: list[Any]) -> str:
    counts: dict[str, int] = {}
    for message in messages:
        if not isinstance(message, dict):
            continue
        role = str(message.get("role") or "?")
        counts[role] = counts.get(role, 0) + 1
    if not counts:
        return _T("无 messages", "No messages")
    return " / ".join(f"{role}: {count}" for role, count in sorted(counts.items()))


def _render_model_input_summary(step: dict[str, Any]) -> str:
    action = step.get("action")
    messages = step.get("messages") or []
    if not isinstance(messages, list):
        messages = []

    if action == "agent_model_request":
        todo_count = sum(1 for message in messages if _is_latest_todo_snapshot_message(message))
        legacy_count = sum(1 for message in messages if _is_legacy_flat_agent_context(message))
        public_count = max(0, len(messages) - todo_count)
        if legacy_count:
            lines = [
                _T("结构：旧版单条拼接 prompt", "Structure: legacy single-prompt concatenation"),
                _T(
                    f"messages：{len(messages)} 条（{_message_role_counts(messages)}）",
                    f"messages: {len(messages)} ({_message_role_counts(messages)})",
                ),
                _T("说明：公开对话、静态上下文和 todo 可能在同一条 user message 中。", "Note: public dialogue, static context, and todos may be in the same user message."),
            ]
        else:
            lines = [
                _T("结构：标准 chat messages + 临时 todo 快照", "Structure: standard chat messages + temporary todo snapshot"),
                f"{_T('公开对话 messages', 'Public dialogue messages')}：{public_count} 条（{_message_role_counts(messages[:public_count])}）",
                f"{_T('最新 todo 快照', 'Latest todo snapshot')}：{todo_count} 条，{_T('仅本次请求注入，不属于公开对话历史。', 'injected for this request only, not part of public dialogue history.')}",
            ]
    elif _is_target_model_request(action):
        lines = [
            _T("结构：被测角色标准 chat messages", "Structure: target role standard chat messages"),
            _T(
                f"messages：{len(messages)} 条（{_message_role_counts(messages)}）",
                f"messages: {len(messages)} ({_message_role_counts(messages)})",
            ),
        ]
    else:
        lines = [
            _T(
                f"messages：{len(messages)} 条（{_message_role_counts(messages)}）",
                f"messages: {len(messages)} ({_message_role_counts(messages)})",
            ),
        ]

    return (
        '<div class="input-summary">'
        f'<div class="input-summary-title">{_T("输入结构摘要", "Input structure summary")}</div>'
        + "".join(f'<div class="small">{_esc(line)}</div>' for line in lines)
        + '</div>'
    )


def _render_peek_buttons(round_requests: dict[str, list], round_no: int, role: str) -> str:
    btns: list[str] = []
    if role == "user":
        for i, _step in enumerate(round_requests.get("agent", [])):
            did = f'mi-agent-{round_no}-{i}'
            n = len(_step.get("messages") or [])
            btns.append(f'<button class="peek-btn" type="button" data-target="{did}">{_T("Agent 输入", "Agent Input")} ({n} msgs)</button>')
    if role == "assistant":
        for i, _step in enumerate(round_requests.get("target", [])):
            did = f'mi-target-{round_no}-{i}'
            n = len(_step.get("messages") or [])
            btns.append(f'<button class="peek-btn" type="button" data-target="{did}">{_T("角色输入", "Role Input")} ({n} msgs)</button>')
    return " ".join(btns)


def _render_side_panel_data(trace: list[dict[str, Any]]) -> str:
    parts: list[str] = []
    requests_by_round = _model_requests_by_round(trace)
    for rn in sorted(requests_by_round):
        bucket = requests_by_round[rn]
        for i, step in enumerate(bucket.get("agent", [])):
            did = f'mi-agent-{rn}-{i}'
            payload = _build_model_input_payload(step)
            n = len(payload.get("messages") or [])
            parts.append(
                f'<div class="model-input-block" id="{did}">'
                f'<h3>{_T(f"第 {rn} 回合 · Agent 模型输入", f"Round {rn} · Agent Model Input")} ({n} msgs)</h3>'
                f'{_render_model_input_summary(step)}'
                f'{_copyable_pre(_T("发给 Agent 模型的完整输入", "Complete input sent to Agent model"), payload)}'
                '</div>'
            )
        for i, step in enumerate(bucket.get("target", [])):
            did = f'mi-target-{rn}-{i}'
            payload = _build_model_input_payload(step)
            n = len(payload.get("messages") or [])
            parts.append(
                f'<div class="model-input-block" id="{did}">'
                f'<h3>{_T(f"第 {rn} 回合 · 被测角色模型输入", f"Round {rn} · Target Role Model Input")} ({n} msgs)</h3>'
                f'{_render_model_input_summary(step)}'
                f'{_copyable_pre(_T("发给被测角色模型的完整输入", "Complete input sent to target role model"), payload)}'
                '</div>'
            )
    return "\n".join(parts)


def _render_lq_scores(target_round: int, lq_meta: dict[str, Any]) -> str:
    """Render per-turn character response length/diversity/language_quality score badge."""
    if not lq_meta:
        return ""

    def _badge(label: str, ev: dict[str, Any] | None, score_key: str = "delta") -> str:
        if ev is None:
            return f'<span class="lq-badge lq-na" title="{_T("未评测", "Not evaluated")}">{_esc(label)}: N/A</span>'
        delta = ev.get(score_key, ev.get("delta"))
        reason = str(ev.get("reason") or "")
        good = float(delta or 0) >= 0.5
        cls = "lq-good" if good else "lq-bad"
        icon = "✓" if good else "✗"
        score_str = str(round(float(delta or 0), 2))
        title_attr = _esc(reason)
        # Show the specific reason below the badge regardless of score
        reason_cls = "lq-reason" if not good else "lq-reason lq-reason-ok"
        reason_html = f'<div class="{reason_cls}">{_esc(reason)}</div>' if reason else ""
        return (
            f'<span class="lq-item">'
            f'<span class="lq-badge {cls}" title="{title_attr}">'
            f'{icon} {_esc(label)}: {score_str}</span>'
            f'{reason_html}'
            f'</span>'
        )

    # Build index by round_no
    length_by_round = {
        int(ev.get("round") or 0): ev
        for ev in (lq_meta.get("length_evaluations") or [])
        if isinstance(ev, dict)
    }
    diversity_by_round = {
        int(ev.get("round") or 0): ev
        for ev in (lq_meta.get("diversity_evaluations") or [])
        if isinstance(ev, dict)
    }
    lq_by_round = {
        int(ev.get("round") or 0): ev
        for ev in (lq_meta.get("evaluations") or [])
        if isinstance(ev, dict)
    }

    parts = []
    parts.append(_badge(_T("长度", "Length"), length_by_round.get(target_round)))
    parts.append(_badge(_T("多样性", "Diversity"), diversity_by_round.get(target_round)))
    if lq_by_round:  # LLM evaluation may not be enabled
        parts.append(_badge(_T("语言质量", "Language Quality"), lq_by_round.get(target_round)))

    return '<div class="lq-scores">' + "".join(parts) + "</div>"


def _render_timeline(turns: list[dict[str, Any]], trace: list[dict[str, Any]], lq_meta: dict[str, Any] | None = None) -> str:
    if not turns:
        return f'<div class="small">{_T("无公开对话", "No public dialogue")}</div>'
    trace_by_msg = _trace_by_public_message(trace)
    result_by_id = _tool_results_by_call_id(trace)
    requests_by_round = _model_requests_by_round(trace)
    used: set[str] = set()

    user_trace_round: dict[int, int] = {}
    for idx, turn in enumerate(turns):
        if str(turn.get("role") or "") != "user":
            continue
        content = str(turn.get("content") or "").strip()
        steps = trace_by_msg.get(content, [])
        if steps:
            try:
                user_trace_round[idx] = int(steps[0].get("round") or 0)
            except (TypeError, ValueError):
                pass
    target_trace_round: dict[int, int] = {}
    for idx, turn in enumerate(turns):
        if str(turn.get("role") or "") == "assistant" and (idx + 1) in user_trace_round:
            target_trace_round[idx] = user_trace_round[idx + 1]

    parts: list[str] = []
    rendered_rounds: set[int] = set()
    target_round = 0
    for message_idx, turn in enumerate(turns):
        idx0 = message_idx
        message_idx1 = message_idx + 1
        role = str(turn.get("role") or "?")
        content = str(turn.get("content") or "")
        cls = "user" if role == "user" else "assistant"
        if role == "assistant":
            target_round += 1
            round_label = _T(f"第 {target_round} 回合 · NPC", f"Round {target_round} · NPC")
        elif target_round > 0:
            round_label = _T(f"第 {target_round} 回合 · User 回应", f"Round {target_round} · User Response")
        else:
            round_label = _T("开场 · User", "Opening · User")
        parts.append(f'<div class="turn {cls}">')
        peek = ""
        if role == "user" and idx0 in user_trace_round:
            tr = user_trace_round[idx0]
            peek = _render_peek_buttons(requests_by_round.get(tr, {}), tr, "user")
        elif role == "assistant" and idx0 in target_trace_round:
            tr = target_trace_round[idx0]
            peek = _render_peek_buttons(requests_by_round.get(tr, {}), tr, "assistant")
        parts.append(
            '<div class="role">'
            f'<span>{_esc(round_label)}</span>'
            f'<span>{peek} message #{message_idx1}</span>'
            '</div>'
        )
        steps = trace_by_msg.get(content.strip(), []) if role == "user" and content.strip() not in used else []
        if steps:
            used.add(content.strip())
            for step in steps:
                try:
                    rendered_rounds.add(int(step.get("round") or 0))
                except (TypeError, ValueError):
                    pass
            pub_msgs = _extract_public_messages(steps)
            pub_html = _render_public_messages(pub_msgs)
            parts.append(
                f'<details><summary>{_T("Agent 执行流程", "Agent Execution Flow")}</summary>'
                + _render_exec_flow(steps, result_by_id) +
                '</details>'
            )
            if pub_html:
                parts.append(pub_html)
        else:
            parts.append(f'<div>{_esc(content)}</div>')
        if role == "assistant" and lq_meta:
            parts.append(_render_lq_scores(target_round, lq_meta))
        parts.append('</div>')
    finish_events = _render_finish_events(trace, rendered_rounds)
    if finish_events:
        parts.append(finish_events)
    return "\n".join(parts)


def _render_finish_events(
    trace: list[dict[str, Any]],
    rendered_rounds: set[int] | None = None,
) -> str:
    finish_steps = [s for s in trace if s.get("action") == "finish"]
    if not finish_steps:
        return ""
    rendered_rounds = rendered_rounds or set()
    result_by_id = _tool_results_by_call_id(trace)
    parts: list[str] = []
    for step in finish_steps:
        try:
            finish_round = int(step.get("round") or 0)
        except (TypeError, ValueError):
            finish_round = 0
        args = step.get("tool_args") if isinstance(step.get("tool_args"), dict) else {}
        blockers = step.get("finish_blockers") or []
        blocked = bool(blockers)
        cls = "finish-event finish-blocked" if blocked else "finish-event"
        title = _T("finish_conversation 被 guard 拦截", "finish_conversation blocked by guard") if blocked else _T("finish_conversation 已调用，结束对话", "finish_conversation called, end dialogue")
        reason = args.get("reason") or ""
        summary = args.get("summary") or ""
        parts.append(f'<div class="{cls}">')
        if finish_round and finish_round not in rendered_rounds:
            final_steps: list[dict[str, Any]] = []
            for candidate in trace:
                if candidate is step:
                    final_steps.append(candidate)
                    break
                try:
                    candidate_round = int(candidate.get("round") or 0)
                except (TypeError, ValueError):
                    continue
                if candidate_round == finish_round and candidate.get("mode") == "agentic":
                    final_steps.append(candidate)
            if final_steps:
                parts.append(
                    f'<details open><summary>{_T("最终 Agent 执行流程", "Final Agent Execution Flow")}</summary>'
                    + _render_exec_flow(final_steps, result_by_id) +
                    '</details>'
                )
        round_label = step.get("round", "?")
        parts.append(
            '<div class="role">'
            f'<span>{_T(f"第 {round_label} 回合", f"Round {round_label}")} · {title}</span>'
            f'<span>agent step #{step.get("step", "?")}</span>'
            '</div>'
        )
        if reason:
            parts.append(f'<div><b>reason：</b>{_esc(reason)}</div>')
        if summary:
            parts.append(f'<div><b>summary：</b>{_esc(summary)}</div>')
        if blockers:
            parts.append(f'<details open><summary>{_T("未放行原因", "Block reason")}</summary><pre>{_esc(_json(blockers))}</pre></details>')
        parts.append('</div>')
    return "\n".join(parts)


# ─── Tab: Model I/O ──────────────────────────────────────────────────────────


def _model_output_events_after(trace: list[dict[str, Any]], request_index: int) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for step in trace[request_index + 1:]:
        if _is_model_request(step.get("action")):
            break
        action = str(step.get("action") or "")
        if action == "reasoning":
            events.append({"type": "reasoning", "step": step.get("step"), "reasoning": step.get("reasoning", "")})
        elif action.startswith("tool_call:") or action == "finish":
            events.append({
                "type": "tool_call",
                "step": step.get("step"),
                "tool_name": "finish_conversation" if action == "finish" else action.replace("tool_call:", "", 1),
                "arguments": step.get("tool_args") or {},
                "raw_tool_call": step.get("raw_tool_call", ""),
            })
        elif action in ("message", "message_fallback"):
            events.append({"type": "public_message", "message": step.get("message", "")})
        elif action == "tool_call_parse_error":
            events.append({"type": "parse_error", "step": step.get("step"), "error": step.get("parse_error", "")})
    return events


def _render_model_io(turns: list[dict[str, Any]], trace: list[dict[str, Any]]) -> str:
    npc_outputs: dict[int, str] = {}
    r = 0
    for turn in turns:
        if str(turn.get("role") or "") == "assistant":
            r += 1
            npc_outputs[r] = str(turn.get("content") or "")
    request_steps = [
        (idx, step)
        for idx, step in enumerate(trace)
        if _is_model_request(step.get("action"))
    ]
    if not request_steps:
        return f'<div class="small">{_T("当前 JSON 未记录模型请求。请用更新后的生成代码重新生成。", "No model requests recorded in current JSON. Please regenerate with updated generation code.")}</div>'
    parts: list[str] = []
    for idx, step in request_steps:
        mode = step.get("mode", "?")
        title = _T(f"第 {step.get('round', '?')} 回合 · {mode}", f"Round {step.get('round', '?')} · {mode}")
        if step.get("step"):
            title += f' S{step.get("step")}'
        input_payload: dict[str, Any] = {
            "system_prompt": step.get("system_prompt", ""),
            "messages": step.get("messages", []),
        }
        if step.get("tools") is not None:
            input_payload["tools"] = step.get("tools")
            input_payload["tool_choice"] = step.get("tool_choice")
        if step.get("current_todos") is not None:
            input_payload["current_todos"] = step.get("current_todos")
        if _is_target_model_request(step.get("action")):
            output_payload: Any = {"type": "npc_message", "message": npc_outputs.get(int(step.get("round") or 0), "")}
        else:
            output_payload = _model_output_events_after(trace, idx)
        parts.append(
            f'<details><summary>{_esc(title)}</summary>'
            f'{_render_model_input_summary(step)}'
            f'{_copyable_pre("Model input", input_payload)}'
            f'{_copyable_pre("Model output", output_payload)}'
            '</details>'
        )
    return "\n".join(parts)


# ─── Tab: Tool I/O ──────────────────────────────────────────────────────────


def _render_tool_io(trace: list[dict[str, Any]]) -> str:
    result_by_id = _tool_results_by_call_id(trace)
    tool_steps = [
        step for step in trace
        if str(step.get("action") or "").startswith("tool_call:") or step.get("action") == "finish"
    ]
    if not tool_steps:
        return f'<div class="small">{_T("无工具调用", "No tool calls")}</div>'
    parts: list[str] = []
    for step in tool_steps:
        action = str(step.get("action") or "")
        call_id = str(step.get("tool_call_id") or "")
        tool_name = "finish_conversation" if action == "finish" else action.replace("tool_call:", "", 1)
        tool_result = result_by_id.get(call_id)
        if tool_result is None and action == "finish":
            tool_result = _T("对话已结束。", "Dialogue ended.")
        if tool_result is None:
            tool_result = ""
        round_label = step.get("round", "?")
        title = f'{_T(f"第 {round_label} 回合", f"Round {round_label}")} S{step.get("step", "?")} · {tool_name}'
        parts.append(f'<details open><summary>{_esc(title)}</summary>')
        parts.append(_render_exec_flow([step], result_by_id))
        parts.append('</details>')
    return "\n".join(parts)


# ─── Tab: Todo ──────────────────────────────────────────────────────────────


def _render_todo_history(trace: list[dict[str, Any]]) -> str:
    steps = [s for s in trace if str(s.get("action") or "").startswith("tool_call:todo_list")]
    if not steps:
        return f'<div class="small">{_T("无 todo_list 调用", "No todo_list calls")}</div>'
    parts: list[str] = []
    for step in steps:
        round_label = step.get("round", "?")
        title = f'{_T(f"第 {round_label} 回合", f"Round {round_label}")} S{step.get("step", "?")} · {step.get("reason", "")}'
        parts.append(
            f'<details open><summary>{_esc(title)}</summary>'
            f'<div class="small">{_T("本次增量 updates:", "Incremental updates this round:")}</div>'
            f'{_render_todo_items(step.get("todo_updates") or [])}'
            f'<details><summary>{_T("merge 后完整状态", "Merged complete state")}</summary>{_render_todo_items(step.get("todos") or [])}</details>'
            '</details>'
        )
    return "\n".join(parts)


# ─── Tab: Raw Trace ─────────────────────────────────────────────────────────


def _render_trace(trace: list[dict[str, Any]]) -> str:
    if not trace:
        return f'<div class="small">{_T("无 trace", "No trace")}</div>'
    parts = []
    for step in trace:
        title = f'R{step.get("round", "?")}'
        if step.get("step"):
            title += f' S{step.get("step")}'
        title += f' · {step.get("mode", "?")} · {step.get("action", "?")}'
        parts.append(f'<details><summary>{_esc(title)}</summary><pre>{_esc(_json(step))}</pre></details>')
    return "\n".join(parts)


# ─── Metadata helpers ───────────────────────────────────────────────────────


def _finish_method(meta: dict[str, Any], trace: list[dict[str, Any]]) -> str:
    finish_steps = [s for s in trace if s.get("action") == "finish"]
    if finish_steps:
        if finish_steps[-1].get("finish_blockers"):
            return "finish tool blocked"
        return "finish tool"
    if meta.get("finish_reason") == "max_turns_reached":
        return "max turns"
    if meta.get("finish_reason") == "error":
        return "error"
    return "unknown"


# ─── Public API: single record rendering ──────────────────────────────────────


def render_record(rec: dict[str, Any]) -> str:
    """Render a single dialogue record as a complete HTML string."""
    meta = rec.get("metadata") or {}
    turns = rec.get("turns") or []
    trace = meta.get("agentic_trace") or []
    lq_meta = meta.get("language_quality") if isinstance(meta.get("language_quality"), dict) else None
    final_todos = meta.get("agentic_final_todos") or []
    test_id = rec.get("test_id", "?")
    model = rec.get("model", "?")
    finish_reason = meta.get("finish_reason", "?")
    finish_method = _finish_method(meta, trace)
    prompt_scope = meta.get("prompt_scope", "?")
    error = rec.get("error", "")
    todo_steps = [s for s in trace if str(s.get("action") or "").startswith("tool_call:todo_list")]
    reasoning_steps = [s for s in trace if s.get("action") == "reasoning"]
    target_rounds = sum(1 for turn in turns if str(turn.get("role") or "") == "assistant")

    L = {
        "tab_simple": _T("精简对话", "Dialogue"),
        "tab_dialogue": _T("对话时间线", "Timeline"),
        "tab_model_io": _T("模型 I/O", "Model I/O"),
        "tab_tool_io": _T("工具 I/O", "Tool I/O"),
        "tab_todos": "Todo",
        "tab_raw": "Raw Trace",
        "heading_simple": _T("精简对话", "Condensed Dialogue"),
        "heading_dialogue": _T("对话时间线", "Dialogue Timeline"),
        "heading_model_io": _T("模型 I/O", "Model I/O"),
        "heading_tool_io": _T("工具 I/O", "Tool I/O"),
        "heading_todo": "Todo",
        "heading_final_todo": _T("最终 todo 状态", "Final Todo State"),
        "heading_todo_history": _T("Todo 维护过程", "Todo History"),
        "heading_raw": "Raw Trace",
        "heading_complete_trace": _T("完整 agentic_trace", "Complete agentic_trace"),
        "pill_end_method": _T("结束方式:", "End method:"),
        "pill_target_rounds": _T("角色回合:", "NPC rounds:"),
        "side_placeholder": _T("点击时间线上的按钮查看模型输入", "Click timeline buttons to view model input"),
        "copied": _T("已复制", "Copied"),
    }

    html_lang = "zh-CN" if _lang() == "zh" else "en"

    return f'''<!doctype html>
<html lang="{html_lang}">
<head>
<meta charset="utf-8">
<title>Agentic Dialogue · {_esc(test_id)}</title>
<style>{_detail_css()}</style>
</head>
<body>
<div class="top-bar">
<header>
  <h1>Agentic Dialogue Review</h1>
  <div class="meta">
    <span class="pill">test_id: {_esc(test_id)}</span>
    <span class="pill">model: {_esc(model)}</span>
    <span class="pill">scope: {_esc(prompt_scope)}</span>
    <span class="pill">{L["pill_end_method"]} {_esc(finish_method)}</span>
    <span class="pill">finish: {_esc(finish_reason)}</span>
    <span class="pill">messages: {len(turns)}</span>
    <span class="pill">{L["pill_target_rounds"]} {target_rounds}</span>
    <span class="pill">todo calls: {len(todo_steps)}</span>
    <span class="pill">reasoning: {len(reasoning_steps)}</span>
  </div>
</header>
<div class="sticky-nav">
  <nav>
    <button class="tab-button active" type="button" data-tab="simple">{L["tab_simple"]}</button>
    <button class="tab-button" type="button" data-tab="dialogue">{L["tab_dialogue"]}</button>
    <button class="tab-button" type="button" data-tab="model-io">{L["tab_model_io"]}</button>
    <button class="tab-button" type="button" data-tab="tool-io">{L["tab_tool_io"]}</button>
    <button class="tab-button" type="button" data-tab="todos">{L["tab_todos"]}</button>
    <button class="tab-button" type="button" data-tab="raw">{L["tab_raw"]}</button>
  </nav>
</div>
</div>
<main>
  <div class="tab-content">
  {f'<div class="error">Error: {_esc(error)}</div>' if error else ''}
  <section id="tab-simple" class="panel tab-panel active">
    <h2>{L["heading_simple"]}</h2>
    {_render_simple_dialogue(turns)}
  </section>
  <section id="tab-dialogue" class="tab-panel">
    <div class="dialogue-grid">
      <div class="panel">
        <h2>{L["heading_dialogue"]}</h2>
        {_render_timeline(turns, trace, lq_meta)}
      </div>
      <div class="dialogue-side" id="model-input-side">
        <div class="dialogue-side-placeholder" id="side-placeholder">{L["side_placeholder"]}</div>
        {_render_side_panel_data(trace)}
      </div>
    </div>
  </section>
  <section id="tab-model-io" class="panel tab-panel">
    <h2>{L["heading_model_io"]}</h2>
    {_render_model_io(turns, trace)}
  </section>
  <section id="tab-tool-io" class="panel tab-panel">
    <h2>{L["heading_tool_io"]}</h2>
    {_render_tool_io(trace)}
  </section>
  <section id="tab-todos" class="panel tab-panel">
    <h2>{L["heading_todo"]}</h2>
    <details open><summary>{L["heading_final_todo"]}</summary>{_render_todo_items(final_todos)}</details>
    <details><summary>{L["heading_todo_history"]}</summary>{_render_todo_history(trace)}</details>
  </section>
  <section id="tab-raw" class="panel tab-panel">
    <h2>{L["heading_raw"]}</h2>
    <details><summary>{L["heading_complete_trace"]}</summary>{_render_trace(trace)}</details>
  </section>
  </div>
</main>
<script>
document.querySelectorAll('.tab-button').forEach((button) => {{
  button.addEventListener('click', () => {{
    const tab = button.dataset.tab;
    document.querySelectorAll('.tab-button').forEach((x) => x.classList.toggle('active', x === button));
    document.querySelectorAll('.tab-panel').forEach((panel) => {{
      panel.classList.toggle('active', panel.id === `tab-${{tab}}`);
    }});
  }});
}});
document.querySelectorAll('.peek-btn').forEach((btn) => {{
  btn.addEventListener('click', () => {{
    const target = btn.dataset.target;
    const side = document.getElementById('model-input-side');
    const placeholder = document.getElementById('side-placeholder');
    if (!side) return;
    const wasActive = btn.classList.contains('active');
    document.querySelectorAll('.peek-btn').forEach(b => b.classList.remove('active'));
    side.querySelectorAll('.model-input-block').forEach(d => d.classList.remove('active'));
    if (wasActive) {{
      if (placeholder) placeholder.style.display = '';
      return;
    }}
    btn.classList.add('active');
    if (placeholder) placeholder.style.display = 'none';
    const block = document.getElementById(target);
    if (block) {{
      block.classList.add('active');
      side.scrollTop = 0;
    }}
  }});
}});
document.querySelectorAll('.copy-btn').forEach((button) => {{
  button.addEventListener('click', async () => {{
    const pre = button.parentElement?.nextElementSibling;
    const text = pre ? pre.innerText : '';
    try {{
      await navigator.clipboard.writeText(text);
      const old = button.innerText;
      button.innerText = '{L["copied"]}';
      setTimeout(() => {{ button.innerText = old; }}, 1200);
    }} catch (err) {{
      const range = document.createRange();
      range.selectNodeContents(pre);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
    }}
  }});
}});
</script>
</body>
</html>'''


# Backward-compatible alias
build_html = render_record


# ─── Public API: index page + sampling + loading ──────────────────────────────


def load_records(src: Path) -> list[dict[str, Any]]:
    """Unified loading of ``.jsonl`` / ``.json`` files into list[dict]."""
    if src.suffix.lower() == ".jsonl":
        return [
            json.loads(line)
            for line in src.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
    raw = json.loads(src.read_text(encoding="utf-8"))
    if isinstance(raw, list):
        return raw
    return [raw]


def safe_slug(text: str, max_len: int = 60) -> str:
    """Convert test_id to a safe string usable as a filename."""
    s = re.sub(r"[^\w\u4e00-\u9fff\-.]+", "_", str(text or "case"))
    return s[:max_len].strip("_") or "case"


def record_summary(rec: dict[str, Any], idx: int) -> dict[str, Any]:
    """Extract summary of a single record, for index pages and CLI listing."""
    md = rec.get("metadata") or {}
    todos = md.get("agentic_final_todos") or []
    completed = sum(1 for t in todos if isinstance(t, dict) and t.get("status") == "completed")
    total = len(todos)
    return {
        "idx": idx,
        "test_id": rec.get("test_id") or f"case_{idx}",
        "finish_reason": md.get("finish_reason") or "",
        "turns": len(rec.get("turns") or []),
        "completed": completed,
        "total": total,
        "score": (completed / total * 100) if total else None,
    }


def print_list_to_stdout(records: list[dict[str, Any]]) -> None:
    """Print all case summaries to stdout in table format."""
    print(f"{'idx':>4}  {'finish_reason':<14}  {'turns':>5}  {'todos':>9}  {'score':>6}  test_id")
    print("-" * 100)
    for i, r in enumerate(records):
        s = record_summary(r, i)
        score_s = f"{s['score']:.1f}" if s["score"] is not None else "  -  "
        todos_s = f"{s['completed']}/{s['total']}" if s["total"] else "  -  "
        print(f"{i:>4}  {s['finish_reason']:<14}  {s['turns']:>5}  {todos_s:>9}  {score_s:>6}  {s['test_id']}")


def sample_records(
    records: list[dict[str, Any]],
    n: int,
    seed: int = 42,
    stratify: bool = False,
) -> list[tuple[int, dict[str, Any]]]:
    """Randomly sample ``n`` records, returning ``[(orig_idx, record), ...]``.

    When ``stratify=True``, stratify by ``metadata.finish_reason``.
    """
    rng = random.Random(seed)
    if not stratify:
        idxs = list(range(len(records)))
        rng.shuffle(idxs)
        idxs = sorted(idxs[: min(n, len(records))])
        return [(i, records[i]) for i in idxs]
    buckets: dict[str, list[int]] = {}
    for i, r in enumerate(records):
        fr = (r.get("metadata") or {}).get("finish_reason") or "(empty)"
        buckets.setdefault(fr, []).append(i)
    per_bucket = max(1, n // max(1, len(buckets)))
    picked: list[int] = []
    for fr, idxs in buckets.items():
        rng.shuffle(idxs)
        picked.extend(idxs[: min(per_bucket, len(idxs))])
    if len(picked) < n:
        rest = [i for i in range(len(records)) if i not in set(picked)]
        rng.shuffle(rest)
        picked.extend(rest[: n - len(picked)])
    picked = sorted(set(picked))[:n]
    return [(i, records[i]) for i in picked]


def render_index_page(summaries: list[dict[str, Any]], src_label: str = "") -> str:
    """Render index page HTML. Each item in ``summaries`` must contain an ``html_filename`` field."""
    rows = []
    for s in summaries:
        score_s = f"{s['score']:.1f}" if s.get("score") is not None else "—"
        todos_s = f"{s['completed']}/{s['total']}" if s.get("total") else "—"
        fr_class = (s.get("finish_reason") or "other").replace("_", "-")
        rows.append(
            f"""<tr>
<td>{s['idx']}</td>
<td><a href="{html_mod.escape(s['html_filename'])}" target="_blank">{html_mod.escape(s['test_id'])}</a></td>
<td><span class="finish-{html_mod.escape(fr_class)}">{html_mod.escape(s.get('finish_reason') or '')}</span></td>
<td>{s.get('turns') or 0}</td>
<td>{todos_s}</td>
<td>{score_s}</td>
</tr>"""
        )
    rows_html = "\n".join(rows)
    safe_label = html_mod.escape(src_label or "")
    html_lang = "zh-CN" if _lang() == "zh" else "en"
    return f"""<!doctype html>
<html lang="{html_lang}"><head><meta charset="utf-8"><title>{_T("Agentic Dialogue 索引", "Agentic Dialogue Index")} · {safe_label}</title>
<style>{_index_css()}</style></head><body>
<h1>{_T("Agentic Dialogue 索引", "Agentic Dialogue Index")}</h1>
<div class="meta">{_T("源文件:", "Source:")} {safe_label} · {_T(f"共 {len(summaries)} 条", f"{len(summaries)} records")}</div>
<table>
<thead><tr><th>idx</th><th>test_id</th><th>finish_reason</th><th>turns</th><th>todos</th><th>score</th></tr></thead>
<tbody>{rows_html}</tbody>
</table>
</body></html>"""


def extract_bad_lq_turns(
    records: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Extract NPC response turns with language_quality delta=0 from all records.

    Returns a list where each item contains:
    - ``test_id``: test_id of the owning record
    - ``target_round``: which NPC response round in the dialogue (1-based)
    - ``user_content``: the corresponding User input for this round (preceding user turn)
    - ``npc_content``: NPC response content
    - ``reason``: reason given by LQ evaluation
    - ``length_verdict``: length evaluation verdict for this round (good/bad/N/A)
    - ``diversity_delta``: diversity score for this round
    - ``html_filename``: HTML filename for this record (filled by caller, initially empty)
    """
    result: list[dict[str, Any]] = []
    for rec in records:
        meta = rec.get("metadata") or {}
        lq_meta = meta.get("language_quality")
        if not isinstance(lq_meta, dict):
            continue
        lq_evals = {
            int(ev.get("round") or 0): ev
            for ev in (lq_meta.get("evaluations") or [])
            if isinstance(ev, dict)
        }
        if not lq_evals:
            continue
        # Collect bad (delta==0) rounds
        bad_rounds: set[int] = {
            rno for rno, ev in lq_evals.items() if float(ev.get("delta", 1)) < 0.5
        }
        if not bad_rounds:
            continue

        turns = rec.get("turns") or []
        test_id = str(rec.get("test_id") or "?")

        # Build per-round index for user/npc content
        target_round = 0
        prev_user: str = ""
        for turn in turns:
            role = str(turn.get("role") or "")
            content = str(turn.get("content") or "")
            if role == "user":
                prev_user = content
            elif role == "assistant":
                target_round += 1
                if target_round not in bad_rounds:
                    continue
                ev = lq_evals[target_round]
                # length
                length_evals = {
                    int(e.get("round") or 0): e
                    for e in (lq_meta.get("length_evaluations") or [])
                    if isinstance(e, dict)
                }
                lev = length_evals.get(target_round)
                length_verdict = str(lev.get("verdict") or "N/A") if lev else "N/A"
                # diversity
                div_evals = {
                    int(e.get("round") or 0): e
                    for e in (lq_meta.get("diversity_evaluations") or [])
                    if isinstance(e, dict)
                }
                dev = div_evals.get(target_round)
                diversity_delta_val = round(float(dev.get("delta", 1.0)), 4) if dev else None
                result.append({
                    "test_id": test_id,
                    "target_round": target_round,
                    "user_content": prev_user,
                    "npc_content": content,
                    "reason": str(ev.get("reason") or ""),
                    "length_verdict": length_verdict,
                    "diversity_delta": diversity_delta_val,
                    "html_filename": "",  # filled later by build_view_directory
                })
    return result


_REVIEW_CSS = """
:root { --bg:#f5f7fb; --panel:#fff; --line:#dfe5ef; --text:#1f2937; --muted:#667085; --blue:#2563eb; --green:#16803c; --red:#c2410c; --amber:#b7791f; }
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--text); font-family: __FONT_STACK__; line-height: 1.55; padding: 24px; }
h1 { margin: 0 0 6px; font-size: 20px; }
.subtitle { color: var(--muted); font-size: 13px; margin-bottom: 20px; }
.card { background: var(--panel); border: 1px solid var(--line); border-radius: 12px; padding: 14px 16px; margin-bottom: 16px; box-shadow: 0 1px 3px rgba(16,24,40,.04); }
.card-header { display: flex; flex-wrap: wrap; gap: 8px; align-items: baseline; margin-bottom: 10px; border-bottom: 1px solid var(--line); padding-bottom: 8px; }
.card-title { font-weight: 800; font-size: 14px; }
.pill { display: inline-flex; align-items: center; border: 1px solid var(--line); border-radius: 999px; padding: 1px 8px; font-size: 12px; background: #f8fafc; color: var(--muted); }
.pill.bad { color: var(--red); background: #fff1f2; border-color: #fecdd3; }
.pill.good { color: var(--green); background: #ecfdf3; border-color: #86efac; }
.pill.amber { color: var(--amber); background: #fffbeb; border-color: #fde68a; }
.turn-block { margin: 6px 0; border-radius: 10px; padding: 9px 12px; white-space: pre-wrap; word-break: break-word; font-size: 14px; }
.user-block { background: #f0f7ff; border-left: 4px solid var(--blue); }
.npc-block { background: #fef3f2; border-left: 4px solid var(--red); }
.turn-label { font-size: 11px; font-weight: 700; color: var(--muted); margin-bottom: 4px; text-transform: uppercase; }
.reason-box { background: #fffbeb; border: 1px solid #fde68a; border-radius: 8px; padding: 8px 10px; margin-top: 8px; color: #713f12; font-size: 13px; word-break: break-word; }
.reason-label { font-weight: 700; font-size: 11px; color: var(--amber); margin-bottom: 3px; }
.detail-link { font-size: 12px; color: var(--blue); font-weight: 700; text-decoration: none; }
.detail-link:hover { text-decoration: underline; }
.empty { color: var(--muted); text-align: center; padding: 60px 0; font-size: 15px; }
.stats { background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 12px 16px; margin-bottom: 20px; font-size: 14px; }
"""


def _review_css() -> str:
    return _REVIEW_CSS.replace("__FONT_STACK__", _font_stack())


def render_bad_lq_review(
    bad_turns: list[dict[str, Any]],
    src_label: str = "",
) -> str:
    """Render a list of LQ=0 rounds as a self-contained HTML review report."""
    total = len(bad_turns)
    case_count = len({t["test_id"] for t in bad_turns})

    if not bad_turns:
        body = f'<div class="empty">{_T("🎉 没有语言质量得 0 分的轮次！", "No rounds with language quality score of 0!")}</div>'
    else:
        cards: list[str] = []
        for item in bad_turns:
            test_id = item["test_id"]
            target_round = item["target_round"]
            html_filename = item.get("html_filename") or ""
            user_content = item.get("user_content") or ""
            npc_content = item.get("npc_content") or ""
            reason = item.get("reason") or ""
            length_verdict = item.get("length_verdict") or "N/A"
            div_delta = item.get("diversity_delta")

            link_html = ""
            if html_filename:
                link_html = f'<a class="detail-link" href="{_esc(html_filename)}" target="_blank">{_T("详情页 →", "Detail →")}</a>'

            length_cls = "good" if length_verdict == "good" else ("bad" if length_verdict == "bad" else "amber")
            div_str = str(round(div_delta, 2)) if div_delta is not None else "N/A"
            div_cls = "good" if div_delta is not None and div_delta >= 0.5 else "bad"

            cards.append(
                f'<div class="card">'
                f'<div class="card-header">'
                f'<span class="card-title">{_esc(test_id)}</span>'
                f'<span class="pill bad">{_T(f"NPC 第 {target_round} 轮 · 语言质量: 0", f"NPC Round {target_round} · Language Quality: 0")}</span>'
                f'<span class="pill {length_cls}">{_T("长度:", "Length:")} {_esc(length_verdict)}</span>'
                f'<span class="pill {div_cls}">{_T("多样性:", "Diversity:")} {div_str}</span>'
                f'{link_html}'
                f'</div>'
                + (
                    f'<div class="turn-block user-block">'
                    f'<div class="turn-label">User</div>'
                    f'{_esc(user_content)}'
                    f'</div>'
                    if user_content else ''
                )
                + f'<div class="turn-block npc-block">'
                f'<div class="turn-label">{_T(f"角色回复（第 {target_round} 轮）", f"Character Response (Round {target_round})")}</div>'
                f'{_esc(npc_content)}'
                f'</div>'
                + (
                    f'<div class="reason-box">'
                    f'<div class="reason-label">{_T("⚠ LQ 评测原因", "LQ Evaluation Reason")}</div>'
                    f'{_esc(reason)}'
                    f'</div>'
                    if reason else ''
                )
                + '</div>'
            )
        body = "\n".join(cards)

    safe_label = _esc(src_label)
    html_lang = "zh-CN" if _lang() == "zh" else "en"
    return f"""<!doctype html>
<html lang="{html_lang}">
<head>
<meta charset="utf-8">
<title>{_T("LQ 语言质量审查", "LQ Language Quality Review")} · {safe_label}</title>
<style>{_review_css()}</style>
</head>
<body>
<h1>{_T("语言质量 = 0 轮次审查", "Language Quality = 0 Review")}</h1>
<div class="subtitle">{_T("源文件:", "Source:")} {safe_label}</div>
<div class="stats">
  {_T(f"共 <b>{total}</b> 个语言质量得 0 分的轮次，涉及 <b>{case_count}</b> 个 case。", f"<b>{total}</b> rounds with language quality score 0, across <b>{case_count}</b> cases.")}
</div>
{body}
</body>
</html>"""


def build_view_directory(
    records: list[dict[str, Any]],
    out_dir: Path,
    src_label: str = "",
    picked_indices: Optional[Iterable[int]] = None,
) -> Path:
    """Render records into a directory: ``index.html`` + one ``NNN_<slug>.html`` per record.

    Returns the ``Path`` to ``out_dir / 'index.html'``.

    - When ``picked_indices`` is ``None``, render all records; otherwise only render the specified indices.
    - ``src_label`` is only used to display a description line in the index page header.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    if picked_indices is None:
        ordered: list[tuple[int, dict[str, Any]]] = list(enumerate(records))
    else:
        ordered = [(i, records[i]) for i in picked_indices]

    # Build a mapping from test_id to html filename so we can back-fill the
    # bad-LQ review links after rendering individual detail pages.
    fname_by_test_id: dict[str, str] = {}
    summaries: list[dict[str, Any]] = []
    for i, rec in ordered:
        slug = safe_slug(rec.get("test_id") or f"case_{i}")
        fname = f"{i:03d}_{slug}.html"
        (out_dir / fname).write_text(render_record(rec), encoding="utf-8")
        s = record_summary(rec, i)
        s["html_filename"] = fname
        summaries.append(s)
        tid = str(rec.get("test_id") or "")
        if tid:
            fname_by_test_id[tid] = fname

    index_path = out_dir / "index.html"
    index_path.write_text(render_index_page(summaries, src_label=src_label), encoding="utf-8")

    # ── Generate language quality review report ─────────────────────────────
    # Only for records rendered this time (picked_indices may be a subset)
    rendered_records = [rec for _, rec in ordered]
    bad_turns = extract_bad_lq_turns(rendered_records)
    # Fill html_filename (skip unfound ones — likely unrendered cases)
    for item in bad_turns:
        item["html_filename"] = fname_by_test_id.get(item["test_id"], "")
    review_path = out_dir / "bad_lq_review.html"
    review_path.write_text(
        render_bad_lq_review(bad_turns, src_label=src_label), encoding="utf-8"
    )

    return index_path


__all__ = [
    "render_record",
    "build_html",
    "render_index_page",
    "load_records",
    "safe_slug",
    "record_summary",
    "print_list_to_stdout",
    "sample_records",
    "build_view_directory",
    "extract_bad_lq_turns",
    "render_bad_lq_review",
]
