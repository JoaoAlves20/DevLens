from __future__ import annotations

from pathlib import Path

import pytest

from devlens.code import analyze_code, build_graph, most_imported
from devlens.code.plugin import RawImport, Resolution
from devlens.code.python import PythonResolver
from devlens.report import (
    Dependency,
    DependencyScope,
    Ecosystem,
    FileEntry,
    FileOrigin,
    FileStatus,
    ImportKind,
)


def dep(name: str, ecosystem: Ecosystem = Ecosystem.PYPI) -> Dependency:
    return Dependency(
        name=name, ecosystem=ecosystem, scope=DependencyScope.RUNTIME, manifest="pyproject.toml"
    )


FILES = [
    "src/app/__init__.py",
    "src/app/core.py",
    "src/app/api/__init__.py",
    "src/app/api/routes.py",
    "src/app/api/schemas.pyi",
    "src/app/logging.py",
    "tests/test_core.py",
    "tests/helpers.py",
    "services/billing/billing/__init__.py",
    "services/billing/billing/tax.py",
    "scripts/tool.py",
    "scripts/logging.py",
    "plugins/ns/one.py",
    "setup.py",
]


@pytest.fixture
def resolver() -> PythonResolver:
    return PythonResolver(FILES, [dep("PyYAML"), dep("requests"), dep("google-cloud-storage")])


def resolve(resolver: PythonResolver, importer: str, module: str, *names: str) -> Resolution:
    return resolver.resolve(importer, RawImport(module=module, names=names, line=1))


@pytest.mark.parametrize(
    ("importer", "module", "names", "targets"),
    [
        # Absolute imports, from any root: src/ layout, tests, a monorepo project.
        ("tests/test_core.py", "app.core", (), ("src/app/core.py",)),
        ("tests/test_core.py", "app", ("core",), ("src/app/core.py",)),
        (
            "tests/test_core.py",
            "app.api",
            ("routes", "VERSION"),
            (
                "src/app/api/routes.py",
                "src/app/api/__init__.py",
            ),
        ),
        ("tests/test_core.py", "helpers", (), ("tests/helpers.py",)),
        (
            "services/billing/billing/tax.py",
            "billing",
            ("x",),
            ("services/billing/billing/__init__.py",),
        ),
        ("scripts/tool.py", "setup", (), ("setup.py",)),
        # Stub files are found when there is no .py file.
        ("src/app/core.py", "app.api.schemas", (), ("src/app/api/schemas.pyi",)),
        # Relative imports.
        ("src/app/api/routes.py", "..core", ("run",), ("src/app/core.py",)),
        ("src/app/api/routes.py", ".", ("schemas",), ("src/app/api/schemas.pyi",)),
        ("src/app/api/routes.py", ".", ("VERSION",), ("src/app/api/__init__.py",)),
        (
            "src/app/api/routes.py",
            "..",
            ("core", "api"),
            (
                "src/app/core.py",
                "src/app/api/__init__.py",
            ),
        ),
        # A local module shadows the standard library only in the importing file's own root.
        ("scripts/tool.py", "logging", (), ("scripts/logging.py",)),
    ],
)
def test_internal_imports(
    resolver: PythonResolver,
    importer: str,
    module: str,
    names: tuple[str, ...],
    targets: tuple[str, ...],
) -> None:
    assert resolve(resolver, importer, module, *names) == Resolution(targets=targets)


@pytest.mark.parametrize(
    ("importer", "module", "kind", "package"),
    [
        ("tests/test_core.py", "logging", ImportKind.STDLIB, None),
        # src/app/logging.py is ``app.logging``: absolute imports never reach it as ``logging``.
        ("src/app/core.py", "logging", ImportKind.STDLIB, None),
        ("src/app/core.py", "os.path", ImportKind.STDLIB, None),
        ("src/app/core.py", "distutils.core", ImportKind.STDLIB, None),
        ("src/app/core.py", "yaml", ImportKind.THIRD_PARTY, "PyYAML"),
        ("src/app/core.py", "requests.adapters", ImportKind.THIRD_PARTY, "requests"),
        ("src/app/core.py", "google.cloud.storage", ImportKind.THIRD_PARTY, "google-cloud-storage"),
        ("src/app/core.py", "numpy", ImportKind.UNRESOLVED, None),
        ("src/app/core.py", "app.missing", ImportKind.UNRESOLVED, None),
        ("src/app/core.py", ".missing", ImportKind.UNRESOLVED, None),
        ("setup.py", "..escape", ImportKind.UNRESOLVED, None),
    ],
)
def test_external_imports(
    resolver: PythonResolver, importer: str, module: str, kind: ImportKind, package: str | None
) -> None:
    assert resolve(resolver, importer, module) == Resolution(kind=kind, package=package)


