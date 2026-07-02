"""Shared helpers for stripping private reasoning/thinking tags from model output.

Some reasoning models (Qwen3 / HER / QwQ style) emit thinking inside
``<thinking>...</thinking>`` blocks (with the ``-ing`` suffix), while others use
``<think>...</think>`` or ``<reason>...</reason>``. Remote vLLM reasoning
parsers are occasionally unstable for the ``<thinking>`` variant: the opening
tag may be consumed into the native ``reasoning_content`` channel while the
closing tag and body leak into ``content``. These helpers normalize all three
tag families so callers can robustly recover the public text and the private
reasoning regardless of which form the model/gateway produced.

The module is dependency-free (only ``re``) and lives in ``core`` so that
``generators``, ``models`` and ``evaluators`` can all reuse it without
introducing a circular dependency.
"""

from __future__ import annotations

import re

__all__ = ["strip_reasoning_tags", "clean_public_text"]

_DEFAULT_TAGS: tuple[str, ...] = ("think", "thinking", "reason")


def strip_reasoning_tags(
    content: str,
    tags: tuple[str, ...] = _DEFAULT_TAGS,
) -> tuple[str, str, bool]:
    """Remove private reasoning/thinking tags from ``content``.

    Handles three shapes for every tag in ``tags``:
      1. Complete block: ``<tag>...private...</tag>`` -> private kept as reasoning.
      2. Orphan closing tag: ``...private...</tag>`` -> text before it is reasoning
         (covers the case where the gateway already stripped the opening tag but
         left the body + closing tag in ``content``).
      3. Orphan opening tag: ``<tag>...private`` -> text after it is reasoning
         (covers a truncated/unclosed thinking block).

    Returns ``(cleaned_text, joined_reasoning, extracted_flag)`` where
    ``joined_reasoning`` is the concatenation of every stripped private segment
    (in encounter order) and ``extracted_flag`` is True iff anything was removed.
    """
    text = str(content or "")
    reasoning_parts: list[str] = []
    extracted = False
    for tag in tags:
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


def clean_public_text(content: str, tags: tuple[str, ...] = _DEFAULT_TAGS) -> str:
    """Return only the public (non-reasoning) text, dropping any private segments."""
    text, _, _ = strip_reasoning_tags(content, tags=tags)
    text = re.sub(r"</?(?:think|thinking|reason)>", "", text, flags=re.I)
    text = re.sub(r"^公开台词[:：]\s*", "", text).strip()
    return text
