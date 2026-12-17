"""The interface every language plugin implements (ADR 0005, D-046).

A plugin does two things for its language:

1. :meth:`LanguagePlugin.parse` reads one file and returns its imports, exactly as written, and
   its functions;
2. :meth:`LanguagePlugin.resolver` builds, once per repository, a :class:`Resolver` that turns
   each import into files of the repository, or classifies it as external.

The engine (:mod:`devlens.code`) does the rest: it reads the files, calls the plugin and builds
the graph. Plugins are registered in :data:`devlens.code.PLUGINS`; the interface is internal and
may change until third-party plugins are allowed.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

from devlens.report import Dependency, Function, ImportKind


@dataclass(frozen=True)
class RawImport:
    """One import statement, before resolution."""

    #: The module as written, relative ones with their leading dots: ``a.b``, ``..utils``, ``.``.
    module: str
    #: The names imported from it (``from m import a, b``); empty for ``import m``.
    names: tuple[str, ...]
    line: int


@dataclass(frozen=True)
class ParsedFile:
    imports: list[RawImport] = field(default_factory=list)
    functions: list[Function] = field(default_factory=list)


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


class Resolver(Protocol):
    def resolve(self, importer: str, raw: RawImport) -> Resolution: ...


class LanguagePlugin(Protocol):
    #: The language name used by the structure analysis (``structure.languages``).
    language: str

    def parse(self, path: str, source: bytes) -> ParsedFile: ...

    def resolver(self, paths: Sequence[str], dependencies: Sequence[Dependency]) -> Resolver:
        """Build the resolver for the parsed files ``paths`` of this language."""
        ...
