# SPDX-License-Identifier: Apache-2.0
"""Opt-in, request-local MCP timing without payload or credential logging."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from itertools import count
import logging
import time

logger = logging.getLogger("robot.mcp.timing")
_CURRENT: ContextVar[RequestTiming | None] = ContextVar("phos_mcp_request_timing", default=None)
_IDS = count(1)


class RequestTiming:
    def __init__(self) -> None:
        self.id = next(_IDS)
        self.tool: str | None = None
        self._wall_start = time.perf_counter_ns()
        self._cpu_start = time.process_time_ns()
        self._marks: dict[str, tuple[float, float]] = {}
        self._spans: dict[str, tuple[float, float, float, int, float]] = {}
        self.mark("request_arrival")

    def mark(self, name: str) -> None:
        self._marks[name] = self._elapsed()

    def _elapsed(self) -> tuple[float, float]:
        return ((time.perf_counter_ns() - self._wall_start) / 1_000_000,
                (time.process_time_ns() - self._cpu_start) / 1_000_000)

    @contextmanager
    def span(self, name: str):
        wall, cpu, thread_cpu = time.perf_counter_ns(), time.process_time_ns(), time.thread_time_ns()
        try:
            yield
        finally:
            elapsed = ((time.perf_counter_ns() - wall) / 1_000_000,
                       (time.process_time_ns() - cpu) / 1_000_000,
                       (time.thread_time_ns() - thread_cpu) / 1_000_000)
            previous = self._spans.get(name, (0.0, 0.0, 0.0, 0, 0.0))
            self._spans[name] = (previous[0] + elapsed[0], previous[1] + elapsed[1],
                                 previous[2] + elapsed[2], previous[3] + 1,
                                 max(previous[4], elapsed[0]))

    def emit(self) -> None:
        if self.tool not in {"phos_get_presence", "phos_get_physical_context"}:
            return
        marks = " ".join(f"{name}_at_ms={wall:.3f} {name}_process_cpu_at_ms={cpu:.3f}"
                         for name, (wall, cpu) in self._marks.items())
        spans = " ".join(f"{name}_ms={wall:.3f} {name}_process_cpu_ms={cpu:.3f} "
                         f"{name}_thread_cpu_ms={thread_cpu:.3f} {name}_count={count} {name}_max_ms={maximum:.3f}"
                         for name, (wall, cpu, thread_cpu, count, maximum) in self._spans.items())
        logger.info("PHOS MCP TIMING id=%d tool=%s %s %s", self.id, self.tool, marks, spans)


def current() -> RequestTiming | None:
    return _CURRENT.get()


def bind(trace: RequestTiming):
    return _CURRENT.set(trace)


def unbind(token) -> None:
    _CURRENT.reset(token)


@contextmanager
def stage(name: str):
    trace = current()
    if trace is None:
        yield
    else:
        with trace.span(name):
            yield
