from __future__ import annotations

import pytest

from devlens.architecture import analyze_architecture, layer_of
from devlens.report import (
    ComplexFunctionThresholds,
    Edge,
    FileEntry,
    FileStatus,
    Finding,
    Function,
    GodModuleThresholds,
    Graph,
    ImportRef,
    Layer,
    Severity,
    Thresholds,
)


def graph(*edges: str, nodes: tuple[str, ...] = (), type_only: tuple[str, ...] = ()) -> Graph:
    """``graph("a.py>b.py", ...)``: ``a.py`` imports ``b.py`` on line 1."""
    pairs = [tuple(e.split(">")) for e in (*edges, *type_only)]
    every = sorted({*nodes, *(path for pair in pairs for path in pair)})
    return Graph(
        nodes=every,
        edges=[
            Edge(
                source=source,
                target=target,
                imports=[
                    ImportRef(module=target, line=1, type_only=f"{source}>{target}" in type_only)
                ],
            )
            for source, target in sorted(pairs)
        ],
        external=[],
    )


def entry(path: str, *complexities: int) -> FileEntry:
    return FileEntry(
        path=path,
        size_bytes=1,
        status=FileStatus.OK,
        language="Python",
        functions=[
            Function(name=f"f{i}", line=i + 1, end_line=i + 1, code_lines=1, complexity=c)
            for i, c in enumerate(complexities)
        ],
    )


def rules(findings: list[Finding], rule_id: str) -> list[Finding]:
    return [f for f in findings if f.rule_id == rule_id]


def test_coupling_instability_and_complexity() -> None:
    files = [entry("app/core.py", 3, 5), entry("app/api.py", 1), entry("cli.py")]
    architecture, _ = analyze_architecture(
        files, graph("app/api.py>app/core.py", "cli.py>app/api.py", nodes=("alone.py",))
    )

    metrics = {m.path: m for m in architecture.files}
    assert [m.path for m in architecture.files] == [
        "alone.py",
        "app/api.py",
        "app/core.py",
        "cli.py",
    ]
    core = metrics["app/core.py"]
    assert (core.fan_in, core.fan_out, core.instability) == (1, 0, 0.0)
    assert (core.functions, core.complexity, core.max_complexity) == (2, 8, 5)
    assert metrics["app/api.py"].instability == 0.5
    assert metrics["cli.py"].instability == 1.0
    alone = metrics["alone.py"]
    assert (alone.instability, alone.functions, alone.max_complexity) == (None, 0, 0)


def test_blast_radius_counts_every_dependent_and_the_farthest_one() -> None:
    #  d -> c -> b -> a,  e -> a,  and a cycle x <-> y that imports a.
    architecture, _ = analyze_architecture(
        [], graph("b>a", "c>b", "d>c", "e>a", "x>y", "y>x", "y>a")
    )

    radius = {m.path: (m.fan_in, m.dependents, m.depth) for m in architecture.files}
    assert radius["a"] == (3, 6, 3)
    assert radius["b"] == (1, 2, 2)
    assert radius["d"] == (0, 0, 0)
    # A file of a cycle never counts itself.
    assert radius["x"] == (1, 1, 1)


def test_type_only_imports_count_for_coupling_and_blast_radius() -> None:
    architecture, _ = analyze_architecture([], graph("a>b", type_only=("b>a",)))

    radius = {m.path: (m.fan_in, m.dependents) for m in architecture.files}
    assert radius == {"a": (1, 1), "b": (1, 1)}


def test_folders_count_only_imports_across_their_boundary() -> None:
    architecture, _ = analyze_architecture(
        [], graph("app/api/routes.py>app/core.py", "app/core.py>lib/db.py", "cli.py>app/core.py")
    )

    folders = {f.path: (f.files, f.fan_in, f.fan_out, f.instability) for f in architecture.folders}
    assert folders == {
        ".": (4, 0, 0, None),
        "app": (2, 1, 1, 0.5),
        "app/api": (1, 0, 1, 1.0),
        "lib": (1, 1, 0, 0.0),
    }


def test_cycles_with_their_shortest_circle() -> None:
    architecture, findings = analyze_architecture(
        [], graph("a>b", "b>c", "c>a", "c>b", "p>q", "q>p", "q>z")
    )

    assert [(c.files, c.shortest) for c in architecture.cycles] == [
        (["a", "b", "c"], ["b", "c"]),
        (["p", "q"], ["p", "q"]),
    ]
    cycles = rules(findings, "architecture.cycle")
    assert [(f.severity, f.message, f.location) for f in cycles] == [
        (
            Severity.MEDIUM,
            "3 files import each other in a cycle: b -> c -> b",
            cycles[0].location,
        ),
        (Severity.MEDIUM, "2 files import each other in a cycle: p -> q -> p", cycles[1].location),
    ]
    assert cycles[0].location is not None
    assert (cycles[0].location.path, cycles[0].location.line) == ("b", 1)


