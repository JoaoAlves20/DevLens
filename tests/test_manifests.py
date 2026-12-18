from __future__ import annotations

from collections.abc import Callable
from textwrap import dedent

import pytest

from devlens.report import Dependency, DependencyScope, Ecosystem
from devlens.stack.manifests import (
    ManifestError,
    normalize_python_name,
    parse_cargo_toml,
    parse_composer_json,
    parse_gemfile,
    parse_gemspec,
    parse_go_mod,
    parse_package_json,
    parse_pipfile,
    parse_pyproject,
    parse_requirements,
    parser_for,
)

RUNTIME, DEV, OPTIONAL, PEER = (
    DependencyScope.RUNTIME,
    DependencyScope.DEV,
    DependencyScope.OPTIONAL,
    DependencyScope.PEER,
)


def summary(deps: list[Dependency]) -> set[tuple[str, str | None, str]]:
    return {(d.name, d.version, d.scope.value) for d in deps}


def test_pyproject_pep621_and_groups() -> None:
    text = dedent("""
        [project]
        dependencies = ["Django>=5.1", "psycopg[binary] (>=3.2)", "requests ; python_version>'3'"]
        [project.optional-dependencies]
        docs = ["mkdocs"]
        [dependency-groups]
        dev = ["pytest>=8", {include-group = "lint"}]
        lint = ["ruff"]
    """)

    deps = parse_pyproject("pyproject.toml", text)

    assert summary(deps) == {
        ("django", ">=5.1", "runtime"),
        ("psycopg", ">=3.2", "runtime"),
        ("requests", None, "runtime"),
        ("mkdocs", None, "optional"),
        ("pytest", ">=8", "dev"),
        ("ruff", None, "dev"),
    }
    assert all(d.ecosystem is Ecosystem.PYPI and d.manifest == "pyproject.toml" for d in deps)


def test_pyproject_poetry() -> None:
    text = dedent("""
        [tool.poetry.dependencies]
        python = "^3.11"
        Flask = "^3.0"
        SQLAlchemy = {version = "^2.0", extras = ["asyncio"]}
        [tool.poetry.group.test.dependencies]
        pytest = "*"
        [tool.poetry.dev-dependencies]
        black = "24.1"
    """)

    assert summary(parse_pyproject("pyproject.toml", text)) == {
        ("flask", "^3.0", "runtime"),
        ("sqlalchemy", "^2.0", "runtime"),
        ("pytest", None, "dev"),
        ("black", "24.1", "dev"),
    }


def test_requirements() -> None:
    text = dedent("""
        # comment
        -r base.txt
        --index-url https://example.com
        Flask==3.0.0  # pinned
        gunicorn
        git+https://github.com/x/y.git
        pkg @ https://example.com/pkg.whl
    """)

    assert summary(parse_requirements("requirements.txt", text)) == {
        ("flask", "==3.0.0", "runtime"),
        ("gunicorn", None, "runtime"),
        ("pkg", None, "runtime"),
    }
    assert summary(parse_requirements("requirements-dev.txt", "pytest\n")) == {
        ("pytest", None, "dev")
    }


def test_pipfile() -> None:
    text = '[packages]\nrequests = "*"\n[dev-packages]\npytest = ">=8"\n'

    assert summary(parse_pipfile("Pipfile", text)) == {
        ("requests", None, "runtime"),
        ("pytest", ">=8", "dev"),
    }


def test_package_json() -> None:
    text = """{
      "dependencies": {"react": "^19.0.0"},
      "devDependencies": {"vite": "^8.0.0"},
      "optionalDependencies": {"fsevents": "*"},
      "peerDependencies": {"react-dom": ">=18"}
    }"""

    deps = parse_package_json("web/package.json", text)

    assert summary(deps) == {
        ("react", "^19.0.0", "runtime"),
        ("vite", "^8.0.0", "dev"),
        ("fsevents", None, "optional"),
        ("react-dom", ">=18", "peer"),
    }
    assert {d.ecosystem for d in deps} == {Ecosystem.NPM}


