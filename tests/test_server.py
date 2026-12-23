from __future__ import annotations

import asyncio
import base64
import gzip
import hashlib
import json
import re
import socket
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import httpx2
import pytest
import uvicorn
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from devlens.cli import app as cli
from devlens.errors import AnalysisCancelledError, DevLensError
from devlens.report import Finding, Health, Report, Severity
from devlens.rules import RULES
from devlens.server import run
from devlens.server.app import STATIC, _loop_error, create_app
from devlens.server.jobs import KEPT, AnalysisRequest, Job, JobStatus, ThreadRunner
from devlens.server.store import Store, StoreError, default_folder
from tests.test_health import make_report

PORT = 8484
ADDRESS = f"http://127.0.0.1:{PORT}"
FINISHED = {JobStatus.DONE, JobStatus.FAILED, JobStatus.CANCELLED}


def scored(score: int, *, partial: bool = False) -> Report:
    report = make_report()
    health = report.health or Health(score=score, grade=None, partial=partial, areas=[])
    found: Report = report.model_copy(
        update={"health": health.model_copy(update={"score": score, "partial": partial})}
    )
    return found


def wait_for(ready: Callable[[], bool]) -> None:
    end = time.monotonic() + 20
    while not ready():
        assert time.monotonic() < end, "took too long"
        time.sleep(0.02)


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store(tmp_path / "data")


@pytest.fixture
def client(store: Store) -> Iterator[TestClient]:
    runner = ThreadRunner(run.analysis_work(store))
    with TestClient(create_app(store, runner, port=PORT), base_url=ADDRESS) as found:
        yield found


def finish(client: TestClient, job: dict[str, Any]) -> dict[str, Any]:
    found = dict[str, Any]()

    def finished() -> bool:
        found.update(client.get(f"/api/jobs/{job['id']}").json())
        return found["status"] in FINISHED

    wait_for(finished)
    return found


# ---------------------------------------------------------------------------------- store


def test_reports_survive_a_restart(store: Store) -> None:
    report = scored(80)
    saved = store.add(report)

    again = Store(store.path.parent)

    assert again.report(saved) == report
    assert [s.id for s in again.summaries()] == [saved]


def test_every_analysis_is_kept_until_deleted(store: Store) -> None:
    first, partial, third, fourth = (
        store.add(r) for r in (scored(70), scored(90, partial=True), scored(75), scored(72))
    )
    assert [(s.id, s.change) for s in store.summaries()] == [
        (fourth, -3),
        (third, None),  # the one before is partial
        (partial, None),
        (first, None),
    ]
    assert store.delete(partial)
    assert not store.delete(partial)
    assert store.report(partial) is None
    assert [(s.id, s.change) for s in store.summaries()] == [
        (fourth, -3),
        (third, 5),
        (first, None),
    ]


def change(store: Store, statement: str, *values: object) -> None:
    with closing(sqlite3.connect(store.path)) as db, db:
        db.execute(statement, values)


def test_a_report_of_an_earlier_minor_version_opens(store: Store) -> None:
    saved = store.add(scored(80))
    data = scored(80).model_dump(mode="json")
    data["schema_version"] = "1.0"
    del data["history"]
    change(store, "UPDATE analyses SET report = ?", gzip.compress(json.dumps(data).encode()))
    assert store.report(saved) is not None


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        (b"not gzip", "damaged"),
        (gzip.compress(b"{"), "damaged"),
        (gzip.compress(b'{"schema_version": "9.0"}'), "of another DevLens"),
    ],
)
def test_an_unreadable_report_is_explained(
    client: TestClient, store: Store, content: bytes, expected: str
) -> None:
    saved = store.add(scored(80))
    change(store, "UPDATE analyses SET report = ?", content)
    answer = client.get(f"/api/analyses/{saved}")
    assert answer.status_code == 500
    assert expected in answer.json()["detail"]


def test_unusable_files_are_explained(store: Store, tmp_path: Path) -> None:
    change(store, "PRAGMA user_version = 99")
    with pytest.raises(StoreError, match="newer DevLens"):
        Store(store.path.parent)
    store.path.write_bytes(b"something else " * 100)
    with pytest.raises(StoreError, match="cannot be used"):
        Store(store.path.parent)
    (tmp_path / "file").write_text("", encoding="utf-8")
    with pytest.raises(StoreError, match="cannot be created"):
        Store(tmp_path / "file" / "data")


