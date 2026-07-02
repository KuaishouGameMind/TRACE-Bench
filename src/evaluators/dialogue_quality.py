"""Language quality evaluation for Agentic-generated dialogue.jsonl (fully decoupled from generation pipeline).

Three dimensions each use ±1 scoring at their most natural granularity, with consistent scale (per-turn) for direct comparison/averaging:

- ``length``: per-**turn** (Chinese/mixed uses CJK char count or non-space length; English uses word count; +1 if within thresholds, 0 otherwise)
- ``language_quality``: per-**turn** (one LLM call evaluates one character reply as a whole;
  good +1 / bad -1); **without dialogue context**, only checking if the reply itself is fluent.
- ``diversity``: per-**sentence** (split by 。！？；!?;\n; compute char bigram Jaccard between current character sentence and all previous character sentences, take max; > ``DIVERSITY_SIMILARITY_THRESHOLD``
  means duplicate → -1, otherwise +1; first sentence defaults to +1). This dimension requires cross-sentence comparison, so it stays per-sentence.

Input: ``dialogue.jsonl``; output: writes results into each record's
``metadata.language_quality`` (field structure consistent with history, ``agentic_scoring`` /
``agentic_leaderboard`` need no changes).

The module does not depend on the Agentic generator and does not modify dialogue content; it only appends metadata fields.
"""

from __future__ import annotations

import json
import logging
import queue
import re
import threading
import time
from contextlib import nullcontext
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, field_validator
from rich.live import Live

from src.core.concurrency import ConcurrencyManager
from src.core.io import read_jsonl_records, write_jsonl_records
from src.core.json_llm import parse_llm_json_model
from src.core.progress import SimpleProgressTracker
from src.core.prompt_store import get_prompt_store
from src.core.text_tags import strip_reasoning_tags

logger = logging.getLogger(__name__)

# ── Length evaluation constants ─────────────────────────────────────────────
LENGTH_MIN_CHARS = 15
LENGTH_MAX_CHARS = 150
LENGTH_MIN_WORDS_EN = 4
LENGTH_MAX_WORDS_EN = 80

# ── Diversity evaluation constants ────────────────────────────────────────────
DIVERSITY_LOW_THRESHOLD = 0.4
"""Low threshold: max-Jaccard ≤ this value is considered "not duplicate", delta = +1."""

DIVERSITY_HIGH_THRESHOLD = 0.6
"""High threshold: max-Jaccard ≥ this value is considered "clearly duplicate", delta = -1.
0.6 is empirically a robust boundary between "paraphrasing vs template repetition"."""

# Backward-compatible parameter name (old code uses single threshold, equivalent to low=high=DIVERSITY_SIMILARITY_THRESHOLD)
DIVERSITY_SIMILARITY_THRESHOLD = DIVERSITY_HIGH_THRESHOLD

DIVERSITY_MIN_SENTENCE_CHARS = 5
"""Sentences shorter than this length are excluded from diversity evaluation, to avoid noise from "mm"/"ok" type responses."""

# ── Field names (preserve history, ensure agentic_scoring / leaderboard need no changes) ──────────────
META_KEY = "language_quality"
DIMENSIONS = ("diversity", "language_quality")

# ── Sentence splitting ──────────────────────────────────────────────────────
_SENT_SPLIT_RE = re.compile(r"[。！？；!?;\n]+")
_EN_WORD_RE = re.compile(r"[A-Za-z]+(?:[-'][A-Za-z]+)*")


def _cjk_char_count(text: str) -> int:
    return sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")


def _split_sentences(text: str) -> list[str]:
    """Split mixed Chinese-English sentences: by 。！？；!?;\n, remove blank short sentences."""
    if not text:
        return []
    parts = _SENT_SPLIT_RE.split(text)
    return [s.strip() for s in parts if s and s.strip()]


# ── Internal utilities ──────────────────────────────────────────────────────


def _iter_target_replies_with_context(
    turns: Iterable[dict[str, Any]],
) -> list[tuple[int, str, str]]:
    """Return scorable ``(round_no, user_query, target_content)`` roleplay turns.

    ``user_query`` is the content of the immediately preceding user turn
    (empty string if the target speaks first with no preceding user message).
    A fixed target opening before any user input is excluded from LQ/length/diversity
    because it is seed data rather than target-model behavior.
    """
    out: list[tuple[int, str, str]] = []
    round_no = 0
    prev_user: str = ""
    has_seen_user: bool = False
    for t in turns or []:
        if not isinstance(t, dict):
            continue
        role = str(t.get("role") or "").strip()
        content = str(t.get("content") or "")
        if role == "user":
            prev_user = content
            has_seen_user = True
        elif role == "assistant":
            round_no += 1
            # Skip first-round fixed reply (character speaks first before receiving any user message)
            if has_seen_user:
                out.append((round_no, prev_user, content))
            prev_user = ""  # reset so next roleplay character turn won't re-use a stale query
    return out


