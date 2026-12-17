from __future__ import annotations

from pathlib import Path

from devlens.analyze import analyze
from devlens.report import DependencyScope, Report, TechnologyCategory
from devlens.stack.catalog import CATALOG


def write(root: Path, path: str, text: str) -> None:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")


def make_project(root: Path) -> Path:
    write(
        root,
        "pyproject.toml",
        '[project]\nname = "x"\ndependencies = ["fastapi>=0.115", "psycopg"]\n'
        '[dependency-groups]\ndev = ["pytest"]\n',
    )
    write(root, "uv.lock", "version = 1\n")
    write(
        root,
        "web/package.json",
        '{"dependencies": {"react": "^19.0.0"}, "devDependencies": {"vite": "^8.0.0"}}',
    )
    write(root, "web/package-lock.json", "{}")
    write(root, "Dockerfile", "FROM python:3.12\n")
    write(root, "compose.yaml", "services: {}\n")
    write(root, ".github/workflows/ci.yml", "on: push\n")
    write(root, "vendor/lib/package.json", '{"dependencies": {"express": "4"}}')
    write(root, "broken/package.json", "{oops")
    return root


def run(tmp_path: Path) -> Report:
    return analyze(str(make_project(tmp_path / "p")))


def test_technologies_with_evidence(tmp_path: Path) -> None:
    stack = run(tmp_path).stack
    assert stack is not None
    found = {t.name: t for t in stack.technologies}

    assert set(found) == {
        "FastAPI",
        "React",
        "PostgreSQL",
        "pytest",
        "Vite",
        "uv",
        "npm",
        "GitHub Actions",
        "Docker",
        "Docker Compose",
    }
    assert found["FastAPI"].version == ">=0.115"
    assert found["FastAPI"].evidence == ["pyproject.toml"]
    assert found["React"].evidence == ["web/package.json"]
    assert found["Docker"].version is None
    assert found["GitHub Actions"].evidence == [".github/workflows/ci.yml"]
    assert "Express" not in found  # only declared in a vendored manifest


def test_technologies_sorted_by_category(tmp_path: Path) -> None:
    stack = run(tmp_path).stack
    assert stack is not None
    order = list(TechnologyCategory)

    positions = [order.index(t.category) for t in stack.technologies]
    assert positions == sorted(positions)


def test_dependencies_are_listed(tmp_path: Path) -> None:
    stack = run(tmp_path).stack
    assert stack is not None

    listed = {(d.manifest, d.name, d.scope) for d in stack.dependencies}
    assert listed == {
        ("pyproject.toml", "fastapi", DependencyScope.RUNTIME),
        ("pyproject.toml", "psycopg", DependencyScope.RUNTIME),
        ("pyproject.toml", "pytest", DependencyScope.DEV),
        ("web/package.json", "react", DependencyScope.RUNTIME),
        ("web/package.json", "vite", DependencyScope.DEV),
    }
    keys = [(d.manifest, d.name) for d in stack.dependencies]
    assert keys == sorted(keys)


def test_invalid_manifest_is_a_finding(tmp_path: Path) -> None:
    report = run(tmp_path)

    invalid = [f for f in report.findings if f.rule_id == "stack.invalid-manifest"]
    assert len(invalid) == 1
    assert invalid[0].location is not None
    assert invalid[0].location.path == "broken/package.json"


def test_runtime_declaration_gives_the_version(tmp_path: Path) -> None:
    root = tmp_path / "p"
    write(root, "a/package.json", '{"devDependencies": {"react": "^18.0.0"}}')
    write(root, "b/package.json", '{"dependencies": {"react": "^19.0.0"}}')

    stack = analyze(str(root)).stack

    assert stack is not None
    react = next(t for t in stack.technologies if t.name == "React")
    assert react.version == "^19.0.0"
    assert react.evidence == ["b/package.json", "a/package.json"]


def test_empty_project(tmp_path: Path) -> None:
    root = tmp_path / "p"
    write(root, "main.c", "int main(void) { return 0; }\n")

    stack = analyze(str(root)).stack

    assert stack is not None
    assert stack.technologies == []
    assert stack.dependencies == []


def test_catalog_has_unique_names_and_some_evidence() -> None:
    names = [tech.name for tech in CATALOG]

    assert len(names) == len(set(names))
    assert all(tech.packages or tech.filenames or tech.paths for tech in CATALOG)