@pytest.mark.parametrize("platform", ["win32", "darwin", "linux"])
def test_default_folder(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, platform: str) -> None:
    monkeypatch.setattr("devlens.server.store.sys.platform", platform)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.delenv("DEVLENS_DATA_DIR", raising=False)
    for name in ("LOCALAPPDATA", "XDG_DATA_HOME"):
        monkeypatch.delenv(name, raising=False)
    assert default_folder().is_relative_to(tmp_path)
    assert default_folder().name == "devlens"
    monkeypatch.setenv("DEVLENS_DATA_DIR", str(tmp_path / "mine"))
    assert default_folder() == tmp_path / "mine"


# ----------------------------------------------------------------------------------- jobs


def ask(source: str) -> AnalysisRequest:
    return AnalysisRequest(source=source)


def status(runner: ThreadRunner, job: Job) -> JobStatus:
    found = runner.get(job.id)
    assert found
    return found.status


def test_one_job_at_a_time_and_cancelling() -> None:
    started: list[str] = []

    def work(request: AnalysisRequest, say: Callable[[str], None], cancel: threading.Event) -> int:
        started.append(request.source)
        say("Working")
        if request.source == "slow":
            cancel.wait(20)
            raise AnalysisCancelledError("cancelled")
        return 7

    runner = ThreadRunner(work)
    slow, waiting, last = (runner.submit(ask(s)) for s in ("slow", "waiting", "last"))
    wait_for(lambda: (runner.get(slow.id) or slow).step == "Working")
    assert status(runner, waiting) is JobStatus.QUEUED

    cancelled = runner.cancel(waiting.id)
    assert cancelled and cancelled.status is JobStatus.CANCELLED
    stopping = runner.cancel(slow.id)
    assert stopping and stopping.status in {JobStatus.CANCELLING, JobStatus.CANCELLED}
    wait_for(lambda: status(runner, last) is JobStatus.DONE)

    assert started == ["slow", "last"]
    assert status(runner, slow) is JobStatus.CANCELLED
    finished = runner.cancel(last.id)  # too late: it stays done
    assert finished and finished.status is JobStatus.DONE and finished.analysis_id == 7
    assert runner.cancel(99) is None
    runner.close()


def test_failures_do_not_stop_the_queue() -> None:
    def work(request: AnalysisRequest, *_rest: object) -> int:
        if request.source == "expected":
            raise DevLensError("no such repository")
        if request.source == "defect":
            raise RuntimeError("secret detail")
        return 1

    runner = ThreadRunner(work)
    expected, defect, good = (runner.submit(ask(s)) for s in ("expected", "defect", "good"))
    wait_for(lambda: status(runner, good) is JobStatus.DONE)
    assert (runner.get(expected.id) or expected).error == "no such repository"
    error = (runner.get(defect.id) or defect).error or ""
    assert "unexpectedly" in error and "secret" not in error
    runner.close()


def test_old_finished_jobs_are_forgotten() -> None:
    runner = ThreadRunner(lambda *_: 1)
    for number in range(KEPT + 5):
        job = runner.submit(ask(str(number)))
        wait_for(lambda job=job: status(runner, job) is JobStatus.DONE)  # type: ignore[misc]
    assert len(runner.jobs()) == KEPT + 1
    assert runner.get(1) is None
    runner.close()


def test_closing_stops_the_running_job() -> None:
    def work(_request: AnalysisRequest, _say: object, cancel: threading.Event) -> int:
        assert cancel.wait(20)
        raise AnalysisCancelledError("cancelled")

    runner = ThreadRunner(work)
    jobs = [runner.submit(ask("a")), runner.submit(ask("b"))]
    wait_for(lambda: status(runner, jobs[0]) is JobStatus.RUNNING)
    runner.close()
    assert {status(runner, job) for job in jobs} == {JobStatus.CANCELLED}


# ------------------------------------------------------------------------------------ API


