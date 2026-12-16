"""Command-line entry point (a thin adapter over :mod:`devlens.analyze`).

Output rules (D-033): the human summary and the JSON report go to stdout; progress messages and
errors go to stderr, so ``devlens analyze ... --format json | jq`` always receives clean JSON.
"""

from __future__ import annotations

import re
from collections import Counter
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from devlens import __version__
from devlens.analyze import DEFAULT_LIMITS, MB, analyze
from devlens.errors import DevLensError
from devlens.report import FileStatus, Limits, Report

app = typer.Typer(
    name="devlens",
    help="Static engineering analysis for code repositories.",
    no_args_is_help=True,
    add_completion=False,
)
console = Console()
err_console = Console(stderr=True)


class OutputFormat(StrEnum):
    TEXT = "text"
    JSON = "json"


_SIZE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(B|KB|MB|GB)?\s*$", re.IGNORECASE)
_UNITS = {"B": 1, "KB": 1024, "MB": 1024**2, "GB": 1024**3}


def parse_size(text: str) -> int:
    """``"500MB"`` -> bytes. Units are binary (1 MB = 1024² bytes); a bare number is bytes."""
    match = _SIZE.match(text)
    if not match:
        raise typer.BadParameter(f"{text!r} is not a size such as 500MB, 2GB or 750KB.")
    value = float(match[1]) * _UNITS[(match[2] or "B").upper()]
    if value < 1:
        raise typer.BadParameter("The size must be at least 1 byte.")
    return int(value)


def _version_callback(value: bool) -> None:
    if value:
        console.print(f"devlens {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            "-V",
            help="Show the DevLens version and exit.",
            callback=_version_callback,
            is_eager=True,
        ),
    ] = False,
) -> None:
    """DevLens analyzes a repository and produces a technical report."""


@app.command("analyze")
def analyze_command(
    source: Annotated[
        str,
        typer.Argument(help="A local folder, an https:// Git URL or a GitHub owner/repo."),
    ],
    output_format: Annotated[
        OutputFormat | None,
        typer.Option(
            "--format",
            "-f",
            help="text: summary in the terminal (default). json: the full report.",
            case_sensitive=False,
        ),
    ] = None,
    output: Annotated[
        Path | None,
        typer.Option(
            "--output",
            "-o",
            help="Write the report to this file; the format comes from its extension.",
            dir_okay=False,
        ),
    ] = None,
    max_size: Annotated[
        str, typer.Option("--max-size", help="Largest repository accepted.")
    ] = f"{DEFAULT_LIMITS.max_repo_bytes // MB}MB",
    max_files: Annotated[
        int, typer.Option("--max-files", min=1, help="Most files accepted.")
    ] = DEFAULT_LIMITS.max_files,
    timeout: Annotated[
        int, typer.Option("--timeout", min=1, help="Seconds allowed for cloning.")
    ] = DEFAULT_LIMITS.timeout_seconds,
    max_file_size: Annotated[
        str, typer.Option("--max-file-size", help="Larger files are listed but not parsed.")
    ] = f"{DEFAULT_LIMITS.max_file_bytes // MB}MB",
) -> None:
    """Analyze a repository and print a summary or write the report."""
    fmt = _resolve_format(output_format, output)
    limits = Limits(
        max_repo_bytes=parse_size(max_size),
        max_files=max_files,
        timeout_seconds=timeout,
        max_file_bytes=parse_size(max_file_size),
    )

    try:
        with err_console.status("Starting...") as status:
            report = analyze(source, limits, progress=lambda m: status.update(f"{m}..."))
    except DevLensError as error:
        err_console.print(f"[bold red]Error:[/bold red] {error}")
        raise typer.Exit(1) from None

    if fmt is OutputFormat.JSON:
        payload = report.model_dump_json(indent=2) + "\n"
        if output:
            output.write_text(payload, encoding="utf-8", newline="\n")
            err_console.print(f"Report written to [bold]{output}[/bold]")
        else:
            typer.echo(payload, nl=False)
        return
    _print_summary(report)


def _resolve_format(chosen: OutputFormat | None, output: Path | None) -> OutputFormat:
    if output is None:
        return chosen or OutputFormat.TEXT
    if chosen is OutputFormat.TEXT:
        raise typer.BadParameter(
            "The text summary cannot be written to a file.", param_hint="--format"
        )
    if chosen is None and output.suffix.lower() != ".json":
        raise typer.BadParameter(
            "Use a .json file name, or choose the format with --format.", param_hint="--output"
        )
    return OutputFormat.JSON


def _print_summary(report: Report) -> None:
    src = report.source
    statuses = Counter(f.status for f in report.files)
    reasons = Counter(s.reason for s in report.skipped)

    table = Table.grid(padding=(0, 2))
    table.add_column(style="bold cyan")
    table.add_column()
    table.add_row("Source", src.location)
    if src.commit:
        table.add_row("Commit", src.commit[:12] + (f" ({src.branch})" if src.branch else ""))
    table.add_row("Files", f"{report.totals.files:,} ({_human(report.totals.bytes)})")
    not_parsed = sorted((s.value, n) for s, n in statuses.items() if s is not FileStatus.OK)
    if not_parsed:
        table.add_row("Not parsed", ", ".join(f"{n} {s.replace('_', ' ')}" for s, n in not_parsed))
    if reasons:
        skipped = sorted((r.value, n) for r, n in reasons.items())
        table.add_row("Skipped", ", ".join(f"{n} {r.replace('_', ' ')}" for r, n in skipped))

    console.print(f"[bold]DevLens[/bold] {report.tool.version}")
    console.print(table)
    console.print(
        "\n[dim]Structure, architecture and other analyses arrive in the next releases. "
        "Use --format json for the full report.[/dim]"
    )


def _human(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB"):
        if value < 1024:
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GB"


@app.command()
def info() -> None:
    """Show what this DevLens build can do."""
    console.print(f"[bold]DevLens[/bold] {__version__}")
    console.print("Available: safe ingestion of local folders and public Git repositories.")
    console.print("Analyzers (structure, technologies, architecture...) arrive from Day 3.")
