from __future__ import annotations

import io
import json
import threading
from collections.abc import Mapping
from email.message import Message
from itertools import pairwise
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request

import pytest
from typer.testing import CliRunner

from devlens.analyze import analyze
from devlens.cli import app
from devlens.dependencies import DependencyChecks, analyze_dependencies
from devlens.dependencies.client import HttpClient, NetworkError
from devlens.dependencies.osv import cvss3_score, find_vulnerabilities
from devlens.dependencies.registries import latest_releases
from devlens.dependencies.versions import exact_version, sort_key, update_kind
from devlens.report import (
    CheckStatus,
    Dependency,
    DependencyScope,
    Ecosystem,
    Severity,
    UncheckedReason,
    UpdateKind,
)
from devlens.stack.lockfiles import parse_lockfile

PYPI, NPM, GEMS = Ecosystem.PYPI, Ecosystem.NPM, Ecosystem.RUBYGEMS


def advisory(
    identifier: str,
    name: str = "minimist",
    ecosystem: str = "npm",
    events: list[dict[str, str]] | None = None,
    **fields: Any,
) -> dict[str, Any]:
    affected = {
        "package": {"name": name, "ecosystem": ecosystem},
        "ranges": [{"type": "SEMVER", "events": events or [{"introduced": "0"}]}],
    }
    return {"id": identifier, "affected": [affected], **fields}


class FakeClient:
    """OSV.dev and the registries, from dictionaries; an unknown URL is a 404."""

    def __init__(
        self,
        vulnerable: Mapping[tuple[str, str], list[str]] | None = None,
        pages: Mapping[str, Any] | None = None,
        broken: tuple[str, ...] = (),
    ) -> None:
        self.vulnerable = vulnerable or {}
        self.pages = pages or {}
        self.broken = broken
        self.sent: list[dict[str, Any]] = []

    def get(self, url: str) -> Any:
        if any(part in url for part in self.broken):
            raise NetworkError(f"{url} is broken")
        return next((page for end, page in self.pages.items() if url.endswith(end)), None)

    def post(self, url: str, payload: Mapping[str, Any]) -> Any:
        if any(part in url for part in self.broken):
            raise NetworkError(f"{url} is broken")
        self.sent += payload["queries"]
        results: list[dict[str, Any]] = []
        for query in payload["queries"]:
            ids = self.vulnerable.get((query["package"]["name"], query["version"]), [])
            # One id per page, to go through the pagination.
            page = int(query.get("page_token", "0"))
            result: dict[str, Any] = {"vulns": [{"id": i} for i in ids[page : page + 1]]}
            if page + 1 < len(ids):
                result["next_page_token"] = str(page + 1)
            results.append(result)
        return {"results": results}


# -------------------------------------------------------------------------------- versions


@pytest.mark.parametrize(
    ("ecosystem", "ordered"),
    [
        (PYPI, ["1.0.dev1", "1.0a1", "1.0rc1", "1.0", "1.0.post1", "1.10", "1!0.1"]),
        (NPM, ["1.0.0-alpha", "1.0.0-alpha.1", "1.0.0-beta.2", "1.0.0-beta.11", "1.0.0", "1.10.0"]),
        (GEMS, ["1.0.a", "1.0.b2", "1.0", "1.0.1", "1.10", "2.0.0.rc1", "2"]),
    ],
)
def test_version_order(ecosystem: Ecosystem, ordered: list[str]) -> None:
    keys = [sort_key(ecosystem, v) for v in ordered]
    assert all(a < b for a, b in pairwise(keys))


def test_equal_and_invalid_versions() -> None:
    assert sort_key(GEMS, "1.0.0") == sort_key(GEMS, "1")
    assert sort_key(NPM, "0") == sort_key(NPM, "0.0.0")
    assert sort_key(PYPI, "not a version") is None
    assert sort_key(NPM, "latest") is None
    assert sort_key(GEMS, ">= 1") is None


