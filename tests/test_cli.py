from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest
import typer
from typer.testing import CliRunner

from devlens import __version__
from devlens.cli import app, parse_size
from devlens.report import Report
from tests.conftest import requires_git, run_git

runner = CliRunner()
_ANSI = re.compile(r"\x1b\[[0-9;]*m")


def plain(text: str) -> str:
    """Output without colour codes (Typer colours its errors on GitHub Actions)."""
    return _ANSI.sub("", text)


def test_version_flag_prints_version() -> None:
    result = runner.invoke(app, ["--version"])

    assert result.exit_code == 0
    assert __version__ in result.output


def test_no_args_shows_help() -> None:
    result = runner.invoke(app, [])

    assert "Usage" in result.output


def test_info_command_runs() -> None:
    result = runner.invoke(app, ["info"])

    assert result.exit_code == 0
    assert "DevLens" in result.output


def test_analyze_prints_a_summary(sample_project: Path) -> None:
    result = runner.invoke(app, ["analyze", str(sample_project), "--max-file-size", "2KB"])

    assert result.exit_code == 0, result.output
    assert "Files" in result.stdout
    assert "1 binary, 1 lfs pointer, 1 too large" in result.stdout
    assert "1 excluded directory, 1 submodule" in result.stdout


def test_analyze_json_to_stdout_is_clean(sample_project: Path) -> None:
    result = runner.invoke(app, ["analyze", str(sample_project), "--format", "json"])

    assert result.exit_code == 0, result.output
    report = Report.model_validate(json.loads(result.stdout))
    assert report.source.kind == "local"
    assert report.totals.files == 6
    assert report.source.commit is None


@requires_git
def test_analyze_json_to_file_with_commit(git_repo: Path, tmp_path: Path) -> None:
    out = tmp_path / "report.json"

    result = runner.invoke(app, ["analyze", str(git_repo), "-o", str(out)])

    assert result.exit_code == 0, result.output
    assert result.stdout == ""
    report = Report.model_validate_json(out.read_text(encoding="utf-8"))
    assert report.source.commit == run_git(git_repo, "rev-parse", "HEAD")
    assert report.source.branch == "main"


@requires_git
def test_analyze_remote_uses_a_temporary_clone(
    git_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cloned_into: list[Path] = []

    def fake_clone(url: str, dest: Path, *, timeout: float) -> None:
        assert url == "https://github.com/owner/repo"
        shutil.copytree(git_repo, dest)
        cloned_into.append(dest)

    monkeypatch.setattr("devlens.ingest.git.clone", fake_clone)

    result = runner.invoke(app, ["analyze", "owner/repo", "--format", "json"])

    assert result.exit_code == 0, result.output
    report = Report.model_validate_json(result.stdout)
    assert report.source.kind == "remote"
    assert report.source.location == "https://github.com/owner/repo"
    assert report.source.commit is not None
    assert not cloned_into[0].parent.exists(), "the temporary clone must be deleted"


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["-o", "report.txt"], "--output"),
        (["--format", "text", "-o", "report.json"], "--format"),
        (["--max-size", "lots"], "not a size"),
        (["--max-files", "0"], "--max-files"),
    ],
)
def test_bad_options(sample_project: Path, args: list[str], message: str) -> None:
    result = runner.invoke(app, ["analyze", str(sample_project), *args])

    assert result.exit_code == 2
    assert message in plain(result.output)


def test_errors_are_messages_not_tracebacks(tmp_path: Path) -> None:
    result = runner.invoke(app, ["analyze", "http://example.com/a/b"])

    assert result.exit_code == 1
    assert "Only https://" in result.stderr
    assert result.stdout == ""


def test_limit_exceeded(sample_project: Path) -> None:
    result = runner.invoke(app, ["analyze", str(sample_project), "--max-files", "2"])

    assert result.exit_code == 1
    assert "--max-files" in result.stderr


@pytest.mark.parametrize(
    ("text", "expected"),
    [("500MB", 500 * 1024**2), ("2gb", 2 * 1024**3), ("1.5 KB", 1536), ("750", 750)],
)
def test_parse_size(text: str, expected: int) -> None:
    assert parse_size(text) == expected


