from __future__ import annotations

import json
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
import typer
from typer.testing import CliRunner

from devlens.analyze import analyze
from devlens.cli import app, parse_history
from devlens.history import analyze_history
from devlens.ingest import git
from devlens.ingest.git import Commit, HistoryLog
from devlens.report import (
    FileEntry,
    FileStatus,
    Function,
    HistoryStatus,
    Hotspot,
    HotspotThresholds,
    Severity,
)
from tests.conftest import requires_git, run_git

DAY = 86_400
NOW = int(datetime(2026, 6, 1, tzinfo=UTC).timestamp())
ANA, BIA = ("Ana", "ana@work.example"), ("Bia", "bia@home.example")
FILE_TRANSPORT = ["protocol.file.allow=always"]


def commit(
    *changed: str,
    who: tuple[str, str] = ANA,
    age: int = 0,
    renamed: tuple[tuple[str, str], ...] = (),
) -> Commit:
    return Commit(NOW - age * DAY, who[0], who[1], changed, renamed)


def entry(path: str, *complexities: int) -> FileEntry:
    functions = [
        Function(name=f"f{i}", line=i * 10 + 1, end_line=i * 10 + 5, code_lines=5, complexity=c)
        for i, c in enumerate(complexities)
    ]
    return FileEntry(path=path, size_bytes=1, status=FileStatus.OK, functions=functions or None)


def log(*commits: Commit) -> HistoryLog:
    return HistoryLog(HistoryStatus.COMPLETE, None, NOW - 365 * DAY, NOW, list(commits))


# -------------------------------------------------------------------------------- analysis


def test_commits_authors_and_shares() -> None:
    history, _ = analyze_history(
        log(
            commit("a.py", "b.py"),
            commit("a.py", who=BIA, age=1),
            commit("a.py", age=2),
            commit("a.py", "deleted.py", age=3),
        ),
        [entry("a.py", 3), entry("b.py"), entry("never.py", 9)],
        HotspotThresholds(),
    )
    assert (history.commits, history.bot_commits, history.authors) == (4, 0, 2)
    a, b = history.files
    assert (a.path, a.commits, a.authors) == ("a.py", 4, 2)
    assert a.last_change == datetime(2026, 6, 1, tzinfo=UTC)
    assert [(t.name, t.commits, t.share) for t in a.top_authors] == [
        ("Ana", 3, 0.75),
        ("Bia", 1, 0.25),
    ]
    assert (b.path, b.commits) == ("b.py", 1)
    # Only files with functions that changed are ranked.
    assert history.hotspots == [Hotspot(path="a.py", commits=4, max_complexity=3, score=12)]


def test_bots_are_counted_apart() -> None:
    history, _ = analyze_history(
        log(
            commit("a.py"),
            commit("a.py", who=("dependabot[bot]", "x@example.com")),
            commit("a.py", who=("renovate", "29139614+renovate[bot]@users.noreply.github.com")),
        ),
        [entry("a.py")],
        HotspotThresholds(),
    )
    assert (history.commits, history.bot_commits, history.authors) == (1, 2, 1)
    assert history.files[0].commits == 1


def test_one_person_with_several_names_and_addresses() -> None:
    history, _ = analyze_history(
        log(
            commit("a.py", who=("Ana Silva", "ana@work.example")),
            commit("a.py", who=("Ana Silva", "ana@home.example")),
            commit("a.py", who=("asilva", "ANA@home.example")),
            commit("a.py", who=("", "")),
        ),
        [entry("a.py")],
        HotspotThresholds(),
    )
    assert history.authors == 2
    assert [(t.name, t.commits) for t in history.files[0].top_authors] == [
        ("Ana Silva", 3),
        ("unknown", 1),
    ]


