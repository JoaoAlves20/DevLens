"""The analysis pipeline: source -> files on disk -> :class:`~devlens.report.Report`.

This module is the engine's entry point. The CLI, the API and the GitHub Action are adapters
that call :func:`analyze` and render its result (ADR 0002).
"""

from __future__ import annotations

import shutil
import stat
import sys
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from devlens import __version__
from devlens.architecture import analyze_architecture
from devlens.code import analyze_code
from devlens.ingest import git
from devlens.ingest.source import LocalSource, RemoteSource, parse_source
from devlens.ingest.walker import walk
from devlens.report import Limits, Report, Source, ToolInfo, Totals
from devlens.stack import analyze_stack
from devlens.structure import analyze_structure

MB = 1024**2

#: ADR 0006 defaults; every value can be changed from the CLI (D-034).
DEFAULT_LIMITS = Limits(
    max_repo_bytes=500 * MB,
    max_files=50_000,
    timeout_seconds=300,
    max_file_bytes=1 * MB,
)

Progress = Callable[[str], None]


def analyze(
    text: str,
    limits: Limits = DEFAULT_LIMITS,
    *,
    progress: Progress | None = None,
    cwd: Path | None = None,
) -> Report:
    """Analyze a local folder, an ``https://`` URL or a GitHub ``owner/repo``."""
    say = progress or (lambda _message: None)
    source = parse_source(text, cwd=cwd)

    if isinstance(source, LocalSource):
        say(f"Reading {source.path}")
        return _analyze_dir(
            source.path, Source(kind="local", location=str(source.path)), limits, say
        )

    assert isinstance(source, RemoteSource)
    with _temporary_dir() as workdir:
        checkout = workdir / "repo"
        say(f"Cloning {source.url}")
        git.clone(source.url, checkout, timeout=limits.timeout_seconds)
        return _analyze_dir(checkout, Source(kind="remote", location=source.url), limits, say)


def _analyze_dir(root: Path, source: Source, limits: Limits, say: Progress) -> Report:
    # The root of a repository, or a folder inside one (D-059): its rules and commit apply.
    is_repo = (root / ".git").exists() or git.tracks_files(root)
    commit, branch = git.head_info(root) if is_repo else (None, None)
    say("Listing files")
    inventory = walk(root, limits, git.ignored_paths(root) if is_repo else frozenset())
    say("Counting lines")
    files, structure, findings = analyze_structure(root, inventory.files)
    say("Detecting technologies")
    stack, stack_findings = analyze_stack(root, files)
    say("Parsing code")
    files, graph = analyze_code(root, files, stack.dependencies)
    say("Measuring architecture")
    architecture, architecture_findings = analyze_architecture(files, graph)
    return Report(
        tool=ToolInfo(version=__version__),
        generated_at=datetime.now(UTC).replace(microsecond=0),
        source=source.model_copy(update={"commit": commit, "branch": branch}),
        limits=limits,
        totals=Totals(
            files=len(inventory.files),
            bytes=inventory.total_bytes,
            skipped=len(inventory.skipped),
        ),
        files=files,
        skipped=inventory.skipped,
        structure=structure,
        stack=stack,
        graph=graph,
        architecture=architecture,
        findings=findings + stack_findings + architecture_findings,
    )


@contextmanager
def _temporary_dir() -> Iterator[Path]:
    path = Path(tempfile.mkdtemp(prefix="devlens-"))
    try:
        yield path
    finally:
        _remove_tree(path)


def _remove_tree(path: Path) -> None:
    """Delete a clone, including Git's read-only object files on Windows."""

    def make_writable_and_retry(func: Callable[[str], object], target: str, _exc: object) -> None:
        Path(target).chmod(stat.S_IWRITE)
        func(target)

    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=make_writable_and_retry)
    else:  # pragma: no cover - exercised on the Python 3.11 CI job
        shutil.rmtree(path, onerror=make_writable_and_retry)
