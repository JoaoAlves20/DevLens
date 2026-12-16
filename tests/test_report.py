from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from devlens.report import SCHEMA_VERSION, Finding, Location, Severity
from devlens.schema import SCHEMA_PATH, render, report_json_schema


def test_committed_schema_is_up_to_date() -> None:
    assert SCHEMA_PATH.read_text(encoding="utf-8") == render(), (
        "schema/report.schema.json is out of date: run `uv run python -m devlens.schema`"
    )


def test_schema_declares_its_version() -> None:
    schema = report_json_schema()

    assert schema["$id"].endswith(f"report-{SCHEMA_VERSION}.json")
    assert schema["properties"]["schema_version"]["const"] == SCHEMA_VERSION
    assert json.loads(render()) == schema


@pytest.mark.parametrize(
    "rule_id", ["structure.large-file", "architecture.cycle", "deps.vulnerable"]
)
def test_valid_rule_ids(rule_id: str) -> None:
    finding = Finding(rule_id=rule_id, severity=Severity.HIGH, message="m")

    assert finding.rule_id == rule_id


@pytest.mark.parametrize(
    "rule_id", ["DL101", "structure", "Structure.Large", "structure.large_file", "a..b"]
)
def test_invalid_rule_ids(rule_id: str) -> None:
    with pytest.raises(ValidationError):
        Finding(rule_id=rule_id, severity=Severity.LOW, message="m")


def test_severity_levels_match_d032() -> None:
    assert [s.value for s in Severity] == ["info", "low", "medium", "high", "critical"]


def test_line_numbers_start_at_one() -> None:
    with pytest.raises(ValidationError):
        Location(path="a.py", line=0)


def test_models_reject_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        Location.model_validate({"path": "a.py", "colour": "red"})
