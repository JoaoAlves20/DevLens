"""JSON Schema of the report contract.

``uv run python -m devlens.schema`` rewrites ``schema/report.schema.json``; a test fails when
the committed file is out of date.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from devlens.report import SCHEMA_VERSION, Report

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "schema" / "report.schema.json"


def report_json_schema() -> dict[str, Any]:
    schema = Report.model_json_schema(mode="serialization")
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": f"https://github.com/JoaoAlves20/DevLens/schema/report-{SCHEMA_VERSION}.json",
        **schema,
    }


def render() -> str:
    return json.dumps(report_json_schema(), indent=2, ensure_ascii=False) + "\n"


def main() -> None:  # pragma: no cover - thin wrapper, exercised manually
    SCHEMA_PATH.parent.mkdir(parents=True, exist_ok=True)
    SCHEMA_PATH.write_text(render(), encoding="utf-8", newline="\n")
    print(f"wrote {SCHEMA_PATH}")


if __name__ == "__main__":  # pragma: no cover
    main()
