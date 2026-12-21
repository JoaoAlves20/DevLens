"""Running analyses in the background (ADR 0003).

:class:`JobRunner` is all the API knows, so a real queue could replace :class:`ThreadRunner`.
Jobs live in memory: what they produce is saved by the function they run.
"""

from __future__ import annotations

import logging
import threading
from collections import OrderedDict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field

from devlens.errors import AnalysisCancelledError, DevLensError

#: Finished jobs kept for the page to show.
KEPT = 20
log = logging.getLogger(__name__)


class AnalysisRequest(BaseModel):
    """What to analyze, as in ``devlens analyze``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    #: A local folder, an ``https://`` address or a GitHub ``owner/repo``.
    source: str = Field(min_length=1, max_length=4096)
    offline: bool = False
    #: Analyze again even if this commit is in the cache.
    no_cache: bool = False


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    #: Asked to stop, and stopping at the next step.
    CANCELLING = "cancelling"
    CANCELLED = "cancelled"
    DONE = "done"
    FAILED = "failed"


ACTIVE = frozenset({JobStatus.QUEUED, JobStatus.RUNNING, JobStatus.CANCELLING})


class Job(BaseModel):
    """The state of one job at a moment."""

    id: int
    source: str
    status: JobStatus
    created_at: datetime
    #: What it is doing, while it runs.
    step: str | None = None
    #: Why it failed.
    error: str | None = None
    #: The analysis it saved, when done.
    analysis_id: int | None = None


#: Does the job and gives back the id of the analysis. It calls the second argument at each step
#: and stops, with :class:`AnalysisCancelledError`, soon after the event is set.
Work = Callable[[AnalysisRequest, Callable[[str], None], threading.Event], int]


class JobRunner(Protocol):
    def submit(self, request: AnalysisRequest) -> Job: ...

    def jobs(self) -> list[Job]:
        """Newest first."""
        ...

    def get(self, job_id: int) -> Job | None: ...

    def cancel(self, job_id: int) -> Job | None:
        """Ask it to stop; a finished job stays as it is."""
        ...

    def close(self) -> None:
        """Stop everything, for the end of the server."""
        ...


@dataclass
class _Entry:
    job: Job
    request: AnalysisRequest
    cancel: threading.Event = field(default_factory=threading.Event)


class ThreadRunner:
    """One job at a time, in the order they came: an analysis already uses the whole machine."""

    def __init__(self, work: Work) -> None:
        self._work = work
        self._lock = threading.Lock()
        self._entries: OrderedDict[int, _Entry] = OrderedDict()
        self._next = 1
        self._pool = ThreadPoolExecutor(1, thread_name_prefix="devlens-analysis")

    def submit(self, request: AnalysisRequest) -> Job:
        with self._lock:
            job = Job(
                id=self._next,
                source=request.source,
                status=JobStatus.QUEUED,
                created_at=datetime.now(UTC),
            )
            self._next += 1
            entry = self._entries[job.id] = _Entry(job, request)
            finished = [i for i, e in self._entries.items() if e.job.status not in ACTIVE]
            for old in finished[: max(0, len(finished) - KEPT)]:
                del self._entries[old]
            self._pool.submit(self._run, entry)
        return job

    def jobs(self) -> list[Job]:
        with self._lock:
            return [entry.job for entry in reversed(self._entries.values())]

    def get(self, job_id: int) -> Job | None:
        with self._lock:
            entry = self._entries.get(job_id)
            return entry.job if entry else None

    def cancel(self, job_id: int) -> Job | None:
        with self._lock:
            entry = self._entries.get(job_id)
            if entry is None:
                return None
            self._stop(entry)
            return entry.job

    def close(self) -> None:
        with self._lock:
            for entry in self._entries.values():
                self._stop(entry)
        self._pool.shutdown(wait=True, cancel_futures=True)

    def _stop(self, entry: _Entry) -> None:
        if entry.job.status is JobStatus.QUEUED:
            entry.cancel.set()
            entry.job = entry.job.model_copy(update={"status": JobStatus.CANCELLED})
        elif entry.job.status is JobStatus.RUNNING:
            entry.cancel.set()
            entry.job = entry.job.model_copy(update={"status": JobStatus.CANCELLING})

    def _run(self, entry: _Entry) -> None:
        with self._lock:
            if entry.job.status is not JobStatus.QUEUED:
                return
            entry.job = entry.job.model_copy(update={"status": JobStatus.RUNNING})
        try:
            result = self._work(
                entry.request, lambda step: self._set(entry, step=step), entry.cancel
            )
        except AnalysisCancelledError:
            self._set(entry, status=JobStatus.CANCELLED, step=None)
        except DevLensError as error:
            self._set(entry, status=JobStatus.FAILED, step=None, error=str(error))
        except Exception:
            # A defect of DevLens must not take the queue down with it.
            log.exception("The analysis of %s failed", entry.request.source)
            message = "DevLens failed unexpectedly: the terminal that runs it has the details."
            self._set(entry, status=JobStatus.FAILED, step=None, error=message)
        else:
            self._set(entry, status=JobStatus.DONE, step=None, analysis_id=result)

    def _set(self, entry: _Entry, **changes: object) -> None:
        with self._lock:
            entry.job = entry.job.model_copy(update=changes)
