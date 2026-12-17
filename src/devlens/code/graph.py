"""The import graph as a :mod:`networkx` graph, for the metrics of Day 8 and the adapters.

The report keeps its own plain structure (D-049) so the JSON never depends on a library;
this module converts it into a ``networkx.DiGraph`` when algorithms are needed.
"""

from __future__ import annotations

import networkx as nx

from devlens.report import Graph


def build_graph(graph: Graph) -> nx.DiGraph[str]:
    """One node per parsed file, one edge per importing file -> imported file."""
    result: nx.DiGraph[str] = nx.DiGraph()
    result.add_nodes_from(graph.nodes)
    for edge in graph.edges:
        result.add_edge(edge.source, edge.target, imports=len(edge.imports))
    return result


def most_imported(graph: Graph, limit: int) -> list[tuple[str, int]]:
    """The files imported by the most other files, most first, then by path."""
    digraph = build_graph(graph)
    ranked = sorted(
        ((node, degree) for node, degree in digraph.in_degree() if degree > 0),
        key=lambda item: (-item[1], item[0]),
    )
    return ranked[:limit]