def _iter_target_sentences(
    turns: Iterable[dict[str, Any]],
) -> list[tuple[int, int, str]]:
    """Return ``(round_no, sent_idx_in_round, sentence_text)`` for every roleplay character sentence.

    ``sent_idx_in_round`` is the 1-based index within that round."""
    out: list[tuple[int, int, str]] = []
    for round_no, _, content in _iter_target_replies_with_context(turns):
        for idx, sent in enumerate(_split_sentences(content), start=1):
            out.append((round_no, idx, sent))
    return out


def _empty_state() -> dict[str, Any]:
    return {
        "diversity_score": 0.0,
        "diversity_turn_count": 0,       # replies evaluated (per-turn, for averaging)
        "language_quality_score": 0,
        "language_quality_turn_count": 0,  # turns evaluated for LQ
        "length_score": 0,
        "length_turn_count": 0,            # turns evaluated for length
        "evaluations": [],            # language_quality per-turn evaluations
        "length_evaluations": [],     # length per-turn evaluations
        "diversity_evaluations": [],  # diversity per-turn evaluations
        "length_min_chars": LENGTH_MIN_CHARS,
        "length_max_chars": LENGTH_MAX_CHARS,
        "length_min_words_en": LENGTH_MIN_WORDS_EN,
        "length_max_words_en": LENGTH_MAX_WORDS_EN,
        "diversity_low_threshold": DIVERSITY_LOW_THRESHOLD,
        "diversity_high_threshold": DIVERSITY_HIGH_THRESHOLD,
    }


# ── Length evaluation (pure code, per-turn) ─────────────────────────────────


def _length_measure(text: str) -> tuple[str, int, int, int]:
    """Return ``(unit, value, lower, upper)`` for length scoring.

    This matches the historical benchmark unit while still skipping fixed
    openings: English-majority replies use word count; Chinese/mixed replies
    use CJK ideograph count, falling back to non-space length when no CJK exists.
    """
    cjk_chars = _cjk_char_count(text)
    words = _EN_WORD_RE.findall(text)
    latin_letters = sum(1 for ch in text if ch.isascii() and ch.isalpha())
    if words and latin_letters > cjk_chars:
        return "words", len(words), LENGTH_MIN_WORDS_EN, LENGTH_MAX_WORDS_EN
    value = cjk_chars if cjk_chars > 0 else len("".join(text.split()))
    return "cjk_chars", value, LENGTH_MIN_CHARS, LENGTH_MAX_CHARS


def evaluate_length(target_content: str, *, round_no: int) -> dict[str, Any]:
    """Deterministic length scoring for one roleplay reply (whole turn).

    good → 1, bad → 0 (consistent with diversity delta, average = [0,1] normalized score).
    """
    text = (target_content or "").strip()
    unit, value, lower, upper = _length_measure(text)
    unit_label = "words" if unit == "words" else "CJK/non-space chars"
    if lower <= value <= upper:
        verdict = "good"
        delta = 1
        reason = (
            f"Character reply has {value} {unit_label}, within range {lower}~{upper}."
        )
    else:
        verdict = "bad"
        delta = 0
        if value < lower:
            reason = f"Character reply has only {value} {unit_label}, below lower bound {lower}."
        else:
            reason = f"Character reply has {value} {unit_label}, exceeds upper bound {upper}."
    return {
        "round": round_no,
        "length_unit": unit,
        "length_value": value,
        "char_len": len(text),
        "nonspace_len": len("".join(text.split())),
        "cjk_chars": _cjk_char_count(text),
        "word_count": len(_EN_WORD_RE.findall(text)),
        "verdict": verdict,
        "delta": delta,
        "reason": reason,
        "min_chars": LENGTH_MIN_CHARS,
        "max_chars": LENGTH_MAX_CHARS,
        "min_words_en": LENGTH_MIN_WORDS_EN,
        "max_words_en": LENGTH_MAX_WORDS_EN,
    }


def score_length_for_turns(
    turns: Iterable[dict[str, Any]],
    progress_callback: Any = None,
) -> dict[str, Any]:
    """Run length scoring over scorable roleplay replies in ``turns``."""
    state = _empty_state()
    for round_no, _, content in _iter_target_replies_with_context(turns):
        rec = evaluate_length(content, round_no=round_no)
        state["length_score"] += rec["delta"]
        state["length_turn_count"] += 1
        state["length_evaluations"].append(rec)
        if progress_callback:
            try:
                progress_callback(advance=1, dim="length")
            except Exception:  # noqa: BLE001
                logger.exception("length progress_callback raised")
    return state


