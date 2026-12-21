from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from typer.testing import CliRunner

from devlens.analyze import DEFAULT_LIMITS, analyze
from devlens.cache import ReportCache, cache_key, default_folder
from devlens.cli import app
from devlens.ingest import git
from devlens.rails import support_changed
from devlens.report import CheckStatus, HistoryStatus, Report
from tests.conftest import requires_git, run_git

# ``own_cache`` replaces it in every test.
REMOTE_HEAD = git.remote_head
URL = "https://github.com/owner/shop"
runner = CliRunner()


class Osv:
    """OSV.dev and the registries, with the vulnerabilities known today."""

    vulnerable = False
    latest = "3.0.0"

    def get(self, url: str) -> object:
        if "/vulns/" in url:
            return {
                "id": "GHSA-1",
                "summary": "Bad",
                "database_specific": {"severity": "HIGH"},
                "affected": [
                    {
                        "package": {"name": "flask", "ecosystem": "PyPI"},
                        "ranges": [
                            {
                                "type": "ECOSYSTEM",
                                "events": [{"introduced": "0"}, {"fixed": "3.0.9"}],
                            }
                        ],
                    }
                ],
            }
        return {"info": {"version": Osv.latest, "license": "MIT"}, "releases": {}}

    def post(self, url: str, payload: Mapping[str, object]) -> object:
        queries = payload["queries"]
        assert isinstance(queries, list)
        found = {"vulns": [{"id": "GHSA-1"}]} if Osv.vulnerable else {}
        return {"results": [found for _ in queries]}

    def cancel(self) -> None:
        """Nothing to stop."""


@pytest.fixture
def clones(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """A remote repository; the list gets the address of every clone."""
    repo = tmp_path / "remote"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "app.py").write_text("from src import db\n", encoding="utf-8")
    (repo / "src" / "db.py").write_text("from src import app\n", encoding="utf-8")
    (repo / "src" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "requirements.txt").write_text("flask==3.0.0\n", encoding="utf-8")
    run_git(repo, "init", "--quiet")
    run_git(repo, "add", "--all")
    run_git(repo, "commit", "--quiet", "-m", "initial")
    done: list[str] = []

    def clone(url: str, dest: Path, **_options: object) -> None:
        done.append(url)
        shutil.copytree(repo, dest)

    monkeypatch.setattr("devlens.ingest.git.clone", clone)
    monkeypatch.setattr(
        "devlens.ingest.git.remote_head",
        lambda _url, **_options: (run_git(repo, "rev-parse", "HEAD"), "main"),
    )
    monkeypatch.setattr("devlens.dependencies.HttpClient", Osv)
    monkeypatch.setattr(Osv, "vulnerable", False)
    return done


def same(first: Report, second: Report) -> bool:
    """Equal in everything but the time of the analysis."""
    return first.model_copy(update={"generated_at": second.generated_at}) == second


@requires_git
def test_the_same_commit_is_analyzed_once(clones: list[str]) -> None:
    cache = ReportCache()

    first = analyze(URL, cache=cache)
    assert cache.reused is None
    second = analyze(URL, cache=cache)

    assert len(clones) == 1
    assert cache.reused == first.generated_at
    assert same(first, second)
    assert [f.rule_id for f in second.findings] == [f.rule_id for f in first.findings]


