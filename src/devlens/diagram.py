"""Architecture diagrams from a report, as Mermaid or Graphviz DOT text (Day 9, D-075, D-076).

One node per folder and one arrow per pair of folders, with the number of file imports between
them. By default the top-level folders are opened, the one with the most imports first, while
the diagram keeps at most :data:`MAX_NODES` nodes, so ``app/models`` and ``app/controllers``
show up while ``db/`` (migrations import nothing) stays one node; test folders are never opened.
``--depth N`` cuts every path at ``N`` folders instead.

The layers of the configuration are drawn as groups; arrows that close a cycle (D-063) are
red and arrows that break a layer rule (D-069) are dashed orange.

The text is all DevLens produces: render DOT with Graphviz (``dot -Tsvg``) and Mermaid on
GitHub, in a Markdown file, or with the Mermaid CLI. Nothing is installed or run.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import PurePosixPath

from devlens.architecture import layer_of
from devlens.errors import DevLensError
from devlens.report import Layer, Report
from devlens.structure.hygiene import is_test_path

#: The automatic depth is the deepest that keeps at most this many folders.
MAX_NODES = 30
CYCLE_COLOR = "#e5534b"
VIOLATION_COLOR = "#d29922"


class DiagramFormat(StrEnum):
    MERMAID = "mermaid"
    DOT = "dot"


class DiagramError(DevLensError):
    """The report has nothing to draw."""


@dataclass
class _Arrow:
    imports: int = 0
    cycle: bool = False
    violation: bool = False


@dataclass
class _Diagram:
    #: ``None`` when the folders were opened automatically.
    depth: int | None
    #: Folder -> number of graph files in it.
    nodes: dict[str, int]
    arrows: dict[tuple[str, str], _Arrow]
    #: Layer index -> folders entirely inside that layer.
    groups: dict[int, list[str]] = field(default_factory=dict)
    layers: list[Layer] = field(default_factory=list)


def render(report: Report, fmt: DiagramFormat, depth: int | None = None) -> str:
    diagram = build(report, depth)
    return _mermaid(report, diagram) if fmt is DiagramFormat.MERMAID else _dot(report, diagram)


def build(report: Report, depth: int | None = None) -> _Diagram:
    graph = report.graph
    if graph is None or not graph.nodes:
        raise DiagramError("The report has no import graph to draw (no supported source files).")
    group = (
        {path: folder(path, depth) for path in graph.nodes}
        if depth is not None
        else auto_groups(graph.nodes, _degrees(report))
    )

    nodes: Counter[str] = Counter(group.values())
    components = {
        path: index
        for index, cycle in enumerate(report.architecture.cycles if report.architecture else [])
        for path in cycle.files
    }
    layers = report.configuration.layers if report.configuration else []
    layer = {path: layer_of(path, layers) for path in graph.nodes} if layers else {}

    arrows: dict[tuple[str, str], _Arrow] = defaultdict(_Arrow)
    for edge in graph.edges:
        source, target = group[edge.source], group[edge.target]
        if source == target:
            continue
        arrow = arrows[(source, target)]
        arrow.imports += 1
        runtime = not all(ref.type_only for ref in edge.imports)
        same_cycle = components.get(edge.source, -1) == components.get(edge.target, -2)
        arrow.cycle |= runtime and same_cycle
        above, below = layer.get(edge.target), layer.get(edge.source)
        arrow.violation |= above is not None and below is not None and above < below

    members: dict[str, set[int | None]] = defaultdict(set)
    for path in graph.nodes:
        members[group[path]].add(layer.get(path))
    groups: dict[int, list[str]] = defaultdict(list)
    for name in sorted(nodes):
        # A folder is drawn inside a layer only when all its files belong to that layer.
        if len(members[name]) == 1 and (only := next(iter(members[name]))) is not None:
            groups[only].append(name)
    return _Diagram(depth, dict(nodes), dict(arrows), dict(groups), list(layers))


def _degrees(report: Report) -> Counter[str]:
    """Imports in and out of every file: where the architecture is."""
    degrees: Counter[str] = Counter()
    for edge in report.graph.edges if report.graph else []:
        degrees[edge.source] += 1
        degrees[edge.target] += 1
    return degrees


def auto_groups(paths: list[str], degrees: Counter[str] | None = None) -> dict[str, str]:
    """The folder node of every file: start from the top-level folders and open the one with
    the most imports (``degrees``), then the next, while the diagram keeps at most
    :data:`MAX_NODES` nodes. A folder that does not fit is skipped and the others are still
    tried; a folder holding only tests is never opened."""
    weight = degrees or Counter()
    group = {path: folder(path, 1) for path in paths}
    closed: set[str] = set()
    while True:
        sizes = Counter(group.values())
        imports: Counter[str] = Counter()
        for path, name in group.items():
            imports[name] += weight[path]
        opened = False
        for name in sorted(sizes, key=lambda n: (-imports[n], -sizes[n], n)):
            if name in closed:
                continue
            level = 0 if name == "." else len(PurePosixPath(name).parts)
            inside = [p for p, g in group.items() if g == name]
            children = {p: folder(p, level + 1) for p in inside}
            distinct = set(children.values())
            # Nothing below it to open; a single subfolder is still opened (same node count).
            if all(is_test_path(p) for p in inside) or distinct == {name}:
                closed.add(name)
                continue
            if len(sizes) - 1 + len(distinct) > MAX_NODES:
                closed.add(name)
                continue
            group.update(children)
            opened = True
            break
        if not opened:
            return group


def folder(path: str, depth: int) -> str:
    """The folder of ``path`` cut to ``depth`` levels; ``"."`` for files at the root."""
    parts = PurePosixPath(path).parts[:-1][:depth]
    return "/".join(parts) or "."


def _title(report: Report, diagram: _Diagram) -> str:
    commit = f" @ {report.source.commit[:12]}" if report.source.commit else ""
    scope = (
        f"folders up to depth {diagram.depth}"
        if diagram.depth is not None
        else f"folders opened to fit {MAX_NODES} nodes"
    )
    return f"DevLens {report.tool.version}: {report.source.location}{commit}, {scope}"


def _label(name: str, files: int) -> tuple[str, str]:
    return name, f"{files} file" if files == 1 else f"{files} files"


# ---------------------------------------------------------------------------------- Mermaid


def _mermaid(report: Report, diagram: _Diagram) -> str:
    ids = {name: f"n{i}" for i, name in enumerate(sorted(diagram.nodes))}
    lines = [
        f"%% {_title(report, diagram)}",
        "%% Red arrows close a cycle; dashed orange arrows break a layer rule.",
        "flowchart TB",
    ]

    def node(name: str, indent: str) -> str:
        title, count = _label(name, diagram.nodes[name])
        return f'{indent}{ids[name]}["{_escape(title)}<br/><small>{count}</small>"]'

    grouped = {name for names in diagram.groups.values() for name in names}
    for index in sorted(diagram.groups):
        lines.append(f'  subgraph layer{index}["{_escape(diagram.layers[index].name)}"]')
        lines += [node(name, "    ") for name in diagram.groups[index]]
        lines.append("  end")
    lines += [node(name, "  ") for name in sorted(diagram.nodes) if name not in grouped]

    styles = []
    for number, ((source, target), arrow) in enumerate(sorted(diagram.arrows.items())):
        link = "-.->" if arrow.violation else "-->"
        lines.append(f"  {ids[source]} {link}|{arrow.imports}| {ids[target]}")
        if arrow.cycle:
            styles.append(f"  linkStyle {number} stroke:{CYCLE_COLOR},stroke-width:2px")
        elif arrow.violation:
            styles.append(f"  linkStyle {number} stroke:{VIOLATION_COLOR},stroke-width:2px")
    return "\n".join(lines + styles) + "\n"


def _escape(text: str) -> str:
    return text.replace('"', "#quot;")


# -------------------------------------------------------------------------------- Graphviz


def _dot(report: Report, diagram: _Diagram) -> str:
    ids = {name: f"n{i}" for i, name in enumerate(sorted(diagram.nodes))}
    lines = [
        f"// {_title(report, diagram)}",
        "// Red arrows close a cycle; dashed orange arrows break a layer rule.",
        "digraph devlens {",
        "  rankdir=TB;",
        '  node [shape=box, style=rounded, fontname="Helvetica"];',
        '  edge [fontname="Helvetica", fontsize=10];',
    ]

    def node(name: str, indent: str) -> str:
        title, count = _label(name, diagram.nodes[name])
        return f'{indent}{ids[name]} [label="{_quote(title)}\\n{count}"];'

    grouped = {name for names in diagram.groups.values() for name in names}
    for index in sorted(diagram.groups):
        lines.append(f"  subgraph cluster_{index} {{")
        lines.append(f'    label="{_quote(diagram.layers[index].name)}";')
        lines += [node(name, "    ") for name in diagram.groups[index]]
        lines.append("  }")
    lines += [node(name, "  ") for name in sorted(diagram.nodes) if name not in grouped]

    for (source, target), arrow in sorted(diagram.arrows.items()):
        attributes = [f'label="{arrow.imports}"']
        if arrow.cycle or arrow.violation:
            color = CYCLE_COLOR if arrow.cycle else VIOLATION_COLOR
            attributes += [f'color="{color}"', "penwidth=2"]
        if arrow.violation:
            attributes.append("style=dashed")
        lines.append(f"  {ids[source]} -> {ids[target]} [{', '.join(attributes)}];")
    lines.append("}")
    return "\n".join(lines) + "\n"


def _quote(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"')


__all__ = ["MAX_NODES", "DiagramError", "DiagramFormat", "auto_groups", "folder", "render"]