# ── Diversity evaluation (pure code, per-sentence char-bigram Jaccard) ─────


def _char_bigrams(text: str) -> set[str]:
    """Character bigram set; degrades to single-character set when length < 2, avoiding empty set and 0/0 division."""
    t = (text or "").strip()
    if len(t) < 2:
        return set(t)
    return {t[i : i + 2] for i in range(len(t) - 1)}


def bigram_jaccard(a: str, b: str) -> float:
    """Character bigram Jaccard similarity ∈ [0, 1]."""
    A = _char_bigrams(a)
    B = _char_bigrams(b)
    if not A and not B:
        return 1.0
    if not A or not B:
        return 0.0
    inter = len(A & B)
    union = len(A | B)
    return inter / union if union else 0.0


def diversity_delta(
    sim: float,
    *,
    low: float = DIVERSITY_LOW_THRESHOLD,
    high: float = DIVERSITY_HIGH_THRESHOLD,
) -> float:
    """Dead-zone piecewise linear: maps [0, 1] similarity to [0, 1] score delta.

    - sim ≤ low      → 1.0  (completely not duplicate, full score)
    - sim ≥ high     → 0.0  (clearly duplicate, zero score)
    - low < sim < high → linear interpolation 1 → 0 (highlights boundary differences)

    When ``low == high`` it degenerates to the old binary threshold (outputting only 0 or 1).
    """
    if high <= low:
        return 1.0 if sim <= low else 0.0
    if sim <= low:
        return 1.0
    if sim >= high:
        return 0.0
    return 1.0 - (sim - low) / (high - low)


def _verdict_from_delta(delta: float) -> str:
    """≥0.75 → good; ≤0.25 → bad; in between → borderline."""
    if delta >= 0.75:
        return "good"
    if delta <= 0.25:
        return "bad"
    return "borderline"


def score_diversity_for_turns(
    turns: Iterable[dict[str, Any]],
    *,
    low_threshold: float = DIVERSITY_LOW_THRESHOLD,
    high_threshold: float = DIVERSITY_HIGH_THRESHOLD,
    min_sentence_chars: int = DIVERSITY_MIN_SENTENCE_CHARS,
    similarity_threshold: Optional[float] = None,  # backward-compatible arg: single threshold → low=high
    progress_callback: Any = None,
) -> dict[str, Any]:
    """Per-turn diversity scoring (based on sentence-level char-bigram Jaccard, dead-zone piecewise linear).

    Scoring logic (per-turn):
    1. Split the current character reply into sentences, filter out short sentences with char count < ``min_sentence_chars``.
    2. Compute char-bigram Jaccard similarity between each valid sentence and all previous valid sentences,
       take the maximum ``max_sim`` across all (current_sentence, historical_sentence) pairs.
    3. If the current reply has no valid sentences, or history has no valid sentences, ``max_sim=0`` (considered not duplicate).
    4. Use :func:`diversity_delta` to map ``max_sim`` to [0, 1] as this turn's delta.
    5. Add all valid sentences from the current reply to the historical sentence pool for subsequent turns.

    The final ``diversity_score`` is the sum of all turn deltas (∈ [0, N]),
    ``diversity_turn_count`` records the number of replies evaluated; dividing them gives the [0, 1] average.

    ``similarity_threshold`` is a historical single-threshold compatibility entry: if provided, sets ``low=high=that_value``,
    behavior degenerates to the old binary version (for regression comparison).

    ``progress_callback(advance=1)`` is called once per completed turn evaluation.
    """
    if similarity_threshold is not None:
        low_threshold = high_threshold = float(similarity_threshold)
    state = _empty_state()
    state["diversity_low_threshold"] = low_threshold
    state["diversity_high_threshold"] = high_threshold

    # Historical sentence pool: (round_no, sentence_text)
    history_sents: list[tuple[int, str]] = []

    for round_no, _, content in _iter_target_replies_with_context(turns):
        # ── Step 1: Split sentences + filter short ones ──────────────────────────────
        cur_sents = [
            s for s in _split_sentences(content)
            if len(s) >= min_sentence_chars
        ]

        # ── Step 2: Find the most similar (current_sentence, historical_sentence) pair ──
        max_sim = 0.0
        most_similar: dict[str, Any] = {}

        if cur_sents and history_sents:
            best_sim = 0.0
            best_cur_sent = ""
            best_hist_sent = ""
            best_hist_round = 0
            for c_sent in cur_sents:
                for h_round, h_sent in history_sents:
                    sim = bigram_jaccard(c_sent, h_sent)
                    if sim > best_sim:
                        best_sim = sim
                        best_cur_sent = c_sent
                        best_hist_sent = h_sent
                        best_hist_round = h_round
            max_sim = best_sim
            if best_sim > 0:
                most_similar = {
                    "round": best_hist_round,
                    "cur_sentence": best_cur_sent[:60] + ("…" if len(best_cur_sent) > 60 else ""),
                    "hist_sentence": best_hist_sent[:60] + ("…" if len(best_hist_sent) > 60 else ""),
                    "similarity": round(best_sim, 4),
                }

        # ── Step 3: Calculate delta / verdict / reason ──────────────────────
        delta = diversity_delta(max_sim, low=low_threshold, high=high_threshold)
        delta = round(delta, 4)
        verdict = _verdict_from_delta(delta)

        if not cur_sents:
            reason = "Current reply has no valid sentences (too short or empty), treated as not duplicate"
        elif not history_sents:
            reason = "First valid reply, no historical sentences to compare"
        elif max_sim >= high_threshold:
            reason = (
                f"Max sentence similarity {round(max_sim, 4)} ≥ high threshold {high_threshold} → duplicate"
                f" (current: \"{most_similar.get('cur_sentence', '')}\""
                f" vs round {most_similar.get('round', '?')}: \"{most_similar.get('hist_sentence', '')}\")"
            )
        elif max_sim <= low_threshold:
            reason = (
                f"Max sentence similarity {round(max_sim, 4)} ≤ low threshold {low_threshold} → not duplicate"
            )
        else:
            reason = (
                f"Max sentence similarity {round(max_sim, 4)} in dead zone "
                f"({low_threshold}, {high_threshold}) → linear interpolation delta={delta}"
            )

        record = {
            "round": round_no,
            "cur_sentence_count": len(cur_sents),
            "max_similarity": round(max_sim, 4),
            "most_similar": most_similar,
            "low_threshold": low_threshold,
            "high_threshold": high_threshold,
            "verdict": verdict,
            "delta": delta,
            "reason": reason,
        }
        state["diversity_score"] = round(state["diversity_score"] + delta, 4)
        state["diversity_turn_count"] += 1
        state["diversity_evaluations"].append(record)

        # ── Step 4: Add current turn's valid sentences to history pool ────────────────
        for s in cur_sents:
            history_sents.append((round_no, s))

        if progress_callback:
            try:
                progress_callback(advance=1, dim="diversity")
            except Exception:  # noqa: BLE001
                logger.exception("diversity progress_callback raised")

    return state


