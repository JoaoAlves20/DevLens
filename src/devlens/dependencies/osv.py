"""Known vulnerabilities, from the OSV.dev API (ADR 0002)."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from urllib.parse import quote

from devlens.dependencies.client import Client, NetworkError
from devlens.dependencies.versions import sort_key
from devlens.report import Check, CheckStatus, Ecosystem, Severity, Vulnerability

API = "https://api.osv.dev/v1"
#: The most queries the API accepts in one request.
BATCH = 1000
#: Pages read of one batch: a guard, a page holds hundreds of vulnerabilities.
MAX_PAGES = 20
WORKERS = 8

Key = tuple[Ecosystem, str, str]

_ORDER = list(Severity)
_LABELS = {
    "LOW": Severity.LOW,
    "MODERATE": Severity.MEDIUM,
    "MEDIUM": Severity.MEDIUM,
    "HIGH": Severity.HIGH,
    "CRITICAL": Severity.CRITICAL,
}
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9:._-]{0,99}$")


def find_vulnerabilities(
    client: Client, keys: Sequence[Key]
) -> tuple[dict[Key, list[Vulnerability]], Check]:
    """The vulnerabilities of every package version, and whether all of them were checked."""
    problems: list[str] = []
    checked = 0
    ids: dict[Key, list[str]] = {}
    for start in range(0, len(keys), BATCH):
        batch = keys[start : start + BATCH]
        try:
            _query(client, batch, ids)
            checked += len(batch)
        except NetworkError as error:
            problems.append(str(error))
    records: dict[str, Mapping[str, Any]] = {}
    wanted = sorted({i for found in ids.values() for i in found})

    def fetch(identifier: str) -> Mapping[str, Any]:
        try:
            record = client.get(f"{API}/vulns/{quote(identifier, safe='')}")
        except NetworkError as error:
            problems.append(str(error))
            record = None
        # Without its details the vulnerability is still reported, by its id.
        return record if isinstance(record, Mapping) else {"id": identifier}

    with ThreadPoolExecutor(WORKERS) as pool:
        records = dict(zip(wanted, pool.map(fetch, wanted), strict=True))
    result = {key: _merge(key, [records[i] for i in found]) for key, found in ids.items()}
    if not problems:
        return result, Check(status=CheckStatus.COMPLETE)
    status = CheckStatus.PARTIAL if checked else CheckStatus.FAILED
    return result, Check(status=status, problem=sorted(problems)[0])


def _query(client: Client, batch: Sequence[Key], ids: dict[Key, list[str]]) -> None:
    pending: list[tuple[Key, str | None]] = [(key, None) for key in batch]
    for _ in range(MAX_PAGES):
        queries = [
            {
                "package": {"name": name, "ecosystem": ecosystem.value},
                "version": version,
                **({"page_token": token} if token else {}),
            }
            for (ecosystem, name, version), token in pending
        ]
        answer = client.post(f"{API}/querybatch", {"queries": queries})
        results = answer.get("results") if isinstance(answer, Mapping) else None
        if not isinstance(results, list) or len(results) != len(pending):
            raise NetworkError("api.osv.dev sent an unexpected answer")
        following: list[tuple[Key, str | None]] = []
        for (key, _token), item in zip(pending, results, strict=True):
            if not isinstance(item, Mapping):
                continue
            for vulnerability in _maps(item.get("vulns")):
                identifier = vulnerability.get("id")
                if isinstance(identifier, str) and _ID.match(identifier):
                    ids.setdefault(key, []).append(identifier)
            token = item.get("next_page_token")
            if isinstance(token, str) and token:
                following.append((key, token))
        if not following:
            return
        pending = following
    raise NetworkError("api.osv.dev sent too many pages")


def _merge(key: Key, records: Iterable[Mapping[str, Any]]) -> list[Vulnerability]:
    """One entry per vulnerability: the same one is often published by several databases
    (``GHSA-...`` and ``PYSEC-...``), which name each other or a common CVE as aliases."""
    groups: list[tuple[set[str], list[Mapping[str, Any]]]] = []
    for record in records:
        if record.get("withdrawn"):
            continue
        names = {str(record["id"]), *_strings(record.get("aliases"))}
        members = [record]
        rest = []
        for group in groups:
            if group[0] & names:
                names |= group[0]
                members = [*group[1], *members]
            else:
                rest.append(group)
        groups = [*rest, (names, members)]
    vulnerabilities = [_vulnerability(key, names, members) for names, members in groups]
    return sorted(vulnerabilities, key=lambda v: (-_ORDER.index(v.severity), v.id))


def _vulnerability(
    key: Key, names: set[str], records: Sequence[Mapping[str, Any]]
) -> Vulnerability:
    # GitHub's advisories are reviewed and have a severity: they speak for the group.
    ranked = sorted(records, key=lambda r: (not str(r["id"]).startswith("GHSA-"), str(r["id"])))
    main = str(ranked[0]["id"])
    severities = [s for r in ranked if (s := _severity(r)) is not None]
    fixes = [fixed for r in ranked if (fixed := _fixed(key, r)) is not None]
    summaries = [s for r in ranked if isinstance(s := r.get("summary"), str) and s.strip()]
    return Vulnerability(
        id=main,
        aliases=sorted(names - {main}),
        # Unknown is not harmless: ``medium`` until somebody rates it (D-089).
        severity=severities[0] if severities else Severity.MEDIUM,
        summary=" ".join(summaries[0].split()) if summaries else None,
        fixed=fixes[0] if fixes else None,
    )


def _severity(record: Mapping[str, Any]) -> Severity | None:
    if str(record["id"]).startswith("MAL-"):  # a malicious package
        return Severity.CRITICAL
    specific = record.get("database_specific")
    label = specific.get("severity") if isinstance(specific, Mapping) else None
    if isinstance(label, str) and label.upper() in _LABELS:
        return _LABELS[label.upper()]
    scores = [
        score
        for item in _maps(record.get("severity"))
        if item.get("type") == "CVSS_V3"
        and (score := cvss3_score(str(item.get("score", "")))) is not None
    ]
    return _rating(max(scores)) if scores else None


def _rating(score: float) -> Severity:
    """The qualitative scale of CVSS v3."""
    for limit, severity in ((9.0, Severity.CRITICAL), (7.0, Severity.HIGH), (4.0, Severity.MEDIUM)):
        if score >= limit:
            return severity
    return Severity.LOW if score > 0 else Severity.INFO


_CVSS3 = {
    "AV": {"N": 0.85, "A": 0.62, "L": 0.55, "P": 0.2},
    "AC": {"L": 0.77, "H": 0.44},
    "UI": {"N": 0.85, "R": 0.62},
    "C": {"H": 0.56, "L": 0.22, "N": 0.0},
    "I": {"H": 0.56, "L": 0.22, "N": 0.0},
    "A": {"H": 0.56, "L": 0.22, "N": 0.0},
}
_CVSS3_PRIVILEGES = {
    "U": {"N": 0.85, "L": 0.62, "H": 0.27},
    "C": {"N": 0.85, "L": 0.68, "H": 0.5},
}


def cvss3_score(vector: str) -> float | None:
    """The base score of a CVSS 3.x vector (specification, section 7.1)."""
    if not vector.startswith("CVSS:3."):
        return None
    metrics = dict(part.split(":", 1) for part in vector.split("/")[1:] if ":" in part)
    try:
        value = {name: weights[metrics[name]] for name, weights in _CVSS3.items()}
        changed = {"U": False, "C": True}[metrics["S"]]
        privileges = _CVSS3_PRIVILEGES[metrics["S"]][metrics["PR"]]
    except KeyError:
        return None
    base = 1 - (1 - value["C"]) * (1 - value["I"]) * (1 - value["A"])
    impact = 7.52 * (base - 0.029) - 3.25 * (base - 0.02) ** 15 if changed else 6.42 * base
    if impact <= 0:
        return 0.0
    exploitability = 8.22 * value["AV"] * value["AC"] * privileges * value["UI"]
    total = min((1.08 if changed else 1.0) * (impact + exploitability), 10.0)
    # "Round up" to one decimal, without floating point surprises (appendix A).
    scaled = round(total * 100_000)
    return scaled / 100_000 if scaled % 10_000 == 0 else (scaled // 10_000 + 1) / 10


def _fixed(key: Key, record: Mapping[str, Any]) -> str | None:
    """The version that ends the affected range the installed version is in."""
    ecosystem, name, version = key
    installed = sort_key(ecosystem, version)
    if installed is None:
        return None
    fixes = []
    for affected in _maps(record.get("affected")):
        package = affected.get("package")
        if (
            not isinstance(package, Mapping)
            or package.get("name") != name
            or package.get("ecosystem") != ecosystem.value
        ):
            continue
        for span in _maps(affected.get("ranges")):
            if span.get("type") not in {"SEMVER", "ECOSYSTEM"}:
                continue
            for event in _maps(span.get("events")):
                fixed = event.get("fixed")
                if isinstance(fixed, str):
                    order = sort_key(ecosystem, fixed)
                    if order is not None and order > installed:
                        fixes.append((order, fixed))
    # Later ranges belong to newer release lines: the first fix ahead ends this one.
    return min(fixes, key=lambda f: f[0])[1] if fixes else None


def _maps(value: object) -> list[Mapping[str, Any]]:
    return [v for v in value if isinstance(v, Mapping)] if isinstance(value, list) else []


def _strings(value: object) -> list[str]:
    return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []


__all__ = ["cvss3_score", "find_vulnerabilities"]
