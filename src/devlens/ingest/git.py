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

import os
import shutil
import subprocess
import tempfile
from collections.abc import Sequence
from pathlib import Path

from devlens.errors import DevLensError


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
    args: Sequence[str], *, timeout: float, cwd: Path | None = None
) -> subprocess.CompletedProcess[str]:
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


def clone(url: str, dest: Path, *, timeout: float, _extra_config: Sequence[str] = ()) -> None:
    """Shallow-clone ``url`` into the new directory ``dest``.

    ``_extra_config`` exists only for the test-suite (to clone a local fixture over ``file://``).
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
        try:
            result = _run(args, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise CloneTimeoutError(
                f"Cloning took longer than {timeout:g} s and was stopped. "
                "Raise the limit with --timeout if the repository is just large."
            ) from None
    if result.returncode != 0:
        raise CloneError(_clone_message(url, result.stderr))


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