def test_namespace_package_is_neither_edge_nor_external(resolver: PythonResolver) -> None:
    assert resolve(resolver, "setup.py", "plugins.ns") == Resolution()
    assert resolve(resolver, "setup.py", "plugins.ns", "one") == Resolution(
        targets=("plugins/ns/one.py",)
    )


def test_only_pypi_dependencies_count() -> None:
    resolver = PythonResolver(["a.py"], [dep("yaml", Ecosystem.NPM), dep("types-requests")])

    assert resolve(resolver, "a.py", "yaml").kind is ImportKind.UNRESOLVED
    assert resolve(resolver, "a.py", "requests").kind is ImportKind.UNRESOLVED


def write(root: Path, path: str, text: str) -> FileEntry:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")
    return FileEntry(path=path, size_bytes=len(text), status=FileStatus.OK, language="Python")


def test_analyze_code_builds_the_graph(tmp_path: Path) -> None:
    files = [
        write(tmp_path, "pkg/__init__.py", "from .core import run\n"),
        write(
            tmp_path, "pkg/core.py", "import os\nimport yaml\nimport nope\n\ndef run():\n    pass\n"
        ),
        write(
            tmp_path, "pkg/cli.py", "from pkg import core\nfrom pkg.core import run\nimport os\n"
        ),
        write(tmp_path, "pkg/self.py", "from pkg import self\n"),
        write(tmp_path, "vendor/lib.py", "import pkg\n").model_copy(
            update={"origin": FileOrigin.VENDORED}
        ),
        FileEntry(path="big.py", size_bytes=10, status=FileStatus.TOO_LARGE, language="Python"),
        FileEntry(path="README.md", size_bytes=10, status=FileStatus.OK, language="Markdown"),
    ]

    enriched, graph = analyze_code(tmp_path, files, [dep("PyYAML")])

    assert graph.nodes == ["pkg/__init__.py", "pkg/cli.py", "pkg/core.py", "pkg/self.py"]
    assert [(e.source, e.target, [(i.module, i.line) for i in e.imports]) for e in graph.edges] == [
        ("pkg/__init__.py", "pkg/core.py", [(".core", 1)]),
        ("pkg/cli.py", "pkg/core.py", [("pkg", 1), ("pkg.core", 2)]),
    ]
    assert [(e.path, e.module, e.kind, e.package) for e in graph.external] == [
        ("pkg/cli.py", "os", ImportKind.STDLIB, None),
        ("pkg/core.py", "os", ImportKind.STDLIB, None),
        ("pkg/core.py", "yaml", ImportKind.THIRD_PARTY, "PyYAML"),
        ("pkg/core.py", "nope", ImportKind.UNRESOLVED, None),
    ]
    functions = {e.path: e.functions for e in enriched}
    assert [f.name for f in functions["pkg/core.py"] or []] == ["run"]
    assert functions["vendor/lib.py"] is None
    assert functions["big.py"] is None
    assert functions["README.md"] is None

    assert most_imported(graph, 5) == [("pkg/core.py", 2)]
    digraph = build_graph(graph)
    assert digraph.number_of_nodes() == 4
    assert digraph.edges["pkg/cli.py", "pkg/core.py"]["imports"] == 2


def test_generated_files_are_nodes_without_functions(tmp_path: Path) -> None:
    files = [
        write(tmp_path, "app.py", "from gen import api_pb2\n"),
        write(tmp_path, "gen/api_pb2.py", "def build():\n    pass\n").model_copy(
            update={"origin": FileOrigin.GENERATED}
        ),
    ]

    enriched, graph = analyze_code(tmp_path, files, [])

    assert graph.nodes == ["app.py", "gen/api_pb2.py"]
    assert [(e.source, e.target) for e in graph.edges] == [("app.py", "gen/api_pb2.py")]
    assert {e.path: e.functions for e in enriched}["gen/api_pb2.py"] is None


def test_relative_import_from_a_folder_without_init(resolver: PythonResolver) -> None:
    assert resolve(resolver, "scripts/tool.py", ".", "logging") == Resolution(
        targets=("scripts/logging.py",)
    )
    assert resolve(resolver, "scripts/tool.py", ".", "nothing").kind is ImportKind.UNRESOLVED


def test_alternative_distributions() -> None:
    resolver = PythonResolver(["a.py"], [dep("psycopg2-binary"), dep("opencv-python-headless")])

    assert resolve(resolver, "a.py", "psycopg2").package == "psycopg2-binary"
    assert resolve(resolver, "a.py", "cv2").package == "opencv-python-headless"
