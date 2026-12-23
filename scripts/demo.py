"""Analyze the repositories of the static demo and write its files (Day 19, D-136 - D-139).

    uv run python scripts/demo.py web/out              # after: npm run build:demo
    uv run python scripts/demo.py web/out --offline    # without the vulnerability checks

Each repository of demo/repositories.toml is analyzed at its commit; "current" is the commit
checked out here (it must be on GitHub). The files are described in src/devlens/server/demo.py.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
import tomllib
from pathlib import Path

from devlens.analyze import analyze
from devlens.report import Report
from devlens.server.demo import export

ROOT = Path(__file__).resolve().parent.parent
LIST = ROOT / "demo" / "repositories.toml"


def repositories(path: Path = LIST) -> list[tuple[str, str]]:
    """The URL and commit of each repository, with "current" replaced."""
    found = tomllib.loads(path.read_text(encoding="utf-8"))["repository"]
    current = ""
    if any(entry["commit"] == "current" for entry in found):
        current = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout.strip()
    return [(e["url"], current if e["commit"] == "current" else e["commit"]) for e in found]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("folder", type=Path, help="the built demo (web/out)")
    parser.add_argument("--offline", action="store_true", help="no vulnerability checks")
    options = parser.parse_args()
    reports: list[Report] = []
    for url, commit in repositories():
        started = time.monotonic()
        report = analyze(url, offline=options.offline, commit=commit)
        score = report.health.score if report.health else None
        print(f"{url} @ {commit[:7]}: score {score}, {time.monotonic() - started:.0f} s")
        reports.append(report)
    export(reports, options.folder)
    print(f"Wrote {options.folder / 'data'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
