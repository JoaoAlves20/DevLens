from __future__ import annotations

from pathlib import Path

import pytest

from devlens.analyze import DEFAULT_LIMITS, analyze
from devlens.config import (
    MAX_BYTES,
    ConfigError,
    LimitRequest,
    LimitsSection,
    load,
    matcher,
    parse_size,
    repository_file,
)
from devlens.report import Thresholds


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_a_full_file(tmp_path: Path) -> None:
    config = load(
        write(
            tmp_path / "devlens.toml",
            """
            [limits]
            max_size = "10MB"
            max_files = 100
            max_file_size = 2048
            timeout = 30

            [thresholds]
            large_file = { low = 400, medium = 800 }
            [thresholds.fat_model]
            low = { lines = 100, methods = 10 }
            medium = { lines = 200, methods = 20 }

            [[layers]]
            name = "web"
            paths = ["app/web/**"]

            [[layers]]
            name = "domain"
            paths = ["app/domain/**", "lib/**"]
            """.replace("            ", ""),
        )
    )

    assert config.limits.as_limits() == {
        "max_repo_bytes": 10 * 1024**2,
        "max_files": 100,
        "max_file_bytes": 2048,
        "timeout_seconds": 30,
    }
    assert (config.thresholds.large_file.low, config.thresholds.large_file.medium) == (400, 800)
    assert config.thresholds.fat_model.medium.methods == 20
    # What the file does not set keeps its default.
    assert config.thresholds.god_module == Thresholds().god_module
    assert [layer.name for layer in config.layers] == ["web", "domain"]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("[limits\n", "is not valid TOML"),
        ("[limits]\nmax_size = 'big'\n", "limits.max_size"),
        ("[limits]\nmax_files = 0\n", "limits.max_files"),
        ("color = 'red'\n", "color: Extra inputs are not permitted"),
        ("[thresholds]\ngod_module = { fan_in = 0 }\n", "thresholds.god_module.fan_in"),
        ("[[layers]]\nname = 'a'\npaths = []\n", "layers.0.paths"),
        (
            "[[layers]]\nname = 'a'\npaths = ['x']\n[[layers]]\nname = 'a'\npaths = ['y']\n",
            "layer names must be unique: a",
        ),
        ("[[layers]]\nname = 'a'\npaths = ['../x/**']\n", "must be relative"),
    ],
)
def test_invalid_files(tmp_path: Path, text: str, message: str) -> None:
    with pytest.raises(ConfigError, match=r"devlens\.toml") as error:
        load(write(tmp_path / "devlens.toml", text), label="devlens.toml")
    assert message in str(error.value)


def test_a_huge_file_is_not_read(tmp_path: Path) -> None:
    path = write(tmp_path / "devlens.toml", "#" * (MAX_BYTES + 1))
    with pytest.raises(ConfigError, match="larger than"):
        load(path)


def test_a_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="cannot be read"):
        load(tmp_path / "nope.toml")


def test_the_repository_file_is_never_a_symlink(tmp_path: Path) -> None:
    assert repository_file(tmp_path) is None
    target = write(tmp_path / "elsewhere.toml", "")
    (tmp_path / "devlens.toml").symlink_to(target)
    assert repository_file(tmp_path) is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [("1024", 1024), ("1.5KB", 1536), ("2 mb", 2 * 1024**2), (7, 7)],
)
def test_parse_size(text: str | int, expected: int) -> None:
    assert parse_size(text) == expected


@pytest.mark.parametrize("text", ["", "ten", "0", "0.1B"])
def test_parse_size_rejects(text: str) -> None:
    with pytest.raises(ValueError):
        parse_size(text)


@pytest.mark.parametrize(
    ("patterns", "path", "matches"),
    [
        (["app/models/**"], "app/models/user.rb", True),
        (["app/models/**"], "app/models/admin/user.rb", True),
        (["app/models"], "app/models/user.rb", True),
        (["app/models/**"], "app/modelsx/user.rb", False),
        (["**/app/models/**"], "app/models/user.rb", True),
        (["**/app/models/**"], "engines/blog/app/models/post.rb", True),
        (["src/*.py"], "src/a.py", True),
        (["src/*.py"], "src/pkg/a.py", False),
        (["src/?.py"], "src/a.py", True),
        (["lib/**", "app/**"], "app/x.rb", True),
    ],
)
def test_matcher(patterns: list[str], path: str, matches: bool) -> None:
    assert bool(matcher(patterns).match(path)) is matches


