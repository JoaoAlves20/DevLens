"""Starting ``devlens serve``."""

from __future__ import annotations

import socket
import sys
import threading
import time
import webbrowser
from collections.abc import Callable
from pathlib import Path

import uvicorn

from devlens import cancel as cancelling
from devlens.analyze import analyze
from devlens.cache import ReportCache
from devlens.errors import DevLensError
from devlens.server import DEFAULT_PORT
from devlens.server.app import create_app
from devlens.server.jobs import AnalysisRequest, ThreadRunner, Work
from devlens.server.store import Store

#: Never another address: whoever reaches the server can read the user's folders (D-112).
HOST = "127.0.0.1"


class PortInUseError(DevLensError):
    """Another program, or another DevLens, listens on the port."""


def analysis_work(store: Store) -> Work:
    """What a job does: ``devlens analyze``, saved in the store."""

    def work(
        request: AnalysisRequest, progress: Callable[[str], None], cancel: threading.Event
    ) -> int:
        report = analyze(
            request.source,
            offline=request.offline,
            cache=None if request.no_cache else ReportCache(),
            progress=progress,
            cancel=cancel,
        )
        cancelling.check(cancel)
        return store.add(report)

    return work


def serve(
    port: int = DEFAULT_PORT,
    *,
    data_folder: Path | None = None,
    open_browser: bool = True,
    ready: Callable[[str], None] | None = None,
) -> None:
    """Run until Ctrl+C. ``ready`` gets the address when the server answers."""
    listener = _listen(port)
    try:
        port = listener.getsockname()[1]
        store = Store(data_folder)
        app = create_app(store, ThreadRunner(analysis_work(store)), port=port)
        server = uvicorn.Server(
            uvicorn.Config(
                app, log_level="warning", access_log=False, server_header=False, lifespan="on"
            )
        )
        address = f"http://{HOST}:{port}"

        def announce() -> None:
            while not server.started:
                if server.should_exit:
                    return
                time.sleep(0.05)
            if ready:
                ready(address)
            if open_browser:
                webbrowser.open(address)

        threading.Thread(target=announce, daemon=True).start()
        server.run(sockets=[listener])
    finally:
        listener.close()


def _listen(port: int) -> socket.socket:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    # On Windows two programs could share the port otherwise; elsewhere, a server that has just
    # stopped would block it for a minute.
    if sys.platform == "win32":
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    else:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        listener.bind((HOST, port))
    except OSError:
        listener.close()
        raise PortInUseError(
            f"Port {port} is in use: DevLens may already be running at http://{HOST}:{port}. "
            "Use --port to choose another one."
        ) from None
    return listener
