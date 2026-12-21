"""Code analysis: imports, functions and the dependency graph, one plugin per language family
(Python on Day 5, JavaScript and TypeScript on Day 6, Ruby on Day 7).

Only ``ok`` files that are not vendored are parsed (D-037): third-party code copied into the
repository is not part of its architecture. Generated files (bundles, ``dist/``, code written by
tools) stay in the graph, since code imports them, but list no functions (D-060): nobody
maintains them, and a bundle would top every complexity ranking.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Sequence
from pathlib import Path

from devlens.code.ecmascript import EcmaScriptPlugin
from devlens.code.graph import build_graph
from devlens.code.plugin import LanguagePlugin, ParsedFile, RawImport, Repository, Resolution
from devlens.code.python import PythonPlugin
from devlens.code.ruby import RubyPlugin
from devlens.code.tokens import TokenStream
from devlens.report import (
    Dependency,
    Edge,
    ExternalImport,
    FileEntry,
    FileOrigin,
    FileStatus,
    Graph,
    ImportRef,
)

#: The registered plugins, by language name (D-046).
PLUGINS: dict[str, LanguagePlugin] = {
    language: plugin
    for plugin in (PythonPlugin(), EcmaScriptPlugin(), RubyPlugin())
    for language in plugin.languages
}


def analyze_code(
    root: Path,
    files: Sequence[FileEntry],
    dependencies: Sequence[Dependency],
    check: Callable[[], None] = lambda: None,
) -> tuple[list[FileEntry], Graph, list[dict[str, TokenStream]]]:
    """Parse every supported file, add its functions and build the import graph.

    Also returns the tokens of the files to compare for duplication, by path, one mapping per
    plugin: generated code is left out, since nobody maintains it (D-083). ``check`` is called
    before each file, to stop by raising an error."""
    parsed: dict[str, ParsedFile] = {}
    # By plugin, not by language: JavaScript and TypeScript files import each other.
    by_plugin: dict[LanguagePlugin, list[str]] = defaultdict(list)
    for entry in files:
        plugin = PLUGINS.get(entry.language or "")
        if plugin is None or entry.status is not FileStatus.OK:
            continue
        if entry.origin is FileOrigin.VENDORED:
            continue
        check()
        # The walker already checked that this is a regular, small, non-binary file (ADR 0006).
        parsed[entry.path] = plugin.parse(entry.path, (root / entry.path).read_bytes())
        by_plugin[plugin].append(entry.path)

    edges: dict[tuple[str, str], list[ImportRef]] = defaultdict(list)
    external: dict[tuple[str, str], ExternalImport] = {}
    repository = Repository(
        root=root,
        paths=frozenset(entry.path for entry in files),
        readable=frozenset(e.path for e in files if e.status is FileStatus.OK),
    )
    for plugin, paths in by_plugin.items():
        resolver = plugin.resolver({p: parsed[p] for p in paths}, dependencies, repository)
        for path in paths:
            for raw in parsed[path].imports:
                _record(path, raw, resolver.resolve(path, raw), edges, external)

    enriched = [
        entry.model_copy(update={"functions": parsed[entry.path].functions})
        if entry.path in parsed and entry.origin is not FileOrigin.GENERATED
        else entry
        for entry in files
    ]
    graph = Graph(
        nodes=sorted(parsed),
        edges=[
            Edge(source=source, target=target, imports=sorted(refs, key=lambda r: r.line))
            for (source, target), refs in sorted(edges.items())
        ],
        external=sorted(external.values(), key=lambda e: (e.path, e.line, e.module)),
    )
    generated = {e.path for e in files if e.origin is FileOrigin.GENERATED}
    tokens = [
        {p: t for p in paths if p not in generated and (t := parsed[p].tokens) is not None}
        for paths in by_plugin.values()
    ]
    return enriched, graph, tokens


def _record(
    path: str,
    raw: RawImport,
    resolution: Resolution,
    edges: dict[tuple[str, str], list[ImportRef]],
    external: dict[tuple[str, str], ExternalImport],
) -> None:
    for target in resolution.targets:
        if target != path:
            edges[(path, target)].append(
                ImportRef(module=raw.module, line=raw.line, type_only=raw.type_only)
            )
    if resolution.kind is not None and (path, raw.module) not in external:
        external[(path, raw.module)] = ExternalImport(
            path=path,
            line=raw.line,
            module=raw.module,
            kind=resolution.kind,
            package=resolution.package,
        )


__all__ = ["PLUGINS", "analyze_code", "build_graph"]
