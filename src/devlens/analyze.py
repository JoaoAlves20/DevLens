"""The analysis pipeline: source -> files on disk -> :class:`~devlens.report.Report`.

This module is the engine's entry point. The CLI, the API and the GitHub Action are adapters
that call :func:`analyze` and render its result (ADR 0002).
"""

from __future__ import annotations

import shutil
import stat
import sys
import tempfile
import threading
from collections.abc import Callable, Collection, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from devlens import __version__, config
from devlens import cancel as cancelling
from devlens.architecture import analyze_architecture
from devlens.cache import ReportCache, cache_key
from devlens.code import analyze_code
from devlens.config import ConfigError, ConfigFile, LimitRequest
from devlens.dependencies import DependencyChecks
from devlens.duplication import analyze_duplication
from devlens.health import measure_health
from devlens.history import analyze_history
from devlens.ingest import git
from devlens.ingest.source import LocalSource, RemoteSource, parse_source
from devlens.ingest.walker import walk
from devlens.rails import RAILS_LAYERS, analyze_rails, is_rails, support_changed
from devlens.report import (
    Configuration,
    Dependency,
    Finding,
    HistoryStatus,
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

#: D-090: days of history before the analyzed commit.
DEFAULT_HISTORY = 365
#: Seconds to download and read the history, never more than the time allowed for cloning.
HISTORY_TIMEOUT = 60

#: A number of days, everything, or nothing.
HistoryPeriod = int | Literal["all"] | None
Progress = Callable[[str], None]


def analyze(
    text: str,
    limits: Limits | None = None,
    *,
    explicit: Collection[str] | None = None,
    config_file: Path | None = None,
    offline: bool = False,
    history: HistoryPeriod = DEFAULT_HISTORY,
    cache: ReportCache | None = None,
    progress: Progress | None = None,
    cancel: threading.Event | None = None,
    cwd: Path | None = None,
    commit: str | None = None,
) -> Report:
    """Analyze a local folder, an ``https://`` URL or a GitHub ``owner/repo``.

    ``limits`` are the caller's; ``explicit`` names the ones it chose on purpose (command-line
    options), which no file overrides; by default, all of them when ``limits`` is given.
    ``config_file`` replaces the repository's own ``devlens.toml`` (D-071, D-077).
    ``offline`` skips the online checks of the dependencies (D-084); a remote repository is
    still cloned.
    ``history`` is how much of the Git history to read (D-090); ``None`` skips it.
    ``cache`` keeps the reports of remote repositories, to reuse them for the same commit
    (D-104).
    ``commit``, a full SHA, analyzes that commit of a remote repository instead of the latest
    one of its default branch (the static demo, D-138).
    ``cancel``, once set by another thread, soon stops the analysis with
    :class:`~devlens.errors.AnalysisCancelledError` (D-110).
    """

    def say(message: str) -> None:
        cancelling.check(cancel)
        if progress:
            progress(message)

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
        option=option,
        option_path=str(config_file) if config_file else None,
        offline=offline,
        history=history,
        cancel=cancel,
    )
    source = parse_source(text, cwd=cwd)

    if isinstance(source, LocalSource):
        if commit is not None:
            raise ValueError("A commit can only be chosen for a remote repository.")
        say(f"Reading {source.path}")
        return _analyze_dir(
            source.path, Source(kind="local", location=str(source.path)), request, settings, say
        )

    assert isinstance(source, RemoteSource)

    def key(commit: str) -> str:
        return cache_key(
            source.url,
            commit,
            (request.values, sorted(request.explicit), option, settings.option_path, history),
        )

    if cache and commit is None:
        say(f"Looking for the latest commit of {source.url}")
        head = git.remote_head(source.url, cancel=cancel)
        saved = cache.load(key(head[0])) if head else None
        if head and saved and (again := _check_again(saved, head[1], settings, say)):
            cache.reused = saved.generated_at
            return again

    with _temporary_dir() as workdir:
        checkout = workdir / "repo"
        say(f"Cloning {source.url}")
        git.clone(
            source.url,
            checkout,
            timeout=request.values.timeout_seconds,
            cancel=cancel,
            commit=commit,
        )
        report = _analyze_dir(
            checkout,
            Source(kind="remote", location=source.url),
            request,
            replace(settings, cloned=True),
            say,
        )
    # The history may fail for a reason that is gone next time.
    whole = report.history is None or report.history.status is HistoryStatus.COMPLETE
    if cache and report.source.commit and whole:
        cache.store(key(report.source.commit), report)
    return report