def test_analyze_open_and_delete(client: TestClient, sample_project: Path) -> None:
    started = client.post("/api/jobs", json={"source": str(sample_project), "offline": True})
    assert started.status_code == 202
    job = finish(client, started.json())
    assert job["status"] == "done", job
    assert [j["id"] for j in client.get("/api/jobs").json()] == [job["id"]]

    (summary,) = client.get("/api/analyses").json()
    assert summary["id"] == job["analysis_id"]
    assert summary["name"] == "project"
    base = f"/api/analyses/{summary['id']}"
    report = Report.model_validate(client.get(base).json())
    assert report.source.location == str(sample_project)

    page = client.get(f"{base}/report.html")
    assert page.headers["content-type"].startswith("text/html")
    assert "allow-same-origin" not in page.headers["content-security-policy"]
    assert page.headers["content-security-policy"].startswith("sandbox")
    for name in ("json", "md", "sarif"):
        answer = client.get(f"{base}/report.{name}")
        assert answer.headers["content-disposition"].endswith(f"devlens-project.{name}")
    assert client.get(f"{base}/report.exe").status_code == 422

    assert client.delete(base).status_code == 204
    assert client.delete(base).status_code == 404
    assert client.get(base).status_code == 404
    assert client.get("/api/analyses").json() == []


@pytest.mark.parametrize("source", ["", "http://example.com/a/b", "file:///etc", "no-such-folder"])
def test_bad_sources_are_refused_at_once(client: TestClient, source: str) -> None:
    assert client.post("/api/jobs", json={"source": source}).status_code == 422
    assert client.get("/api/jobs").json() == []


def test_unknown_numbers_and_options(client: TestClient) -> None:
    assert client.get("/api/jobs/5").status_code == 404
    assert client.delete("/api/jobs/5").status_code == 404
    assert client.get(f"/api/analyses/{2**70}").status_code == 422
    assert client.post("/api/jobs", json={"source": "a/b", "limits": 1}).status_code == 422
    assert client.get("/api/info").json()["name"] == "devlens"


@pytest.mark.parametrize(
    "headers",
    [
        {"host": "evil.example"},
        {"host": f"evil.example:{PORT}"},
        {"host": "127.0.0.1:9999"},
        {"origin": "https://evil.example"},
        {"origin": "null"},
        {"origin": "http://127.0.0.1:9999"},
        {"sec-fetch-site": "cross-site"},
        {"sec-fetch-site": "same-site"},
        {"sec-fetch-site": "cross-site", "sec-fetch-mode": "navigate"},
    ],
)
def test_other_sites_cannot_use_the_server(
    client: TestClient, sample_project: Path, headers: dict[str, str]
) -> None:
    body = {"source": str(sample_project)}
    assert client.post("/api/jobs", json=body, headers=headers).status_code == 403
    answer = client.get("/api/analyses", headers=headers)
    assert answer.status_code == 403
    assert not [name for name in answer.headers if name.startswith("access-control")]
    assert client.get("/api/jobs").json() == []


def test_a_form_of_another_site_is_not_json(client: TestClient, sample_project: Path) -> None:
    """Even without the headers, what a page can send without asking first is not accepted."""
    text = json.dumps({"source": str(sample_project)})
    answer = client.post("/api/jobs", content=text, headers={"content-type": "text/plain"})
    assert answer.status_code == 422


def test_the_page_opens_from_a_link_and_its_own_requests_work(client: TestClient) -> None:
    link = {"sec-fetch-site": "cross-site", "sec-fetch-mode": "navigate"}
    page = client.get("/", headers=link)
    assert page.status_code == 200
    policy = page.headers["content-security-policy"]
    assert "default-src 'none'" in policy
    assert "unsafe" not in policy.replace("style-src-attr 'unsafe-inline'", "")
    assert page.headers["x-frame-options"] == "DENY"
    own = {"origin": f"http://localhost:{PORT}", "sec-fetch-site": "same-origin"}
    answer = client.get("/api/jobs", headers={**own, "host": f"localhost:{PORT}"})
    assert answer.status_code == 200


@pytest.mark.parametrize("path", ["/", "/analysis/"])
def test_every_script_of_a_page_is_allowed_by_its_hash(client: TestClient, path: str) -> None:
    page = client.get(path)
    policy = page.headers["content-security-policy"]
    inline = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", page.text, re.DOTALL)
    assert inline, "Next.js pages have inline scripts"
    for script in inline:
        digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        assert f"'sha256-{digest}'" in policy
    for source in re.findall(r'<script[^>]*\bsrc="([^"]+)"', page.text):
        answer = client.get(source)
        assert answer.status_code == 200
        assert answer.headers["content-type"].startswith("text/javascript")


