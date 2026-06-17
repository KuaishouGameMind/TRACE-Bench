from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

from rich.progress import BarColumn, Progress, TextColumn
from rich.table import Table
from rich.text import Text


@dataclass
class _WorkerStatus:
    worker_id: int
    test_id: str = ""
    turn: int = 0
    max_turns: int = 0
    step: int = 0
    max_steps: int = 0
    phase: str = "idle"
    case_start_time: float = 0.0
    error_msg: str = ""


@dataclass
class _SimpleWorkerStatus:
    worker_id: int
    current_record_idx: int = -1
    phase: str = "idle"  # idle, evaluating, done, error
    start_time: float = 0.0
    error_msg: str = ""
    current_dim: str = ""  # Currently evaluating dimension


class SimpleProgressTracker:
    """Thread-safe progress tracker for simple evaluation tasks.

    Suitable for simple evaluation scenarios like dialogue_quality.py,
    tracking overall progress. Does not track detailed worker status,
    only shows the currently evaluating record and overall progress.

    Usage::

        tracker = SimpleProgressTracker(max_workers=4, total_cases=100)
        with Live(tracker.get_renderables, refresh_per_second=1):
            # ... run evaluation with callbacks ...
    """

    def __init__(
        self,
        max_workers: int,
        total_cases: int = 0,
        phase: str = "evaluate",
        max_visible_rows: int = 20,
    ) -> None:
        self._max_workers = max_workers
        self._max_visible_rows = max_visible_rows
        self._lock = threading.Lock()
        self._workers: dict[int, _SimpleWorkerStatus] = {}
        for wid in range(1, max_workers + 1):
            self._workers[wid] = _SimpleWorkerStatus(worker_id=wid)
        self._completed = 0
        self._errors = 0
        self._total = total_cases
        self._start_time = time.monotonic()
        self._phase = phase
        self._recently_done: list[tuple[int, str, float]] = []  # (record_idx, status, duration)
        # Independent progress bar instance for each worker
        self._worker_progress: dict[int, Progress] = {}
        self._worker_tasks: dict[int, int] = {}  # worker_id -> task_id
        self._worker_total: dict[int, int] = {}  # worker_id -> total_turns

    def make_worker_callback(self, worker_id: int) -> Callable[[str, dict[str, Any]], None]:
        """Return a ``(event, data)`` callable bound to *worker_id*.

        Accepted events:

        * ``"start_record"`` — ``{"record_idx": int, "total": int, "total_turns": int}``
        * ``"update_progress"`` — ``{"record_idx": int, "advance": int, "dim": str}``
        * ``"finish_record"`` — ``{"record_idx": int, "success": bool}``
        """
        def _cb(event: str, data: dict[str, Any]) -> None:
            if event == "start_record":
                self._on_start_record(worker_id, data)
            elif event == "update_progress":
                self._on_update_progress(worker_id, data)
            elif event == "finish_record":
                self._on_finish_record(worker_id, data)
        return _cb

    # ── worker-thread callbacks ──────────────────────────────────────────

    def _on_start_record(self, wid: int, data: dict[str, Any]) -> None:
        with self._lock:
            w = self._workers[wid]
            record_idx = int(data.get("record_idx", -1))
            w.current_record_idx = record_idx
            w.phase = "evaluating"
            w.start_time = time.monotonic()
            w.error_msg = ""
            w.current_dim = ""
            if record_idx >= 0:
                total_turns = int(data.get("total_turns") or 0)
                # Create independent progress bar for this worker
                progress = Progress(
                    TextColumn(f"[cyan]R{record_idx}", justify="right"),
                    BarColumn(bar_width=16),
                    "[progress.completed]{task.completed}/{task.total}",
                )
                task_id = progress.add_task(
                    f"R{record_idx}", total=total_turns if total_turns > 0 else None
                )
                self._worker_progress[wid] = progress
                self._worker_tasks[wid] = task_id
                self._worker_total[wid] = total_turns

    def _on_update_progress(self, wid: int, data: dict[str, Any]) -> None:
        with self._lock:
            advance = int(data.get("advance", 1))
            dim = str(data.get("dim", ""))
            if wid in self._worker_progress and wid in self._worker_tasks:
                self._worker_progress[wid].update(
                    self._worker_tasks[wid], advance=advance
                )
            if dim:
                self._workers[wid].current_dim = dim

    def _on_finish_record(self, wid: int, data: dict[str, Any]) -> None:
        with self._lock:
            w = self._workers[wid]
            record_idx = int(data.get("record_idx", -1))
            success = bool(data.get("success", True))
            duration = time.monotonic() - w.start_time if w.start_time > 0 else 0

            if success:
                w.phase = "idle"
                self._completed += 1
                self._recently_done.insert(0, (record_idx, "done", duration))
            else:
                w.phase = "error"
                w.error_msg = str(data.get("error", ""))
                self._errors += 1
                self._recently_done.insert(0, (record_idx, "error", duration))

            self._recently_done = self._recently_done[:4]
            w.current_record_idx = -1
            w.current_dim = ""
            # Clean up this worker's progress bar
            self._worker_progress.pop(wid, None)
            self._worker_tasks.pop(wid, None)
            self._worker_total.pop(wid, None)

    def finish_worker_case(self, worker_id: int, error: str | None = None) -> None:
        """Mark the current case for *worker_id* as finished (or errored).

        Called from the runner thread (inside *one()* in the pool).
        """
        with self._lock:
            w = self._workers[worker_id]
            if error:
                w.phase = "error"
                w.error_msg = error
                self._errors += 1
            else:
                w.phase = "idle"
            self._completed += 1
            w.current_record_idx = -1

    def set_phase(self, phase: str) -> None:
        with self._lock:
            self._phase = phase

    # ── main-thread rendering ────────────────────────────────────────────

    def get_renderables(self) -> Table:
        with self._lock:
            workers = {k: _SimpleWorkerStatus(**v.__dict__) for k, v in self._workers.items()}
            completed = self._completed
            errors = self._errors
            total = self._total
            phase = self._phase
            recently_done = list(self._recently_done)
            worker_progress = dict(self._worker_progress)

        elapsed = time.monotonic() - self._start_time
        elapsed_str = self._format_duration(elapsed)

        active_count = sum(1 for w in workers.values() if w.phase == "evaluating")
        idle_count = sum(1 for w in workers.values() if w.phase == "idle")

        table = Table(
            title_style="bold cyan",
            show_header=True,
            header_style="bold cyan",
            border_style="dim cyan",
            padding=(0, 1),
            box=None,
            width=None,
            caption_justify="left",
        )

        table.add_column("ID", style="dim", width=3, justify="right")
        table.add_column("Record", width=36, no_wrap=True)
        table.add_column("Phase", justify="center", width=10)
        table.add_column("Duration", justify="right", width=10)

        def sort_key(w: _SimpleWorkerStatus) -> tuple[int, int]:
            pri = {"error": 0, "evaluating": 1, "idle": 2, "done": 3}
            return (pri.get(w.phase, 4), w.worker_id)

        sorted_w = sorted(workers.values(), key=sort_key)
        visible = sorted_w
        collapsed = 0
        if len(visible) > self._max_visible_rows:
            visible = sorted_w[: self._max_visible_rows]
            collapsed = len(sorted_w) - self._max_visible_rows

        for w in visible:
            if w.phase == "evaluating":
                dur = time.monotonic() - w.start_time if w.start_time else 0
                # Use this worker's independent progress bar
                if w.worker_id in worker_progress:
                    record_col = worker_progress[w.worker_id]
                else:
                    record_col = Text(f"Record {w.current_record_idx}", style="bold white")
                # Show currently evaluating dimension
                dim_text = w.current_dim if w.current_dim else "eval"
                table.add_row(
                    str(w.worker_id),
                    record_col,
                    Text(dim_text, style="yellow"),
                    self._format_duration(dur),
                )
            elif w.phase == "error":
                dur = time.monotonic() - w.start_time if w.start_time else 0
                table.add_row(
                    str(w.worker_id),
                    Text(f"Record {w.current_record_idx}", style="bold red"),
                    Text("ERR", style="red"),
                    self._format_duration(dur),
                )
            else:
                table.add_row(str(w.worker_id), "─" * 20, "─", "─")

        if collapsed > 0:
            table.add_row("⋮", f"({collapsed} idle workers hidden)", "", "")

        # ── footer caption ──
        est = "─"
        if completed > 0 and total > 0:
            rate = completed / elapsed
            remaining_cases = total - completed
            if rate > 0:
                est = self._format_duration(remaining_cases / rate)

        caption_parts: list[str] = [
            f"[bold cyan]Phase: {phase}[/]",
            f"[bold]{completed}/{total}[/] records",
            f"Active: [yellow]{active_count}[/]  Idle: {idle_count}  Errors: [red]{errors}[/]",
            f"Elapsed: {elapsed_str}  ETA: {est}",
        ]
        if recently_done:
            done_labels = [f"r{s}" for s, _, _ in recently_done if s]
            caption_parts.append(f"Recent: [dim]{', '.join(done_labels)}[/]")

        table.caption = "  │  ".join(caption_parts)
        return table

    @staticmethod
    def _format_duration(seconds: float) -> str:
        if seconds < 60:
            return f"{seconds:.0f}s"
        elif seconds < 3600:
            m = int(seconds // 60)
            s = int(seconds % 60)
            return f"{m}m {s}s"
        else:
            h = int(seconds // 3600)
            m = int((seconds % 3600) // 60)
            return f"{h}h {m}m"


class AgenticProgressTracker:
    """Thread-safe progress tracker for agentic multi-turn evaluation.

    Worker threads write via callbacks (turn / step updates);
    the main thread reads via :meth:`get_renderables` for
    ``rich.live.Live`` rendering.

    Usage::

        tracker = AgenticProgressTracker(max_workers=32)
        with Live(tracker.get_renderables, refresh_per_second=1):
            # ... run generation with callbacks ...
    """

    def __init__(
        self,
        max_workers: int,
        total_cases: int = 0,
        max_visible_rows: int = 20,
    ) -> None:
        self._max_workers = max_workers
        self._max_visible_rows = max_visible_rows
        self._lock = threading.Lock()
        self._workers: dict[int, _WorkerStatus] = {}
        for wid in range(1, max_workers + 1):
            self._workers[wid] = _WorkerStatus(worker_id=wid)
        self._completed = 0
        self._errors = 0
        self._total = total_cases
        self._start_time = time.monotonic()
        self._phase = "generate"
        self._recently_done: list[tuple[str, str, float]] = []
        self._phase_current = 0
        self._phase_total = 0

    def add_total(self, n: int) -> None:
        with self._lock:
            self._total += n

    def make_worker_callback(self, worker_id: int) -> Callable[[str, dict[str, Any]], None]:
        """Return a ``(event, data)`` callable bound to *worker_id*.

        Accepted events:

        * ``"start_case"`` — ``{"test_id": …, "max_turns": …}``
        * ``"target_request"`` — ``{"turn": …, "max_turns": …}``
        * ``"agent_step"`` — ``{"turn": …, "max_turns": …, "step": …, "max_steps": …}``
        """
        def _cb(event: str, data: dict[str, Any]) -> None:
            if event == "start_case":
                self._on_start_case(worker_id, data)
            elif event == "target_request":
                self._on_target_request(worker_id, data)
            elif event == "agent_step":
                self._on_agent_step(worker_id, data)
        return _cb

    # ── worker-thread callbacks ──────────────────────────────────────────

    def _on_start_case(self, wid: int, data: dict[str, Any]) -> None:
        with self._lock:
            w = self._workers[wid]
            w.test_id = str(data.get("test_id", ""))
            w.max_turns = int(data.get("max_turns", 0) or 0)
            w.turn = 0
            w.step = 0
            w.max_steps = 0
            w.phase = "target"
            w.case_start_time = time.monotonic()
            w.error_msg = ""

    def _on_target_request(self, wid: int, data: dict[str, Any]) -> None:
        with self._lock:
            w = self._workers[wid]
            w.turn = int(data.get("turn", 0))
            w.max_turns = int(data.get("max_turns", 0) or 0)
            w.step = 0
            w.max_steps = 0
            w.phase = "target"

    def _on_agent_step(self, wid: int, data: dict[str, Any]) -> None:
        with self._lock:
            w = self._workers[wid]
            w.turn = int(data.get("turn", 0))
            w.max_turns = int(data.get("max_turns", 0) or 0)
            w.step = int(data.get("step", 0))
            w.max_steps = int(data.get("max_steps", 0))
            w.phase = "agent"

    def finish_worker_case(self, worker_id: int, error: str | None = None) -> None:
        """Mark the current case for *worker_id* as finished (or errored).

        Called from the runner thread (inside *one()* in the pool).
        """
        with self._lock:
            w = self._workers[worker_id]
            test_id = w.test_id or "?"
            duration = time.monotonic() - w.case_start_time if w.case_start_time > 0 else 0
            if error:
                w.phase = "error"
                w.error_msg = error
                self._errors += 1
            else:
                w.phase = "idle"
            self._completed += 1
            w.test_id = ""
            if test_id:
                self._recently_done.insert(
                    0, (test_id, "error" if error else "done", duration)
                )
                self._recently_done = self._recently_done[:4]

    def set_phase(self, phase: str, current: int = 0, total: int = 0) -> None:
        with self._lock:
            self._phase = phase
            self._phase_current = current
            self._phase_total = total

    # ── main-thread rendering ────────────────────────────────────────────

    def get_renderables(self) -> Table:
        with self._lock:
            workers = {k: _WorkerStatus(**v.__dict__) for k, v in self._workers.items()}
            completed = self._completed
            errors = self._errors
            total = self._total
            phase = self._phase
            recently_done = list(self._recently_done)
            phase_current = self._phase_current
            phase_total = self._phase_total

        elapsed = time.monotonic() - self._start_time
        elapsed_str = self._format_duration(elapsed)

        active_count = sum(1 for w in workers.values() if w.phase in ("target", "agent"))
        idle_count = sum(1 for w in workers.values() if w.phase == "idle")

        table = Table(
            title_style="bold cyan",
            show_header=True,
            header_style="bold cyan",
            border_style="dim cyan",
            padding=(0, 1),
            box=None,
            width=None,
            caption_justify="left",
        )

        table.add_column("ID", style="dim", width=3, justify="right")
        table.add_column("Case ID", width=36, no_wrap=True)
        table.add_column("Turn", justify="right", width=9)
        table.add_column("Phase", justify="center", width=6)
        table.add_column("Duration", justify="right", width=10)

        def sort_key(w: _WorkerStatus) -> tuple[int, int]:
            pri = {"error": 0, "target": 1, "agent": 2, "idle": 3, "done": 4}
            return (pri.get(w.phase, 5), w.worker_id)

        sorted_w = sorted(workers.values(), key=sort_key)
        visible = sorted_w
        collapsed = 0
        if len(visible) > self._max_visible_rows:
            visible = sorted_w[: self._max_visible_rows]
            collapsed = len(sorted_w) - self._max_visible_rows

        for w in visible:
            if w.phase in ("target", "agent"):
                dur = time.monotonic() - w.case_start_time if w.case_start_time else 0
                turn_str = (
                    f"{w.turn}/{w.max_turns}"
                    if w.max_turns > 0
                    else (str(w.turn) if w.turn > 0 else "─")
                )
                table.add_row(
                    str(w.worker_id),
                    Text(w.test_id, style="bold white"),
                    turn_str,
                    Text(
                        "target" if w.phase == "target" else w.phase,
                        style="green" if w.phase == "agent" else "yellow",
                    ),
                    self._format_duration(dur),
                )
            elif w.phase == "error":
                dur = time.monotonic() - w.case_start_time if w.case_start_time else 0
                table.add_row(
                    str(w.worker_id),
                    Text(w.test_id, style="bold red"),
                    "─",
                    Text("ERR", style="red"),
                    self._format_duration(dur),
                )
            else:
                table.add_row(str(w.worker_id), "─" * 20, "─", "─", "─")

        if collapsed > 0:
            table.add_row("⋮", f"({collapsed} idle workers hidden)", "", "", "")

        # ── footer caption ──
        est = "─"
        if completed > 0 and total > 0:
            rate = completed / elapsed
            remaining_cases = total - completed
            if rate > 0:
                est = self._format_duration(remaining_cases / rate)

        caption_parts: list[str] = [
            f"[bold cyan]Phase: {phase}[/]",
            f"[bold]{completed}/{total}[/] cases",
            f"Active: [yellow]{active_count}[/]  Idle: {idle_count}  Errors: [red]{errors}[/]",
            f"Elapsed: {elapsed_str}  ETA: {est}",
        ]
        if phase != "generate" and phase_total > 0:
            caption_parts.insert(1, f"Step: {phase_current}/{phase_total}")
        if recently_done:
            done_labels = [f"{t}({s})" for t, s, _ in recently_done if t]
            caption_parts.append(f"Recent: [dim]{', '.join(done_labels)}[/]")

        table.caption = "  │  ".join(caption_parts)
        return table

    @staticmethod
    def _format_duration(seconds: float) -> str:
        if seconds < 60:
            return f"{seconds:.0f}s"
        elif seconds < 3600:
            m = int(seconds // 60)
            s = int(seconds % 60)
            return f"{m}m {s}s"
        else:
            h = int(seconds // 3600)
            m = int((seconds % 3600) // 60)
            return f"{h}h {m}m"