#: The findings before the ones of the dependencies, in the order :func:`_analyze_files` uses.
_BEFORE_DEPENDENCIES = ("config.", "structure.", "stack.", "deps.unread-lockfile")
_ONLINE = ("deps.vulnerable", "deps.outdated")


def _check_again(
    saved: Report, branch: str | None, settings: _Settings, say: Progress
) -> Report | None:
    """The report of the same commit with today's answers about its dependencies (D-105);
    ``None`` when the date changes something else in it."""
    now = datetime.now(UTC).replace(microsecond=0)
    if saved.dependencies is None or (
        is_rails(saved.stack) and support_changed(saved.generated_at.date(), now.date())
    ):
        return None
    checks = DependencyChecks.again(saved.dependencies, offline=settings.offline)
    try:
        dependencies, found = checks.result(say, settings.cancel)
    except BaseException:
        checks.cancel()
        raise
    kept = [f for f in saved.findings if f.rule_id not in _ONLINE]
    before = sum(f.rule_id.startswith(_BEFORE_DEPENDENCIES) for f in kept)
    report = saved.model_copy(
        update={
            "generated_at": now,
            "source": saved.source.model_copy(update={"branch": branch or saved.source.branch}),
            "dependencies": dependencies,
            "findings": [*kept[:before], *found, *kept[before:]],
        }
    )
    return report.model_copy(update={"health": measure_health(report)})


@dataclass(frozen=True)
class _Settings:
    """The ``--config`` file, read before anything else, its path as given, whether the online
    checks are off, how much history to read, whether it has to be downloaded, and the event
    that stops the analysis."""

    option: ConfigFile | None
    option_path: str | None
    offline: bool = False
    history: HistoryPeriod = None
    cloned: bool = False
    cancel: threading.Event | None = None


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
    with ThreadPoolExecutor(1) as background:
        return _analyze_files(root, source, request, settings, say, background)


def _analyze_files(
    root: Path,
    source: Source,
    request: LimitRequest,
    settings: _Settings,
    say: Progress,
    background: ThreadPoolExecutor,
) -> Report:
    generated_at = datetime.now(UTC).replace(microsecond=0)
    file, limits, configuration, config_findings = _configure(root, request, settings)
    # The root of a repository, or a folder inside one (D-059): its rules and commit apply.
    is_repo = (root / ".git").exists() or git.tracks_files(root)
    commit, branch = git.head_info(root) if is_repo else (None, None)
    say("Listing files")
    ignored = git.ignored_paths(root) if is_repo else frozenset()
    # The history is another wait for the network: it runs while the files are analyzed.
    log = (
        background.submit(
            git.read_history,
            root,
            None if settings.history == "all" else settings.history,
            timeout=min(HISTORY_TIMEOUT, limits.timeout_seconds),
            fetch=settings.cloned,
            cancel=settings.cancel,
        )
        if commit and settings.history is not None
        else None
    )
    inventory = walk(root, limits, ignored)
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
        files, graph, tokens = analyze_code(
            root, files, stack.dependencies, lambda: cancelling.check(settings.cancel)
        )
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
        dependencies, dependency_findings = checks.result(say, settings.cancel)
    history, history_findings = None, list[Finding]()
    if log:
        if not log.done():
            say("Reading the Git history")
        history, history_findings = analyze_history(log.result(), files, file.thresholds.hotspot)
    cancelling.check(settings.cancel)
    report = Report(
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
        history=history,
        findings=[
            *config_findings,
            *findings,
            *stack_findings,
            *lock_findings,
            *dependency_findings,
            *architecture_findings,
            *rails_findings,
            *duplication_findings,
            *history_findings,
        ],
    )
    return report.model_copy(update={"health": measure_health(report)})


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
