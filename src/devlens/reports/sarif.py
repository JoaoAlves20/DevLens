"""SARIF 2.1.0 (D-102): the findings for GitHub code scanning, editors and other viewers."""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import quote

from devlens.report import Finding, HygieneStatus, Location, Report, Severity
from devlens.reports.common import web_url
from devlens.rules import DOCS, rule

SCHEMA = "https://json.schemastore.org/sarif-2.1.0.json"
HOME = "https://github.com/JoaoAlves20/DevLens"
#: D-032.
LEVELS = {
    Severity.INFO: "note",
    Severity.LOW: "note",
    Severity.MEDIUM: "warning",
    Severity.HIGH: "error",
    Severity.CRITICAL: "error",
}


def render_sarif(report: Report) -> str:
    ids = sorted({f.rule_id for f in report.findings})
    index = {rule_id: i for i, rule_id in enumerate(ids)}
    fallback = _readme(report)
    run: dict[str, Any] = {
        "tool": {
            "driver": {
                "name": "DevLens",
                "version": report.tool.version,
                "informationUri": HOME,
                "rules": [_rule(rule_id) for rule_id in ids],
            }
        },
        "invocations": [
            {
                "executionSuccessful": True,
                "endTimeUtc": report.generated_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
        ],
        "columnKind": "unicodeCodePoints",
        "results": [_result(f, index[f.rule_id], fallback) for f in report.findings],
    }
    repository = web_url(report.source)
    if repository and report.source.commit:
        provenance = {"repositoryUri": repository, "revisionId": report.source.commit}
        if report.source.branch:
            provenance["branch"] = report.source.branch
        run["versionControlProvenance"] = [provenance]
    if report.health:
        run["properties"] = {"health": report.health.model_dump(mode="json")}
    document = {"$schema": SCHEMA, "version": "2.1.0", "runs": [run]}
    return json.dumps(document, indent=2, ensure_ascii=False) + "\n"


def _rule(rule_id: str) -> dict[str, Any]:
    known = rule(rule_id)
    described: dict[str, Any] = {
        "id": rule_id,
        "shortDescription": {"text": known.title},
        "helpUri": DOCS,
        "properties": {"tags": ["security"] if rule_id == "deps.vulnerable" else []},
    }
    if known.help:
        described["fullDescription"] = {"text": known.help}
        described["help"] = {"text": known.help}
    return described


def _result(finding: Finding, index: int, fallback: str) -> dict[str, Any]:
    result: dict[str, Any] = {
        "ruleId": finding.rule_id,
        "ruleIndex": index,
        "level": LEVELS[finding.severity],
        "message": {"text": _plain(finding.message)},
        # GitHub refuses the whole file when a result has no place, and a missing file has none.
        "locations": [_location(finding.location or Location(path=fallback))],
        "properties": {"severity": finding.severity.value},
    }
    if finding.related:
        result["relatedLocations"] = [
            {"id": i, **_location(location)} for i, location in enumerate(finding.related, 1)
        ]
    return result


def _location(location: Location) -> dict[str, Any]:
    physical: dict[str, Any] = {
        "artifactLocation": {"uri": quote(location.path), "uriBaseId": "%SRCROOT%"}
    }
    if location.line:
        physical["region"] = {"startLine": location.line}
        if location.end_line:
            physical["region"]["endLine"] = location.end_line
    return {"physicalLocation": physical}


def _plain(text: str) -> str:
    """``[text](target)`` in a message is a link: a repository must not be able to write one."""
    return re.sub(r"\[([^\]]*)\](?=\()", r"\\[\1\\]", text)


def _readme(report: Report) -> str:
    checks = report.structure.hygiene if report.structure else []
    for check in checks:
        if check.id == "readme" and check.status is HygieneStatus.PRESENT and check.evidence:
            return check.evidence[0]
    return "README.md"
