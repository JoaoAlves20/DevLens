"""Running the system ``git`` safely (D-030, ADR 0006).

The analyzed repository is untrusted. Every call here:

- ignores the user's global and system Git configuration, so no credential helper, alias,
  ``url.insteadOf`` rewrite or other personal setting is used;
- never prompts for credentials;
- points ``core.hooksPath`` to an empty directory, so no hook can run;
- allows only the ``https`` transport, which also blocks ``file://``, ``ssh`` and ``ext::``
  submodule tricks;
- disables Git LFS downloads and submodule recursion.
"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from devlens import cancel as cancelling
from devlens.errors import DevLensError
from devlens.report import HistoryStatus


class GitNotFoundError(DevLensError):
    """The ``git`` executable is not installed or not on PATH."""


class CloneError(DevLensError):
    """``git clone`` failed (repository not found, private, network error...)."""


class CloneTimeoutError(DevLensError):
    """``git clone`` took longer than the configured timeout."""


#: Configuration passed with ``-c`` on every call; ``{hooks}`` is an empty directory.
SAFE_CONFIG: tuple[str, ...] = (
    "core.hooksPath={hooks}",
    "core.fsmonitor=false",
    "core.longpaths=true",
    "credential.helper=",
    "protocol.allow=never",
    "protocol.https.allow=always",
    "submodule.recurse=false",
    # A local repository's own configuration could ask for a program to check signatures.
    "log.showSignature=false",
    "filter.lfs.smudge=",
    "filter.lfs.process=",
    "filter.lfs.required=false",
)


def git_executable() -> str:
    found = shutil.which("git")
    if not found:
        raise GitNotFoundError(
            "Git is not installed (or not on PATH). Install it from https://git-scm.com "
            "to analyze remote repositories."
        )
    return found


def safe_env() -> dict[str, str]:
    """The current environment without any ``GIT_*`` variable, plus the safety switches."""
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(
        {
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_LFS_SKIP_SMUDGE": "1",
            "GCM_INTERACTIVE": "never",
        }
    )
    return env


def safe_args(hooks_dir: Path, *extra_config: str) -> list[str]:
    args = [git_executable()]
    for item in (*SAFE_CONFIG, *extra_config):
        args += ["-c", item.format(hooks=hooks_dir.as_posix())]
    return args


def _run(
    args: Sequence[str],
    *,
    timeout: float,
    cwd: Path | None = None,
    cancel: threading.Event | None = None,
) -> subprocess.CompletedProcess[str]:
    if cancel:
        return _run_cancellable(args, timeout=timeout, cwd=cwd, cancel=cancel)
    return subprocess.run(
        args,
        cwd=cwd,
        env=safe_env(),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )


def _run_cancellable(
    args: Sequence[str], *, timeout: float, cwd: Path | None, cancel: threading.Event
) -> subprocess.CompletedProcess[str]:
    """Like :func:`_run`, but stops Git when ``cancel`` is set."""
    end = time.monotonic() + timeout
    process = subprocess.Popen(
        args,
        cwd=cwd,
        env=safe_env(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        # Its own group, to stop the programs Git starts too.
        start_new_session=True,
    )
    try:
        while True:
            cancelling.check(cancel)
            try:
                output, errors = process.communicate(timeout=cancelling.INTERVAL)
                return subprocess.CompletedProcess(args, process.returncode, output, errors)
            except subprocess.TimeoutExpired:
                if time.monotonic() >= end:
                    raise subprocess.TimeoutExpired(args, timeout) from None
    except BaseException:
        _stop_tree(process)
        raise


def _stop_tree(process: subprocess.Popen[str]) -> None:
    """Stop Git and its children: the one that downloads would go on, writing in a folder that
    is about to be deleted."""
    if sys.platform == "win32":
        taskkill = Path(os.environ.get("SYSTEMROOT", r"C:\Windows"), "System32", "taskkill.exe")
        subprocess.run(
            [str(taskkill), "/T", "/F", "/PID", str(process.pid)], capture_output=True, check=False
        )
    else:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
    process.kill()
    process.communicate()


def clone(
    url: str,
    dest: Path,
    *,
    timeout: float,
    cancel: threading.Event | None = None,
    commit: str | None = None,
    _extra_config: Sequence[str] = (),
) -> None:
    """Shallow-clone ``url`` into the new directory ``dest``.

    ``commit``, a full SHA, is checked out instead of the default branch: the static demo
    analyzes fixed commits (D-138). ``_extra_config`` exists only for the test-suite (to clone a
    local fixture over ``file://``).
    """
    with tempfile.TemporaryDirectory(prefix="devlens-hooks-") as hooks:
        args = [
            *safe_args(Path(hooks), *_extra_config),
            "clone",
            "--depth=1",
            "--single-branch",
            "--no-tags",
            "--no-recurse-submodules",
            "--quiet",
            "--",
            url,
            str(dest),
        ]
        limit = _Deadline(timeout, cancel)
        try:
            result = _run(args, timeout=limit.left(), cancel=cancel)
            if result.returncode == 0 and commit is not None:
                if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", commit):
                    raise CloneError(f"{commit!r} is not the full SHA of a commit.")
                safe = [*args[: args.index("clone")], "-c", f"safe.directory={dest.as_posix()}"]
                for step in (
                    ["fetch", "--quiet", "--depth=1", "--no-tags", "origin", commit],
                    ["checkout", "--quiet", "--detach", commit],
                ):
                    result = _run([*safe, *step], cwd=dest, timeout=limit.left(), cancel=cancel)
                    if result.returncode != 0:
                        break
        except subprocess.TimeoutExpired:
            raise CloneTimeoutError(
                f"Cloning took longer than {timeout:g} s and was stopped. "
                "Raise the limit with --timeout if the repository is just large."
            ) from None
    if result.returncode != 0:
        raise CloneError(_clone_message(url, result.stderr))


def remote_head(
    url: str, *, timeout: float = 30, cancel: threading.Event | None = None
) -> tuple[str, str | None] | None:
    """The commit and branch that :func:`clone` would download, without downloading them;
    ``None`` when the server does not say (cloning then explains why)."""
    with tempfile.TemporaryDirectory(prefix="devlens-hooks-") as hooks:
        args = [*safe_args(Path(hooks)), "ls-remote", "--quiet", "--symref", "--", url, "HEAD"]
        try:
            # From an empty folder: the configuration of a repository around the current one
            # could send the request elsewhere.
            result = _run(args, timeout=timeout, cwd=Path(hooks), cancel=cancel)
        except subprocess.TimeoutExpired:
            return None
    if result.returncode != 0:
        return None
    commit = re.search(r"^([0-9a-f]{40,64})\tHEAD$", result.stdout, re.MULTILINE)
    branch = re.search(r"^ref: refs/heads/(.+)\tHEAD$", result.stdout, re.MULTILINE)
    return (commit[1], branch[1] if branch else None) if commit else None


def _clone_message(url: str, stderr: str) -> str:
    lines = [ln.strip() for ln in stderr.splitlines() if ln.strip()]
    detail = lines[-1] if lines else "unknown error"
    lowered = stderr.lower()
    if (
        "could not read username" in lowered
        or "authentication" in lowered
        or "not found" in lowered
    ):
        return (
            f"Could not clone {url}: the repository does not exist or is private. "
            "DevLens only analyzes public repositories and local folders."
        )
    return f"Could not clone {url}: {detail}"


def tracks_files(folder: Path, *, timeout: float = 60) -> bool:
    """Whether ``folder`` is inside a Git work tree that tracks files in it (D-059).

    A folder of a repository's subtree counts; a folder that only sits below a repository
    without being part of it (a home directory under version control that ignores ``*``) does
    not, so its rules are never applied to an unrelated project.
    """
    with tempfile.TemporaryDirectory(prefix="devlens-hooks-") as hooks:
        try:
            args = safe_args(Path(hooks), f"safe.directory={folder.as_posix()}")
        except GitNotFoundError:
            return False
        try:
            result = _run([*args, "ls-files", "-z", "--", "."], cwd=folder, timeout=timeout)
        except subprocess.TimeoutExpired:
            return False
    return result.returncode == 0 and bool(result.stdout.strip("\0"))


def head_info(repo: Path, *, timeout: float = 30) -> tuple[str | None, str | None]:
    """Commit SHA and branch of ``repo``, or ``None`` when they cannot be read safely."""
    with tempfile.TemporaryDirectory(prefix="devlens-hooks-") as hooks:
        try:
            args = safe_args(Path(hooks), f"safe.directory={repo.as_posix()}")
        except GitNotFoundError:
            return None, None
        try:
            result = _run(
                [*args, "rev-parse", "HEAD", "--abbrev-ref", "HEAD"], cwd=repo, timeout=timeout
            )
        except subprocess.TimeoutExpired:
            return None, None
    lines = result.stdout.split()
    if result.returncode != 0 or len(lines) != 2:
        return None, None
    commit, branch = lines
    return commit, (None if branch == "HEAD" else branch)


def ignored_paths(repo: Path, *, timeout: float = 60) -> frozenset[str]:
    """Files and folders that ``repo``'s ``.gitignore`` rules exclude (D-050).

    Folders come once, without their content. Tracked files are never in the result, even when
    a rule matches them. Only the repository's own rules apply (``.gitignore`` files and
    ``.git/info/exclude``): the user's global configuration is ignored, as in every call here.
    An empty set when Git is missing or fails.
    """
    with tempfile.TemporaryDirectory(prefix="devlens-hooks-") as hooks:
        try:
            args = safe_args(Path(hooks), f"safe.directory={repo.as_posix()}")
        except GitNotFoundError:
            return frozenset()
        command = [*args, "ls-files", "--others", "--ignored", "--exclude-standard", "--directory"]
        try:
            result = _run([*command, "-z"], cwd=repo, timeout=timeout)
        except subprocess.TimeoutExpired:
            return frozenset()
    if result.returncode != 0:
        return frozenset()
    return frozenset(item.rstrip("/") for item in result.stdout.split("\0") if item.strip("/"))


# --------------------------------------------------------------------------------- history

DAY = 86_400
_HEADER = re.compile(r"^\n?\x01[0-9a-f]{40,64}\x02(\d+)\x02([^\x02]*)\x02(.*)$", re.DOTALL)
#: Commits added to every branch in each attempt to complete the period.
_DEEPEN = (1, 20, 200, 2000)
_FORMAT = "%x01%H%x02%ct%x02%aE%x02%aN"


@dataclass(frozen=True)
class Commit:
    """A commit that is not a merge. Paths are relative to the analyzed folder."""

    timestamp: int
    author: str
    email: str
    changed: tuple[str, ...]
    #: (old path, new path) of the files that only moved.
    renamed: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class HistoryLog:
    """What could be read of the history: ``commits`` from newest to oldest."""

    status: HistoryStatus
    problem: str | None = None
    #: Unix times of the start of the period (``None``: the whole history) and of the analyzed
    #: commit.
    since: int | None = None
    until: int | None = None
    commits: list[Commit] = field(default_factory=list)


def read_history(
    repo: Path,
    days: int | None,
    *,
    timeout: float,
    fetch: bool = False,
    cancel: threading.Event | None = None,
    _extra_config: Sequence[str] = (),
) -> HistoryLog:
    """The commits of the ``days`` before the analyzed commit, or all of them with ``None``.

    The period ends at the analyzed commit, not today, so the same commit always gives the same
    result. ``fetch`` first completes a shallow clone made by :func:`clone`, without the old
    contents of the files (``--filter=blob:none``). ``timeout`` is for all of it. A failure is
    described in the result: the rest of the analysis does not need the history.
    """
    since = until = None
    limit = _Deadline(timeout, cancel)
    with tempfile.TemporaryDirectory(prefix="devlens-hooks-") as hooks:
        try:
            args = safe_args(Path(hooks), f"safe.directory={repo.as_posix()}", *_extra_config)
            head = _text([*args, "log", "-1", "--format=%ct", "HEAD"], repo, limit)
            until = int(head)
            since = None if days is None else until - days * DAY
            if fetch:
                _fetch_history(args, repo, since, limit)
            output = _text(_log_command(args, since), repo, limit)
            cut = _is_cut(args, repo, since, limit)
        except subprocess.TimeoutExpired:
            problem = f"reading the history took longer than {timeout:g} s"
            return HistoryLog(HistoryStatus.FAILED, problem, since, until)
        except (GitNotFoundError, _GitFailedError, ValueError) as error:
            problem = str(error) or "Git failed"
            return HistoryLog(HistoryStatus.FAILED, problem, since, until)
    boundary, complete = cut
    commits = [c for sha, c in _commits(output) if sha not in boundary]
    if since is not None:
        commits = [c for c in commits if c.timestamp >= since]
    if complete:
        return HistoryLog(HistoryStatus.COMPLETE, None, since, until, commits)
    problem = "the repository is a shallow clone: older commits are missing"
    return HistoryLog(HistoryStatus.PARTIAL, problem, since, until, commits)


class _Deadline:
    """The time allowed for several commands together."""

    def __init__(self, seconds: float, cancel: threading.Event | None = None) -> None:
        self.cancel = cancel
        self._end = time.monotonic() + seconds

    def left(self) -> float:
        return max(0.1, self._end - time.monotonic())


class _GitFailedError(Exception):
    """A Git command failed; the message is its last line."""


def _text(command: Sequence[str], repo: Path, limit: _Deadline) -> str:
    result = _run(command, cwd=repo, timeout=limit.left(), cancel=limit.cancel)
    if result.returncode != 0:
        lines = [ln.strip() for ln in result.stderr.splitlines() if ln.strip()]
        raise _GitFailedError(lines[-1] if lines else "Git failed")
    return result.stdout


def _fetch_history(args: Sequence[str], repo: Path, since: int | None, limit: _Deadline) -> None:
    if not _shallow_commits(args, repo, limit):
        return  # a repository with a single commit: nothing is missing
    fetch = [*args, "fetch", "--quiet", "--no-tags", "--no-recurse-submodules"]
    fetch.append("--filter=blob:none")
    if since is None:
        _text([*fetch, "--unshallow", "origin"], repo, limit)
        return
    _text([*fetch, f"--shallow-since={since}", "origin"], repo, limit)
    # One commit more at least: without its parent, the oldest one seems to create every file.
    # Git also cuts some branches before the date, so it goes on until the period is complete.
    for commits in _DEEPEN:
        if _is_cut(args, repo, since, limit)[1] and commits > 1:
            return
        _text([*fetch, f"--deepen={commits}", "origin"], repo, limit)


def _log_command(args: Sequence[str], since: int | None) -> list[str]:
    return [
        *args,
        "log",
        "-z",
        "--no-merges",
        "--name-status",
        # Only files moved without changes: comparing contents would need the old ones.
        "--find-renames=100%",
        "--no-ext-diff",
        "--no-textconv",
        "--relative",
        f"--format={_FORMAT}",
        *([] if since is None else [f"--since={since}"]),
        "HEAD",
        "--",
        ".",
    ]


def _shallow_commits(args: Sequence[str], repo: Path, limit: _Deadline) -> frozenset[str]:
    """The commits whose parents are missing."""
    name = _text([*args, "rev-parse", "--git-path", "shallow"], repo, limit).strip()
    try:
        return frozenset((repo / name).read_text(encoding="ascii", errors="replace").split())
    except OSError:
        return frozenset()


def _is_cut(
    args: Sequence[str], repo: Path, since: int | None, limit: _Deadline
) -> tuple[frozenset[str], bool]:
    """The commits without parents to compare with, and whether the period is complete."""
    boundary = _shallow_commits(args, repo, limit)
    if not boundary:
        return boundary, True
    if since is None:
        return boundary, False
    command = [*args, "log", "--no-walk", "--format=%ct", *sorted(boundary), "--"]
    times = _text(command, repo, limit).split()
    return boundary, all(int(t) < since for t in times)


def _commits(output: str) -> Iterator[tuple[str, Commit]]:
    """Parse ``git log -z --name-status``: headers and paths are separated by NUL, so a file
    name cannot be taken for anything else."""
    tokens = iter(output.split("\0"))
    header: tuple[str, int, str, str] | None = None
    changed: list[str] = []
    renamed: list[tuple[str, str]] = []

    def finished() -> Iterator[tuple[str, Commit]]:
        if header:
            sha, timestamp, email, author = header
            yield sha, Commit(timestamp, author, email, tuple(changed), tuple(renamed))

    for token in tokens:
        if match := _HEADER.match(token):
            yield from finished()
            header = (
                token.lstrip("\n")[1:].partition("\x02")[0],
                int(match[1]),
                match[2],
                match[3],
            )
            changed, renamed = [], []
            continue
        status = token.strip("\n")
        if not status:
            continue
        path = next(tokens, "")
        if status[0] == "R":
            renamed.append((path, next(tokens, "")))
        elif status[0] == "C":
            changed.append(next(tokens, ""))
        else:
            changed.append(path)
    yield from finished()
