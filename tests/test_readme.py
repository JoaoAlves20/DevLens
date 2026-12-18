"""The READMEs: their links work, and the PyPI page built from them is up to date."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _pypi_readme() -> ModuleType:
    spec = importlib.util.spec_from_file_location("pypi_readme", ROOT / "scripts/pypi_readme.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_pypi_page_is_up_to_date() -> None:
    page = (ROOT / "docs" / "pypi-readme.md").read_text(encoding="utf-8")
    assert page == _pypi_readme().build(), "run: uv run python scripts/pypi_readme.py"


def test_the_pypi_page_has_both_languages_and_no_relative_links() -> None:
    page = _pypi_readme().build()
    assert "# DevLens\n" in page
    assert "# DevLens (Português)\n" in page
    targets = re.findall(r"\]\(([^)]+)\)|src=\"([^\"]+)\"", page)
    for markdown, html in targets:
        target = markdown or html
        assert target.startswith(("https://", "#")), target


@pytest.mark.parametrize("readme", ["README.md", "README.pt-BR.md"])
def test_relative_links_point_to_existing_files(readme: str) -> None:
    text = (ROOT / readme).read_text(encoding="utf-8")
    for target in re.findall(r"\]\(([^)#:]+)\)", text):
        assert (ROOT / target).exists(), f"{readme}: {target}"


def test_both_readmes_have_the_same_sections() -> None:
    def shape(name: str) -> list[int]:
        text = (ROOT / name).read_text(encoding="utf-8")
        return [len(m) for m in re.findall(r"^(#+) ", text, re.M)]

    assert shape("README.md") == shape("README.pt-BR.md")
