"""The files of the static demo hold the same answers as the API of devlens serve (D-137)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from devlens.analyze import analyze
from devlens.report import Report, Source
from devlens.server import run
from devlens.server.app import create_app
from devlens.server.demo import export
from devlens.server.jobs import ThreadRunner
from devlens.server.store import Store
from tests.test_health import make_report

ROOT = Path(__file__).resolve().parent.parent


def reports() -> list[Report]:
    first = make_report()
    second = first.model_copy(
        update={"source": Source(kind="remote", location="https://github.com/o/r", commit="a" * 40)}
    )
    return [first, second]


def test_the_files_answer_like_the_api(tmp_path: Path) -> None:
    export(reports(), tmp_path / "site")
    data = tmp_path / "site" / "data"
    store = Store(tmp_path / "store")
    for report in reports():
        store.add(report)
    runner = ThreadRunner(run.analysis_work(store))
    with TestClient(create_app(store, runner, port=8484), base_url="http://127.0.0.1:8484") as api:
        listed = json.loads((data / "analyses.json").read_text(encoding="utf-8"))
        assert [a["id"] for a in listed] == [1, 2]  # the order of the list, not newest first
        assert sorted(listed, key=lambda a: -a["id"]) == api.get("/api/analyses").json()
        assert (
            json.loads((data / "rules.json").read_text(encoding="utf-8"))
            == api.get("/api/rules").json()
        )
        for analysis_id in (1, 2):
            place = data / str(analysis_id)
            for name, path in (
                ("analysis.json", ""),
                ("portuguese.json", "/portuguese"),
                ("report.json", "/report.json"),
                ("report.sarif", "/report.sarif"),
            ):
                answer = api.get(f"/api/analyses/{analysis_id}{path}").json()
                assert json.loads((place / name).read_text(encoding="utf-8")) == answer
            for name in ("report.html", "report.md"):
                answer = api.get(f"/api/analyses/{analysis_id}/{name}").text
                assert (place / name).read_text(encoding="utf-8") == answer


def test_a_commit_is_only_for_remote_repositories(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="remote"):
        analyze(str(tmp_path), commit="a" * 40)


def test_the_list_of_repositories() -> None:
    spec = importlib.util.spec_from_file_location("demo_script", ROOT / "scripts/demo.py")
    assert spec and spec.loader
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    found = script.repositories()

    assert len(found) == 5
    assert all(url.startswith("https://github.com/") for url, _ in found)
    assert all(len(commit) == 40 for _, commit in found)
    assert found[-1][0] == "https://github.com/JoaoAlves20/DevLens"
