from __future__ import annotations

import socket
import threading
import time
from collections.abc import Iterator
from concurrent.futures import Future
from pathlib import Path

import pytest

from devlens import cancel
from devlens.analyze import analyze
from devlens.errors import AnalysisCancelledError
from devlens.ingest import git
from tests.conftest import requires_git

HTTP_TRANSPORT = ["protocol.http.allow=always"]


@pytest.fixture
def silent_server() -> Iterator[str]:
    """Accepts connections and never answers."""
    with socket.create_server(("127.0.0.1", 0)) as server:
        yield f"http://127.0.0.1:{server.getsockname()[1]}/a/b"


def set_soon() -> threading.Event:
    event = threading.Event()
    threading.Timer(0.5, event.set).start()
    return event


@requires_git
def test_a_clone_stops_with_its_children(silent_server: str, tmp_path: Path) -> None:
    started = time.monotonic()
    with pytest.raises(AnalysisCancelledError):
        git.clone(
            silent_server,
            tmp_path / "clone",
            timeout=60,
            cancel=set_soon(),
            _extra_config=HTTP_TRANSPORT,
        )
    # A child left behind would keep the pipes open, and the call waiting.
    assert time.monotonic() - started < 20


@requires_git
def test_a_cancellable_clone_still_has_a_time_limit(silent_server: str, tmp_path: Path) -> None:
    with pytest.raises(git.CloneTimeoutError):
        git.clone(
            silent_server,
            tmp_path / "clone",
            timeout=0.5,
            cancel=threading.Event(),
            _extra_config=HTTP_TRANSPORT,
        )


@requires_git
def test_the_same_result_with_and_without_the_event(git_repo: Path) -> None:
    plain = git.read_history(git_repo, 365, timeout=60)
    assert git.read_history(git_repo, 365, timeout=60, cancel=threading.Event()) == plain


@pytest.mark.parametrize("step", ["Listing", "Parsing", "Looking for duplicated"])
def test_the_analysis_stops_at_the_next_step(sample_project: Path, step: str) -> None:
    event = threading.Event()
    steps: list[str] = []

    def progress(message: str) -> None:
        steps.append(message)
        if message.startswith(step):
            event.set()

    with pytest.raises(AnalysisCancelledError):
        analyze(str(sample_project), progress=progress, cancel=event)
    assert steps[-1].startswith(step)


def test_waiting_for_something_else_stops() -> None:
    with pytest.raises(AnalysisCancelledError):
        cancel.result(Future[int](), set_soon())
    done: Future[int] = Future()
    done.set_result(3)
    assert cancel.result(done, threading.Event()) == cancel.result(done, None) == 3