# ── language_quality (per-turn LLM evaluation; one character reply = one call) ──
#
# Why per-turn not per-sentence:
# 1. A character reply is a semantic unit; splitting into sentences loses inter-sentence coherence info;
# 2. Granularity aligns perfectly with the length dimension (both ±1 per turn), total scores are directly comparable;
# 3. No need to stitch into full dialogue context; short prompt, focused judgment, low single-call cost.


def _build_lq_prompt(
    target_content: str,
    *,
    user_query: str = "",
) -> str:
    """Render the LQ prompt for one roleplay reply.

    Includes the preceding user message (``user_query``) as context so the
    judge can assess whether the reply is coherent given the question.
    Only *linguistic quality* (fluency, grammar, logic) is evaluated;
    persona consistency is intentionally excluded.
    """
    return get_prompt_store().text(
        "judges.language_quality",
        target_content=(target_content or "").strip(),
        user_query=(user_query or "").strip() or get_prompt_store().text("judges.language_quality_no_user_query"),
    ) + "\n"


class _LanguageQualityVerdict(BaseModel):
    model_config = ConfigDict(extra="ignore")

    verdict: Literal["good", "bad"]
    reason: str = ""

    @field_validator("verdict", mode="before")
    @classmethod
    def _normalize_verdict(cls, value: Any) -> str:
        return str(value or "").strip().lower()

    @field_validator("reason", mode="before")
    @classmethod
    def _normalize_reason(cls, value: Any) -> str:
        return str(value or "").strip()


def _parse_lq_verdict(raw: str) -> Optional[dict[str, str]]:
    """Parse and validate one ``{verdict, reason}`` object from LLM output.

    Reasoning models (Qwen3/HER) sometimes leak ``<thinking>`` blocks into the
    judge's ``content``. Strip them first so a thinking body containing a stray
    ``"reason":`` token cannot be mistaken for the real JSON verdict.
    """
    cleaned, _, extracted = strip_reasoning_tags(raw)
    candidate_raw = cleaned if extracted else raw
    verdict = parse_llm_json_model(candidate_raw, _LanguageQualityVerdict)
    if verdict is None:
        return _parse_lq_verdict_fallback(candidate_raw)
    return verdict.model_dump()


def _normalize_quotes(text: str) -> str:
    return (
        text.replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\uff02", '"')
    )


