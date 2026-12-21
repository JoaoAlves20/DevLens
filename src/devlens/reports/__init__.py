"""Day 13: the report for people (Markdown, HTML) and for other tools (SARIF).

Each module turns a :class:`~devlens.report.Report` into text. Names, paths and messages come
from the analyzed repository, so they are untrusted: each format escapes them its own way.
"""

from devlens.reports.html import render_html
from devlens.reports.markdown import render_markdown
from devlens.reports.sarif import render_sarif

__all__ = ["render_html", "render_markdown", "render_sarif"]
