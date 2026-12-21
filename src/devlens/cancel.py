"""Stopping an analysis from another thread: the caller sets an event, the engine looks at it."""

from __future__ import annotations

import concurrent.futures
import threading
from concurrent.futures import Future
from typing import TypeVar

from devlens.errors import AnalysisCancelledError

#: Seconds between two looks while waiting for something else.
INTERVAL = 0.2
T = TypeVar("T")


def check(cancel: threading.Event | None) -> None:
    if cancel and cancel.is_set():
        raise AnalysisCancelledError("The analysis was cancelled.")


def result(future: Future[T], cancel: threading.Event | None) -> T:
    """``future.result()`` that gives up when the analysis is cancelled."""
    while cancel and not future.done():
        check(cancel)
        concurrent.futures.wait([future], timeout=INTERVAL)
    return future.result()