def _extract_lq_verdict_regex(text: str) -> Optional[dict[str, str]]:
    verdict_m = re.search(r'"verdict"\s*:\s*"(good|bad)"', text, re.IGNORECASE)
    if not verdict_m:
        return None
    reason = ""
    reason_start_m = re.search(r'"reason"\s*:\s*"', text)
    if reason_start_m:
        value_start = reason_start_m.end()
        brace_end = text.rfind("}")
        if brace_end > value_start:
            last_quote = text.rfind('"', value_start, brace_end)
            reason = text[value_start:last_quote if last_quote > value_start else brace_end].strip()
        else:
            last_quote = text.rfind('"', value_start)
            reason = text[value_start:last_quote].strip() if last_quote > value_start else ""
    return {"verdict": verdict_m.group(1).lower(), "reason": reason}


def _parse_lq_verdict_fallback(raw: str) -> Optional[dict[str, str]]:
    text = (raw or "").strip()
    if not text:
        return None
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
        text = text.strip()

    for candidate in (text, _normalize_quotes(text)):
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start >= 0 and end > start:
            candidate = candidate[start:end + 1]
        result = _extract_lq_verdict_regex(candidate)
        if result is not None:
            return result
    return None


def evaluate_llm_quality(
    turns: list[dict[str, Any]],
    *,
    judge_chat: Any,
    raw_log_path: Optional[Path] = None,
    conc: Optional[ConcurrencyManager] = None,
    progress_callback: Any = None,
) -> Optional[list[dict[str, Any]]]:
    """Per-turn LQ scoring: one Judge LLM call per roleplay reply.

    Only evaluates linguistic fluency (grammar/usage/logic), not persona consistency.
    good → +1, bad → 0. Does not split into sentences.

    Concurrency is controlled by the caller (``evaluate_dialogue_file``) via ``ThreadPoolExecutor``;
    this function does not manage its own concurrency. For retry / RPM rate limiting, pass ``conc``
    (``ConcurrencyManager``); LLM calls will go through ``conc.call()`` for retry guarantees
    and rate limiting.

    Returns a list of per-turn records (sorted by round_no); any single turn parse/call failure
    does not score but also does not invalidate the whole case — the turn is simply skipped in the
    returned list. Empty content turns are also skipped.

    ``judge_chat`` signature: ``(system_prompt: str, messages: list[dict]) -> str``
    (consistent with :meth:`LiteLLMModel.chat`).

    ``progress_callback(advance=1)`` is called once per completed turn evaluation.
    """
    items: list[tuple[int, str, str]] = []
    for round_no, user_query, content in _iter_target_replies_with_context(turns):
        text = (content or "").strip()
        if text:
            items.append((round_no, user_query, text))

    if not items:
        return []

    # Thread-safe lock for raw log writes
    _raw_log_lock = threading.Lock() if raw_log_path is not None else None

    def _append_raw_log(entry: dict[str, Any]) -> None:
        if raw_log_path is None:
            return
        line = json.dumps(entry, ensure_ascii=False)
        with _raw_log_lock:  # type: ignore[union-attr]
            with raw_log_path.open("a", encoding="utf-8") as f:
                f.write(line + "\n")

    def _call_one(item: tuple[int, str, str]) -> Optional[dict[str, Any]]:
        round_no, user_query, text = item
        prompt = _build_lq_prompt(text, user_query=user_query)
        messages = [{"role": "user", "content": prompt}]
        ts = time.strftime("%Y-%m-%dT%H:%M:%S")
        try:
            if conc is not None:
                raw = conc.call(judge_chat, "", messages)
            else:
                raw = judge_chat(system_prompt="", messages=messages)
        except Exception as e:  # noqa: BLE001
            logger.warning(
                "language_quality LLM call failed at round %s: %s", round_no, e
            )
            _append_raw_log({
                "ts": ts, "round": round_no,
                "prompt": prompt, "raw": None, "error": str(e),
            })
            return None
        # Immediately persist raw output (reasoning_content + content logged separately)
        if isinstance(raw, dict):
            raw_content = str(raw.get("content") or "")
            raw_reasoning = str(raw.get("reasoning_content") or "")
        else:
            raw_content = str(raw or "")
            raw_reasoning = ""
        _append_raw_log({
            "ts": ts, "round": round_no,
            "prompt": prompt,
            "reasoning_content": raw_reasoning,
            "content": raw_content,
        })
        parsed = _parse_lq_verdict(raw_content or str(raw or ""))
        if parsed is None:
            token_usage = raw.get("tokens") if isinstance(raw, dict) else None
            logger.warning(
                "language_quality LLM response unparseable at round %s: "
                "content_len=%s reasoning_len=%s tokens=%s content_preview=%r reasoning_preview=%r",
                round_no,
                len(raw_content),
                len(raw_reasoning),
                token_usage,
                raw_content[:200],
                raw_reasoning[:200],
            )
            return None
        delta = 1 if parsed["verdict"] == "good" else 0
        return {
            "round": round_no,
            "user_query": user_query,
            "content": text,
            "verdict": parsed["verdict"],
            "reason": parsed["reason"],
            "delta": delta,
        }

    results: list[dict[str, Any]] = []
    for item in items:
        rec = _call_one(item)
        if rec is not None:
            results.append(rec)
        if progress_callback:
            try:
                progress_callback(advance=1, dim="lq")
            except Exception:  # noqa: BLE001
                logger.exception("language_quality progress_callback raised")

    return results


