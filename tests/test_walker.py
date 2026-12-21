from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from devlens.ingest.walker import LimitExceededError, walk
from devlens.report import FileStatus, Limits, SkipReason

LIMITS = Limits(max_repo_bytes=10_000_000, max_files=1000, timeout_seconds=60, max_file_bytes=2048)


def _statuses(root: Path) -> dict[str, FileStatus]:
    return {f.path: f.status for f in walk(root, LIMITS).files}


def test_classifies_every_file(sample_project: Path) -> None:
    assert _statuses(sample_project) == {
        ".gitmodules": FileStatus.OK,
        "README.md": FileStatus.OK,
        "big.txt": FileStatus.TOO_LARGE,
        "logo.png": FileStatus.BINARY,
        "model.bin": FileStatus.LFS_POINTER,
        "src/pkg/app.py": FileStatus.OK,
    }


def test_reports_what_was_skipped(sample_project: Path) -> None:
    skipped = {s.path: s.reason for s in walk(sample_project, LIMITS).skipped}

    assert skipped == {
        "node_modules": SkipReason.EXCLUDED_DIRECTORY,
        "vendor_sub": SkipReason.SUBMODULE,
    }


def test_ignores_git_directory(sample_project: Path) -> None:
    (sample_project / ".git" / "objects").mkdir(parents=True)
    (sample_project / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")

    inventory = walk(sample_project, LIMITS)

    assert not any(f.path.startswith(".git/") for f in inventory.files)
    assert not any(s.path == ".git" for s in inventory.skipped)


def test_totals_and_order_are_deterministic(sample_project: Path) -> None:
    first, second = walk(sample_project, LIMITS), walk(sample_project, LIMITS)

    assert first == second
    assert [f.path for f in first.files] == sorted(f.path for f in first.files)
    assert first.total_bytes == sum(f.size_bytes for f in first.files)


def test_too_many_files(sample_project: Path) -> None:
    with pytest.raises(LimitExceededError, match="--max-files"):
        walk(sample_project, LIMITS.model_copy(update={"max_files": 3}))


def test_repository_too_large(sample_project: Path) -> None:
    with pytest.raises(LimitExceededError, match="--max-size"):
        walk(sample_project, LIMITS.model_copy(update={"max_repo_bytes": 1000}))


def _symlink(link: Path, target: Path, *, directory: bool = False) -> None:
    try:
        link.symlink_to(target, target_is_directory=directory)
    except (OSError, NotImplementedError):
        pytest.skip("this system does not allow creating symlinks")


def test_symlink_outside_root_is_not_followed(sample_project: Path, tmp_path: Path) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text("private key", encoding="utf-8")
    _symlink(sample_project / "leak.txt", secret)
    _symlink(sample_project / "home", tmp_path, directory=True)

    inventory = walk(sample_project, LIMITS)

    skipped = {s.path: s.reason for s in inventory.skipped}
    assert skipped["leak.txt"] is SkipReason.SYMLINK_OUTSIDE_ROOT
    assert skipped["home"] is SkipReason.SYMLINK_OUTSIDE_ROOT
    assert "leak.txt" not in {f.path for f in inventory.files}


def test_symlink_inside_root_is_listed_as_skipped(sample_project: Path) -> None:
    _symlink(sample_project / "readme-link.md", sample_project / "README.md")

    skipped = {s.path: s.reason for s in walk(sample_project, LIMITS).skipped}

    assert skipped["readme-link.md"] is SkipReason.SYMLINK


def test_gitignored_paths_are_skipped(sample_project: Path) -> None:
    (sample_project / "build").mkdir()
    (sample_project / "build" / "out.js").write_text("x\n", encoding="utf-8")

    inventory = walk(sample_project, LIMITS, frozenset({"build", "README.md"}))

    skipped = {s.path: s.reason for s in inventory.skipped}
    assert skipped["build"] is SkipReason.GITIGNORED
    assert skipped["README.md"] is SkipReason.GITIGNORED
    assert not any(f.path in {"README.md", "build/out.js"} for f in inventory.files)


def test_a_file_that_cannot_be_opened_is_skipped(
    sample_project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = Path.open

    def fail(self: Path, *args: Any, **kwargs: Any) -> Any:
        if self.name == "README.md":
            raise PermissionError
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", fail)
    inventory = walk(sample_project, LIMITS)

    assert {s.path: s.reason for s in inventory.skipped}["README.md"] is SkipReason.UNREADABLE
    assert "README.md" not in {f.path for f in inventory.files}
    assert inventory.total_bytes == sum(f.size_bytes for f in inventory.files)


def test_no_file_is_opened_when_a_limit_is_exceeded(
    sample_project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (sample_project / ".gitmodules").unlink()
    monkeypatch.setattr(Path, "open", lambda *_a, **_k: pytest.fail("a file was opened"))
    with pytest.raises(LimitExceededError):
        walk(sample_project, LIMITS.model_copy(update={"max_files": 3}))
