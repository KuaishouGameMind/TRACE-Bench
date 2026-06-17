from __future__ import annotations

from abc import ABC, abstractmethod
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import TYPE_CHECKING, Any

from src.core.prompt_store import get_prompt_store

if TYPE_CHECKING:
    from src.core.types import Response, TestCase
    from src.models.litellm_adapter import LiteLLMModel


def apply_prompt_limit(system_prompt: str, enabled: bool) -> str:
    if not enabled:
        return system_prompt
    if not str(system_prompt or "").strip():
        return system_prompt
    suffix = get_prompt_store().text("generators.prompt_limit_suffix")
    if system_prompt.endswith(suffix):
        return system_prompt
    return system_prompt + suffix


class BaseGenerator(ABC):
    @abstractmethod
    def generate(self, test_case: TestCase, model: LiteLLMModel) -> Response:
        ...

    def generate_batch(
        self,
        test_cases: list[TestCase],
        model: LiteLLMModel,
        max_workers: int = 10,
    ) -> list[Response]:
        results: list[Response | None] = [None] * len(test_cases)
        with ThreadPoolExecutor(max_workers=max_workers) as ex:
            futs = {
                ex.submit(self.generate, tc, model): i
                for i, tc in enumerate(test_cases)
            }
            for fut in as_completed(futs):
                i = futs[fut]
                results[i] = fut.result()
        return [r for r in results if r is not None]
