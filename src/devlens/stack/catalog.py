"""The technologies DevLens recognizes, and the evidence that reveals each one (D-042).

A technology is detected from a declared dependency (``ecosystem:name``) or from a file
(an exact path, a file name anywhere, or a ``fnmatch`` pattern on the path). Adding one is a
single entry plus a test.
"""

from __future__ import annotations

from dataclasses import dataclass

from devlens.report import Ecosystem, TechnologyCategory

FW = TechnologyCategory.FRAMEWORK
LIB = TechnologyCategory.LIBRARY
DB = TechnologyCategory.DATABASE
TEST = TechnologyCategory.TESTING
QA = TechnologyCategory.QUALITY
BUILD = TechnologyCategory.BUILD
PM = TechnologyCategory.PACKAGE_MANAGER
CI = TechnologyCategory.CI
CONTAINER = TechnologyCategory.CONTAINER
INFRA = TechnologyCategory.INFRASTRUCTURE

PY, JS, RB = Ecosystem.PYPI, Ecosystem.NPM, Ecosystem.RUBYGEMS
GO, RS, PHP = Ecosystem.GO, Ecosystem.CRATES_IO, Ecosystem.PACKAGIST


@dataclass(frozen=True)
class Tech:
    name: str
    category: TechnologyCategory
    #: (ecosystem, package name); Python names are normalized (PEP 503).
    packages: tuple[tuple[Ecosystem, str], ...] = ()
    #: File names matched anywhere in the repository (``Dockerfile``).
    filenames: tuple[str, ...] = ()
    #: ``fnmatch`` patterns matched against the whole path (``.github/workflows/*.yml``).
    paths: tuple[str, ...] = ()


def _py(*names: str) -> tuple[tuple[Ecosystem, str], ...]:
    return tuple((PY, n) for n in names)


def _js(*names: str) -> tuple[tuple[Ecosystem, str], ...]:
    return tuple((JS, n) for n in names)


def _rb(*names: str) -> tuple[tuple[Ecosystem, str], ...]:
    return tuple((RB, n) for n in names)


