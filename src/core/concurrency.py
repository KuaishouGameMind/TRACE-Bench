from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Optional, TypeVar

from tenacity import Retrying, retry_if_exception_type, stop_after_attempt, wait_exponential

logger = logging.getLogger(__name__)

T = TypeVar("T")


@dataclass
class CostTracker:
    total_prompt_tokens: int = 0
    total_completion_tokens: int = 0
    total_calls: int = 0
    failed_calls: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def record(
        self,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        success: bool = True,
    ) -> None:
        with self._lock:
            self.total_calls += 1
            if success:
                self.total_prompt_tokens += prompt_tokens
                self.total_completion_tokens += completion_tokens
            else:
                self.failed_calls += 1

    def summary(self) -> dict[str, int]:
        return {
            "total_calls": self.total_calls,
            "failed_calls": self.failed_calls,
            "total_prompt_tokens": self.total_prompt_tokens,
            "total_completion_tokens": self.total_completion_tokens,
            "total_tokens": self.total_prompt_tokens + self.total_completion_tokens,
        }


class RateLimiter:
    def __init__(self, requests_per_minute: int):
        self.interval = 60.0 / max(requests_per_minute, 1)
        self._lock = threading.Lock()
        self._last_call = 0.0

    def wait(self) -> None:
        sleep_time = 0.0
        with self._lock:
            now = time.time()
            next_allowed = self._last_call + self.interval
            if now < next_allowed:
                sleep_time = next_allowed - now
                self._last_call = next_allowed
            else:
                self._last_call = now
        if sleep_time > 0:
            time.sleep(sleep_time)


class ConcurrencyManager:
    def __init__(self, config: dict[str, Any]):
        self.semaphore = threading.Semaphore(int(config.get("max_workers", 10)))
        self.retry = int(config.get("retry", 3))
        self.retry_delay = float(config.get("retry_delay", 2.0))
        self.cost_tracker = CostTracker()
        rpm = config.get("rate_limit_rpm")
        self.rate_limiter: Optional[RateLimiter] = (
            RateLimiter(int(rpm)) if rpm else None
        )

    def call(self, fn: Callable[..., T], *args: Any, **kwargs: Any) -> T:
        def _before_sleep(state: Any) -> None:
            exc = state.outcome.exception() if state.outcome else None
            logger.warning(
                "Attempt %s/%s failed: %s, retrying...",
                state.attempt_number,
                self.retry,
                exc,
            )

        for attempt in Retrying(
            stop=stop_after_attempt(self.retry),
            wait=wait_exponential(multiplier=self.retry_delay, min=0),
            retry=retry_if_exception_type(Exception),
            reraise=True,
            before_sleep=_before_sleep,
        ):
            with attempt:
                with self.semaphore:
                    if self.rate_limiter:
                        self.rate_limiter.wait()
                    try:
                        result = fn(*args, **kwargs)
                    except Exception:
                        self.cost_tracker.record(success=False)
                        raise
                    pt = ct = 0
                    if isinstance(result, dict):
                        tok = result.get("tokens") or {}
                        pt = int(tok.get("prompt") or 0)
                        ct = int(tok.get("completion") or 0)
                    self.cost_tracker.record(
                        prompt_tokens=pt, completion_tokens=ct, success=True
                    )
                    return result
        raise RuntimeError("unreachable retry state")