def test_the_interface_files(client: TestClient) -> None:
    missing = client.get("/no-such-page")
    assert missing.status_code == 404
    assert "<script" not in missing.text
    assert "script-src" not in missing.headers["content-security-policy"]
    moved = client.get("/analysis", follow_redirects=False)
    assert (moved.status_code, moved.headers["location"]) == (308, "/analysis/")
    kept = client.get("/analysis?id=3&view=graph", follow_redirects=False)
    assert kept.headers["location"] == "/analysis/?id=3&view=graph"
    for outside in ("/..%2f..%2fpyproject.toml", "/%5c..%5capp.py", "/../app.py", "/static/x"):
        assert client.get(outside).status_code == 404
    unknown = client.get("/api/nothing")
    assert unknown.status_code == 404
    assert unknown.json() == {"detail": "Not found."}
    fonts = [f for f in STATIC.rglob("*.woff2")]
    assert fonts, "the fonts are in the package"
    font = client.get("/" + fonts[0].relative_to(STATIC).as_posix())
    assert font.headers["content-type"] == "font/woff2"


def test_rules_and_portuguese(client: TestClient, store: Store) -> None:
    rules = client.get("/api/rules").json()
    assert set(rules["en"]) == set(rules["pt"]) == set(RULES)
    assert rules["pt"]["architecture.cycle"]["title"] != rules["en"]["architecture.cycle"]["title"]
    report = scored(80).model_copy(
        update={
            "findings": [
                Finding(
                    rule_id="architecture.cycle", severity=Severity.MEDIUM, message="unknown shape"
                ),
                Finding(
                    rule_id="structure.large-file",
                    severity=Severity.LOW,
                    message="a.py has 2,000 lines of code.",
                ),
            ]
        }
    )
    saved = store.add(report)
    translated = client.get(f"/api/analyses/{saved}/portuguese").json()
    assert translated["findings"] == [None, "a.py tem 2.000 linhas de código."]
    assert report.health
    assert set(translated["areas"]) == {area.id for area in report.health.areas}


def test_a_closed_tab_is_not_an_error(caplog: pytest.LogCaptureFixture) -> None:
    with closing(asyncio.new_event_loop()) as loop:
        _loop_error(loop, {"message": "closed", "exception": ConnectionResetError()})
        assert not caplog.records
        _loop_error(loop, {"message": "a defect", "exception": ValueError()})
        assert "a defect" in caplog.text


def test_the_automatic_documentation_is_off(client: TestClient) -> None:
    assert client.get("/docs").status_code == client.get("/redoc").status_code == 404
    assert client.get("/openapi.json").status_code == 200


# --------------------------------------------------------------------------------- server


def test_serve_answers_until_it_is_stopped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    servers: list[Any] = []
    original = uvicorn.Server

    def remember(config: Any) -> Any:
        servers.append(original(config))
        return servers[-1]

    opened: list[str] = []
    monkeypatch.setattr("devlens.server.run.uvicorn.Server", remember)
    monkeypatch.setattr("devlens.server.run.webbrowser.open", opened.append)
    ready: list[str] = []
    thread = threading.Thread(
        target=run.serve, args=(0,), kwargs={"data_folder": tmp_path, "ready": ready.append}
    )
    thread.start()
    try:
        wait_for(lambda: bool(opened))
        assert opened == ready
        assert ready[0].startswith("http://127.0.0.1:")
        assert httpx2.get(f"{ready[0]}/api/info", trust_env=False).status_code == 200
    finally:
        servers[0].should_exit = True
        thread.join(20)
    assert not thread.is_alive()


def test_a_port_in_use_is_explained() -> None:
    with closing(socket.socket()) as other:
        other.bind(("127.0.0.1", 0))
        other.listen()
        result = CliRunner().invoke(cli, ["serve", "--port", str(other.getsockname()[1])])
    assert result.exit_code == 1
    assert "is in use" in result.output


def test_the_command_passes_its_options(monkeypatch: pytest.MonkeyPatch) -> None:
    given: dict[str, Any] = {}

    def fake(port: int, **options: Any) -> None:
        options["ready"]("http://127.0.0.1:9000")
        given.update(options, port=port)
        raise KeyboardInterrupt

    monkeypatch.setattr("devlens.server.run.serve", fake)
    result = CliRunner().invoke(cli, ["serve", "-p", "9000", "--no-browser"])
    assert result.exit_code == 0
    assert "http://127.0.0.1:9000" in result.output
    assert given["port"] == 9000 and given["open_browser"] is False