def test_a_repository_file_only_tightens_limits() -> None:
    request = LimitRequest(values=DEFAULT_LIMITS, explicit=frozenset({"max_files"}))
    section = LimitsSection(max_size=10**12, max_files=5, max_file_size=1024)

    untrusted = request.with_file(section, trusted=False)
    assert untrusted.max_repo_bytes == DEFAULT_LIMITS.max_repo_bytes  # cannot loosen
    assert untrusted.max_file_bytes == 1024  # can tighten
    assert untrusted.max_files == DEFAULT_LIMITS.max_files  # the command line wins

    trusted = request.with_file(section, trusted=True)
    assert trusted.max_repo_bytes == 10**12
    assert trusted.max_files == DEFAULT_LIMITS.max_files


# ------------------------------------------------------------------------------- pipeline


def test_the_repository_file_is_applied(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    write(root / "devlens.toml", '[limits]\nmax_file_size = "8B"\nmax_size = "9GB"\n')
    write(root / "a.py", "x = 1\n" * 10)

    report = analyze(str(root))

    assert report.configuration is not None
    assert (report.configuration.origin, report.configuration.path) == (
        "repository",
        "devlens.toml",
    )
    assert report.limits.max_file_bytes == 8
    assert report.limits.max_repo_bytes == DEFAULT_LIMITS.max_repo_bytes
    assert {f.path: f.status.value for f in report.files}["a.py"] == "too_large"


def test_an_invalid_repository_file_is_a_finding(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    write(root / "devlens.toml", "[limits]\nmax_files = -1\n")

    report = analyze(str(root))

    assert report.configuration is not None
    assert report.configuration.origin == "default"
    invalid = [f for f in report.findings if f.rule_id == "config.invalid"]
    assert len(invalid) == 1
    assert "the defaults were used" in invalid[0].message


def test_a_config_option_replaces_the_repository_file(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    write(root / "devlens.toml", "[limits]\nmax_files = -1\n")
    option = write(tmp_path / "mine.toml", '[limits]\nmax_size = "9GB"\n')

    report = analyze(str(root), config_file=option)

    assert report.configuration is not None
    assert report.configuration.origin == "option"
    assert report.limits.max_repo_bytes == 9 * 1024**3
    assert not [f for f in report.findings if f.rule_id == "config.invalid"]


def test_an_invalid_config_option_is_an_error(tmp_path: Path) -> None:
    option = write(tmp_path / "mine.toml", "[limits\n")
    with pytest.raises(ConfigError):
        analyze(str(tmp_path), config_file=option)


def test_thresholds_and_layers_from_the_file(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    write(
        root / "devlens.toml",
        "[thresholds]\nlarge_file = { low = 3, medium = 5 }\n"
        "[[layers]]\nname = 'web'\npaths = ['web/**']\n"
        "[[layers]]\nname = 'core'\npaths = ['core/**']\n",
    )
    write(root / "web/__init__.py", "")
    write(root / "web/views.py", "from core import models\n")
    write(root / "core/__init__.py", "")
    write(root / "core/models.py", "from web import views\nx = 1\ny = 2\n")

    report = analyze(str(root))

    assert report.configuration is not None
    assert report.configuration.layers_from == "config"
    large = [f for f in report.findings if f.rule_id == "structure.large-file"]
    assert [(f.message, f.severity.value) for f in large] == [
        ("core/models.py has 3 lines of code.", "low")
    ]
    violations = [f for f in report.findings if f.rule_id == "architecture.layer-violation"]
    assert [f.message for f in violations] == [
        "core/models.py (core) imports web/views.py (web), a layer above it"
    ]


def test_the_documented_example_is_valid(tmp_path: Path) -> None:
    import re

    guide = Path(__file__).resolve().parents[1] / "docs" / "configuration.md"
    example = re.search(r"```toml\n(.*?)```", guide.read_text(encoding="utf-8"), re.DOTALL)
    assert example is not None

    config = load(write(tmp_path / "devlens.toml", example[1]))

    assert [layer.name for layer in config.layers] == ["controllers", "services", "models"]