def merge_llm_evaluation(
    state: dict[str, Any],
    llm_records: Optional[list[dict[str, Any]]],
) -> dict[str, Any]:
    """Fold per-sentence LQ records into the running state."""
    if not llm_records:
        return state
    for rec in llm_records:
        state["language_quality_score"] += int(rec.get("delta", 0))
        state["language_quality_turn_count"] += 1
        state["evaluations"].append(rec)
    return state


# ── End-to-end: process dialogue.jsonl ─────────────────────────────────────


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    return read_jsonl_records(path)


def _dump_jsonl(records: list[dict[str, Any]], path: Path) -> None:
    write_jsonl_records(path, records)


def _merge_state(dst: dict[str, Any], src: dict[str, Any]) -> None:
    """Merge per-dimension fields from ``src`` into ``dst`` in place.

    diversity_score uses float accumulation (per-sentence delta ∈ [0, 1]); length / language_quality
    use int accumulation (delta ∈ {0, 1}).
    """
    dst["diversity_score"] = round(
        float(dst.get("diversity_score") or 0) + float(src.get("diversity_score") or 0),
        4,
    )
    dst["diversity_turn_count"] = (
        int(dst.get("diversity_turn_count") or 0)
        + int(src.get("diversity_turn_count") or 0)
    )
    for k in ("language_quality_score", "language_quality_turn_count",
               "length_score", "length_turn_count"):
        dst[k] = int(dst.get(k, 0)) + int(src.get(k, 0))
    for k in ("evaluations", "length_evaluations", "diversity_evaluations"):
        if src.get(k):
            dst.setdefault(k, []).extend(src[k])


def evaluate_record(
    record: dict[str, Any],
    *,
    enable_length: bool = True,
    enable_diversity: bool = True,
    enable_llm: bool = True,
    judge_chat: Any = None,
    low_threshold: float = DIVERSITY_LOW_THRESHOLD,
    high_threshold: float = DIVERSITY_HIGH_THRESHOLD,
    similarity_threshold: Optional[float] = None,  # backward-compatible parameter
    raw_log_path: Optional[Path] = None,
    conc: Optional[ConcurrencyManager] = None,
    progress_callback: Any = None,
) -> dict[str, Any]:
    """Score a single dialogue record and write the result into
    ``record["metadata"]["language_quality"]``. Returns the written state dict.

    Dual thresholds (``low_threshold`` / ``high_threshold``) implement dead-zone piecewise linear scoring;
    if the legacy ``similarity_threshold`` is passed, it forces degeneration to the old binary version (low=high).

    **Incremental resume**: for dimensions **not enabled** in the current run, inherit existing results
    (prevents LQ data from being overwritten); for dimensions **enabled** in the current run,
    recompute from scratch (prevents ``_merge_state`` accumulation from inflating score/turn_count).

    ``progress_callback(advance=1)`` is called once per completed turn evaluation,
    for updating the progress bar.

    ``conc``: optional :class:`ConcurrencyManager`; when provided, LLM calls will go through
    ``conc.call()`` for retry guarantees and RPM rate limiting.
    """
    if similarity_threshold is not None:
        low_threshold = high_threshold = float(similarity_threshold)
    turns = record.get("turns") or []
    # First restore existing results from metadata, but only inherit dimensions not enabled in current run
    metadata = record.get("metadata")
    if not isinstance(metadata, dict):
        metadata = {}
        record["metadata"] = metadata
    existing = metadata.get(META_KEY)
    state = _empty_state()

    # ── Dimension → field mapping ────────────────────────────────────
    # Enabled dimensions: recompute from scratch (no inheritance), prevents _merge_state double accumulation
    # Disabled dimensions: inherit existing values, prevents LQ / length data from being unexpectedly zeroed
    _DIM_FIELDS: dict[str, tuple[str, ...]] = {
        "length":        ("length_score", "length_turn_count", "length_evaluations"),
        "diversity":     ("diversity_score", "diversity_turn_count", "diversity_evaluations"),
        "language_quality": ("language_quality_score", "language_quality_turn_count", "evaluations"),
    }
    enabled_dims = {
        "length": enable_length,
        "diversity": enable_diversity,
        "language_quality": enable_llm,
    }
    # Fields to inherit = fields belonging to disabled dimensions
    inherit_fields: set[str] = set()
    for dim, fields in _DIM_FIELDS.items():
        if not enabled_dims[dim]:
            inherit_fields.update(fields)

    if isinstance(existing, dict):
        for k in ("diversity_score", "diversity_turn_count",
                  "language_quality_score", "language_quality_turn_count",
                  "length_score", "length_turn_count"):
            if k in existing and k in inherit_fields:
                state[k] = existing[k]
        for k in ("evaluations", "length_evaluations", "diversity_evaluations"):
            if existing.get(k) and k in inherit_fields:
                state[k] = list(existing[k])
        for k in ("length_min_chars", "length_max_chars",
                  "diversity_low_threshold", "diversity_high_threshold"):
            if k in existing:
                state[k] = existing[k]
    state["diversity_low_threshold"] = low_threshold
    state["diversity_high_threshold"] = high_threshold
    if enable_length:
        _merge_state(state, score_length_for_turns(turns, progress_callback=progress_callback))
    if enable_diversity:
        _merge_state(
            state,
            score_diversity_for_turns(
                turns,
                low_threshold=low_threshold,
                high_threshold=high_threshold,
                progress_callback=progress_callback,
            ),
        )
    if enable_llm:
        if judge_chat is None:
            raise ValueError("enable_llm=True requires judge_chat to be provided")
        llm_records = evaluate_llm_quality(
            turns,
            judge_chat=judge_chat,
            raw_log_path=raw_log_path,
            conc=conc,
            progress_callback=progress_callback,
        )
        merge_llm_evaluation(state, llm_records)
    metadata[META_KEY] = state
    return state