CATALOG: tuple[Tech, ...] = (
    # ------------------------------------------------------------------ Python
    Tech("Django", FW, _py("django")),
    Tech("Flask", FW, _py("flask")),
    Tech("FastAPI", FW, _py("fastapi")),
    Tech("Starlette", FW, _py("starlette")),
    Tech("Typer", LIB, _py("typer")),
    Tech("Click", LIB, _py("click")),
    Tech("Pydantic", LIB, _py("pydantic")),
    Tech("SQLAlchemy", LIB, _py("sqlalchemy", "flask-sqlalchemy")),
    Tech("Celery", LIB, _py("celery")),
    Tech("pandas", LIB, _py("pandas")),
    Tech("NumPy", LIB, _py("numpy")),
    Tech("pytest", TEST, _py("pytest"), filenames=("pytest.ini", "conftest.py")),
    Tech("Ruff", QA, _py("ruff"), filenames=("ruff.toml", ".ruff.toml")),
    Tech("mypy", QA, _py("mypy"), filenames=("mypy.ini",)),
    Tech("Black", QA, _py("black")),
    Tech("uv", PM, filenames=("uv.lock",)),
    Tech("Poetry", PM, filenames=("poetry.lock",)),
    Tech("Pipenv", PM, filenames=("Pipfile",)),
    Tech("pip", PM, paths=("requirements*.txt", "*/requirements*.txt", "requirements/*.txt")),
    # ------------------------------------------------------------------ JavaScript / TypeScript
    Tech("React", FW, _js("react")),
    Tech(
        "Next.js",
        FW,
        _js("next"),
        filenames=("next.config.js", "next.config.mjs", "next.config.ts"),
    ),
    Tech("Vue", FW, _js("vue")),
    Tech("Nuxt", FW, _js("nuxt"), filenames=("nuxt.config.ts", "nuxt.config.js")),
    Tech("Svelte", FW, _js("svelte")),
    Tech("SvelteKit", FW, _js("@sveltejs/kit")),
    Tech("Angular", FW, _js("@angular/core"), filenames=("angular.json",)),
    Tech("Express", FW, _js("express")),
    Tech("NestJS", FW, _js("@nestjs/core")),
    Tech("React Router", LIB, _js("react-router", "react-router-dom")),
    Tech("TanStack Query", LIB, _js("@tanstack/react-query", "@tanstack/vue-query")),
    Tech("Redux", LIB, _js("redux", "@reduxjs/toolkit")),
    Tech("Tailwind CSS", LIB, _js("tailwindcss"), filenames=("tailwind.config.js",)),
    Tech("Prisma", LIB, _js("prisma", "@prisma/client"), paths=("*schema.prisma",)),
    Tech("TypeScript", BUILD, _js("typescript"), filenames=("tsconfig.json",)),
    Tech(
        "Vite",
        BUILD,
        _js("vite"),
        filenames=("vite.config.ts", "vite.config.js", "vite.config.mjs"),
    ),
    Tech("webpack", BUILD, _js("webpack"), filenames=("webpack.config.js",)),
    Tech("Jest", TEST, _js("jest"), filenames=("jest.config.js", "jest.config.ts")),
    Tech("Vitest", TEST, _js("vitest"), filenames=("vitest.config.ts", "vitest.config.js")),
    Tech("Playwright", TEST, _js("@playwright/test"), filenames=("playwright.config.ts",)),
    Tech("Cypress", TEST, _js("cypress"), filenames=("cypress.config.ts", "cypress.config.js")),
    Tech(
        "ESLint",
        QA,
        _js("eslint"),
        filenames=("eslint.config.js", "eslint.config.mjs", ".eslintrc.json", ".eslintrc.js"),
    ),
    Tech("Prettier", QA, _js("prettier"), filenames=(".prettierrc", ".prettierrc.json")),
    Tech("Oxlint", QA, _js("oxlint"), filenames=(".oxlintrc.json",)),
    Tech("Biome", QA, _js("@biomejs/biome"), filenames=("biome.json",)),
    Tech("npm", PM, filenames=("package-lock.json",)),
    Tech("Yarn", PM, filenames=("yarn.lock",)),
    Tech("pnpm", PM, filenames=("pnpm-lock.yaml",)),
    Tech("Bun", PM, filenames=("bun.lock", "bun.lockb")),
    # ------------------------------------------------------------------ Ruby
    Tech("Ruby on Rails", FW, _rb("rails"), paths=("config/application.rb",)),
    Tech("Sinatra", FW, _rb("sinatra")),
    Tech("Sidekiq", LIB, _rb("sidekiq")),
    Tech("RSpec", TEST, _rb("rspec", "rspec-rails"), filenames=(".rspec",)),
    Tech("Minitest", TEST, _rb("minitest")),
    Tech("RuboCop", QA, _rb("rubocop"), filenames=(".rubocop.yml",)),
    Tech("Bundler", PM, filenames=("Gemfile.lock",)),
    # ------------------------------------------------------------------ Go, Rust, PHP
    Tech("Gin", FW, ((GO, "github.com/gin-gonic/gin"),)),
    Tech("Echo", FW, ((GO, "github.com/labstack/echo/v4"),)),
    Tech("Fiber", FW, ((GO, "github.com/gofiber/fiber/v2"),)),
    Tech("Cobra", LIB, ((GO, "github.com/spf13/cobra"),)),
    Tech("Go modules", PM, filenames=("go.mod",)),
    Tech("Axum", FW, ((RS, "axum"),)),
    Tech("Actix Web", FW, ((RS, "actix-web"),)),
    Tech("Tokio", LIB, ((RS, "tokio"),)),
    Tech("Serde", LIB, ((RS, "serde"),)),
    Tech("Cargo", PM, filenames=("Cargo.toml",)),
    Tech("Laravel", FW, ((PHP, "laravel/framework"),), filenames=("artisan",)),
    Tech("Symfony", FW, ((PHP, "symfony/framework-bundle"),)),
    Tech("PHPUnit", TEST, ((PHP, "phpunit/phpunit"),), filenames=("phpunit.xml",)),
    Tech("Composer", PM, filenames=("composer.json",)),
    # ------------------------------------------------------------------ databases
    Tech(
        "PostgreSQL",
        DB,
        (*_py("psycopg", "psycopg2", "psycopg2-binary", "asyncpg"), *_js("pg"), *_rb("pg")),
    ),
    Tech("MySQL", DB, (*_py("mysqlclient", "pymysql"), *_js("mysql2"), *_rb("mysql2"))),
    Tech("SQLite", DB, (*_js("better-sqlite3", "sqlite3"), *_rb("sqlite3"))),
    Tech("MongoDB", DB, (*_py("pymongo", "motor"), *_js("mongodb", "mongoose"), *_rb("mongoid"))),
    Tech("Redis", DB, (*_py("redis"), *_js("redis", "ioredis"), *_rb("redis"))),
    # ------------------------------------------------------------------ CI
    Tech("GitHub Actions", CI, paths=(".github/workflows/*.yml", ".github/workflows/*.yaml")),
    Tech("GitLab CI", CI, paths=(".gitlab-ci.yml",)),
    Tech("CircleCI", CI, paths=(".circleci/config.yml",)),
    Tech("Travis CI", CI, paths=(".travis.yml",)),
    Tech("Azure Pipelines", CI, paths=("azure-pipelines.yml",)),
    Tech("Jenkins", CI, filenames=("Jenkinsfile",)),
    Tech("Bitbucket Pipelines", CI, paths=("bitbucket-pipelines.yml",)),
    Tech("Dependabot", CI, paths=(".github/dependabot.yml", ".github/dependabot.yaml")),
    Tech("pre-commit", QA, filenames=(".pre-commit-config.yaml",)),
    # ------------------------------------------------------------------ containers, infrastructure
    Tech("Docker", CONTAINER, filenames=("Dockerfile", "Containerfile"), paths=("*Dockerfile.*",)),
    Tech(
        "Docker Compose",
        CONTAINER,
        filenames=("docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"),
    ),
    Tech("Dev Containers", CONTAINER, paths=(".devcontainer/devcontainer.json",)),
    Tech("Helm", INFRA, filenames=("Chart.yaml",)),
    Tech("Terraform", INFRA, paths=("*.tf",)),
)
