"""The import graph as a :mod:`networkx` graph, for the architecture metrics and the adapters.

The report keeps its own plain structure (D-049) so the JSON never depends on a library;
this module converts it into a ``networkx.DiGraph`` when algorithms are needed.
"""

from __future__ import annotations

import networkx as nx

from devlens.report import Graph


def build_graph(graph: Graph, *, runtime_only: bool = False) -> nx.DiGraph[str]:
    """One node per parsed file, one edge per importing file -> imported file.

    With ``runtime_only``, an edge made only of type-only imports (D-064) is left out: the
    files are not loaded together when the program runs.
    """
    result: nx.DiGraph[str] = nx.DiGraph()
    result.add_nodes_from(graph.nodes)
    for edge in graph.edges:
        if runtime_only and all(ref.type_only for ref in edge.imports):
            continue
        result.add_edge(edge.source, edge.target, imports=len(edge.imports))
    return result