def test_gemfile_groups() -> None:
    text = dedent("""
        source "https://rubygems.org"
        ruby "3.3.0"
        gem "rails", "~> 8.0.1"
        gem 'pg' # database
        gem "bootsnap", require: false
        if ENV["REDIS"]
          gem "redis"
        end
        group :development, :test do
          gem "rspec-rails", ">= 6"
          platforms :mri do
            gem "debug"
          end
        end
        gem "puma", group: [:production]
        gem "rubocop", group: :development
        group :production do
          gem "lograge"
        end
    """)

    assert summary(parse_gemfile("Gemfile", text)) == {
        ("rails", "~> 8.0.1", "runtime"),
        ("pg", None, "runtime"),
        ("bootsnap", None, "runtime"),
        ("redis", None, "runtime"),
        ("rspec-rails", ">= 6", "dev"),
        ("debug", None, "dev"),
        ("puma", None, "runtime"),
        ("rubocop", None, "dev"),
        ("lograge", None, "runtime"),
    }


def test_go_mod_skips_indirect() -> None:
    text = dedent("""
        module example.com/app

        go 1.23

        require github.com/spf13/cobra v1.8.1

        require (
            github.com/gin-gonic/gin v1.10.0
            golang.org/x/sys v0.20.0 // indirect
        )
    """)

    assert summary(parse_go_mod("go.mod", text)) == {
        ("github.com/spf13/cobra", "v1.8.1", "runtime"),
        ("github.com/gin-gonic/gin", "v1.10.0", "runtime"),
    }


def test_cargo_toml() -> None:
    text = dedent("""
        [dependencies]
        serde = { version = "1.0", features = ["derive"] }
        tokio = "1"
        local = { path = "../local" }
        [dev-dependencies]
        insta = "1.40"
    """)

    assert summary(parse_cargo_toml("Cargo.toml", text)) == {
        ("serde", "1.0", "runtime"),
        ("tokio", "1", "runtime"),
        ("local", None, "runtime"),
        ("insta", "1.40", "dev"),
    }


def test_composer_json_skips_platform_requirements() -> None:
    text = '{"require": {"php": "^8.2", "ext-json": "*", "laravel/framework": "^11.0"},'
    text += ' "require-dev": {"phpunit/phpunit": "^11"}}'

    assert summary(parse_composer_json("composer.json", text)) == {
        ("laravel/framework", "^11.0", "runtime"),
        ("phpunit/phpunit", "^11", "dev"),
    }


@pytest.mark.parametrize(
    ("parser", "text"),
    [
        (parse_package_json, "{not json"),
        (parse_package_json, "[1, 2]"),
        (parse_pyproject, "[project\nname="),
    ],
)
def test_invalid_manifests(parser: Callable[[str, str], list[Dependency]], text: str) -> None:
    with pytest.raises(ManifestError):
        parser("m", text)


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("pyproject.toml", parse_pyproject),
        ("api/package.json", parse_package_json),
        ("requirements.txt", parse_requirements),
        ("requirements/dev.txt", parse_requirements),
        ("docs/requirements-docs.txt", parse_requirements),
        ("notes.txt", None),
        ("package-lock.json", None),
    ],
)
def test_parser_for(path: str, expected: object) -> None:
    assert parser_for(path) is expected


def test_python_names_are_normalized() -> None:
    assert normalize_python_name("Flask_SQLAlchemy") == "flask-sqlalchemy"
    assert normalize_python_name("zope.interface") == "zope-interface"


def test_gemspec() -> None:
    text = dedent("""
        Gem::Specification.new do |spec|
          spec.name = "tool"
          spec.add_dependency "railties", ">= 7.0"
          spec.add_runtime_dependency("warden", "~> 1.2.3")
          s.add_dependency 'bcrypt', ['>= 3.0', '< 4']
          spec.add_dependency "orm_adapter" # no version
          spec.add_development_dependency "rake"
          # spec.add_dependency "commented"
          spec.add_dependency name_from_a_variable
        end
    """)

    assert summary(parse_gemspec("tool.gemspec", text)) == {
        ("railties", ">= 7.0", "runtime"),
        ("warden", "~> 1.2.3", "runtime"),
        ("bcrypt", ">= 3.0", "runtime"),
        ("orm_adapter", None, "runtime"),
        ("rake", None, "dev"),
    }
    assert parser_for("gems/tool/tool.gemspec") is parse_gemspec
