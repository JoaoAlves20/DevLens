"""Turning what the user typed into a source to analyze (D-031)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from devlens.errors import DevLensError

_OWNER_REPO = re.compile(
    r"^(?P<owner>[A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/(?P<repo>[A-Za-z0-9._-]{1,100})$"
)
_HOST = re.compile(r"^[A-Za-z0-9.-]+(:\d{1,5})?$")


class InvalidSourceError(DevLensError):
    """The text is not a local path, an HTTPS URL or ``owner/repo``."""


@dataclass(frozen=True)
class LocalSource:
    path: Path


@dataclass(frozen=True)
class RemoteSource:
    url: str


Source = LocalSource | RemoteSource


def parse_source(text: str, *, cwd: Path | None = None) -> Source:
    """Interpret ``text`` as a local directory, an ``https://`` URL or a GitHub ``owner/repo``.

    An existing local directory wins over the ``owner/repo`` shorthand, so a folder called
    ``owner/repo`` is never sent to the network by accident.
    """
    text = text.strip()
    if not text:
        raise InvalidSourceError("Give a local path, an https:// URL or owner/repo.")

    base = cwd or Path.cwd()
    if "://" not in text:
        candidate = (base / text).expanduser()
        if candidate.is_dir():
            return LocalSource(candidate.resolve())
        if candidate.exists():
            raise InvalidSourceError(f"{text} is a file; give the repository folder instead.")
        match = _OWNER_REPO.match(text)
        if match:
            repo = match["repo"].removesuffix(".git")
            return RemoteSource(f"https://github.com/{match['owner']}/{repo}")
        if text.startswith("git@") or re.match(r"^[\w.-]+@[\w.-]+:", text):
            raise InvalidSourceError(
                "SSH addresses are not supported; use the https:// URL of the repository."
            )
        raise InvalidSourceError(
            f"{text} is not an existing folder, an https:// URL or owner/repo."
        )

    return RemoteSource(_validate_url(text))


def _validate_url(text: str) -> str:
    parts = urlsplit(text)
    if parts.scheme.lower() != "https":
        raise InvalidSourceError(
            f"Only https:// URLs are accepted (got {parts.scheme}://). "
            "Other transports are blocked for safety (ADR 0006)."
        )
    if parts.username or parts.password:
        raise InvalidSourceError(
            "Remove the user name or token from the URL: DevLens only reads public repositories."
        )
    if not parts.hostname or not _HOST.match(parts.netloc):
        raise InvalidSourceError(f"{text} does not have a valid host name.")
    if parts.query or parts.fragment:
        raise InvalidSourceError("Remove the ?query or #fragment from the URL.")
    path = parts.path.rstrip("/")
    if not path or path == "/":
        raise InvalidSourceError(f"{text} does not point to a repository.")
    return f"https://{parts.netloc.lower()}{path}"
