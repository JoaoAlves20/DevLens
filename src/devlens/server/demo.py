"""The files of the static demo (Day 19, D-136 - D-139).

The interface built with ``DEVLENS_DEMO=1`` reads these files instead of the API of
``devlens serve``; they hold the same answers, made by the same code:

- ``data/analyses.json``: the list of analyses (``GET /api/analyses``), in the order given;
- ``data/rules.json``: what every rule means (``GET /api/rules``);
- ``data/<id>/analysis.json``: the report (``GET /api/analyses/<id>``);
- ``data/<id>/portuguese.json``: its sentences in Portuguese;
- ``data/<id>/report.{html,json,md,sarif}``: the reports to open and download.
"""

from __future__ import annotations

import json
import tempfile
from collections.abc import Sequence
from pathlib import Path

from devlens.report import Report
from devlens.server.app import RENDERERS, portuguese_of, rule_texts
from devlens.server.store import Store


def export(reports: Sequence[Report], folder: Path) -> None:
    """Write the files of ``reports`` into ``folder/data``, replacing what was there."""
    data = folder / "data"
    data.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="devlens-demo-") as temporary:
        store = Store(Path(temporary))
        ids = [store.add(report) for report in reports]
        by_id = {summary.id: summary for summary in store.summaries()}
        summaries = [by_id[i].model_dump(mode="json") for i in ids]
    _write(data / "analyses.json", json.dumps(summaries, ensure_ascii=False))
    _write(data / "rules.json", rule_texts().model_dump_json())
    for analysis_id, report in zip(ids, reports, strict=True):
        place = data / str(analysis_id)
        place.mkdir(exist_ok=True)
        _write(place / "analysis.json", report.model_dump_json())
        _write(place / "portuguese.json", portuguese_of(report).model_dump_json())
        for report_format, (render, _media_type) in RENDERERS.items():
            _write(place / f"report.{report_format.value}", render(report))


def _write(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8", newline="\n")
