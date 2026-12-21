"""The latest version and the license of a package, from PyPI, npm and RubyGems (D-088)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

from devlens.dependencies.client import Client, NetworkError
from devlens.report import Check, CheckStatus, Ecosystem

WORKERS = 8
#: Some packages paste the whole license text where its name should be.
MAX_LICENSE = 100
_URLS = {
    Ecosystem.PYPI: "https://pypi.org/pypi/{}/json",
    Ecosystem.NPM: "https://registry.npmjs.org/{}/latest",
    Ecosystem.RUBYGEMS: "https://rubygems.org/api/v1/gems/{}.json",
}


@dataclass(frozen=True)
class Release:
    version: str | None
    license: str | None


def latest_releases(
    client: Client, names: Sequence[tuple[Ecosystem, str]]
) -> tuple[dict[tuple[Ecosystem, str], Release], Check]:
    """The latest release of every package; one the registry does not know has no entry."""
    problems: list[str] = []

    def fetch(item: tuple[Ecosystem, str]) -> Release | None:
        ecosystem, name = item
        try:
            data = client.get(_URLS[ecosystem].format(quote(name, safe="@")))
        except NetworkError as error:
            problems.append(str(error))
            return None
        return _release(ecosystem, data) if isinstance(data, Mapping) else None

    with ThreadPoolExecutor(WORKERS) as pool:
        found = dict(zip(names, pool.map(fetch, names), strict=True))
    releases = {item: release for item, release in found.items() if release}
    if not problems:
        return releases, Check(status=CheckStatus.COMPLETE)
    status = CheckStatus.FAILED if len(problems) == len(names) else CheckStatus.PARTIAL
    return releases, Check(status=status, problem=sorted(problems)[0])


def _release(ecosystem: Ecosystem, data: Mapping[str, Any]) -> Release:
    if ecosystem is Ecosystem.PYPI:
        info = data.get("info")
        info = info if isinstance(info, Mapping) else {}
        return Release(_text(info.get("version")), _pypi_license(info))
    if ecosystem is Ecosystem.NPM:
        return Release(_text(data.get("version")), _npm_license(data))
    licenses = data.get("licenses")
    names = [n for n in licenses if _name(n)] if isinstance(licenses, list) else []
    return Release(_text(data.get("version")), ", ".join(names) or None)


def _pypi_license(info: Mapping[str, Any]) -> str | None:
    if expression := _name(info.get("license_expression")) or _name(info.get("license")):
        return expression
    classifiers = info.get("classifiers")
    names = [
        c.rpartition(" :: ")[2]
        for c in (classifiers if isinstance(classifiers, list) else [])
        if isinstance(c, str) and c.startswith("License :: ") and c.count(" :: ") > 1
    ]
    return ", ".join(names) or None


def _npm_license(data: Mapping[str, Any]) -> str | None:
    """``"MIT"``, or the old ``{"type": "MIT"}`` and ``licenses: [...]``."""
    old = data.get("licenses")
    values = [data.get("license"), *(old if isinstance(old, list) else [])]
    names = [_name(v.get("type") if isinstance(v, Mapping) else v) for v in values]
    return ", ".join(n for n in names if n) or None


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _name(value: object) -> str | None:
    """A license name: one short line."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    return text if text and len(text) <= MAX_LICENSE and "\n" not in text else None


__all__ = ["Release", "latest_releases"]
