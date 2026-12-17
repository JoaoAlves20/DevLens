from __future__ import annotations

import pytest

from devlens.report import LanguageType
from devlens.structure.languages import LANGUAGES, by_name, detect, needs_first_line


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("src/app.py", "Python"),
        ("web/App.TSX", "TypeScript"),
        ("lib/tasks/db.rake", "Ruby"),
        ("Gemfile", "Ruby"),
        ("docker/Dockerfile", "Dockerfile"),
        ("Dockerfile.dev", "Dockerfile"),
        ("CMakeLists.txt", "CMake"),
        ("notes.txt", "Text"),
        ("README.md", "Markdown"),
        ("config/app.yaml", "YAML"),
    ],
)
def test_detect_by_name_and_extension(path: str, expected: str) -> None:
    language = detect(path)

    assert language is not None
    assert language.name == expected


@pytest.mark.parametrize(
    ("first_line", "expected"),
    [
        ("#!/usr/bin/env python3", "Python"),
        ("#!/usr/bin/python3.12 -u", "Python"),
        ("#!/bin/bash", "Shell"),
        ("#!/usr/bin/env -S node --no-warnings", "JavaScript"),
        ("#! /usr/bin/env ruby", "Ruby"),
    ],
)
def test_detect_by_shebang(first_line: str, expected: str) -> None:
    language = detect("bin/tool", first_line)

    assert language is not None
    assert language.name == expected


@pytest.mark.parametrize("first_line", [None, "plain text", "#!", "#!/usr/bin/env", "#!/x/awk"])
def test_unknown_files(first_line: str | None) -> None:
    assert detect("bin/tool", first_line) is None


def test_unknown_extension() -> None:
    assert detect("image.png") is None
    assert not needs_first_line("image.png")


def test_only_extensionless_files_need_the_first_line() -> None:
    assert needs_first_line("bin/tool")
    assert not needs_first_line("Makefile")
    assert not needs_first_line("Dockerfile.prod")


def test_table_has_no_conflicts() -> None:
    extensions = [ext for lang in LANGUAGES for ext in lang.extensions]
    names = [lang.name for lang in LANGUAGES]

    assert len(extensions) == len(set(extensions))
    assert len(names) == len(set(names))
    assert all(ext == ext.lower() and ext.startswith(".") for ext in extensions)


def test_language_types() -> None:
    assert by_name("Python").type is LanguageType.PROGRAMMING
    assert by_name("HTML").type is LanguageType.MARKUP
    assert by_name("JSON").type is LanguageType.DATA
    assert by_name("Markdown").type is LanguageType.PROSE
