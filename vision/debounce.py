# -*- coding: utf-8 -*-
"""Multi-frame visual debounce helper to suppress transient UI-refresh flaky false alarms."""

from dataclasses import dataclass
import statistics
import time
from typing import Callable, List, Optional


@dataclass
class DebounceResult:
    """Outcome of consecutive-frame visual stability confirmation."""

    confirmed: bool
    frames_checked: int
    consecutive_hits: int
    values: List[float]
    median_value: Optional[float]


def confirm_consecutive_frames(
    sample_fn: Callable[[], float],
    predicate: Callable[[float], bool],
    required_consecutive: int = 3,
    max_attempts: int = 8,
    interval_ms: int = 200,
    wait_fn: Optional[Callable[[int], None]] = None,
) -> DebounceResult:
    """Require required_consecutive consecutive samples passing predicate before confirming."""
    values: List[float] = []
    consecutive = 0

    for idx in range(max_attempts):
        val = float(sample_fn())
        values.append(val)
        if predicate(val):
            consecutive += 1
            if consecutive >= required_consecutive:
                return DebounceResult(
                    confirmed=True,
                    frames_checked=len(values),
                    consecutive_hits=consecutive,
                    values=values,
                    median_value=float(statistics.median(values)),
                )
        else:
            consecutive = 0

        if idx < max_attempts - 1:
            if wait_fn is not None:
                wait_fn(interval_ms)
            else:
                time.sleep(interval_ms / 1000.0)

    return DebounceResult(
        confirmed=False,
        frames_checked=len(values),
        consecutive_hits=consecutive,
        values=values,
        median_value=float(statistics.median(values)) if values else None,
    )
