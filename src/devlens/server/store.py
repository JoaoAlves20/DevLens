"""The finished analyses, in a SQLite file (D-111).

Reports are stored compressed, as the JSON of the report contract, next to the few values the list
of analyses shows. Running analyses are not here (see :mod:`devlens.server.jobs`), so a computer
that turns off in the middle of one leaves nothing half done.
"""

from __future__ import annotations

import gzip
import json
import os
import sqlite3
import sys
import zlib
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ValidationError

from devlens.errors import DevLensError
from devlens.report import SCHEMA_VERSION, Grade, Report
from devlens.reports.common import display_name

FILE_NAME = "analyses.db"
#: ``PRAGMA user_version`` of the file; a change of the table is a new number and a migration.
VERSION = 1
_CREATE = """
CREATE TABLE analyses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    location TEXT NOT NULL,
    commit_sha TEXT,
    branch TEXT,
    analyzed_at TEXT NOT NULL,
    devlens TEXT NOT NULL,
    score INTEGER,
    grade TEXT,
    partial INTEGER NOT NULL,
    findings INTEGER NOT NULL,
    report BLOB NOT NULL
);
CREATE INDEX analyses_location ON analyses (location, id);
"""
_SUMMARY = """
SELECT id, name, kind, location, commit_sha AS "commit", branch, analyzed_at, devlens, score,
       grade, partial, findings, previous, previous_partial
FROM (
    SELECT id, name, kind, location, commit_sha, branch, analyzed_at, devlens, score, grade,
           partial, findings, LAG(score) OVER same AS previous,
           LAG(partial) OVER same AS previous_partial
    FROM analyses WINDOW same AS (PARTITION BY location ORDER BY id)
)
"""


class StoreError(DevLensError):
    """The file of the analyses, or a report in it, cannot be used."""


class AnalysisSummary(BaseModel):
    """One line of the list of analyses."""

    id: int
    #: ``owner/repo``, or the name of the local folder.
    name: str
    kind: Literal["remote", "local"]
    #: The address or the full path.
    location: str
    commit: str | None
    branch: str | None
    analyzed_at: datetime
    #: The version of DevLens.
    devlens: str
    score: int | None
    grade: Grade | None
    partial: bool
    findings: int
    #: The score minus the one of the previous analysis of the same place; ``None`` for the first
    #: one, and when either is partial: they cannot be compared (D-098).
    change: int | None


def default_folder() -> Path:
    """``DEVLENS_DATA_DIR``, or where the operating system keeps the data of applications."""
    if chosen := os.environ.get("DEVLENS_DATA_DIR"):
        return Path(chosen)
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA")
        return (Path(base) if base else Path.home() / "AppData" / "Local") / "devlens"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "devlens"
    base = os.environ.get("XDG_DATA_HOME")
    return (Path(base) if base else Path.home() / ".local" / "share") / "devlens"


class Store:
    """Every method opens its own connection: requests and the analysis run in different
    threads."""

    def __init__(self, folder: Path | None = None) -> None:
        self.path = (folder or default_folder()) / FILE_NAME
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            raise StoreError(f"{self.path.parent} cannot be created: {error}") from None
        with self._connect() as db:
            found = db.execute("PRAGMA user_version").fetchone()[0]
            if found > VERSION:
                raise StoreError(
                    f"{self.path} was written by a newer DevLens: update DevLens to open it."
                )
            if found == 0:
                db.executescript(f"BEGIN;{_CREATE}PRAGMA user_version = {VERSION};COMMIT;")

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        db: sqlite3.Connection | None = None
        try:
            db = sqlite3.connect(self.path, timeout=10)
            db.row_factory = sqlite3.Row
            with db:
                yield db
        except sqlite3.Error as error:
            raise StoreError(f"{self.path} cannot be used: {error}") from None
        finally:
            if db:
                db.close()

    def add(self, report: Report) -> int:
        source, health = report.source, report.health
        values = (
            display_name(source),
            source.kind,
            source.location,
            source.commit,
            source.branch,
            report.generated_at.isoformat(),
            report.tool.version,
            health.score if health else None,
            health.grade.value if health and health.grade else None,
            health.partial if health else True,
            len(report.findings),
            gzip.compress(report.model_dump_json().encode(), 6),
        )
        with self._connect() as db:
            cursor = db.execute(
                "INSERT INTO analyses (name, kind, location, commit_sha, branch, analyzed_at,"
                " devlens, score, grade, partial, findings, report)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                values,
            )
        assert cursor.lastrowid is not None
        return cursor.lastrowid

    def summaries(self) -> list[AnalysisSummary]:
        """Every analysis, newest first."""
        with self._connect() as db:
            return [_summary(row) for row in db.execute(f"{_SUMMARY} ORDER BY id DESC")]

    def report(self, analysis_id: int) -> Report | None:
        """The whole report; ``None`` when there is no such analysis."""
        with self._connect() as db:
            row = db.execute("SELECT report FROM analyses WHERE id = ?", (analysis_id,)).fetchone()
        if row is None:
            return None
        try:
            return _read(json.loads(gzip.decompress(row["report"])))
        except (OSError, EOFError, zlib.error, ValueError) as error:
            kind = "of another DevLens" if isinstance(error, ValidationError) else "damaged"
            raise StoreError(
                f"The saved report is {kind} and cannot be opened: analyze again."
            ) from None

    def delete(self, analysis_id: int) -> bool:
        with self._connect() as db:
            return db.execute("DELETE FROM analyses WHERE id = ?", (analysis_id,)).rowcount > 0


def _read(data: dict[str, object]) -> Report:
    """A report of an earlier minor version only lacks optional fields, so it is still valid."""
    major = SCHEMA_VERSION.partition(".")[0]
    if str(data.get("schema_version")).partition(".")[0] == major:
        data["schema_version"] = SCHEMA_VERSION
    return Report.model_validate(data)


def _summary(row: sqlite3.Row) -> AnalysisSummary:
    values = dict(row)
    previous, previous_partial = values.pop("previous"), values.pop("previous_partial")
    comparable = None not in (previous, values["score"]) and not (
        previous_partial or values["partial"]
    )
    return AnalysisSummary(**values, change=values["score"] - previous if comparable else None)