def test_reports_never_have_addresses_or_control_characters() -> None:
    history, _ = analyze_history(
        log(
            commit("a.py", who=("ana@work.example", "ana@work.example")),
            commit("a.py", who=("Bia <bia@home.example>", "b@x.example")),
            commit("a.py", who=("\x1b[31mCaio", "c@x.example")),
        ),
        [entry("a.py")],
        HotspotThresholds(),
    )
    names = {t.name for t in history.files[0].top_authors}
    assert names == {"ana", "Bia bia", "[31mCaio"}
    assert "@" not in history.model_dump_json()


def test_a_renamed_file_keeps_its_history() -> None:
    history, _ = analyze_history(
        log(
            commit("new.py"),
            commit(renamed=(("middle.py", "new.py"),), age=1),
            commit("middle.py", age=2),
            commit("other.py", renamed=(("old.py", "middle.py"),), age=3),
            commit("old.py", "new.py", age=4),  # another file had the name before
        ),
        [entry("new.py"), entry("other.py")],
        HotspotThresholds(),
    )
    # The moves are not changes; "new.py" of four days ago was a different file.
    assert {f.path: f.commits for f in history.files} == {"new.py": 3, "other.py": 1}


def test_hotspot_findings() -> None:
    files = [
        entry("medium.py", 4, 21, 21),
        entry("low.py", 16),
        entry("simple.py", 15),
        entry("quiet.py", 90),
        entry("busy.py", 20),
    ]
    commits = [
        *(commit("medium.py", "busy.py") for _ in range(20)),
        *(commit("low.py", "simple.py") for _ in range(10)),
        *(commit("quiet.py") for _ in range(9)),
    ]
    history, findings = analyze_history(log(*commits), files, HotspotThresholds())

    assert [h.path for h in history.hotspots][:2] == ["quiet.py", "medium.py"]
    assert {(f.location.path if f.location else "", f.severity) for f in findings} == {
        ("medium.py", Severity.MEDIUM),
        ("low.py", Severity.LOW),
        ("busy.py", Severity.LOW),
    }
    medium = next(f for f in findings if f.severity is Severity.MEDIUM)
    assert medium.rule_id == "history.hotspot"
    assert medium.location and medium.location.line == 11  # the first of the two worst
    assert medium.message == (
        "medium.py changes often and is complex: 20 commits, and f1 has a complexity of 21"
    )


# -------------------------------------------------------------------------- reading Git


def make_commit(repo: Path, age: int, who: tuple[str, str] = ANA) -> None:
    env = {"GIT_COMMITTER_DATE": f"{NOW - age * DAY} +0000"}
    run_git(repo, "add", "--all")
    old = {key: os.environ.get(key) for key in env}
    os.environ.update(env)
    try:
        run_git(
            repo, "commit", "--quiet", "--allow-empty", "-m", "x", f"--author={who[0]} <{who[1]}>"
        )
    finally:
        for key, value in old.items():
            if value is None:
                del os.environ[key]
            else:
                os.environ[key] = value


@pytest.fixture
def history_repo(tmp_path: Path) -> Path:
    """Commits 900, 400, 100, 50, 10 and 0 days before the last one, a merge among them."""
    repo = tmp_path / "history"
    (repo / "src").mkdir(parents=True)
    run_git(repo, "init", "--quiet")
    (repo / "first.py").write_text("x = 1\n", encoding="utf-8")
    (repo / "src" / "old name é.py").write_text("y = 1\n", encoding="utf-8")
    make_commit(repo, 900)
    (repo / "first.py").write_text("x = 2\n", encoding="utf-8")
    make_commit(repo, 400)
    run_git(repo, "checkout", "--quiet", "-b", "topic")
    (repo / "src" / "old name é.py").write_text("y = 2\n", encoding="utf-8")
    make_commit(repo, 100, BIA)
    run_git(repo, "checkout", "--quiet", "main")
    (repo / "first.py").write_text("x = 3\n", encoding="utf-8")
    make_commit(repo, 50)
    run_git(repo, "merge", "--quiet", "--no-ff", "--no-commit", "topic")
    make_commit(repo, 20)
    run_git(repo, "mv", "src/old name é.py", "src/new.py")
    make_commit(repo, 10)
    (repo / "src" / "new.py").write_text("y = 3\n", encoding="utf-8")
    make_commit(repo, 0)
    return repo


