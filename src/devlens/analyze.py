"""The analysis pipeline: source -> files on disk -> :class:`~devlens.report.Report`.

This module is the engine's entry point. The CLI, the API and the GitHub Action are adapters
that call :func:`analyze` and render its result (ADR 0002).
"""

from __future__ import annotations

import shutil
import stat
import sys
import tempfile
from collections.abc import Callable, Collection, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from devlens import __version__, config
from devlens.architecture import analyze_architecture
from devlens.code import analyze_code
from devlens.config import ConfigError, ConfigFile, LimitRequest
from devlens.dependencies import DependencyChecks
from devlens.duplication import analyze_duplication
from devlens.ingest import git
from devlens.ingest.source import LocalSource, RemoteSource, parse_source
from devlens.ingest.walker import walk
from devlens.rails import RAILS_LAYERS, analyze_rails, is_rails
from devlens.report import (
    Configuration,
    Dependency,
    Finding,
    Limits,
    Location,
    Report,
    Severity,
    Source,
    ToolInfo,
    Totals,
)
from devlens.stack import analyze_stack
from devlens.stack.lockfiles import Lockfile, read_lockfiles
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
    limits: Limits | None = None,
    *,
    explicit: Collection[str] | None = None,
    config_file: Path | None = None,
    offline: bool = False,
    progress: Progress | None = None,
    cwd: Path | None = None,
) -> Report:
    """Analyze a local folder, an ``https://`` URL or a GitHub ``owner/repo``.

    ``limits`` are the caller's; ``explicit`` names the ones it chose on purpose (command-line
    options), which no file overrides; by default, all of them when ``limits`` is given.
    ``config_file`` replaces the repository's own ``devlens.toml`` (D-071, D-077).
    ``offline`` skips the online checks of the dependencies (D-084); a remote repository is
    still cloned.
    """
    say = progress or (lambda _message: None)
    chosen = frozenset(explicit) if explicit is not None else frozenset()
    if limits is not None and explicit is None:
        chosen = frozenset(Limits.model_fields)
    request = LimitRequest(values=limits or DEFAULT_LIMITS, explicit=chosen)
    option: ConfigFile | None = None
    if config_file is not None:
        option = config.load(config_file)
        request = LimitRequest(
            values=request.with_file(option.limits, trusted=True), explicit=request.explicit
        )
    settings = _Settings(
        option=option, option_path=str(config_file) if config_file else None, offline=offline
    )
    source = parse_source(text, cwd=cwd)

    if isinstance(source, LocalSource):
        say(f"Reading {source.path}")
        return _analyze_dir(
            source.path, Source(kind="local", location=str(source.path)), request, settings, say
        )

    assert isinstance(source, RemoteSource)
    with _temporary_dir() as workdir:
        checkout = workdir / "repo"
        say(f"Cloning {source.url}")
        git.clone(source.url, checkout, timeout=request.values.timeout_seconds)
        return _analyze_dir(
            checkout, Source(kind="remote", location=source.url), request, settings, say
        )


@dataclass(frozen=True)
class _Settings:
    """The ``--config`` file, read before anything else, its path as given, and whether the
    online checks are off."""

    option: ConfigFile | None
    option_path: str | None
    offline: bool = False


def _configure(
    root: Path, request: LimitRequest, settings: _Settings
) -> tuple[ConfigFile, Limits, Configuration, list[Finding]]:
    """The file in effect: ``--config``, else the repository's ``devlens.toml`` (D-071)."""
    if settings.option is not None:
        configuration = Configuration(origin="option", path=settings.option_path)
        return settings.option, request.values, configuration, []
    found = config.repository_file(root)
    if found is None:
        return ConfigFile(), request.values, Configuration(origin="default"), []
    try:
        loaded = config.load(found, label=config.FILE_NAME)
    except ConfigError as error:
        finding = Finding(
            rule_id="config.invalid",
            severity=Severity.LOW,
            message=f"{error}; the defaults were used",
            location=Location(path=config.FILE_NAME),
        )
        return ConfigFile(), request.values, Configuration(origin="default"), [finding]
    limits = request.with_file(loaded.limits, trusted=False)
    return loaded, limits, Configuration(origin="repository", path=config.FILE_NAME), []


def _analyze_dir(
    root: Path, source: Source, request: LimitRequest, settings: _Settings, say: Progress
) -> Report:
    generated_at = datetime.now(UTC).replace(microsecond=0)
    file, limits, configuration, config_findings = _configure(root, request, settings)
    # The root of a repository, or a folder inside one (D-059): its rules and commit apply.
    is_repo = (root / ".git").exists() or git.tracks_files(root)
    commit, branch = git.head_info(root) if is_repo else (None, None)
    say("Listing files")
    inventory = walk(root, limits, git.ignored_paths(root) if is_repo else frozenset())
    say("Counting lines")
    files, structure, findings = analyze_structure(
        root, inventory.files, file.thresholds.large_file
    )
    say("Detecting technologies")
    locks, lock_findings = read_lockfiles(root, files)
    stack, stack_findings = analyze_stack(root, files, locks)
    # The online checks run while the code is analyzed, so the network costs little extra time.
    with _dependency_checks(stack.dependencies, locks, offline=settings.offline) as checks:
        say("Parsing code")
        files, graph, tokens = analyze_code(root, files, stack.dependencies)
        # D-070: without layers in the file, the minimal Rails rule in a Rails application.
        layers, layers_from = list(file.layers), "config" if file.layers else None
        if not layers and is_rails(stack):
            layers, layers_from = list(RAILS_LAYERS), "rails"
        configuration = configuration.model_copy(
            update={"thresholds": file.thresholds, "layers": layers, "layers_from": layers_from}
        )
        say("Measuring architecture")
        architecture, architecture_findings = analyze_architecture(
            files, graph, file.thresholds, layers
        )
        say("Looking for duplicated code")
        duplication, duplication_findings = analyze_duplication(tokens, file.thresholds.duplication)
        rails_findings = analyze_rails(root, files, stack, file.thresholds, generated_at.date())
        dependencies, dependency_findings = checks.result(say)
    return Report(
        tool=ToolInfo(version=__version__),
        generated_at=generated_at,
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
        configuration=configuration,
        duplication=duplication,
        dependencies=dependencies,
        findings=[
            *config_findings,
            *findings,
            *stack_findings,
            *lock_findings,
            *dependency_findings,
            *architecture_findings,
            *rails_findings,
            *duplication_findings,
        ],
    )


@contextmanager
def _dependency_checks(
    dependencies: Sequence[Dependency], locks: Sequence[Lockfile], *, offline: bool
) -> Iterator[DependencyChecks]:
    """Checks that stop asking when the rest of the analysis fails or is interrupted."""
    checks = DependencyChecks(dependencies, locks, offline=offline)
    try:
        yield checks
    except BaseException:
        checks.cancel()
        raise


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