@requires_git
def test_a_new_vulnerability_is_seen(clones: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    before = analyze(URL, cache=ReportCache())
    monkeypatch.setattr(Osv, "vulnerable", True)

    reused = analyze(URL, cache=ReportCache())
    fresh = analyze(URL)

    assert len(clones) == 2  # the second one is ``fresh``
    assert "deps.vulnerable" not in {f.rule_id for f in before.findings}
    assert "deps.vulnerable" in {f.rule_id for f in reused.findings}
    assert same(reused, fresh)
    assert before.health and reused.health
    assert before.health.score is not None and reused.health.score is not None
    assert reused.health.score < before.health.score


@requires_git
def test_online_and_offline_share_the_analysis(clones: list[str]) -> None:
    analyze(URL, offline=True, cache=ReportCache())
    online = analyze(URL, cache=ReportCache())
    offline = analyze(URL, offline=True, cache=ReportCache())

    assert len(clones) == 1
    assert online.dependencies and offline.dependencies
    assert online.dependencies.vulnerabilities.status is CheckStatus.COMPLETE
    assert offline.dependencies.vulnerabilities.status is CheckStatus.OFFLINE
    assert offline.dependencies.packages[0].license is None
    assert same(offline, analyze(URL, offline=True))


@requires_git
def test_a_new_commit_is_analyzed(clones: list[str], tmp_path: Path) -> None:
    first = analyze(URL, offline=True, cache=ReportCache())
    (tmp_path / "remote" / "new.py").write_text("x = 1\n", encoding="utf-8")
    run_git(tmp_path / "remote", "add", "--all")
    run_git(tmp_path / "remote", "commit", "--quiet", "-m", "second")

    second = analyze(URL, offline=True, cache=ReportCache())

    assert len(clones) == 2
    assert second.totals.files == first.totals.files + 1


@requires_git
def test_other_options_are_another_analysis(clones: list[str], tmp_path: Path) -> None:
    rules = tmp_path / "rules.toml"
    rules.write_text("[thresholds]\nlarge_file = { low = 1 }\n", encoding="utf-8")
    cache = ReportCache()

    analyze(URL, offline=True, cache=cache)
    analyze(URL, offline=True, cache=cache, history=30)
    analyze(URL, DEFAULT_LIMITS.model_copy(update={"max_files": 9}), offline=True, cache=cache)
    analyze(URL, offline=True, cache=cache, config_file=rules)
    rules.write_text("[thresholds]\nlarge_file = { low = 2 }\n", encoding="utf-8")
    analyze(URL, offline=True, cache=cache, config_file=rules)

    assert len(clones) == 5
    assert cache.reused is None


@requires_git
def test_an_incomplete_history_is_not_kept(
    clones: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    failed = git.HistoryLog(HistoryStatus.FAILED, "no network")
    with monkeypatch.context() as patch:
        patch.setattr("devlens.ingest.git.read_history", lambda *_a, **_k: failed)
        analyze(URL, offline=True, cache=ReportCache())

    report = analyze(URL, offline=True, cache=ReportCache())

    assert len(clones) == 2
    assert report.history and report.history.status is HistoryStatus.COMPLETE


@requires_git
def test_a_rails_version_that_lost_support_is_analyzed_again(
    clones: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "remote" / "Gemfile").write_text('gem "rails", "7.2.0"\n', encoding="utf-8")
    run_git(tmp_path / "remote", "add", "--all")
    run_git(tmp_path / "remote", "commit", "--quiet", "-m", "rails")
    analyze(URL, offline=True, cache=ReportCache())
    analyze(URL, offline=True, cache=ReportCache())
    assert len(clones) == 1

    monkeypatch.setattr("devlens.analyze.support_changed", lambda _since, _today: True)
    analyze(URL, offline=True, cache=ReportCache())

    assert len(clones) == 2


def test_when_rails_support_changes() -> None:
    last = date(2026, 8, 9)  # security fixes of Rails 7.2

    assert not support_changed(last - timedelta(9), last)
    assert support_changed(last, last + timedelta(1))
    assert not support_changed(last + timedelta(1), last + timedelta(30))
    assert support_changed(last, last - timedelta(1)), "a clock that went back"


# ---------------------------------------------------------------- files


def report(sample_project: Path) -> Report:
    return analyze(str(sample_project), offline=True)


def test_a_damaged_file_is_ignored(sample_project: Path, tmp_path: Path) -> None:
    cache = ReportCache(tmp_path / "saved")
    cache.store("k", report(sample_project))
    [path] = (tmp_path / "saved").iterdir()

    assert cache.load("k") == report(sample_project).model_copy(
        update={"generated_at": cache.load("k").generated_at}  # type: ignore[union-attr]
    )
    for damaged in (path.read_bytes()[:-20], b"", b"not gzip", b"\x1f\x8b\x08garbage"):
        path.write_bytes(damaged)
        assert cache.load("k") is None
    assert cache.load("other") is None


def test_the_oldest_reports_are_deleted(sample_project: Path, tmp_path: Path) -> None:
    saved = report(sample_project)
    probe = ReportCache(tmp_path / "probe")
    probe.store("k", saved)
    size = next((tmp_path / "probe").iterdir()).stat().st_size
    folder = tmp_path / "saved"
    cache = ReportCache(folder, max_bytes=int(size * 2.5))
    (folder / "sub").mkdir(parents=True)
    (folder / "notes.txt").write_text("not ours", encoding="utf-8")

    for age, key in ((30, "a"), (20, "b")):
        cache.store(key, saved)
        then = datetime.now(UTC).timestamp() - age
        os.utime(next(folder.glob(f"{key}.*")), (then, then))
    assert cache.load("a")  # used now: "b" is the oldest
    cache.store("c", saved)

    assert {p.name.split(".")[0] for p in folder.glob("*.gz")} == {"a", "c"}
    assert (folder / "notes.txt").exists()


def test_a_folder_that_cannot_be_written(sample_project: Path, tmp_path: Path) -> None:
    blocked = tmp_path / "file"
    blocked.write_text("", encoding="utf-8")
    cache = ReportCache(blocked)

    cache.store("k", report(sample_project))

    assert cache.load("k") is None


def test_the_key_depends_on_everything() -> None:
    keys = {
        cache_key(URL, "a", (1,)),
        cache_key(URL, "b", (1,)),
        cache_key(URL, "a", (2,)),
        cache_key(URL + "2", "a", (1,)),
    }

    assert len(keys) == 4
    assert cache_key(URL, "a", (1,)) in keys


@pytest.mark.parametrize("platform", ["win32", "darwin", "linux"])
def test_the_default_folder(platform: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    assert default_folder() == Path(os.environ["DEVLENS_CACHE_DIR"])

    monkeypatch.delenv("DEVLENS_CACHE_DIR")
    monkeypatch.setattr("devlens.cache.sys.platform", platform)
    monkeypatch.setattr("devlens.cache.Path.home", lambda: tmp_path)
    for name in ("LOCALAPPDATA", "XDG_CACHE_HOME"):
        monkeypatch.delenv(name, raising=False)
    assert tmp_path in default_folder().parents
    for name in ("LOCALAPPDATA", "XDG_CACHE_HOME"):
        monkeypatch.setenv(name, str(tmp_path / "chosen"))
    if platform != "darwin":
        assert tmp_path / "chosen" in default_folder().parents


# ---------------------------------------------------------------- git and command line


def answer(stdout: str, code: int = 0) -> Callable[..., subprocess.CompletedProcess[str]]:
    return lambda *_a, **_k: subprocess.CompletedProcess([], code, stdout, "")


@requires_git
def test_the_latest_commit_of_a_server(monkeypatch: pytest.MonkeyPatch) -> None:
    sha = "a" * 40
    for stdout, code, expected in (
        (f"ref: refs/heads/feat/x\tHEAD\n{sha}\tHEAD\n", 0, (sha, "feat/x")),
        (f"{sha}\tHEAD\n", 0, (sha, None)),
        (f"{sha}\trefs/heads/HEAD\n", 0, None),
        ("", 0, None),
        ("", 128, None),
    ):
        monkeypatch.setattr("devlens.ingest.git._run", answer(stdout, code))
        assert REMOTE_HEAD(URL) == expected

    def too_slow(*_args: object, **_kwargs: object) -> None:
        raise subprocess.TimeoutExpired("git", 1)

    monkeypatch.setattr("devlens.ingest.git._run", too_slow)
    assert REMOTE_HEAD(URL) is None


@requires_git
def test_the_command_says_that_it_reused_an_analysis(clones: list[str], own_cache: Path) -> None:
    command = ["analyze", "owner/shop", "--offline", "--format", "json"]

    ignored = runner.invoke(app, [*command, "--no-cache"])
    assert not list(own_cache.iterdir())
    first = runner.invoke(app, command)
    second = runner.invoke(app, command)

    assert ignored.exit_code == first.exit_code == second.exit_code == 0
    assert len(clones) == 2
    assert "Same commit" not in first.stderr
    assert "Same commit" in second.stderr
    assert same(Report.model_validate_json(first.stdout), Report.model_validate_json(second.stdout))
