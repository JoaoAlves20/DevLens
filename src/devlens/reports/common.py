"""What the report formats share."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import PurePosixPath, PureWindowsPath
from urllib.parse import quote, urlsplit

from devlens.report import Finding, HealthAreaId, Location, Severity, Source

AREA_LABELS: dict[HealthAreaId, str] = {
    "architecture": "Architecture",
    "code": "Code",
    "dependencies": "Dependencies",
    "duplication": "Duplication",
    "hygiene": "Hygiene",
}

_SEVERITY_ORDER = {severity: i for i, severity in enumerate(Severity)}
#: Where a file of a commit can be linked: the host and what goes before the commit.
_BLOB = {"github.com": "blob", "gitlab.com": "-/blob"}


def by_severity(findings: Iterable[Finding]) -> list[Finding]:
    """Most severe first."""
    return sorted(findings, key=lambda f: (-_SEVERITY_ORDER[f.severity], f.rule_id, f.message))


def display_name(source: Source) -> str:
    """``owner/repo``, or the name of a local folder: reports are shared, and the full path
    says where the author keeps their files."""
    if source.kind == "remote":
        return urlsplit(source.location).path.strip("/").removesuffix(".git")
    windows = "\\" in source.location
    name = (PureWindowsPath if windows else PurePosixPath)(source.location).name
    return name or "repository"


def web_url(source: Source) -> str | None:
    """The address of the repository, when it is one a browser can open."""
    if source.kind == "remote" and source.location.startswith("https://"):
        return source.location.removesuffix("/").removesuffix(".git")
    return None


def file_url(source: Source, location: Location) -> str | None:
    """The file and line on GitHub or GitLab, at the analyzed commit."""
    base = web_url(source)
    blob = _BLOB.get((urlsplit(base).hostname or "") if base else "")
    if base is None or blob is None or source.commit is None:
        return None
    line = f"#L{location.line}" if location.line else ""
    return f"{base}/{blob}/{source.commit}/{quote(location.path)}{line}"


def place(location: Location) -> str:
    return f"{location.path}:{location.line}" if location.line else location.path


def plural(count: int, word: str) -> str:
    return f"{count:,} {word}" if count == 1 else f"{count:,} {word}s"