def evaluate_dialogue_file(
    dialogue_path: Path,
    *,
    output_path: Optional[Path] = None,
    enable_length: bool = True,
    enable_diversity: bool = True,
    enable_llm: bool = True,
    judge_chat: Any = None,
    low_threshold: float = DIVERSITY_LOW_THRESHOLD,
    high_threshold: float = DIVERSITY_HIGH_THRESHOLD,
    similarity_threshold: Optional[float] = None,  # backward-compatible parameter
    progress_callback: Any = None,
    lq_workers: int = 1,
    raw_log_path: Optional[Path] = None,
    concurrency_config: Optional[dict[str, Any]] = None,
    show_progress: bool = True,
) -> dict[str, Any]:
    """Evaluate every record in ``dialogue_path`` and rewrite the JSONL.

    ``output_path is None`` → overwrite in place. ``progress_callback(idx, total, record)``
    is called once after each record.

    ``lq_workers`` controls LLM evaluation concurrency:

    - ``lq_workers == 1`` (default): fully serial, historical behavior unchanged.
    - ``lq_workers > 1``: cross-record concurrency. Each record's evaluation is submitted
      as a whole to ``ThreadPoolExecutor``, with at most ``lq_workers`` records
      being evaluated concurrently. LLM calls use ``ConcurrencyManager`` for retry guarantees
      and RPM rate limiting.

    ``concurrency_config`` is used to pass configuration to ``ConcurrencyManager``
    (retry / retry_delay / rate_limit_rpm, etc.). If ``None``, only the Semaphore throttle
    controlled by ``lq_workers`` is used, without RPM rate limiting.

    Progress display uses ``SimpleProgressTracker`` and ``rich.live.Live`` to render a table interface,
    consistent with the Agentic generation pipeline's progress display style. ``progress_callback``
    behavior remains compatible in concurrent mode (updates once per completed record).
    """
    if similarity_threshold is not None:
        low_threshold = high_threshold = float(similarity_threshold)
    records = _load_jsonl(dialogue_path)
    total = len(records)
    llm_done = 0
    length_total = 0
    diversity_total = 0.0
    language_quality_total = 0
    dims = []
    if enable_length:
        dims.append("length")
    if enable_diversity:
        dims.append("diversity")
    if enable_llm:
        dims.append("lq")
    desc = f"lq-eval({'+'.join(dims) or 'none'})"

    max_workers = max(1, int(lq_workers or 1))

    conc: Optional[ConcurrencyManager] = None
    if enable_llm and max_workers > 1:
        cfg = {**(concurrency_config or {}), "max_workers": max_workers}
        conc = ConcurrencyManager(cfg)

    tracker = SimpleProgressTracker(
        max_workers=max_workers,
        total_cases=total,
        phase=desc,
    )

    def _make_progress_callback(record_idx: int, worker_id: int) -> Any:
        callback = tracker.make_worker_callback(worker_id)
        def _progress_callback(advance: int = 1, dim: str = "") -> None:
            callback("update_progress", {"record_idx": record_idx, "advance": advance, "dim": dim})
        return _progress_callback

    def _eval_one_with_progress(
        idx: int, rec: dict[str, Any], worker_id: int = 1,
    ) -> tuple[int, dict[str, Any]]:
        callback = tracker.make_worker_callback(worker_id)
        turns = rec.get("turns") or []
        target_turns = len(_iter_target_replies_with_context(turns))
        enabled_dims_count = sum([enable_length, enable_diversity, enable_llm])
        total_progress = target_turns * enabled_dims_count
        callback("start_record", {"record_idx": idx, "total": total, "total_turns": total_progress})
        progress_cb = _make_progress_callback(idx, worker_id)
        try:
            state = evaluate_record(
                rec,
                enable_length=enable_length,
                enable_diversity=enable_diversity,
                enable_llm=enable_llm,
                judge_chat=judge_chat,
                low_threshold=low_threshold,
                high_threshold=high_threshold,
                raw_log_path=raw_log_path,
                conc=conc,
                progress_callback=progress_cb,
            )
            callback("finish_record", {"record_idx": idx, "success": True})
            return idx, state
        except Exception as e:
            callback("finish_record", {"record_idx": idx, "success": False, "error": str(e)})
            raise

    live_ctx = Live(get_renderable=tracker.get_renderables, refresh_per_second=1) if show_progress else nullcontext()
    with live_ctx:
        if max_workers <= 1:
            # ── Serial path (default) ────────────────────────────────────
            for idx, rec in enumerate(records):
                try:
                    _, state = _eval_one_with_progress(idx, rec)
                    length_total += int(state.get("length_score") or 0)
                    diversity_total += float(state.get("diversity_score") or 0)
                    language_quality_total += int(state.get("language_quality_score") or 0)
                    if enable_llm and (state.get("evaluations") or []):
                        llm_done += 1
                    if progress_callback:
                        try:
                            progress_callback(idx + 1, total, rec)
                        except Exception:  # noqa: BLE001
                            logger.exception("language_quality progress_callback raised")
                except Exception:  # noqa: BLE001
                    logger.exception("language_quality evaluation failed for record idx=%s", idx)
        else:
            # ── Cross-record concurrent path (same pattern as runner.py) ──────
            # Dynamic worker_id allocation: threads acquire worker_id from pool, release after processing,
            # ensuring the progress bar accurately reflects active threads, not static task indices.
            _wid_pool: queue.LifoQueue[int] = queue.LifoQueue()
            for wid in range(1, max_workers + 1):
                _wid_pool.put(wid)

            def _run(idx: int, rec: dict[str, Any]) -> tuple[int, dict[str, Any]]:
                wid = _wid_pool.get()
                try:
                    return _eval_one_with_progress(idx, rec, worker_id=wid)
                finally:
                    _wid_pool.put(wid)

            with ThreadPoolExecutor(max_workers=max_workers) as ex:
                future_map = {
                    ex.submit(_run, idx, rec): idx
                    for idx, rec in enumerate(records)
                }
                for fut in as_completed(future_map):
                    orig_idx = future_map[fut]
                    try:
                        _, state = fut.result()
                    except Exception:  # noqa: BLE001
                        logger.exception(
                            "language_quality evaluation failed for record idx=%s", orig_idx
                        )
                        continue
                    length_total += int(state.get("length_score") or 0)
                    diversity_total += float(state.get("diversity_score") or 0)
                    language_quality_total += int(state.get("language_quality_score") or 0)
                    if enable_llm and (state.get("evaluations") or []):
                        llm_done += 1
                    if progress_callback:
                        try:
                            progress_callback(orig_idx + 1, total, records[orig_idx])
                        except Exception:  # noqa: BLE001
                            logger.exception("language_quality progress_callback raised")

    target = output_path if output_path is not None else dialogue_path
    _dump_jsonl(records, target)
    return {
        "records": total,
        "with_llm": llm_done,
        "length_total": length_total,
        "diversity_total": round(diversity_total, 4),
        "language_quality_total": language_quality_total,
    }


__all__ = [
    "LENGTH_MIN_CHARS",
    "LENGTH_MAX_CHARS",
    "LENGTH_MIN_WORDS_EN",
    "LENGTH_MAX_WORDS_EN",
    "DIVERSITY_LOW_THRESHOLD",
    "DIVERSITY_HIGH_THRESHOLD",
    "DIVERSITY_SIMILARITY_THRESHOLD",
    "DIVERSITY_MIN_SENTENCE_CHARS",
    "META_KEY",
    "DIMENSIONS",
    "bigram_jaccard",
    "diversity_delta",
    "evaluate_length",
    "score_length_for_turns",
    "score_diversity_for_turns",
    "evaluate_llm_quality",
    "merge_llm_evaluation",
    "evaluate_record",
    "evaluate_dialogue_file",
]
