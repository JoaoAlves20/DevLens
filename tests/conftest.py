from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Mapping
from pathlib import Path

import pytest

from devlens.dependencies.client import NetworkError

requires_git = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")


class NoNetwork:
    """What every test gets instead of the real client: tests never go online."""

    def get(self, url: str) -> object:
        raise NetworkError("no network in the tests")

    def post(self, url: str, payload: Mapping[str, object]) -> object:
        raise NetworkError("no network in the tests")


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("devlens.dependencies.HttpClient", NoNetwork)


@pytest.fixture(autouse=True)
def own_cache(monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Tests never touch the user's cache, nor ask a server for its latest commit."""
    folder = tmp_path_factory.mktemp("cache")
    monkeypatch.setenv("DEVLENS_CACHE_DIR", str(folder))
    monkeypatch.setattr("devlens.ingest.git.remote_head", lambda _url, **_options: None)
    return folder


def run_git(repo: Path, *args: str) -> str:
    env = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}
    result = subprocess.run(
        [
            "git",
            "-c",
            "user.name=DevLens Tests",
            "-c",
            "user.email=tests@devlens.invalid",
            "-c",
            "init.defaultBranch=main",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


@pytest.fixture
def sample_project(tmp_path: Path) -> Path:
    """A small project with one file of every kind the walker distinguishes."""
    root = tmp_path / "project"
    (root / "src" / "pkg").mkdir(parents=True)
    (root / "src" / "pkg" / "app.py").write_text("print('hello')\n", encoding="utf-8")
    (root / "README.md").write_text("# Sample\n", encoding="utf-8")
    (root / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00binary")
    (root / "big.txt").write_bytes(b"x" * 3000)
    (root / "model.bin").write_text(
        "version https://git-lfs.github.com/spec/v1\noid sha256:abc\nsize 123\n", encoding="utf-8"
    )
    (root / "node_modules" / "lib").mkdir(parents=True)
    (root / "node_modules" / "lib" / "index.js").write_text(
        "module.exports = 1\n", encoding="utf-8"
    )
    (root / "vendor_sub").mkdir()
    (root / ".gitmodules").write_text(
        '[submodule "vendor_sub"]\n\tpath = vendor_sub\n\turl = https://example.com/x.git\n',
        encoding="utf-8",
    )
    return root


@pytest.fixture
def git_repo(sample_project: Path) -> Path:
    """``sample_project`` committed into a Git repository."""
    run_git(sample_project, "init", "--quiet")
    run_git(sample_project, "add", "--all")
    run_git(sample_project, "commit", "--quiet", "-m", "initial")
    return sample_project