@pytest.mark.parametrize("text", ["", "MB", "-1MB", "0", "10TB"])
def test_parse_size_rejects(text: str) -> None:
    with pytest.raises(typer.BadParameter):
        parse_size(text)


def test_analyze_summary_shows_structure(sample_project: Path) -> None:
    (sample_project / "src" / "pkg" / "big.py").write_text("x = 1\n" * 600, encoding="utf-8")

    result = runner.invoke(app, ["analyze", str(sample_project)])

    out = plain(result.stdout)
    assert result.exit_code == 0, result.output
    assert "Main language  Python" in out
    assert "Languages" in out
    assert "Largest files" in out
    assert "src/pkg/big.py" in out
    assert "Project hygiene" in out
    assert "structure.large-file" in out
    assert "structure.missing-tests" in out


def test_analyze_summary_shows_technologies(sample_project: Path) -> None:
    (sample_project / "package.json").write_text(
        '{"dependencies": {"react": "^19.0.0"}, "devDependencies": {"vite": "^8.0.0"}}',
        encoding="utf-8",
    )

    result = runner.invoke(app, ["analyze", str(sample_project)])

    out = plain(result.stdout)
    assert result.exit_code == 0, result.output
    assert "2 declared (1 dev, 1 runtime) in 1 manifest" in out
    assert "Technologies" in out
    assert "React ^19.0.0" in out
    assert "structure.missing-lockfile" in out


@requires_git
def test_analyze_summary_shows_code(sample_project: Path) -> None:
    pkg = sample_project / "src" / "pkg"
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "util.py").write_text(
        "import json\nimport missing_lib\n\ndef pick(a, b):\n    return a if a and b else b\n",
        encoding="utf-8",
    )
    (pkg / "app.py").write_text("from pkg.util import pick\n", encoding="utf-8")
    (sample_project / "build").mkdir()
    (sample_project / "build" / "copy.py").write_text("import pkg\n", encoding="utf-8")
    (sample_project / ".gitignore").write_text("build/\n", encoding="utf-8")
    run_git(sample_project, "init", "--quiet")

    result = runner.invoke(app, ["analyze", str(sample_project)])

    out = plain(result.stdout)
    assert result.exit_code == 0, result.output
    assert "3 parsed, 1 import edge" in out
    assert "1 standard library, 1 unresolved" in out
    assert "src/pkg/util.py" in out
    assert "pick" in out
    assert "1 gitignored" in out
    assert re.search(r"Cycles +none", out)
    assert "Widest blast radius" in out


@requires_git
def test_analyze_a_subfolder_of_a_repository(tmp_path: Path) -> None:
    service = tmp_path / "apps" / "api"
    (service / "build").mkdir(parents=True)
    (service / "build" / "copy.py").write_text("def copied():\n    pass\n", encoding="utf-8")
    (service / "main.py").write_text("def main():\n    pass\n", encoding="utf-8")
    (tmp_path / ".gitignore").write_text("build/\n", encoding="utf-8")
    run_git(tmp_path, "init", "--quiet")
    run_git(tmp_path, "add", "--all")

    result = runner.invoke(app, ["analyze", str(service), "--format", "json"])

    assert result.exit_code == 0, result.output
    report = json.loads(result.stdout_bytes)
    assert [f["path"] for f in report["files"]] == ["main.py"]


def test_json_on_stdout_is_utf8(sample_project: Path) -> None:
    (sample_project / "src" / "pkg" / "symbols.py").write_text(
        "def area_π():\n    pass\n", encoding="utf-8"
    )

    result = runner.invoke(app, ["analyze", str(sample_project), "--format", "json"])

    assert result.exit_code == 0, result.output
    assert "area_π" in result.stdout_bytes.decode("utf-8")


def test_analyze_summary_shows_cycles(tmp_path: Path) -> None:
    for name, other in (("a", "b"), ("b", "a")):
        (tmp_path / f"{name}.py").write_text(f"import {other}\n", encoding="utf-8")

    result = runner.invoke(app, ["analyze", str(tmp_path)])

    out = plain(result.stdout)
    assert result.exit_code == 0, result.output
    assert re.search(r"Cycles +1 \(2 files\)", out)
    assert "architecture.cycle" in out
