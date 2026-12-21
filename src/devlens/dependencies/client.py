"""The only code of the analysis that uses the network (D-084).

Requests go to a fixed set of public hosts, over HTTPS, and carry package names and versions:
nothing else about the repository. All of them share one time budget, so a slow or missing
network delays the analysis, never blocks it.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable, Mapping
from http.client import HTTPException
from typing import Any, Protocol
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from devlens import __version__

#: Seconds for every request of one analysis together, and for one of them.
BUDGET = 60.0
REQUEST_TIMEOUT = 10.0
MAX_RESPONSE_BYTES = 32 * 1024**2
#: Seconds between requests to a host that limits them (rubygems.org accepts 10 per second).
SPACING = {"rubygems.org": 0.11}
_ATTEMPTS = 3
_RETRY_STATUS = frozenset({429, 500, 502, 503, 504})


class NetworkError(Exception):
    """A request got no usable answer."""


class Client(Protocol):
    def get(self, url: str) -> Any:
        """The JSON at ``url``; ``None`` when it does not exist (404)."""

    def post(self, url: str, payload: Mapping[str, Any]) -> Any: ...


class HttpClient:
    """Thread-safe; retries once in a while and gives up on a host that cannot be reached."""

    def __init__(
        self,
        budget: float = BUDGET,
        *,
        opener: Callable[..., Any] = urlopen,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._deadline = clock() + budget
        self._open = opener
        self._clock = clock
        self._sleep = sleep
        self._lock = threading.Lock()
        self._next_slot: dict[str, float] = {}
        self._down: dict[str, str] = {}

    def get(self, url: str) -> Any:
        return self._send(url, None)

    def post(self, url: str, payload: Mapping[str, Any]) -> Any:
        return self._send(url, json.dumps(payload).encode("utf-8"))

    def cancel(self) -> None:
        """Make every request from now on fail at once: nobody waits for the answers."""
        self._deadline = self._clock()

    def _send(self, url: str, body: bytes | None) -> Any:
        host = urlsplit(url).hostname or ""
        headers = {"Accept": "application/json", "User-Agent": f"devlens/{__version__}"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        problem = ""
        for attempt in range(_ATTEMPTS):
            self._wait_for_slot(host)
            try:
                return self._once(Request(url, data=body, headers=headers))
            except HTTPError as error:
                error.close()
                if error.code == 404:
                    return None
                problem = f"{host} answered {error.code}"
                if error.code not in _RETRY_STATUS:
                    raise NetworkError(problem) from None
                pause = _retry_after(error) or 0.5 * 2**attempt
            except (OSError, HTTPException) as error:  # DNS, TLS, refused, timeout
                reason = getattr(error, "reason", None) or error
                problem = f"{host} could not be reached ({reason})"
                pause = 0.5
                if attempt:
                    with self._lock:
                        self._down.setdefault(host, problem)
            except ValueError:
                raise NetworkError(f"{host} sent an invalid answer") from None
            if attempt + 1 < _ATTEMPTS:
                self._pause(pause)
        raise NetworkError(problem)

    def _once(self, request: Request) -> Any:
        timeout = min(REQUEST_TIMEOUT, max(0.1, self._deadline - self._clock()))
        chunks: list[bytes] = []
        size = 0
        with self._open(request, timeout=timeout) as response:
            while chunk := response.read(256 * 1024):
                chunks.append(chunk)
                size += len(chunk)
                if size > MAX_RESPONSE_BYTES:
                    raise NetworkError("an answer was too large")
                self._check_budget()
        return json.loads(b"".join(chunks))

    def _check_budget(self) -> None:
        if self._clock() >= self._deadline:
            raise NetworkError("the time allowed for online checks ran out")

    def _pause(self, seconds: float) -> None:
        self._sleep(max(0.0, min(seconds, self._deadline - self._clock())))

    def _wait_for_slot(self, host: str) -> None:
        self._check_budget()
        with self._lock:
            if host in self._down:
                raise NetworkError(self._down[host])
            now = self._clock()
            slot = max(now, self._next_slot.get(host, now))
            self._next_slot[host] = slot + SPACING.get(host, 0.0)
        if slot > now:
            self._pause(slot - now)
            self._check_budget()


def _retry_after(error: HTTPError) -> float | None:
    value = error.headers.get("Retry-After", "") if error.headers else ""
    return min(float(value), 10.0) if value.isdigit() else None


__all__ = ["Client", "HttpClient", "NetworkError"]