@pytest.mark.parametrize(
    ("ecosystem", "installed", "latest", "kind"),
    [
        (NPM, "1.2.3", "2.0.0", UpdateKind.MAJOR),
        (NPM, "1.2.3", "1.3.0", UpdateKind.MINOR),
        (GEMS, "8.1.4", "8.1.4.1", UpdateKind.PATCH),
        (GEMS, "8", "8.1", UpdateKind.MINOR),
        (PYPI, "2.0", "1!1.0", UpdateKind.MAJOR),
        (PYPI, "2.0", "2.0", None),
        (PYPI, "2.1", "2.0", None),
        (PYPI, "2.1", "unknown", None),
    ],
)
def test_update_kind(
    ecosystem: Ecosystem, installed: str, latest: str, kind: UpdateKind | None
) -> None:
    assert update_kind(ecosystem, installed, latest) is kind


def dep(
    name: str,
    version: str | None,
    ecosystem: Ecosystem = PYPI,
    manifest: str = "requirements.txt",
    scope: DependencyScope = DependencyScope.RUNTIME,
) -> Dependency:
    return Dependency(
        name=name, ecosystem=ecosystem, version=version, scope=scope, manifest=manifest
    )


@pytest.mark.parametrize(
    ("ecosystem", "declared", "exact"),
    [
        (PYPI, "==1.2", "1.2"),
        (PYPI, "== 1.2.3", "1.2.3"),
        (PYPI, "==1.2.*", None),
        (PYPI, "==1.2,<2", None),
        (PYPI, ">=1.2", None),
        (NPM, "1.2.3", "1.2.3"),
        (NPM, "=1.2.3", "1.2.3"),
        (NPM, "1.2", None),
        (NPM, "^1.2.3", None),
        (NPM, "1.x", None),
        (GEMS, "8.1.4.1", "8.1.4.1"),
        (GEMS, "= 7.0", "7.0"),
        (GEMS, "~> 7.0", None),
        (GEMS, None, None),
        (Ecosystem.GO, "v1.2.3", None),
    ],
)
def test_exact_version(ecosystem: Ecosystem, declared: str | None, exact: str | None) -> None:
    assert exact_version(dep("x", declared, ecosystem)) == exact


# --------------------------------------------------------------------------- vulnerabilities


@pytest.mark.parametrize(
    ("vector", "score"),
    [  # base scores published by NVD
        ("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H", 9.8),
        ("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:C/C:H/I:H/A:H", 10.0),
        ("CVSS:3.1/AV:N/AC:L/PR:N/UI:R/S:C/C:L/I:L/A:N", 6.1),
        ("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:N/I:N/A:H", 7.5),
        ("CVSS:3.0/AV:L/AC:L/PR:L/UI:N/S:U/C:H/I:H/A:H", 7.8),
        ("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:N/I:N/A:N", 0.0),
        ("CVSS:3.1/AV:N", None),
        ("CVSS:4.0/AV:N/AC:L", None),
    ],
)
def test_cvss3_score(vector: str, score: float | None) -> None:
    assert cvss3_score(vector) == score


def test_the_same_vulnerability_of_two_databases_is_one() -> None:
    key = (NPM, "minimist", "1.2.0")
    client = FakeClient(
        {("minimist", "1.2.0"): ["PYSEC-1", "GHSA-a", "GHSA-b", "GHSA-gone"]},
        {
            "/PYSEC-1": advisory("PYSEC-1", aliases=["CVE-1"]),
            "/GHSA-a": advisory(
                "GHSA-a",
                aliases=["CVE-1"],
                summary="Prototype  pollution",
                database_specific={"severity": "CRITICAL"},
                events=[{"introduced": "1.0.0"}, {"fixed": "1.2.6"}, {"fixed": "0.2.4"}],
            ),
            "/GHSA-b": advisory("GHSA-b", database_specific={"severity": "MODERATE"}),
            "/GHSA-gone": advisory("GHSA-gone", withdrawn="2024-01-01T00:00:00Z"),
        },
    )

    found, check = find_vulnerabilities(client, [key])

    assert check.status is CheckStatus.COMPLETE
    first, second = found[key]
    assert (first.id, first.aliases) == ("GHSA-a", ["CVE-1", "PYSEC-1"])
    assert (first.severity, first.fixed) == (Severity.CRITICAL, "1.2.6")
    assert first.summary == "Prototype pollution"
    assert (second.id, second.severity, second.fixed) == ("GHSA-b", Severity.MEDIUM, None)


