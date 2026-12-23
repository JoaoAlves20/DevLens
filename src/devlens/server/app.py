"""The HTTP API and the page of ``devlens serve``: an adapter over the engine (ADR 0002).

It can read any folder of the user, so only the user's own browser page may talk to it (D-112):

- the server listens on 127.0.0.1 only (:mod:`devlens.server.run`);
- the ``Host`` header must be ours, or a site could point its own name to 127.0.0.1 and pass for
  this page (DNS rebinding);
- a request that another site started is refused, and no answer allows other origins to read it;
- reports show text of the analyzed repository, so they are opened in a sandbox, without access to
  this API even if some of it managed to run;
- the interface (``web/``, built into ``static/``) runs only its own scripts.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from enum import StrEnum
from pathlib import Path as FilePath
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Path, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel

from devlens import __version__
from devlens.errors import DevLensError
from devlens.ingest.source import parse_source
from devlens.report import Report
from devlens.reports import portuguese, render_html, render_markdown, render_sarif
from devlens.reports.common import display_name
from devlens.rules import RULES, Rule, rule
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
#: The built interface (``npm run build`` in ``web/``).
STATIC = FilePath(__file__).with_name("static")
_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json",
    # What Next.js loads when it moves between pages.
    ".txt": "text/x-component",
    ".woff2": "font/woff2",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
    ".png": "image/png",
}
_SANDBOX = "sandbox allow-scripts allow-popups allow-popups-to-escape-sandbox"
#: SQLite has no larger id, and refuses to look for one.
_Id = Annotated[int, Path(ge=1, lt=2**63)]


class ReportFormat(StrEnum):
    HTML = "html"
    JSON = "json"
    MARKDOWN = "md"
    SARIF = "sarif"


RENDERERS: dict[ReportFormat, tuple[Callable[[Report], str], str]] = {
    ReportFormat.HTML: (render_html, "text/html"),
    ReportFormat.JSON: (lambda report: report.model_dump_json(indent=2) + "\n", "application/json"),
    ReportFormat.MARKDOWN: (render_markdown, "text/markdown"),
    ReportFormat.SARIF: (render_sarif, "application/sarif+json"),
}


class Info(BaseModel):
    name: str = "devlens"
    version: str = __version__


class RuleText(BaseModel):
    title: str
    help: str


class Rules(BaseModel):
    """What every rule means, in both languages of the interface."""

    en: dict[str, RuleText]
    pt: dict[str, RuleText]


class Portuguese(BaseModel):
    """The sentences of one report in Portuguese; ``None`` where the shape is not known, and the
    English one is shown (D-108)."""

    findings: list[str | None]
    areas: dict[str, str | None]


def portuguese_of(report: Report) -> Portuguese:
    return Portuguese(
        findings=[portuguese.message(f.rule_id, f.message) for f in report.findings],
        areas={a.id: portuguese.detail(a.detail) for a in report.health.areas}
        if report.health
        else {},
    )


def rule_texts() -> Rules:
    def texts(known: dict[str, Rule]) -> dict[str, RuleText]:
        return {key: RuleText(title=r.title, help=r.help) for key, r in known.items()}

    translated = {key: portuguese.RULES.get(key) or rule(key) for key in RULES}
    return Rules(en=texts(RULES), pt=texts(translated))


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
    pages = _Pages(STATIC)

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

    @app.get("/api/analyses/{analysis_id}/portuguese")
    def translation(analysis_id: _Id) -> Portuguese:
        return portuguese_of(_find(analysis_id))

    @app.get("/api/rules")
    def rules() -> Rules:
        return rule_texts()

    @app.get("/api/analyses/{analysis_id}/report.{report_format}")
    def report(analysis_id: _Id, report_format: ReportFormat) -> Response:
        """The report as a file: the page opens the HTML one and downloads the others."""
        found = _find(analysis_id)
        render, media_type = RENDERERS[report_format]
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

    @app.get("/api/{rest:path}", include_in_schema=False)
    def unknown(rest: str) -> None:
        raise HTTPException(404, "Not found.")

    @app.get("/{path:path}", include_in_schema=False)
    def interface(path: str, request: Request) -> Response:
        return pages.answer(path, request.url.query)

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


_NOT_FOUND = (
    '<!DOCTYPE html><html lang="en"><meta charset="utf-8"><title>DevLens</title>'
    '<body style="background:#06080c;color:#d8e1ec;font:15px system-ui;text-align:center;'
    'margin-top:15vh">This page does not exist. <a style="color:#34d5c8" href="/">DevLens</a>'
)
_NOT_FOUND_POLICY = "default-src 'none'; style-src-attr 'unsafe-inline'; frame-ancestors 'none'"
_INLINE = re.compile(r"<(script|style)\b([^>]*)>(.*?)</\1>", re.DOTALL | re.IGNORECASE)


class _Pages:
    """The files of the interface. Next.js writes small scripts into its pages: each page lets
    exactly those run, by their hashes, besides the files of the interface itself."""

    def __init__(self, folder: FilePath) -> None:
        self._folder = folder.resolve()
        self._policies: dict[FilePath, str] = {}

    def answer(self, path: str, query: str = "") -> Response:
        """``query`` is kept when a folder is asked without its slash (``/analysis?id=3``)."""
        if path == "" or path.endswith("/"):
            path += "index.html"
        found = self._file(path)
        if found is None and self._file(f"{path}/index.html"):
            return RedirectResponse(f"/{path}/" + (f"?{query}" if query else ""), status_code=308)
        if found is None:
            return HTMLResponse(
                _NOT_FOUND, status_code=404, headers={"Content-Security-Policy": _NOT_FOUND_POLICY}
            )
        if found.suffix == ".html":
            return self._html(found)
        return FileResponse(found, media_type=_TYPES.get(found.suffix, "application/octet-stream"))

    def _file(self, path: str) -> FilePath | None:
        """Only files inside the folder of the interface."""
        if "\\" in path or "\x00" in path:
            return None
        found = (self._folder / path).resolve()
        if not found.is_relative_to(self._folder) or not found.is_file():
            return None
        return found

    def _html(self, file: FilePath) -> Response:
        text = file.read_text(encoding="utf-8")
        if file not in self._policies:
            self._policies[file] = _policy(text)
        headers = {"Content-Security-Policy": self._policies[file]}
        return HTMLResponse(text, headers=headers)


def _policy(page: str) -> str:
    hashes: dict[str, list[str]] = {"script": [], "style": []}
    for tag, attributes, content in _INLINE.findall(page):
        if "src=" not in attributes.lower():
            digest = base64.b64encode(hashlib.sha256(content.encode()).digest()).decode()
            hashes[tag.lower()].append(f"'sha256-{digest}'")
    return (
        f"default-src 'none'; script-src 'self' {' '.join(sorted(set(hashes['script'])))}; "
        f"style-src 'self' {' '.join(sorted(set(hashes['style'])))}; "
        # The widths of the bars and the colours of the languages.
        "style-src-attr 'unsafe-inline'; font-src 'self'; img-src 'self' data:; "
        "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    )
