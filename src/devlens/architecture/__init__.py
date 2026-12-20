"""Architecture analysis (Day 8): metrics and findings computed from the import graph.

- **Coupling** of every file and folder: fan-in, fan-out and instability (Robert C. Martin's
  ``I = Ce / (Ca + Ce)``); a folder counts only the imports that cross its boundary.
- **Blast radius** (D-066): how many files depend on a file, directly or through others, and
  how far away the farthest one is. Only the numbers are kept: the list of a file's dependents
  can always be computed from ``graph``.
- **Cycles** (D-063): one per strongly connected component, with its shortest circle as
  evidence. Type-only imports are left out (D-064): they are not loaded when the program runs.
- **Complexity** per file, from the functions of each file (D-048, D-054, D-058).

- **Layers** (Day 9, D-069): with layers listed top first, a file may import the layers
  below its own, never the ones above.

Findings: ``architecture.cycle`` (D-063), ``architecture.god-module`` (D-067),
``code.complex-function`` (D-068) and ``architecture.layer-violation`` (D-069). Thresholds come
from ``devlens.toml`` (D-071).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from pathlib import PurePosixPath

import networkx as nx

from devlens.code.graph import build_graph
from devlens.config import matcher
from devlens.report import (
    Architecture,
    ComplexFunctionThresholds,
    Cycle,
    FileEntry,
    FileMetrics,
    Finding,
    FolderMetrics,
    GodModuleThresholds,
    Graph,
    Layer,
    Location,
    Severity,
    Thresholds,
)
from devlens.structure.hygiene import is_test_path

#: A cycle of this many files or more is ``high`` instead of ``medium`` (D-063).
LARGE_CYCLE = 10
#: Files that re-export a package and define nothing: hubs by design, never god modules.
_BARREL_NAMES = frozenset(
    {"__init__.py", "index.js", "index.mjs", "index.cjs", "index.jsx", "index.ts", "index.mts"}
    | {"index.cts", "index.tsx"}
)


def analyze_architecture(
    files: Sequence[FileEntry],
    graph: Graph,
    thresholds: Thresholds | None = None,
    layers: Sequence[Layer] = (),
) -> tuple[Architecture, list[Finding]]:
    limits = thresholds or Thresholds()
    digraph = build_graph(graph)
    dependents, depths = _blast_radius(digraph)
    functions = {entry.path: entry.functions or [] for entry in files}

    metrics = []
    for path in graph.nodes:
        fan_in, fan_out = digraph.in_degree(path), digraph.out_degree(path)
        complexities = [fn.complexity for fn in functions.get(path, [])]
        metrics.append(
            FileMetrics(
                path=path,
                fan_in=fan_in,
                fan_out=fan_out,
                instability=_instability(fan_in, fan_out),
                functions=len(complexities),
                complexity=sum(complexities),
                max_complexity=max(complexities, default=0),
                dependents=dependents[path],
                depth=depths[path],
            )
        )

    cycles = _cycles(build_graph(graph, runtime_only=True))
    architecture = Architecture(files=metrics, folders=_folders(digraph), cycles=cycles)
    findings = [
        *_cycle_findings(cycles, graph),
        *_god_module_findings(metrics, digraph, limits.god_module),
        *_complexity_findings(files, limits.complex_function),
        *_layer_findings(graph, layers),
    ]
    return architecture, findings


def _instability(fan_in: int, fan_out: int) -> float | None:
    total = fan_in + fan_out
    return round(fan_out / total, 3) if total else None


# ---------------------------------------------------------------------------------- blast radius


def _blast_radius(digraph: nx.DiGraph[str]) -> tuple[dict[str, int], dict[str, int]]:
    """For every file, how many files depend on it and the distance of the farthest one.

    ``reach[v]`` is the set of files at most ``k`` imports away from ``v`` (as bits of an int),
    grown one level per round from the files that import ``v`` until nothing changes: the cost
    is (longest distance) x (edges), not (files) x (edges) as with one search per file.
    """
    nodes = list(digraph.nodes)
    index = {node: i for i, node in enumerate(nodes)}
    importers = [[index[u] for u in digraph.predecessors(node)] for node in nodes]
    own = [~(1 << i) for i in range(len(nodes))]
    reach = [0] * len(nodes)
    for i, sources in enumerate(importers):
        for u in sources:
            reach[i] |= 1 << u
    depth = [1 if bits else 0 for bits in reach]
    level = 1
    changed = True
    while changed:
        level += 1
        changed = False
        grown = list(reach)
        for i, sources in enumerate(importers):
            bits = reach[i]
            for u in sources:
                bits |= reach[u]
            bits &= own[i]
            if bits != reach[i]:
                grown[i] = bits
                depth[i] = level
                changed = True
        reach = grown
    return (
        {node: reach[i].bit_count() for i, node in enumerate(nodes)},
        {node: depth[i] for i, node in enumerate(nodes)},
    )


# --------------------------------------------------------------------------------------- folders


def _folders(digraph: nx.DiGraph[str]) -> list[FolderMetrics]:
    files: dict[str, int] = defaultdict(int)
    fan_in: dict[str, set[str]] = defaultdict(set)
    fan_out: dict[str, set[str]] = defaultdict(set)
    for node in digraph.nodes:
        for folder in _folders_of(node):
            files[folder] += 1
    for source, target in digraph.edges:
        inside_source, inside_target = set(_folders_of(source)), set(_folders_of(target))
        for folder in inside_target - inside_source:
            fan_in[folder].add(source)
        for folder in inside_source - inside_target:
            fan_out[folder].add(target)
    return [
        FolderMetrics(
            path=folder,
            files=count,
            fan_in=len(fan_in[folder]),
            fan_out=len(fan_out[folder]),
            instability=_instability(len(fan_in[folder]), len(fan_out[folder])),
        )
        for folder, count in sorted(files.items())
    ]


def _folders_of(path: str) -> list[str]:
    return [str(parent) for parent in PurePosixPath(path).parents]


# ---------------------------------------------------------------------------------------- cycles


def _cycles(digraph: nx.DiGraph[str]) -> list[Cycle]:
    cycles = [
        Cycle(files=sorted(component), shortest=_shortest_cycle(digraph, component))
        for component in nx.strongly_connected_components(digraph)
        if len(component) > 1
    ]
    return sorted(cycles, key=lambda c: (-len(c.files), c.files[0]))


def _shortest_cycle(digraph: nx.DiGraph[str], component: set[str]) -> list[str]:
    """The shortest circle inside ``component``; among equal ones, the one starting at the first
    file by path. A search from each file stops before the length of the best circle so far."""
    best: list[str] = []
    for start in sorted(component):
        limit = len(best) - 1 if best else len(component)
        parent: dict[str, str | None] = {start: None}
        frontier, distance, closing = [start], 0, None
        while frontier and distance < limit and closing is None:
            distance += 1
            following = []
            for node in frontier:
                successors = sorted(n for n in digraph.successors(node) if n in component)
                if start in successors:
                    closing = node
                    break
                for successor in successors:
                    if successor not in parent:
                        parent[successor] = node
                        following.append(successor)
            frontier = following
        if closing is not None:
            path: list[str] = []
            step: str | None = closing
            while step is not None:
                path.append(step)
                step = parent[step]
            best = path[::-1]
            if len(best) == 2:
                break
    return best


def _cycle_findings(cycles: Sequence[Cycle], graph: Graph) -> list[Finding]:
    lines = {
        (edge.source, edge.target): min(ref.line for ref in edge.imports if not ref.type_only)
        for edge in graph.edges
        if not all(ref.type_only for ref in edge.imports)
    }
    findings = []
    for cycle in cycles:
        first, second = cycle.shortest[0], cycle.shortest[1]
        circle = " -> ".join([*cycle.shortest, first])
        count = len(cycle.files)
        findings.append(
            Finding(
                rule_id="architecture.cycle",
                severity=Severity.HIGH if count >= LARGE_CYCLE else Severity.MEDIUM,
                message=f"{count} files import each other in a cycle: {circle}",
                location=Location(path=first, line=lines[(first, second)]),
            )
        )
    return findings


# --------------------------------------------------------------------------- modules, functions


def _god_module_findings(
    metrics: Sequence[FileMetrics], digraph: nx.DiGraph[str], limits: GodModuleThresholds
) -> list[Finding]:
    """Hubs of the application code (D-067). Test files and barrels (an ``__init__.py`` or
    ``index`` file with no function of its own) are hubs by design and never reported, and an
    import from a test does not count: a test helper required by every spec is not a problem."""
    findings = []
    for m in metrics:
        if m.fan_in < limits.fan_in or m.fan_out < limits.fan_out:
            continue
        if is_test_path(m.path) or (m.functions == 0 and _is_barrel(m.path)):
            continue
        fan_in = sum(1 for source in digraph.predecessors(m.path) if not is_test_path(source))
        if fan_in < limits.fan_in:
            continue
        findings.append(
            Finding(
                rule_id="architecture.god-module",
                severity=Severity.MEDIUM,
                message=f"{m.path} is imported by {fan_in} files and imports {m.fan_out}",
                location=Location(path=m.path),
            )
        )
    return findings


def _is_barrel(path: str) -> bool:
    return PurePosixPath(path).name.lower() in _BARREL_NAMES


def _complexity_findings(
    files: Sequence[FileEntry], limits: ComplexFunctionThresholds
) -> list[Finding]:
    return [
        Finding(
            rule_id="code.complex-function",
            severity=(Severity.HIGH if function.complexity > limits.high else Severity.MEDIUM),
            message=(
                f"{function.name} in {entry.path} has a cyclomatic complexity of "
                f"{function.complexity}"
            ),
            location=Location(path=entry.path, line=function.line, end_line=function.end_line),
        )
        for entry in files
        for function in entry.functions or []
        if function.complexity > limits.medium
    ]


# ---------------------------------------------------------------------------------------- layers


def layer_of(path: str, layers: Sequence[Layer]) -> int | None:
    """The index of the first layer whose patterns match ``path`` (0 is the top)."""
    for index, layer in enumerate(layers):
        if matcher(layer.paths).match(path):
            return index
    return None


def _layer_findings(graph: Graph, layers: Sequence[Layer]) -> list[Finding]:
    """One finding per import of a file into a layer above its own (D-069). Type-only imports
    count: they are still a dependency of the design, unlike in cycles (D-064)."""
    if not layers:
        return []
    index = {path: layer_of(path, layers) for path in graph.nodes}
    findings = []
    for edge in graph.edges:
        source, target = index.get(edge.source), index.get(edge.target)
        if source is None or target is None or target >= source:
            continue
        findings.append(
            Finding(
                rule_id="architecture.layer-violation",
                severity=Severity.MEDIUM,
                message=(
                    f"{edge.source} ({layers[source].name}) imports {edge.target} "
                    f"({layers[target].name}), a layer above it"
                ),
                location=Location(path=edge.source, line=edge.imports[0].line),
            )
        )
    return findings


__all__ = ["analyze_architecture", "layer_of"]