@pytest.mark.parametrize(
    ("record", "severity"),
    [
        ({"id": "MAL-1"}, Severity.CRITICAL),
        ({"id": "X-1"}, Severity.MEDIUM),  # nobody rated it yet
        (
            {
                "id": "X-1",
                "severity": [
                    {"type": "CVSS_V3", "score": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:N/I:N/A:H"}
                ],
            },
            Severity.HIGH,
        ),
    ],
)
def test_severity_without_a_label(record: dict[str, Any], severity: Severity) -> None:
    key = (NPM, "a", "1.0.0")
    client = FakeClient({("a", "1.0.0"): [record["id"]]}, {f"/{record['id']}": record})
    found, _ = find_vulnerabilities(client, [key])
    assert found[key][0].severity is severity


def test_missing_details_keep_the_vulnerability_and_are_said() -> None:
    key = (NPM, "a", "1.0.0")
    client = FakeClient({("a", "1.0.0"): ["GHSA-a"]}, broken=("/vulns/",))
    found, check = find_vulnerabilities(client, [key])
    assert [v.id for v in found[key]] == ["GHSA-a"]
    assert check.status is CheckStatus.PARTIAL
    assert check.problem


def test_an_unexpected_answer_is_a_failure() -> None:
    class Odd(FakeClient):
        def post(self, url: str, payload: Mapping[str, Any]) -> Any:
            return {"results": []}

    found, check = find_vulnerabilities(Odd(), [(NPM, "a", "1.0.0")])
    assert (found, check.status) == ({}, CheckStatus.FAILED)


# ------------------------------------------------------------------------------ registries


def test_latest_versions_and_licenses() -> None:
    long_text = "Permission is hereby granted\n" * 10
    client = FakeClient(
        pages={
            "/pypi/new/json": {"info": {"version": "2.0", "license_expression": "MIT"}},
            "/pypi/old/json": {
                "info": {
                    "version": "1.0",
                    "license": long_text,
                    "classifiers": [
                        "License :: OSI Approved",
                        "License :: OSI Approved :: BSD License",
                    ],
                }
            },
            "/@s%2Fpkg/latest": {"version": "3.0.0", "license": {"type": "ISC"}},
            "/legacy/latest": {"version": "1.0.0", "licenses": [{"type": "MIT"}, "GPL-2.0"]},
            "/gems/rack.json": {"version": "3.2.9", "licenses": ["MIT"]},
            "/gems/none.json": {"version": "1.0", "licenses": None},
        }
    )
    names = [
        (PYPI, "new"),
        (PYPI, "old"),
        (NPM, "@s/pkg"),
        (NPM, "legacy"),
        (GEMS, "rack"),
        (GEMS, "none"),
        (GEMS, "unpublished"),
    ]
    releases, check = latest_releases(client, names)

    assert check.status is CheckStatus.COMPLETE
    assert {name: (r.version, r.license) for (_, name), r in releases.items()} == {
        "new": ("2.0", "MIT"),
        "old": ("1.0", "BSD License"),
        "@s/pkg": ("3.0.0", "ISC"),
        "legacy": ("1.0.0", "MIT, GPL-2.0"),
        "rack": ("3.2.9", "MIT"),
        "none": ("1.0", None),
    }


def test_one_registry_down_is_partial() -> None:
    client = FakeClient(pages={"/a/latest": {"version": "1.0.0"}}, broken=("pypi.org",))
    releases, check = latest_releases(client, [(NPM, "a"), (PYPI, "b")])
    assert set(releases) == {(NPM, "a")}
    assert check.status is CheckStatus.PARTIAL


# -------------------------------------------------------------------------------- analysis

LOCK = json.dumps(
    {
        "lockfileVersion": 3,
        "packages": {
            "": {},
            "node_modules/left": {"version": "1.0.0"},
            "node_modules/minimist": {"version": "1.2.0"},
            "node_modules/ours": {
                "version": "1.0.0",
                "resolved": "https://npm.example.com/ours.tgz",
            },
            "node_modules/../evil": {"version": "1.0.0"},
        },
    },
    indent=2,
)


def use(monkeypatch: pytest.MonkeyPatch, client: FakeClient) -> FakeClient:
    monkeypatch.setattr("devlens.dependencies.HttpClient", lambda: client)
    return client


def test_direct_and_transitive_packages(monkeypatch: pytest.MonkeyPatch) -> None:
    client = use(
        monkeypatch,
        FakeClient(
            {("minimist", "1.2.0"): ["GHSA-a"]},
            {
                "/GHSA-a": advisory(
                    "GHSA-a",
                    aliases=["CVE-1"],
                    database_specific={"severity": "HIGH"},
                    events=[{"introduced": "0"}, {"fixed": "1.2.6"}],
                ),
                "/left/latest": {"version": "3.0.0", "license": "MIT"},
            },
        ),
    )
    dependencies = [
        dep("left", "^1.0.0", NPM, "package.json"),
        dep("ours", "^1.0.0", NPM, "package.json"),
        dep("fork", "github:x/fork", NPM, "package.json"),
        dep("member", "workspace:*", NPM, "package.json"),
        dep("host", ">=16", NPM, "package.json", DependencyScope.PEER),
        dep("flask", ">=3"),
        dep("jinja2", "==2.11.2"),
        dep("github.com/x/y", "v1.0.0", Ecosystem.GO, "go.mod"),
    ]
    locks = [
        parse_lockfile("package-lock.json", LOCK),
        parse_lockfile("web/package-lock.json", LOCK),
    ]

    analysis, findings = analyze_dependencies(dependencies, locks)

    assert [(p.name, p.version, p.direct) for p in analysis.packages] == [
        ("jinja2", "2.11.2", True),
        ("left", "1.0.0", True),
        ("minimist", "1.2.0", False),
    ]
    jinja, left, minimist = analysis.packages
    assert [p.path for p in jinja.locations] == ["requirements.txt"]
    assert (left.latest, left.license, left.update) == ("3.0.0", "MIT", UpdateKind.MAJOR)
    assert minimist.latest is None
    assert {(u.name, u.reason) for u in analysis.unchecked} == {
        ("ours", UncheckedReason.PRIVATE_REGISTRY),
        ("fork", UncheckedReason.NOT_FROM_REGISTRY),
        ("flask", UncheckedReason.NO_EXACT_VERSION),
        ("github.com/x/y", UncheckedReason.UNSUPPORTED_ECOSYSTEM),
    }
    # Neither private nor malformed names leave the machine.
    assert {q["package"]["name"] for q in client.sent} == {"jinja2", "left", "minimist"}

    vulnerable, *outdated = findings
    assert (vulnerable.rule_id, vulnerable.severity) == ("deps.vulnerable", Severity.HIGH)
    assert vulnerable.message == (
        "minimist 1.2.0 (transitive) has a known vulnerability: CVE-1; fixed in 1.2.6"
    )
    assert vulnerable.location is not None
    assert vulnerable.location.path == "package-lock.json"
    assert [r.path for r in vulnerable.related] == ["web/package-lock.json"]
    assert [f.message for f in outdated] == [
        f"{path}: 1 direct dependency is at least one major version behind: "
        "left 1.0.0 (latest 3.0.0)"
        for path in ("package-lock.json", "web/package-lock.json")
    ]


def test_offline_never_creates_a_client(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail() -> None:
        raise AssertionError("offline")

    monkeypatch.setattr("devlens.dependencies.HttpClient", fail)
    analysis, findings = analyze_dependencies([dep("jinja2", "==2.11.2")], [], offline=True)
    assert analysis.vulnerabilities.status is CheckStatus.OFFLINE
    assert analysis.registries.status is CheckStatus.OFFLINE
    assert [p.name for p in analysis.packages] == ["jinja2"]
    assert findings == []

    analysis, _ = analyze_dependencies([], [])  # nothing to ask: no connection either
    assert analysis.vulnerabilities.status is CheckStatus.COMPLETE


def test_a_missing_network_does_not_stop_the_analysis(tmp_path: Path) -> None:
    (tmp_path / "requirements.txt").write_text("jinja2==2.11.2\n", encoding="utf-8")
    report = analyze(str(tmp_path))
    assert report.dependencies is not None
    assert report.dependencies.vulnerabilities.status is CheckStatus.FAILED
    assert report.dependencies.vulnerabilities.problem == "no network in the tests"

    result = CliRunner().invoke(app, ["analyze", str(tmp_path)])
    assert result.exit_code == 0
    assert "not checked: no network in the tests" in result.stdout


def test_the_summary(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    (tmp_path / "requirements.txt").write_text("jinja2==2.11.2\nflask>=3\n", encoding="utf-8")
    use(
        monkeypatch,
        FakeClient(
            {("jinja2", "2.11.2"): ["GHSA-a"]},
            {
                "/GHSA-a": advisory("GHSA-a", "jinja2", "PyPI", summary="Bad [bold] input"),
                "/pypi/jinja2/json": {"info": {"version": "3.1", "license": "BSD"}},
            },
        ),
    )
    result = CliRunner().invoke(app, ["analyze", str(tmp_path)])
    assert result.exit_code == 0
    for text in (
        "1 package (1 medium)",
        "1 major",
        "1 BSD",
        "1 no exact version",
        "Bad [bold] input",
        "deps.vulnerable",
    ):
        assert text in result.stdout

    result = CliRunner().invoke(app, ["analyze", str(tmp_path), "--offline"])
    assert "not checked (--offline)" in result.stdout
    assert "deps.vulnerable" not in result.stdout


def test_the_two_services_are_asked_at_the_same_time(monkeypatch: pytest.MonkeyPatch) -> None:
    both = threading.Barrier(2, timeout=10)

    class Meeting(FakeClient):
        """Each service answers only once the other one has been asked too."""

        def get(self, url: str) -> Any:
            both.wait()
            return super().get(url)

        def post(self, url: str, payload: Mapping[str, Any]) -> Any:
            both.wait()
            return super().post(url, payload)

    use(monkeypatch, Meeting(pages={"/jinja2/json": {"info": {"version": "3.1.0"}}}))
    said: list[str] = []
    analysis, _ = DependencyChecks([dep("jinja2", "==2.11.2")], []).result(said.append)

    assert analysis.vulnerabilities.status is CheckStatus.COMPLETE
    assert analysis.packages[0].latest == "3.1.0"
    assert set(said) <= {
        "Checking known vulnerabilities (OSV.dev)",
        "Looking up latest versions and licenses",
    }


def test_a_failed_analysis_stops_the_online_checks(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cancelled: list[bool] = []

    class Cancellable(FakeClient):
        def cancel(self) -> None:
            cancelled.append(True)

    def fail(*_args: object) -> None:
        raise KeyboardInterrupt

    use(monkeypatch, Cancellable())
    monkeypatch.setattr("devlens.analyze.analyze_code", fail)
    (tmp_path / "requirements.txt").write_text("jinja2==2.11.2\n", encoding="utf-8")
    with pytest.raises(KeyboardInterrupt):
        analyze(str(tmp_path))
    assert cancelled == [True]


def test_diagrams_never_go_online(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def fail() -> None:
        raise AssertionError("online")

    monkeypatch.setattr("devlens.dependencies.HttpClient", fail)
    (tmp_path / "requirements.txt").write_text("jinja2==2.11.2\n", encoding="utf-8")
    (tmp_path / "a.py").write_text("import b\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("x = 1\n", encoding="utf-8")
    assert CliRunner().invoke(app, ["diagram", str(tmp_path)]).exit_code == 0


# ---------------------------------------------------------------------------------- client


class Web:
    """A fake ``urlopen`` with a clock that only moves when somebody sleeps."""

    def __init__(self, *answers: bytes | Exception) -> None:
        self.answers = list(answers)
        self.requests: list[Request] = []
        self.now = 0.0

    def open(self, request: Request, timeout: float) -> io.BytesIO:
        self.requests.append(request)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return io.BytesIO(answer)

    def sleep(self, seconds: float) -> None:
        self.now += seconds

    def client(self, budget: float = 60) -> HttpClient:
        return HttpClient(budget, opener=self.open, clock=lambda: self.now, sleep=self.sleep)


def http_error(code: int, retry_after: str | None = None) -> HTTPError:
    headers = Message()
    if retry_after:
        headers["Retry-After"] = retry_after
    return HTTPError("https://pypi.org", code, "error", headers, None)


def test_requests_carry_nothing_but_the_question() -> None:
    web = Web(b'{"ok": true}')
    assert web.client().post("https://api.osv.dev/v1/querybatch", {"queries": []}) == {"ok": True}
    request = web.requests[0]
    assert request.data == b'{"queries": []}'
    assert set(request.headers) == {"Accept", "User-agent", "Content-type"}
    assert request.headers["User-agent"].startswith("devlens/")


def test_not_found_is_an_answer_and_busy_is_retried() -> None:
    assert Web(http_error(404)).client().get("https://pypi.org/x") is None
    web = Web(http_error(429, "3"), b"{}")
    assert web.client().get("https://pypi.org/x") == {}
    assert web.now == 3
    with pytest.raises(NetworkError, match="403"):
        Web(http_error(403)).client().get("https://pypi.org/x")
    with pytest.raises(NetworkError, match="invalid"):
        Web(b"<html>").client().get("https://pypi.org/x")


def test_an_unreachable_host_is_asked_twice_and_then_left_alone() -> None:
    web = Web(URLError("no route"), URLError("no route"), b"{}")
    client = web.client()
    for _ in range(2):
        with pytest.raises(NetworkError, match="no route"):
            client.get("https://pypi.org/x")
    assert len(web.requests) == 2
    assert client.get("https://registry.npmjs.org/x") == {}


def test_the_time_budget_is_shared() -> None:
    web = Web(b"{}", b"{}")
    client = web.client(budget=5)
    client.get("https://pypi.org/x")
    web.now = 5
    with pytest.raises(NetworkError, match="ran out"):
        client.get("https://pypi.org/y")


def test_a_cancelled_client_asks_nothing_more() -> None:
    web = Web(b"{}")
    client = web.client()
    client.cancel()
    with pytest.raises(NetworkError):
        client.get("https://pypi.org/x")
    assert web.requests == []


def test_rubygems_requests_are_spaced() -> None:
    web = Web(b"{}", b"{}", b"{}")
    client = web.client()
    for _ in range(3):
        client.get("https://rubygems.org/x")
    assert web.now == pytest.approx(0.22)


def test_answers_have_a_size_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("devlens.dependencies.client.MAX_RESPONSE_BYTES", 10)
    with pytest.raises(NetworkError, match="too large"):
        Web(b"[" + b" " * 20 + b"]").client().get("https://pypi.org/x")