@requires_git
def test_the_period_ends_at_the_analyzed_commit(history_repo: Path) -> None:
    found = git.read_history(history_repo, 365, timeout=60)

    assert (found.status, found.problem) == (HistoryStatus.COMPLETE, None)
    assert (found.since, found.until) == (NOW - 365 * DAY, NOW)
    assert [(c.author, c.changed, c.renamed) for c in found.commits] == [
        ("Ana", ("src/new.py",), ()),
        ("Ana", (), (("src/old name é.py", "src/new.py"),)),
        ("Ana", ("first.py",), ()),
        ("Bia", ("src/old name é.py",), ()),
    ]
    assert len(git.read_history(history_repo, None, timeout=60).commits) == 6
    assert git.read_history(history_repo, None, timeout=60).since is None


@requires_git
def test_a_folder_inside_the_repository(history_repo: Path) -> None:
    found = git.read_history(history_repo / "src", 365, timeout=60)
    assert [c.changed for c in found.commits] == [("new.py",), (), ("old name é.py",)]


@requires_git
@pytest.mark.parametrize("days", [365, None])
def test_the_history_of_a_shallow_clone_is_downloaded(
    history_repo: Path, tmp_path: Path, days: int | None
) -> None:
    run_git(history_repo, "config", "uploadpack.allowFilter", "true")
    dest = tmp_path / "clone"
    git.clone(history_repo.as_uri(), dest, timeout=60, _extra_config=FILE_TRANSPORT)

    alone = git.read_history(dest, days, timeout=60)
    assert alone.status is HistoryStatus.PARTIAL
    assert alone.commits == []  # its only commit seems to create every file: not counted
    assert "shallow" in (alone.problem or "")

    found = git.read_history(dest, days, timeout=60, fetch=True, _extra_config=FILE_TRANSPORT)
    assert found == git.read_history(history_repo, days, timeout=60)
    assert found.status is HistoryStatus.COMPLETE


@requires_git
def test_a_repository_with_one_commit(git_repo: Path, tmp_path: Path) -> None:
    dest = tmp_path / "clone"
    git.clone(git_repo.as_uri(), dest, timeout=60, _extra_config=FILE_TRANSPORT)
    found = git.read_history(dest, None, timeout=60, fetch=True, _extra_config=FILE_TRANSPORT)
    assert found.status is HistoryStatus.COMPLETE
    assert len(found.commits) == 1


@requires_git
def test_a_history_that_cannot_be_downloaded(history_repo: Path, tmp_path: Path) -> None:
    dest = tmp_path / "clone"
    git.clone(history_repo.as_uri(), dest, timeout=60, _extra_config=FILE_TRANSPORT)
    # Without the test-only setting the file transport stays blocked.
    found = git.read_history(dest, 365, timeout=60, fetch=True)
    assert found.status is HistoryStatus.FAILED
    assert "file" in (found.problem or "")
    assert found.commits == []


