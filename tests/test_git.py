from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from devlens.ingest import git
from tests.conftest import requires_git, run_git


def test_safe_env_drops_git_variables_and_disables_prompts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_DIR", "/somewhere/else")
    monkeypatch.setenv("GIT_SSH_COMMAND", "evil")

    env = git.safe_env()

    assert "GIT_DIR" not in env
    assert "GIT_SSH_COMMAND" not in env
    assert env["GIT_TERMINAL_PROMPT"] == "0"
    assert env["GIT_CONFIG_NOSYSTEM"] == "1"
    assert env["GIT_CONFIG_GLOBAL"] == os.devnull
    assert env["GIT_LFS_SKIP_SMUDGE"] == "1"


@requires_git
def test_safe_args_disable_hooks_and_other_transports(tmp_path: Path) -> None:
    args = git.safe_args(tmp_path)

    config = [args[i + 1] for i, a in enumerate(args) if a == "-c"]
    assert f"core.hooksPath={tmp_path.as_posix()}" in config
    assert "protocol.allow=never" in config
    assert "protocol.https.allow=always" in config
    assert "credential.helper=" in config


def test_missing_git(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("devlens.ingest.git.shutil.which", lambda _name: None)

    with pytest.raises(git.GitNotFoundError, match=r"git-scm\.com"):
        git.git_executable()
    assert git.head_info(Path.cwd()) == (None, None)


@requires_git
def test_clone_and_head_info(git_repo: Path, tmp_path: Path) -> None:
    dest = tmp_path / "clone"

    git.clone(git_repo.as_uri(), dest, timeout=60, _extra_config=["protocol.file.allow=always"])

    commit, branch = git.head_info(dest)
    assert commit == run_git(git_repo, "rev-parse", "HEAD")
    assert branch == "main"
    assert (dest / "src" / "pkg" / "app.py").is_file()


@requires_git
def test_clone_a_chosen_commit(git_repo: Path, tmp_path: Path) -> None:
    first = run_git(git_repo, "rev-parse", "HEAD")
    (git_repo / "later.txt").write_text("later\n", encoding="utf-8")
    run_git(git_repo, "add", "later.txt")
    run_git(git_repo, "commit", "-q", "-m", "later")
    dest = tmp_path / "clone"
    extra = ["protocol.file.allow=always"]

    git.clone(git_repo.as_uri(), dest, timeout=60, commit=first, _extra_config=extra)

    assert git.head_info(dest) == (first, None)
    assert not (dest / "later.txt").exists()
    with pytest.raises(git.CloneError, match="full SHA"):
        git.clone(
            git_repo.as_uri(), tmp_path / "x", timeout=60, commit="--help", _extra_config=extra
        )
    with pytest.raises(git.CloneError):
        git.clone(
            git_repo.as_uri(), tmp_path / "y", timeout=60, commit="0" * 40, _extra_config=extra
        )


@requires_git
def test_file_transport_is_blocked(git_repo: Path, tmp_path: Path) -> None:
    with pytest.raises(git.CloneError):
        git.clone(git_repo.as_uri(), tmp_path / "clone", timeout=60)


@requires_git
def test_clone_timeout(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def too_slow(*_args: object, **_kwargs: object) -> None:
        raise subprocess.TimeoutExpired(cmd="git", timeout=1)

    monkeypatch.setattr("devlens.ingest.git.subprocess.run", too_slow)

    with pytest.raises(git.CloneTimeoutError, match="--timeout"):
        git.clone("https://example.com/a/b", tmp_path / "clone", timeout=1)


@pytest.mark.parametrize(
    ("stderr", "expected"),
    [
        ("fatal: could not read Username for 'https://github.com'", "does not exist or is private"),
        (
            "remote: Repository not found.\nfatal: repository not found",
            "does not exist or is private",
        ),
        ("fatal: unable to access: Could not resolve host", "Could not resolve host"),
        ("", "unknown error"),
    ],
)
def test_clone_messages(stderr: str, expected: str) -> None:
    assert expected in git._clone_message("https://github.com/a/b", stderr)


def test_head_info_outside_a_repository(tmp_path: Path) -> None:
    assert git.head_info(tmp_path) == (None, None)


@requires_git
def test_ignored_paths(tmp_path: Path) -> None:
    (tmp_path / "build" / "deep").mkdir(parents=True)
    (tmp_path / "build" / "deep" / "out.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "debug.log").write_text("log\n", encoding="utf-8")
    (tmp_path / "kept.log").write_text("tracked even though ignored\n", encoding="utf-8")
    (tmp_path / "app.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / ".gitignore").write_text("build/\n*.log\n", encoding="utf-8")
    run_git(tmp_path, "init", "--quiet")
    run_git(tmp_path, "add", "--force", "kept.log")

    assert git.ignored_paths(tmp_path) == frozenset({"build", "debug.log"})


def test_ignored_paths_outside_a_repository(tmp_path: Path) -> None:
    assert git.ignored_paths(tmp_path) == frozenset()


def test_ignored_paths_without_git(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("devlens.ingest.git.shutil.which", lambda _name: None)

    assert git.ignored_paths(tmp_path) == frozenset()


@requires_git
def test_a_subfolder_of_a_repository(tmp_path: Path) -> None:
    app = tmp_path / "apps" / "web"
    (app / "out").mkdir(parents=True)
    (app / "out" / "bundle.js").write_text("x\n", encoding="utf-8")
    (app / "main.js").write_text("x\n", encoding="utf-8")
    (app / ".gitignore").write_text("out/\n", encoding="utf-8")
    (tmp_path / "untracked").mkdir()
    (tmp_path / "untracked" / "a.py").write_text("x\n", encoding="utf-8")
    run_git(tmp_path, "init", "--quiet")
    run_git(tmp_path, "add", "apps")

    assert git.tracks_files(app)
    assert git.ignored_paths(app) == frozenset({"out"})
    # Below the repository but not part of it: its rules must not apply.
    assert not git.tracks_files(tmp_path / "untracked")


def test_tracks_files_outside_a_repository(tmp_path: Path) -> None:
    assert not git.tracks_files(tmp_path)


def test_tracks_files_without_git(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("devlens.ingest.git.shutil.which", lambda _name: None)

    assert not git.tracks_files(tmp_path)
