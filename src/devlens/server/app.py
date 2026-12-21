"""The HTTP API and the page of ``devlens serve``: an adapter over the engine (ADR 0002).

It can read any folder of the user, so only the user's own browser page may talk to it (D-112):

- the server listens on 127.0.0.1 only (:mod:`devlens.server.run`);
- the ``Host`` header must be ours, or a site could point its own name to 127.0.0.1 and pass for
  this page (DNS rebinding);
- a request that another site started is refused, and no answer allows other origins to read it;
- reports show text of the analyzed repository, so they are opened in a sandbox, without access to
  this API even if some of it managed to run.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from enum import StrEnum
from importlib.resources import files as package_files
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Path, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

from devlens import __version__
from devlens.errors import DevLensError
from devlens.ingest.source import parse_source
from devlens.report import Report
from devlens.reports import render_html, render_markdown, render_sarif
from devlens.reports.common import display_name
from devlens.server.jobs import AnalysisRequest, Job, JobRunner
from devlens.server.store import AnalysisSummary, Store, StoreError

_HEADERS = {
    "Cache-Control": "no-store",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
}
#: No ``allow-same-origin``: for the browser, a report is not part of this site.
_SANDBOX = "sandbox allow-scripts allow-popups allow-popups-to-escape-sandbox"
#: SQLite has no larger id, and refuses to look for one.
_Id = Annotated[int, Path(ge=1, lt=2**63)]


class ReportFormat(StrEnum):
    HTML = "html"
    JSON = "json"
    MARKDOWN = "md"
    SARIF = "sarif"


_RENDERERS: dict[ReportFormat, tuple[Callable[[Report], str], str]] = {
    ReportFormat.HTML: (render_html, "text/html"),
    ReportFormat.JSON: (lambda report: report.model_dump_json(indent=2) + "\n", "application/json"),
    ReportFormat.MARKDOWN: (render_markdown, "text/markdown"),
    ReportFormat.SARIF: (render_sarif, "application/sarif+json"),
}


class Info(BaseModel):
    name: str = "devlens"
    version: str = __version__


def create_app(store: Store, runner: JobRunner, *, port: int) -> FastAPI:
    """The application for the address ``http://127.0.0.1:<port>``."""

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        asyncio.get_running_loop().set_exception_handler(_loop_error)
        yield
        runner.close()

    # The automatic documentation loads its scripts from the internet: only the schema is served.
    app = FastAPI(
        title="DevLens", version=__version__, docs_url=None, redoc_url=None, lifespan=lifespan
    )
    hosts = {f"{name}:{port}" for name in ("127.0.0.1", "localhost")}
    if port == 80:
        hosts |= {"127.0.0.1", "localhost"}
    origins = {f"http://{host}" for host in hosts}
    page, page_policy = _page()

    @app.middleware("http")
    async def protect(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if request.headers.get("host") not in hosts:
            response: Response = _refused("Open DevLens at the address shown in the terminal.")
        elif _from_another_site(request, origins):
            response = _refused("Only the page of DevLens can use it.")
        else:
            response = await call_next(request)
        response.headers.update(_HEADERS)
        return response

    @app.exception_handler(StoreError)
    async def store_failed(_request: Request, error: StoreError) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status_code=500)

    @app.get("/", include_in_schema=False)
    def home() -> HTMLResponse:
        return HTMLResponse(page, headers={"Content-Security-Policy": page_policy})

    @app.get("/api/info")
    def info() -> Info:
        return Info()

    @app.get("/api/analyses")
    def analyses() -> list[AnalysisSummary]:
        """Every saved analysis, newest first."""
        return store.summaries()

    @app.get("/api/analyses/{analysis_id}")
    def analysis(analysis_id: _Id) -> Response:
        """The report, in the report contract (docs/report-format.md)."""
        return Response(_find(analysis_id).model_dump_json(), media_type="application/json")

    @app.get("/api/analyses/{analysis_id}/report.{report_format}")
    def report(analysis_id: _Id, report_format: ReportFormat) -> Response:
        """The report as a file: the page opens the HTML one and downloads the others."""
        found = _find(analysis_id)
        render, media_type = _RENDERERS[report_format]
        headers = {"Content-Security-Policy": _SANDBOX}
        if report_format is not ReportFormat.HTML:
            name = re.sub(r"[^\w.-]+", "-", display_name(found.source)).strip("-.") or "report"
            file_name = quote(f"devlens-{name}.{report_format.value}")
            headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{file_name}"
        return Response(render(found), media_type=media_type, headers=headers)

    @app.delete("/api/analyses/{analysis_id}", status_code=204)
    def delete(analysis_id: _Id) -> None:
        if not store.delete(analysis_id):
            raise HTTPException(404, "There is no such analysis.")

    @app.get("/api/jobs")
    def jobs() -> list[Job]:
        """The analyses waiting, running and recently finished, newest first."""
        return runner.jobs()

    @app.post("/api/jobs", status_code=202)
    def start(request: AnalysisRequest) -> Job:
        """Analyze in the background: the answer has the id to follow it."""
        try:
            parse_source(request.source)
        except (DevLensError, OSError, ValueError) as error:
            raise HTTPException(422, str(error)) from None
        return runner.submit(request)

    @app.get("/api/jobs/{job_id}")
    def job(job_id: _Id) -> Job:
        return _known(runner.get(job_id))

    @app.delete("/api/jobs/{job_id}")
    def cancel(job_id: _Id) -> Job:
        """Stop it: at once when it is waiting, at its next step when it runs."""
        return _known(runner.cancel(job_id))

    def _find(analysis_id: int) -> Report:
        found = store.report(analysis_id)
        if found is None:
            raise HTTPException(404, "There is no such analysis.")
        return found

    return app


def _loop_error(loop: asyncio.AbstractEventLoop, context: dict[str, Any]) -> None:
    """On Windows, asyncio reports as an error every browser tab that closes its connection."""
    if not isinstance(context.get("exception"), ConnectionResetError):
        loop.default_exception_handler(context)


def _known(job: Job | None) -> Job:
    if job is None:
        raise HTTPException(404, "There is no such job.")
    return job


def _refused(message: str) -> JSONResponse:
    return JSONResponse({"detail": message}, status_code=403)


def _from_another_site(request: Request, origins: set[str]) -> bool:
    """Programs (``curl``) send none of these headers; browsers always say who is asking."""
    origin = request.headers.get("origin")
    if origin is not None and origin not in origins:
        return True
    if request.headers.get("sec-fetch-site", "none") in ("none", "same-origin"):
        return False
    # A link to the page itself is harmless; anything else from outside is not.
    opening = request.headers.get("sec-fetch-mode") == "navigate" and request.method == "GET"
    return not (opening and request.url.path == "/")


def _page() -> tuple[str, str]:
    """The page and its policy: only its own script and style, and only this server."""
    folder = package_files("devlens.server")
    text = folder.joinpath("home.html").read_text(encoding="utf-8")

    def digest(tag: str) -> str:
        content = text.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
        return base64.b64encode(hashlib.sha256(content.encode()).digest()).decode()

    policy = (
        f"default-src 'none'; style-src 'sha256-{digest('style')}'; "
        f"script-src 'sha256-{digest('script')}'; connect-src 'self'; base-uri 'none'; "
        "form-action 'none'; frame-ancestors 'none'"
    )
    return text, policy