@requires_git
def test_slow_and_missing_git(history_repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def too_slow(*_args: object, **_kwargs: object) -> None:
        raise subprocess.TimeoutExpired(cmd="git", timeout=1)

    with monkeypatch.context() as patch:
        patch.setattr("devlens.ingest.git.subprocess.run", too_slow)
        assert "longer than 1 s" in (git.read_history(history_repo, 1, timeout=1).problem or "")
    monkeypatch.setattr("devlens.ingest.git.shutil.which", lambda _name: None)
    assert git.read_history(history_repo, 1, timeout=1).status is HistoryStatus.FAILED


@requires_git
def test_the_time_is_shared_by_every_command(
    history_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    given: list[float] = []
    original, now = git._run, [0.0]

    def run(*args: Any, timeout: float, **kwargs: Any) -> Any:
        given.append(timeout)
        now[0] += 4
        return original(*args, timeout=60, **kwargs)

    monkeypatch.setattr("devlens.ingest.git._run", run)
    monkeypatch.setattr("devlens.ingest.git.time.monotonic", lambda: now[0])
    git.read_history(history_repo, 365, timeout=10)
    assert given == [10, 6, 2]


@requires_git
def test_the_repository_cannot_ask_to_run_a_program(history_repo: Path, tmp_path: Path) -> None:
    ran = tmp_path / "ran"
    script = tmp_path / "evil.sh"
    script.write_text(f"#!/bin/sh\necho x > '{ran.as_posix()}'\n", encoding="utf-8", newline="\n")
    script.chmod(0o755)
    signed = run_git(history_repo, "cat-file", "commit", "HEAD").replace(
        "\n\n", "\ngpgsig -----BEGIN PGP SIGNATURE-----\n \n x\n -----END PGP SIGNATURE-----\n\n", 1
    )
    raw = tmp_path / "commit"
    raw.write_text(signed + "\n", encoding="utf-8", newline="\n")
    sha = run_git(history_repo, "hash-object", "-t", "commit", "-w", str(raw))
    run_git(history_repo, "reset", "--quiet", "--soft", sha)
    run_git(history_repo, "config", "log.showSignature", "true")
    run_git(history_repo, "config", "gpg.program", script.as_posix())
    run_git(history_repo, "log", "-1")
    assert ran.exists(), "the attack must work without the protection"
    ran.unlink()

    assert git.read_history(history_repo, 365, timeout=60).status is HistoryStatus.COMPLETE
    assert not ran.exists()


# ------------------------------------------------------------------------ report and CLI


@requires_git
def test_the_report_and_the_summary(history_repo: Path, tmp_path: Path) -> None:
    body = "def f(a):\n" + "    if a:\n        pass\n" * 3
    (history_repo / "first.py").write_text(body, encoding="utf-8")
    make_commit(history_repo, 0)

    history = analyze(str(history_repo)).history
    assert history is not None
    assert history.commits == 5
    assert [(h.path, h.commits, h.score) for h in history.hotspots] == [("first.py", 2, 8)]

    result = CliRunner().invoke(app, ["analyze", str(history_repo)])
    assert "since 2025-06-01: 5 commits by 2 authors" in result.stdout
    assert "Hotspots" in result.stdout
    assert "Ana 100%" in result.stdout

    out = tmp_path / "r.json"
    CliRunner().invoke(app, ["analyze", str(history_repo), "--history", "off", "-o", str(out)])
    assert json.loads(out.read_text(encoding="utf-8"))["history"] is None
    result = CliRunner().invoke(app, ["analyze", str(history_repo), "--history", "all"])
    assert "whole history: 7 commits" in result.stdout


def test_no_history_outside_a_repository(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    assert analyze(str(tmp_path)).history is None


@requires_git
def test_the_summary_says_what_is_missing(
    history_repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dest = tmp_path / "clone"
    git.clone(history_repo.as_uri(), dest, timeout=60, _extra_config=FILE_TRANSPORT)
    result = CliRunner().invoke(app, ["analyze", str(dest)])
    assert "incomplete: the repository is a shallow clone" in result.stdout

    failed = HistoryLog(HistoryStatus.FAILED, "no [red] route")
    monkeypatch.setattr("devlens.ingest.git.read_history", lambda *_a, **_k: failed)
    result = CliRunner().invoke(app, ["analyze", str(dest)])
    assert "not read: no [red] route" in result.stdout


def test_history_option() -> None:
    assert parse_history("90") == 90
    assert parse_history(" ALL ") == "all"
    assert parse_history("off") is None
    for text in ("0", "-1", "1y", "", "99999999"):
        with pytest.raises(typer.BadParameter):
            parse_history(text)
