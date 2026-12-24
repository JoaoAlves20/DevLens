"""The interface every language plugin implements (ADR 0005, D-046).

A plugin does two things for its language:

1. :meth:`LanguagePlugin.parse` reads one file and returns its imports, exactly as written,
   its functions and its tokens;
2. :meth:`LanguagePlugin.resolver` builds, once per repository, a :class:`Resolver` that turns
   each import into files of the repository, or classifies it as external.

The engine (:mod:`devlens.code`) does the rest: it reads the files, calls the plugin and builds
the graph. Plugins are registered in :data:`devlens.code.PLUGINS`; the interface is internal and
may change until third-party plugins are allowed.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from tree_sitter import Node, Query, QueryCursor

from devlens.code.tokens import TokenStream
from devlens.report import Dependency, Function, ImportKind

#: tree-sitter counts the depth of a node in 16 bits: past it, a query takes quadratic time
#: (one expression ``a + b + ...`` with 100,000 terms took minutes). Patterns never start
#: deeper; code that deep only exists in generated files.
_MAX_START_DEPTH = 65_000


def run_query(query: Query, root: Node) -> dict[str, list[Node]]:
    """The nodes captured by ``query`` under ``root``, by capture name."""
    cursor = QueryCursor(query)
    cursor.set_max_start_depth(_MAX_START_DEPTH)
    return cursor.captures(root)


@dataclass(frozen=True)
class RawImport:
    """One import statement, before resolution."""

    #: The module as written: ``a.b``, ``..utils`` and ``.`` in Python, ``./a``, ``react`` and
    #: ``@/lib/db`` in JavaScript.
    module: str
    #: The names imported from it (``from m import a, b``); empty for ``import m``, and always
    #: empty in JavaScript, where they do not change which file is imported.
    names: tuple[str, ...]
    line: int
    #: How it was written, for languages with several kinds of import: ``require``,
    #: ``require_relative`` and ``constant`` in Ruby (D-055). Empty elsewhere.
    form: str = ""
    #: Where a Ruby constant was written: the enclosing classes and modules, innermost first, as
    #: ``Module.nesting`` gives them (D-056). Empty elsewhere.
    nesting: tuple[str, ...] = ()
    #: Needed only by the type checker, never at run time (D-064): Python imports under
    #: ``if TYPE_CHECKING:``, TypeScript's ``import type`` / ``export type``, and every import of
    #: a declaration file (``.d.ts``), which is never run.
    type_only: bool = False


@dataclass(frozen=True)
class ParsedFile:
    imports: list[RawImport] = field(default_factory=list)
    functions: list[Function] = field(default_factory=list)
    #: What the file defines, for languages that import names rather than files: the classes,
    #: modules and constants of a Ruby file, fully qualified (``Admin::User``).
    definitions: tuple[str, ...] = ()
    #: The code to compare with other files (Day 10); ``None`` for a file that only declares
    #: (``.d.ts``), which is not compared (D-083).
    tokens: TokenStream | None = None


@dataclass(frozen=True)
class Resolution:
    """Where an import points to.

    ``targets`` lists the repository files it reaches (more than one for ``from pkg import a, b``
    when both are submodules). With no target, ``kind`` says what it is instead; an import of a
    folder of the repository with no file to point to (a namespace package) has neither.
    """

    targets: tuple[str, ...] = ()
    kind: ImportKind | None = None
    #: The declared dependency behind a ``third_party`` import.
    package: str | None = None


@dataclass(frozen=True)
class Repository:
    """What a resolver may look at besides the parsed files: every listed path, and the content
    of the files the walker accepted (``ok``), such as ``tsconfig.json`` or ``package.json``."""

    root: Path
    #: Every path listed by the walker, whatever its status: a file that exists but is not code
    #: (an image, a stylesheet) is still the target of an import.
    paths: frozenset[str]
    #: The ``ok`` paths, safe to read (ADR 0006).
    readable: frozenset[str]

    def read(self, path: str) -> bytes | None:
        return (self.root / path).read_bytes() if path in self.readable else None


class Resolver(Protocol):
    def resolve(self, importer: str, raw: RawImport) -> Resolution: ...


class LanguagePlugin(Protocol):
    #: The language names used by the structure analysis (``structure.languages``). Languages
    #: that import each other (JavaScript and TypeScript) share one plugin, so one resolver.
    languages: tuple[str, ...]

    def parse(self, path: str, source: bytes) -> ParsedFile: ...

    def resolver(
        self,
        files: Mapping[str, ParsedFile],
        dependencies: Sequence[Dependency],
        repository: Repository,
    ) -> Resolver:
        """Build the resolver for the parsed ``files`` of this plugin's languages, by path."""
        ...
