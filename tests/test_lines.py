from __future__ import annotations

from textwrap import dedent

import pytest

from devlens.report import LineCounts
from devlens.structure.languages import by_name
from devlens.structure.lines import count_lines


def counts(language: str, source: str) -> tuple[int, int, int]:
    result = count_lines(dedent(source).strip("\n"), by_name(language))
    return result.code, result.comment, result.blank


def test_python_docstrings_and_comments() -> None:
    source = '''
        """Module docstring
        spanning two lines."""
        import os  # trailing comment is still code

        # a comment
        def f():
            """One-line docstring."""
            return os.sep
    '''
    assert counts("Python", source) == (3, 4, 1)


def test_python_multiline_string_is_code() -> None:
    source = '''
        query = """
        SELECT 1
        # not a comment, we are inside a string
        """
        x = 1
    '''
    assert counts("Python", source) == (5, 0, 0)


def test_c_like_block_comments() -> None:
    source = """
        /* header
         * more header
         */
        int a = 1; /* code first */
        /* comment first */ int b = 2;
        // line comment
        /* one line */
    """
    assert counts("C", source) == (2, 5, 0)


def test_javascript_template_literal_hides_markers() -> None:
    source = """
        const html = `
          // this is text
          /* and so is this
        `;
        // real comment
    """
    assert counts("JavaScript", source) == (4, 1, 0)


def test_ruby_begin_end_block() -> None:
    source = """
        =begin
        documentation
        =end
        puts 1 # trailing
    """
    assert counts("Ruby", source) == (1, 3, 0)


def test_lua_long_comment_wins_over_line_comment() -> None:
    source = """
        --[[ block
        still block ]] print(1)
        -- line
    """
    assert counts("Lua", source) == (1, 2, 0)


def test_html_comments() -> None:
    assert counts("HTML", "<!-- c -->\n<p>hi</p>\n<!--\nlong\n-->") == (1, 4, 0)


def test_data_languages_without_comments_count_content() -> None:
    assert counts("JSON", '{\n  "a": 1\n}\n\n') == (3, 0, 0)


def test_blank_lines_inside_a_block_are_blank() -> None:
    assert counts("C", "/*\n\n*/\n") == (0, 2, 1)


def test_empty_text() -> None:
    assert count_lines("", by_name("Python")) == LineCounts(code=0, comment=0, blank=0)


@pytest.mark.parametrize("ending", ["\n", "\r\n"])
def test_line_endings(ending: str) -> None:
    text = ending.join(["x = 1", "", "# c"])

    assert count_lines(text, by_name("Python")) == LineCounts(code=1, comment=1, blank=1)
