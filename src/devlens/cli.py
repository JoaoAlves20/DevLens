"""Command-line entry point (a thin adapter over :mod:`devlens.analyze`).

Output rules (D-033): the summary and the reports go to stdout; progress messages and errors go
to stderr, so ``devlens analyze ... --format json | jq`` always receives clean JSON.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Sequence
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer
from pydantic import ValidationError
from rich.console import Console, Group
from rich.markup import escape
from rich.table import Table
from rich.tree import Tree

from devlens import __version__
from devlens.analyze import DEFAULT_HISTORY, DEFAULT_LIMITS, MB, HistoryPeriod, analyze
from devlens.cache import ReportCache
from devlens.compare import Comparison, at_least, compare, to_json
from devlens.config import parse_size as _parse_size
from devlens.diagram import DiagramFormat, render
from devlens.errors import DevLensError
from devlens.health import grade_of
from devlens.report import (
    Architecture,
    Check,
    CheckStatus,
    Configuration,
    DependencyAnalysis,
    DirectoryStats,
    Duplication,
    FileEntry,
    FileStatus,
    Graph,
    Health,
    History,
    HistoryStatus,
    HygieneStatus,
    ImportKind,
    Report,
    Severity,
    Stack,
    Structure,
    TechnologyCategory,
)
from devlens.reports import render_html, render_markdown, render_sarif
from devlens.reports.common import AREA_LABELS
from devlens.reports.markdown import render_comparison
from devlens.server import DEFAULT_PORT

app = typer.Typer(
    name="devlens",
    help="Static engineering analysis for code repositories.",
    no_args_is_help=True,
    add_completion=False,
)
#: A century: what matters is that the date stays valid.
MAX_HISTORY_DAYS = 36_500
console = Console()
err_console = Console(stderr=True)


class OutputFormat(StrEnum):
    TEXT = "text"
    JSON = "json"
    MARKDOWN = "markdown"
    HTML = "html"
    SARIF = "sarif"


def _render_json(report: Report) -> str:
    return report.model_dump_json(indent=2) + "\n"


_RENDERERS: dict[OutputFormat, Callable[[Report], str]] = {
    OutputFormat.JSON: _render_json,
    OutputFormat.MARKDOWN: render_markdown,
    OutputFormat.HTML: render_html,
    OutputFormat.SARIF: render_sarif,
}
#: The format of each file name (D-103).
_EXTENSIONS = {
    ".json": OutputFormat.JSON,
    ".md": OutputFormat.MARKDOWN,
    ".markdown": OutputFormat.MARKDOWN,
    ".html": OutputFormat.HTML,
    ".htm": OutputFormat.HTML,
    ".sarif": OutputFormat.SARIF,
}


def parse_size(text: str) -> int:
    """``"500MB"`` -> bytes. Units are binary (1 MB = 1024² bytes); a bare number is bytes."""
    try:
        return _parse_size(text)
    except ValueError as error:
        message = str(error)
        raise typer.BadParameter(message[0].upper() + message[1:] + ".") from None


def parse_history(text: str) -> HistoryPeriod:
    """``"90"`` -> days of history; ``all`` and ``off`` are the whole history and none."""
    value = text.strip().lower()
    if value == "all":
        return "all"
    if value == "off":
        return None
    if value.isdecimal() and 1 <= int(value) <= MAX_HISTORY_DAYS:
        return int(value)
    raise typer.BadParameter(
        f"Use a number of days (1 to {MAX_HISTORY_DAYS}), 'all' or 'off'.", param_hint="--history"
    )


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


ConfigOption = Annotated[
    Path | None,
    typer.Option(
        "--config",
        "-c",
        help="Use this devlens.toml instead of the repository's own.",
        exists=True,
        dir_okay=False,
    ),
]
MaxSizeOption = Annotated[
    str | None,
    typer.Option(
        "--max-size",
        help=f"Largest repository accepted \\[default: {DEFAULT_LIMITS.max_repo_bytes // MB}MB].",
    ),
]
MaxFilesOption = Annotated[
    int | None,
    typer.Option(
        "--max-files", min=1, help=f"Most files accepted \\[default: {DEFAULT_LIMITS.max_files}]."
    ),
]
TimeoutOption = Annotated[
    int | None,
    typer.Option(
        "--timeout",
        min=1,
        help=f"Seconds allowed for cloning \\[default: {DEFAULT_LIMITS.timeout_seconds}].",
    ),
]
MaxFileSizeOption = Annotated[
    str | None,
    typer.Option(
        "--max-file-size",
        help=(
            "Larger files are listed but not parsed "
            f"\\[default: {DEFAULT_LIMITS.max_file_bytes // MB}MB]."
        ),
    ),
]

NoCacheOption = Annotated[
    bool,
    typer.Option(
        "--no-cache",
        help=(
            "Analyze a remote repository again even if this commit was analyzed before, and do "
            "not save the result."
        ),
    ),
]


def _run(
    source: str,
    config_file: Path | None,
    max_size: str | None,
    max_files: int | None,
    timeout: int | None,
    max_file_size: str | None,
    *,
    offline: bool,
    history: HistoryPeriod,
    no_cache: bool,
) -> Report:
    """Run the analysis; the limits typed on the command line win over any file (D-034)."""
    given = {
        "max_repo_bytes": parse_size(max_size) if max_size is not None else None,
        "max_files": max_files,
        "timeout_seconds": timeout,
        "max_file_bytes": parse_size(max_file_size) if max_file_size is not None else None,
    }
    chosen = {key: value for key, value in given.items() if value is not None}
    limits = DEFAULT_LIMITS.model_copy(update=chosen)
    cache = None if no_cache else ReportCache()
    try:
        with err_console.status("Starting...") as status:
            report = analyze(
                source,
                limits,
                explicit=chosen.keys(),
                config_file=config_file,
                offline=offline,
                history=history,
                cache=cache,
                progress=lambda m: status.update(f"{m}..."),
            )
    except DevLensError as error:
        err_console.print(f"[bold red]Error:[/bold red] {error}")
        raise typer.Exit(1) from None
    if cache and cache.reused:
        err_console.print(
            f"[dim]Same commit as the analysis of {cache.reused:%Y-%m-%d %H:%M} UTC, reused "
            "(--no-cache analyzes it again).[/dim]"
        )
    return report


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
            help=(
                "text: summary in the terminal (default). json: the full report. html: one page "
                "to open in a browser. markdown: a short summary. sarif: the findings, for "
                "GitHub code scanning and editors."
            ),
            case_sensitive=False,
        ),
    ] = None,
    output: Annotated[
        list[Path] | None,
        typer.Option(
            "--output",
            "-o",
            help=(
                "Write the report to this file (.json, .html, .md or .sarif). Repeat it for "
                "more formats of the same analysis."
            ),
            dir_okay=False,
        ),
    ] = None,
    config_file: ConfigOption = None,
    offline: Annotated[
        bool,
        typer.Option(
            "--offline",
            help=(
                "Do not look up vulnerabilities, latest versions and licenses online "
                "(package names and versions are sent to OSV.dev, PyPI, npm and RubyGems)."
            ),
        ),
    ] = False,
    history: Annotated[
        str,
        typer.Option(
            "--history",
            metavar="DAYS|all|off",
            help=(
                "Git history to read, in days before the analyzed commit: changes per file, "
                "authors and hotspots."
            ),
        ),
    ] = str(DEFAULT_HISTORY),
    max_size: MaxSizeOption = None,
    max_files: MaxFilesOption = None,
    timeout: TimeoutOption = None,
    max_file_size: MaxFileSizeOption = None,
    no_cache: NoCacheOption = False,
) -> None:
    """Analyze a repository and print a summary or write the report."""
    outputs = _resolve_outputs(output_format, output or [])
    report = _run(
        source,
        config_file,
        max_size,
        max_files,
        timeout,
        max_file_size,
        offline=offline,
        history=parse_history(history),
        no_cache=no_cache,
    )

    if outputs:
        for path, fmt in outputs:
            path.write_text(_RENDERERS[fmt](report), encoding="utf-8", newline="\n")
            err_console.print(f"Report written to [bold]{escape(str(path))}[/bold]")
    elif output_format in (None, OutputFormat.TEXT):
        _print_summary(report)
    else:
        # Bytes, so the report stays UTF-8 whatever the console encoding (cp1252 on Windows).
        typer.echo(_RENDERERS[output_format](report).encode("utf-8"), nl=False)


@app.command("diagram")
def diagram_command(
    source: Annotated[
        str,
        typer.Argument(
            help="A JSON report saved by `devlens analyze -o`, or what `analyze` accepts."
        ),
    ],
    diagram_format: Annotated[
        DiagramFormat,
        typer.Option(
            "--format",
            "-f",
            help="mermaid (GitHub, Markdown) or dot (Graphviz).",
            case_sensitive=False,
        ),
    ] = DiagramFormat.MERMAID,
    depth: Annotated[
        int | None,
        typer.Option(
            "--depth", min=1, help="Folder levels drawn \\[default: the most that fit 30 folders]."
        ),
    ] = None,
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Write the diagram to this file.", dir_okay=False),
    ] = None,
    config_file: ConfigOption = None,
    max_size: MaxSizeOption = None,
    max_files: MaxFilesOption = None,
    timeout: TimeoutOption = None,
    max_file_size: MaxFileSizeOption = None,
    no_cache: NoCacheOption = False,
) -> None:
    """Draw the architecture: folders, the imports between them, cycles and layers."""
    saved = Path(source)
    if saved.suffix.lower() == ".json" and saved.is_file():
        report = _load_report(saved)
    else:
        # A diagram shows nothing about the dependencies or the history: no reason to ask.
        report = _run(
            source,
            config_file,
            max_size,
            max_files,
            timeout,
            max_file_size,
            offline=True,
            history=None,
            no_cache=no_cache,
        )
    try:
        text = render(report, diagram_format, depth)
    except DevLensError as error:
        err_console.print(f"[bold red]Error:[/bold red] {error}")
        raise typer.Exit(1) from None
    if output:
        output.write_text(text, encoding="utf-8", newline="\n")
        err_console.print(f"Diagram written to [bold]{output}[/bold]")
    else:
        typer.echo(text.encode("utf-8"), nl=False)


def _load_report(path: Path) -> Report:
    try:
        return Report.model_validate_json(path.read_bytes())
    except ValidationError:
        err_console.print(
            f"[bold red]Error:[/bold red] {path} is not a report of this DevLens version "
            f"(schema {Report.model_fields['schema_version'].default}); run "
            "`devlens analyze ... -o report.json` again."
        )
        raise typer.Exit(1) from None


def _resolve_outputs(
    chosen: OutputFormat | None, outputs: Sequence[Path]
) -> list[tuple[Path, OutputFormat]]:
    """The format of each file, checked before the analysis: it can take a minute."""
    if outputs and chosen is OutputFormat.TEXT:
        raise typer.BadParameter(
            "The text summary cannot be written to a file.", param_hint="--format"
        )
    if len(outputs) > 1 and chosen is not None:
        raise typer.BadParameter(
            "With more than one file, the formats come from the file names.", param_hint="--format"
        )
    resolved = []
    for path in outputs:
        fmt = chosen or _EXTENSIONS.get(path.suffix.lower())
        if fmt is None:
            raise typer.BadParameter(
                f"{path.name}: use a .json, .html, .md or .sarif file name, or choose the "
                "format with --format.",
                param_hint="--output",
            )
        resolved.append((path, fmt))
    return resolved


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

    if report.structure and report.structure.main_language:
        lines = report.structure.lines
        table.add_row("Main language", report.structure.main_language)
        table.add_row(
            "Lines",
            f"{lines.code:,} code, {lines.comment:,} comment, {lines.blank:,} blank",
        )

    if report.stack and report.stack.dependencies:
        table.add_row("Dependencies", _dependencies(report.stack))
    if report.configuration:
        table.add_row("Configuration", _configuration(report.configuration))

    console.print(f"[bold]DevLens[/bold] {report.tool.version}")
    console.print(table)
    if report.health:
        _print_health(report.health)
    if report.stack and report.stack.technologies:
        _print_technologies(report.stack)
    if report.structure:
        _print_structure(report.structure)
    if report.graph and report.graph.nodes:
        _print_code(report.graph, report.files, report.architecture)
    if report.duplication and report.duplication.compared_lines:
        _print_duplication(report.duplication)
    if report.dependencies and (report.dependencies.packages or report.dependencies.unchecked):
        _print_dependencies(report.dependencies)
    if report.history:
        _print_history(report.history)
    _print_findings(report)
    console.print("\n[dim]Use -o report.html for a page with everything, or -o report.json.[/dim]")


_GRADE_STYLES = {"A": "green", "B": "green", "C": "yellow", "D": "yellow", "E": "red"}


def _print_health(health: Health) -> None:
    """Day 13: the score, what each area contributes and what was not measured."""
    title = "[bold]Health score[/bold]  "
    if health.score is None or health.grade is None:
        title += "[yellow]not available[/yellow]: only the project hygiene could be measured"
    else:
        style = _GRADE_STYLES[health.grade.value]
        title += f"[bold {style}]{health.score}/100 ({health.grade.value})[/bold {style}]"
        if health.partial:
            title += "  [yellow]partial: some areas were not measured[/yellow]"
    grid = Table.grid(padding=(0, 2))
    grid.add_column(style="bold")
    grid.add_column(justify="right")
    grid.add_column(style="dim", justify="right")
    grid.add_column(style="dim")
    for area in health.areas:
        if area.score is None:
            score = "[yellow]-[/yellow]"
        else:
            style = _GRADE_STYLES[grade_of(area.score).value]
            score = f"[{style}]{area.score}[/{style}]"
        grid.add_row(area.id.capitalize(), score, f"{area.weight}%", escape(area.detail))
    console.print()
    console.print(Group(title, grid))


def _configuration(configuration: Configuration) -> str:
    origin = {
        "default": "defaults (no devlens.toml)",
        "repository": "devlens.toml of the repository",
        "option": f"{configuration.path} (--config)",
    }[configuration.origin]
    names = " > ".join(layer.name for layer in configuration.layers)
    if configuration.layers_from == "rails":
        return f"{origin}; minimal Rails layers: {names}"
    if configuration.layers:
        return f"{origin}; layers: {names}"
    return origin


TOP_LANGUAGES = 8
TOP_FILES = 5
TREE_DEPTH = 2
TREE_CHILDREN = 8
_HYGIENE_LABELS = {
    "readme": "README",
    "license": "License",
    "tests": "Tests",
    "ci": "CI",
    "lockfile": "Lockfile",
    "docs": "Docs",
    "changelog": "Changelog",
    "contributing": "Contributing",
}
_HYGIENE_MARKS = {
    HygieneStatus.PRESENT: "[green]yes[/green]",
    HygieneStatus.MISSING: "[red]missing[/red]",
    HygieneStatus.NOT_APPLICABLE: "[dim]n/a[/dim]",
}
_SEVERITY_STYLES = {
    Severity.INFO: "dim",
    Severity.LOW: "cyan",
    Severity.MEDIUM: "yellow",
    Severity.HIGH: "red",
    Severity.CRITICAL: "bold red",
}


_CATEGORY_LABELS = {
    TechnologyCategory.FRAMEWORK: "Frameworks",
    TechnologyCategory.LIBRARY: "Libraries",
    TechnologyCategory.DATABASE: "Databases",
    TechnologyCategory.TESTING: "Testing",
    TechnologyCategory.QUALITY: "Code quality",
    TechnologyCategory.BUILD: "Build",
    TechnologyCategory.PACKAGE_MANAGER: "Packages",
    TechnologyCategory.CI: "CI",
    TechnologyCategory.CONTAINER: "Containers",
    TechnologyCategory.INFRASTRUCTURE: "Infrastructure",
}


def _dependencies(stack: Stack) -> str:
    scopes = Counter(d.scope.value for d in stack.dependencies)
    manifests = len({d.manifest for d in stack.dependencies})
    detail = ", ".join(f"{n} {scope}" for scope, n in sorted(scopes.items()))
    return f"{len(stack.dependencies):,} declared ({detail}) in {_plural(manifests, 'manifest')}"


def _print_technologies(stack: Stack) -> None:
    grid = Table.grid(padding=(0, 2))
    grid.add_column(style="bold")
    grid.add_column()
    for category, label in _CATEGORY_LABELS.items():
        names = [
            f"{t.name} [dim]{t.version}[/dim]" if t.version else t.name
            for t in stack.technologies
            if t.category is category
        ]
        if names:
            grid.add_row(label, ", ".join(names))
    console.print()
    console.print(Group("[bold]Technologies[/bold]", grid))


def _print_structure(structure: Structure) -> None:
    if structure.languages:
        total = structure.lines.code or 1
        languages = Table(title="Languages", title_justify="left", title_style="bold")
        for name in ("Language", "Files", "Code", "Comment", "Blank", "Share"):
            languages.add_column(name, justify="left" if name == "Language" else "right")
        for stats in structure.languages[:TOP_LANGUAGES]:
            languages.add_row(
                stats.name,
                f"{stats.files:,}",
                f"{stats.lines.code:,}",
                f"{stats.lines.comment:,}",
                f"{stats.lines.blank:,}",
                f"{stats.lines.code / total:.1%}",
            )
        hidden = len(structure.languages) - TOP_LANGUAGES
        if hidden > 0:
            languages.caption = f"and {hidden} more"
        console.print()
        console.print(languages)

    if structure.largest_files:
        largest = Table(title="Largest files", title_justify="left", title_style="bold")
        largest.add_column("File")
        largest.add_column("Language")
        largest.add_column("Code", justify="right")
        for ranked in structure.largest_files[:TOP_FILES]:
            largest.add_row(ranked.path, ranked.language, f"{ranked.code_lines:,}")
        console.print()
        console.print(largest)

    console.print()
    console.print(_tree(structure.directories))

    hygiene = Table.grid(padding=(0, 2))
    hygiene.add_column(style="bold")
    hygiene.add_column()
    hygiene.add_column(style="dim")
    for check in structure.hygiene:
        hygiene.add_row(
            _HYGIENE_LABELS[check.id], _HYGIENE_MARKS[check.status], ", ".join(check.evidence[:3])
        )
    console.print()
    console.print(Group("[bold]Project hygiene[/bold]", hygiene))


def _tree(directories: list[DirectoryStats]) -> Tree:
    """Folders up to :data:`TREE_DEPTH` levels, the ones with the most code first."""
    children: dict[str, list[DirectoryStats]] = {}
    root: DirectoryStats | None = None
    for directory in directories:
        if directory.path == ".":
            root = directory
            continue
        parent = directory.path.rpartition("/")[0] or "."
        children.setdefault(parent, []).append(directory)

    def label(directory: DirectoryStats, name: str) -> str:
        files = _plural(directory.files, "file")
        return f"[bold]{name}[/bold] [dim]{files}, {directory.code_lines:,} lines of code[/dim]"

    tree = Tree(label(root, ".") if root else ".")

    def add(node: Tree, path: str, depth: int) -> None:
        if depth > TREE_DEPTH:
            return
        kids = sorted(children.get(path, []), key=lambda d: (-d.code_lines, -d.files, d.path))
        for kid in kids[:TREE_CHILDREN]:
            add(node.add(label(kid, kid.path.rpartition("/")[2] + "/")), kid.path, depth + 1)
        if len(kids) > TREE_CHILDREN:
            node.add(f"[dim]... {len(kids) - TREE_CHILDREN} more folders[/dim]")

    add(tree, ".", 1)
    return tree


def _print_code(graph: Graph, files: list[FileEntry], architecture: Architecture | None) -> None:
    """Days 5 - 8: the import graph, cycles, blast radius and the most complex functions."""
    kinds = Counter(e.kind for e in graph.external)
    functions = [
        (fn.complexity, path, fn.name, fn.line)
        for path, fns in ((f.path, f.functions) for f in files)
        if fns
        for fn in fns
    ]
    grid = Table.grid(padding=(0, 2))
    grid.add_column(style="bold")
    grid.add_column()
    grid.add_row(
        "Modules", f"{len(graph.nodes):,} parsed, {_plural(len(graph.edges), 'import edge')}"
    )
    grid.add_row("Functions", f"{len(functions):,}")
    external = ", ".join(
        f"{kinds[kind]:,} {label}"
        for kind, label in (
            (ImportKind.STDLIB, "standard library"),
            (ImportKind.THIRD_PARTY, "third-party"),
            (ImportKind.UNRESOLVED, "[yellow]unresolved[/yellow]"),
        )
        if kinds[kind]
    )
    if external:
        grid.add_row("External imports", external)
    if architecture is not None:
        cycles = architecture.cycles
        grid.add_row(
            "Cycles",
            (
                f"[yellow]{len(cycles):,}[/yellow] ("
                + ", ".join(_plural(len(c.files), "file") for c in cycles[:3])
                + (", ..." if len(cycles) > 3 else "")
                + ")"
            )
            if cycles
            else "none",
        )
    console.print()
    console.print(Group("[bold]Code[/bold]", grid))

    if architecture is not None:
        _print_blast_radius(architecture)

    complex_functions = sorted(functions, key=lambda f: (-f[0], f[1], f[3]))[:TOP_FILES]
    if complex_functions:
        table = Table(title="Most complex functions", title_justify="left", title_style="bold")
        table.add_column("Function")
        table.add_column("File")
        table.add_column("Complexity", justify="right")
        for complexity, path, name, line in complex_functions:
            table.add_row(name, f"{path}:{line}", str(complexity))
        console.print()
        console.print(table)


def _print_blast_radius(architecture: Architecture) -> None:
    """Day 8 (D-066): the files whose change reaches the most other files."""
    ranked = sorted(
        (m for m in architecture.files if m.dependents),
        key=lambda m: (-m.dependents, -m.fan_in, m.path),
    )[:TOP_FILES]
    if not ranked:
        return
    table = Table(title="Widest blast radius", title_justify="left", title_style="bold")
    table.add_column("File")
    table.add_column("Imported by", justify="right")
    table.add_column("Reaches", justify="right")
    table.add_column("Depth", justify="right")
    for m in ranked:
        table.add_row(
            m.path, _plural(m.fan_in, "file"), _plural(m.dependents, "file"), str(m.depth)
        )
    console.print()
    console.print(table)


def _print_duplication(duplication: Duplication) -> None:
    """Day 10 (D-081): how much code is repeated and the largest copies."""
    clones = duplication.clones
    console.print()
    if not clones:
        console.print("[bold]Duplication[/bold]  none found")
        return
    console.print(
        f"[bold]Duplication[/bold]  {duplication.ratio:.1%} of the code "
        f"({duplication.duplicated_lines:,} of {duplication.compared_lines:,} lines), "
        f"{_plural(len(clones), 'repeated block')}"
    )
    table = Table()
    table.add_column("Lines", justify="right")
    table.add_column("Copies", justify="right")
    table.add_column("Names")
    table.add_column("Where")
    for clone in clones[:TOP_FILES]:
        first, second = clone.locations[:2]
        table.add_row(
            str(clone.lines),
            str(len(clone.locations)),
            "renamed" if clone.renamed else "same",
            f"{first.path}:{first.line}\n{second.path}:{second.line}",
        )
    console.print(table)


def _print_dependencies(analysis: DependencyAnalysis) -> None:
    """Day 11: what is known about the exact versions in use, and what was not checked."""
    packages = analysis.packages
    direct = [p for p in packages if p.direct]
    vulnerable = [p for p in packages if p.vulnerabilities]
    grid = Table.grid(padding=(0, 2))
    grid.add_column(style="bold")
    grid.add_column()
    grid.add_row(
        "Packages",
        f"{len(packages):,} exact versions ({len(direct):,} direct)" if packages else "0",
    )
    if packages:
        severities = Counter(p.vulnerabilities[0].severity for p in vulnerable)
        counts = ", ".join(
            f"[{_SEVERITY_STYLES[s]}]{severities[s]} {s.value}[/{_SEVERITY_STYLES[s]}]"
            for s in reversed(Severity)
            if severities[s]
        )
        found = f"{_plural(len(vulnerable), 'package')} ({counts})" if vulnerable else "none known"
        grid.add_row("Vulnerable", _checked(analysis.vulnerabilities, found))
        updates = Counter(p.update.value for p in direct if p.update)
        outdated = ", ".join(
            f"{updates[kind]} {kind}" for kind in ("major", "minor", "patch") if updates[kind]
        )
        grid.add_row("Outdated", _checked(analysis.registries, outdated or "none"))
        if analysis.registries.status is not CheckStatus.OFFLINE:
            licenses = Counter(p.license or "unknown" for p in direct).most_common()
            shown = ", ".join(f"{n} {escape(name)}" for name, n in licenses[:TOP_FILES])
            hidden = len(licenses) - TOP_FILES
            grid.add_row(
                "Licenses",
                _checked(
                    analysis.registries, shown + (f" and {hidden} more" if hidden > 0 else "")
                ),
            )
    if analysis.unchecked:
        reasons = Counter(u.reason.value.replace("_", " ") for u in analysis.unchecked)
        detail = ", ".join(f"{n} {reason}" for reason, n in sorted(reasons.items()))
        grid.add_row("Not checked", f"[yellow]{len(analysis.unchecked):,}[/yellow] ({detail})")
    console.print()
    console.print(Group("[bold]Dependencies[/bold]", grid))

    if vulnerable:
        order = list(Severity)
        worst = sorted(
            vulnerable,
            key=lambda p: (-order.index(p.vulnerabilities[0].severity), not p.direct, p.name),
        )
        table = Table(title="Vulnerable packages", title_justify="left", title_style="bold")
        table.add_column("Package")
        table.add_column("Severity")
        table.add_column("Used")
        table.add_column("Worst vulnerability")
        for package in worst[:TOP_FILES]:
            top = package.vulnerabilities[0]
            style = _SEVERITY_STYLES[top.severity]
            table.add_row(
                escape(f"{package.name} {package.version}"),
                f"[{style}]{top.severity.value}[/{style}]",
                "directly" if package.direct else "transitively",
                escape(f"{top.summary or top.id}"),
            )
        console.print()
        console.print(table)


def _print_history(history: History) -> None:
    """Day 12: how active the repository was, and the files that change a lot and are complex."""
    console.print()
    if history.status is HistoryStatus.FAILED:
        problem = escape(history.problem or "unknown problem")
        console.print(f"[bold]History[/bold]  [yellow]not read[/yellow]: {problem}")
        return
    period = f"since {history.since:%Y-%m-%d}" if history.since else "whole history"
    bots = f", and {history.bot_commits:,} of bots left out" if history.bot_commits else ""
    console.print(
        f"[bold]History[/bold]  {period}: {_plural(history.commits, 'commit')} by "
        f"{_plural(history.authors, 'author')}{bots}"
    )
    if history.problem:
        console.print(f"  [yellow]incomplete: {escape(history.problem)}[/yellow]")
    spots = [s for s in history.hotspots if s.commits > 1][:TOP_FILES]
    if not spots:
        return
    by_path = {f.path: f for f in history.files}
    table = Table(title="Hotspots", title_justify="left", title_style="bold")
    table.add_column("File")
    table.add_column("Commits", justify="right")
    table.add_column("Complexity", justify="right")
    table.add_column("Main author")
    for spot in spots:
        file = by_path[spot.path]
        top = file.top_authors[0]
        others = f", {_plural(file.authors - 1, 'other')}" if file.authors > 1 else ""
        table.add_row(
            escape(spot.path),
            str(spot.commits),
            str(spot.max_complexity),
            escape(f"{top.name} {top.share:.0%}{others}"),
        )
    console.print(table)


def _checked(check: Check, result: str) -> str:
    """``result``, unless the check was not done: "none" must mean that somebody looked."""
    if check.status is CheckStatus.COMPLETE:
        return result
    if check.status is CheckStatus.OFFLINE:
        return "[yellow]not checked[/yellow] (--offline)"
    problem = escape(check.problem or "unknown problem")
    if check.status is CheckStatus.FAILED:
        return f"[yellow]not checked[/yellow]: {problem}"
    return f"{result} [yellow](incomplete: {problem})[/yellow]"


def _print_findings(report: Report) -> None:
    if not report.findings:
        return
    order = list(Severity)
    findings = sorted(
        report.findings, key=lambda f: (-order.index(f.severity), f.rule_id, f.message)
    )
    console.print()
    console.print(f"[bold]Findings[/bold] ({len(findings)})")
    for finding in findings[:10]:
        style = _SEVERITY_STYLES[finding.severity]
        console.print(
            f"  [{style}]{finding.severity.value:<8}[/{style}] {finding.rule_id}  "
            f"[dim]{escape(finding.message)}[/dim]"
        )
    if len(findings) > 10:
        console.print(f"  [dim]... {len(findings) - 10} more in the HTML and JSON reports[/dim]")


def _plural(count: int, word: str) -> str:
    return f"{count:,} {word}" if count == 1 else f"{count:,} {word}s"


def _human(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB"):
        if value < 1024:
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GB"


class CompareFormat(StrEnum):
    TEXT = "text"
    MARKDOWN = "markdown"
    JSON = "json"


@app.command("compare")
def compare_command(
    base: Annotated[
        Path,
        typer.Argument(
            help="The JSON report of the base: the commit the change starts from.",
            exists=True,
            dir_okay=False,
        ),
    ],
    head: Annotated[
        Path,
        typer.Argument(help="The JSON report with the change.", exists=True, dir_okay=False),
    ],
    output_format: Annotated[
        CompareFormat,
        typer.Option(
            "--format",
            "-f",
            help=(
                "text: a summary in the terminal. markdown: for a pull request comment. "
                "json: for scripts."
            ),
            case_sensitive=False,
        ),
    ] = CompareFormat.TEXT,
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Write the Markdown to this file.", dir_okay=False),
    ] = None,
    fail_on: Annotated[
        Severity | None,
        typer.Option(
            "--fail-on",
            help="Exit with 1 when the change adds a finding this severe or more.",
            case_sensitive=False,
        ),
    ] = None,
) -> None:
    """Compare two reports: the change in the health score, new and resolved findings."""
    comparison = compare(_load_report(base), _load_report(head))
    if output:
        output.write_text(render_comparison(comparison), encoding="utf-8", newline="\n")
        err_console.print(f"Comparison written to [bold]{escape(str(output))}[/bold]")
    elif output_format is CompareFormat.MARKDOWN:
        typer.echo(render_comparison(comparison).encode("utf-8"), nl=False)
    elif output_format is CompareFormat.JSON:
        typer.echo(to_json(comparison).encode("utf-8"), nl=False)
    else:
        _print_comparison(comparison)
    if fail_on is not None:
        failing = at_least(comparison.new, fail_on)
        if failing:
            err_console.print(
                f"[bold red]{_plural(len(failing), 'new finding')} {fail_on.value} or more "
                "severe.[/bold red]"
            )
            raise typer.Exit(1)


def _print_comparison(comparison: Comparison) -> None:
    before, after, change = comparison.before, comparison.after, comparison.change
    if after is None:
        console.print("[bold]Health score[/bold]  not available")
    elif before is None:
        console.print(f"[bold]Health score[/bold]  {after}  [dim](the base has none)[/dim]")
    elif change is None:
        console.print(
            f"[bold]Health score[/bold]  {before} → {after}  "
            "[dim](not compared: the two measured different areas)[/dim]"
        )
    else:
        style = "green" if change > 0 else "red" if change < 0 else "dim"
        console.print(
            f"[bold]Health score[/bold]  {before} → {after}  [{style}]({change:+d})[/{style}]"
        )
    for area in comparison.areas:
        if area.change:
            style = "green" if area.change > 0 else "red"
            console.print(
                f"  {AREA_LABELS[area.id]:<14} {area.before} → {area.after}  "
                f"[{style}]({area.change:+d})[/{style}]"
            )
    console.print()
    console.print(f"[bold]New findings[/bold] ({len(comparison.new)})")
    for finding in comparison.new[:10]:
        style = _SEVERITY_STYLES[finding.severity]
        where = f"  [dim]{escape(finding.location.path)}[/dim]" if finding.location else ""
        console.print(
            f"  [{style}]{finding.severity.value:<8}[/{style}] {finding.rule_id}  "
            f"{escape(finding.message)}{where}"
        )
    if len(comparison.new) > 10:
        console.print(f"  [dim]... {len(comparison.new) - 10} more[/dim]")
    console.print(f"[bold]Resolved[/bold] {len(comparison.resolved)}")


@app.command("serve")
def serve_command(
    port: Annotated[
        int,
        typer.Option("--port", "-p", min=0, max=65535, help="Port to use; 0 for any free one."),
    ] = DEFAULT_PORT,
    no_browser: Annotated[
        bool, typer.Option("--no-browser", help="Do not open the browser.")
    ] = False,
) -> None:
    """Open the local web UI: analyze and keep the reports, only on this computer."""
    # Only this command needs the web server, and importing it takes a while.
    from devlens.server.run import serve

    def ready(address: str) -> None:
        err_console.print(f"DevLens is running at [bold]{address}[/bold] (Ctrl+C stops it).")

    try:
        serve(port, open_browser=not no_browser, ready=ready)
    except KeyboardInterrupt:
        pass
    except DevLensError as error:
        err_console.print("[bold red]Error:[/bold red]", escape(str(error)))
        raise typer.Exit(1) from None


@app.command()
def info() -> None:
    """Show what this DevLens build can do."""
    console.print(f"[bold]DevLens[/bold] {__version__}")
    console.print("Available: safe ingestion of local folders and public Git repositories.")
    console.print("Analyzers:")
    console.print("  structure: languages, lines of code, folders, largest files, hygiene")
    console.print("  stack: declared dependencies, frameworks, tools, CI and containers")
    console.print("  code: import graph, functions and complexity (Python, JS/TS, Ruby)")
    console.print("  architecture: cycles, coupling, instability, god modules, blast radius,")
    console.print("    layer rules (devlens.toml)")
    console.print("  rails: end-of-life versions, fat controllers and models, complex actions")
    console.print("  diagram: Mermaid and Graphviz architecture diagrams")
    console.print("  duplication: copied code, also with renamed identifiers")
    console.print("  dependencies: known vulnerabilities (OSV.dev), outdated packages, licenses")
    console.print("  history: changes per file, authors and hotspots from the Git history")
    console.print("  health: a score from 0 to 100, from five areas")
    console.print("Reports: JSON, HTML, Markdown and SARIF.")
    console.print("Web UI: devlens serve (only on this computer).")