def test_the_shortest_circle_of_a_long_ring() -> None:
    ring = [f"m{i:02}" for i in range(12)]
    edges = [f"{a}>{b}" for a, b in zip(ring, ring[1:] + ring[:1], strict=True)]
    architecture, findings = analyze_architecture([], graph(*edges))

    assert architecture.cycles[0].shortest == ring
    assert rules(findings, "architecture.cycle")[0].severity is Severity.HIGH


def test_type_only_imports_do_not_make_cycles() -> None:
    architecture, findings = analyze_architecture(
        [], graph("app>models", type_only=("models>app",))
    )

    assert architecture.cycles == []
    assert rules(findings, "architecture.cycle") == []


def hub(name: str, fan_in_from: list[str], fan_out: int = 10) -> list[str]:
    edges = [f"{source}>{name}" for source in fan_in_from]
    return edges + [f"{name}>{name}_dep{i}.py" for i in range(fan_out)]


def test_god_modules() -> None:
    users = [f"app/u{i}.py" for i in range(10)]
    specs = [f"spec/u{i}_spec.rb" for i in range(10)]
    edges = [
        *hub("app/models/user.rb", users),
        *hub("app/thin.py", users, fan_out=9),
        *hub("spec/rails_helper.rb", specs),
        *hub("app/report.rb", users[:9] + specs),
        *hub("app/__init__.py", users),
        *hub("src/index.ts", users),
        *hub("src/components/index.tsx", users),
    ]
    files = [entry("app/models/user.rb", 1), entry("src/components/index.tsx", 1)]
    _, findings = analyze_architecture(files, graph(*edges))

    assert [
        (f.location.path if f.location else None, f.message)
        for f in rules(findings, "architecture.god-module")
    ] == [
        ("app/models/user.rb", "app/models/user.rb is imported by 10 files and imports 10"),
        # An index file with functions of its own is a module, not a barrel.
        (
            "src/components/index.tsx",
            "src/components/index.tsx is imported by 10 files and imports 10",
        ),
    ]


@pytest.mark.parametrize(
    ("complexity", "severity"),
    [(20, None), (21, Severity.MEDIUM), (40, Severity.MEDIUM), (41, Severity.HIGH)],
)
def test_complex_functions(complexity: int, severity: Severity | None) -> None:
    _, findings = analyze_architecture([entry("a.py", 2, complexity)], graph(nodes=("a.py",)))

    found = rules(findings, "code.complex-function")
    assert [f.severity for f in found] == ([severity] if severity else [])
    if found:
        assert found[0].message == f"f1 in a.py has a cyclomatic complexity of {complexity}"
        assert found[0].location is not None
        assert (found[0].location.path, found[0].location.line) == ("a.py", 2)


def test_layer_violations() -> None:
    layers = [
        Layer(name="web", paths=["web/**"]),
        Layer(name="core", paths=["core/**", "web/shared/**"]),  # the first match wins
        Layer(name="db", paths=["db/**"]),
    ]
    edges = graph(
        "web/views>core/rules",
        "web/views>db/tables",
        "core/rules>db/tables",
        "db/tables>core/rules",
        "core/rules>web/shared/x",
        "core/rules>scripts/tool",
        "scripts/tool>web/views",
        type_only=("db/tables>web/views",),
    )

    _, findings = analyze_architecture([], edges, layers=layers)

    assert [f.message for f in rules(findings, "architecture.layer-violation")] == [
        "core/rules (core) imports web/shared/x (web), a layer above it",
        "db/tables (db) imports core/rules (core), a layer above it",
        "db/tables (db) imports web/views (web), a layer above it",
    ]
    assert layer_of("web/shared/x", layers) == 0
    assert layer_of("scripts/tool", layers) is None


def test_thresholds_from_the_configuration() -> None:
    thresholds = Thresholds(
        god_module=GodModuleThresholds(fan_in=1, fan_out=1),
        complex_function=ComplexFunctionThresholds(medium=2, high=3),
    )
    _, findings = analyze_architecture(
        [entry("b.py", 3, 4)], graph("a.py>b.py", "b.py>c.py"), thresholds
    )

    assert [f.location.path for f in rules(findings, "architecture.god-module") if f.location] == [
        "b.py"
    ]
    assert [f.severity for f in rules(findings, "code.complex-function")] == [
        Severity.MEDIUM,
        Severity.HIGH,
    ]
