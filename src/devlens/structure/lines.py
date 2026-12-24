"""Counting code, comment and blank lines (D-036).

A line is **blank** when it has only whitespace, **comment** when everything on it is inside a
comment, and **code** otherwise (a line with code and a trailing comment is code). For data
and prose languages, "code" simply means a line with content.

Known limitation, accepted in D-036: comment markers inside single-line strings are not
recognized as strings (``s = "/*"`` opens a comment). Multi-line strings that commonly hold
such markers (Python triple quotes, JavaScript template literals) are handled.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Iterator
from functools import cache
from typing import Literal

from devlens.report import LineCounts
from devlens.structure.languages import Language

#: An open multi-line construct: (closing marker, whether its lines are code).
_Open = tuple[str, bool] | None
LineKind = Literal["code", "comment", "blank"]


def count_lines(text: str, language: Language) -> LineCounts:
    kinds = Counter(line_kinds(text.splitlines(), language))
    return LineCounts(code=kinds["code"], comment=kinds["comment"], blank=kinds["blank"])


def line_kinds(lines: Iterable[str], language: Language) -> Iterator[LineKind]:
    """The kind of each line, in order (lets callers count any range of lines)."""
    state: _Open = None
    markers = _markers(language)
    for raw in lines:
        line = raw.strip()
        if not line:
            yield "blank"
            continue
        if state is None and (markers is None or not markers.search(line)):
            yield "code"  # Most lines: no comment or string marker at all.
            continue
        has_code, state = _scan(line, language, state)
        yield "code" if has_code else "comment"


@cache
def _markers(language: Language) -> re.Pattern[str] | None:
    """Finds any text that may open a comment or a multi-line string; None when nothing can."""
    found = {
        *language.line_comments,
        *(start for start, _ in language.block_comments),
        *(start for start, _ in language.line_start_blocks),
        *language.multiline_strings,
    }
    if not found:
        return None
    return re.compile("|".join(re.escape(marker) for marker in sorted(found)))


def _scan(line: str, lang: Language, state: _Open) -> tuple[bool, _Open]:
    """Classify one stripped line; return whether it holds code and what is left open."""
    pos, end_of_line = 0, len(line)
    has_code = False
    at_line_start = state is None

    while pos < end_of_line:
        if state is not None:
            closing, is_code = state
            has_code = has_code or is_code
            found = line.find(closing, pos)
            if found < 0:
                return has_code, state
            pos, state = found + len(closing), None
            continue

        while pos < end_of_line and line[pos].isspace():
            pos += 1
        if pos >= end_of_line:
            break

        if at_line_start:
            at_line_start = False
            opened = next(
                ((start, end) for start, end in lang.line_start_blocks if line.startswith(start)),
                None,
            )
            if opened:
                pos, state = len(opened[0]), (opened[1], False)
                continue

        token = _next_token(line, pos, lang)
        if token is None:
            return True, None
        index, kind, opening, closing = token
        if index > pos:
            has_code = True
        if kind == "line":
            return has_code, None
        pos, state = index + len(opening), (closing, kind == "string")

    return has_code, state


def _next_token(line: str, pos: int, lang: Language) -> tuple[int, str, str, str] | None:
    """The earliest comment or multi-line string opening at or after ``pos``."""
    candidates: list[tuple[int, int, str, str, str]] = []
    for marker in lang.line_comments:
        if (i := line.find(marker, pos)) >= 0:
            candidates.append((i, -len(marker), "line", marker, ""))
    for start, end in lang.block_comments:
        if (i := line.find(start, pos)) >= 0:
            candidates.append((i, -len(start), "block", start, end))
    for quote in lang.multiline_strings:
        if (i := line.find(quote, pos)) >= 0:
            candidates.append((i, -len(quote), "string", quote, quote))
    if not candidates:
        return None
    index, _, kind, opening, closing = min(candidates)
    return index, kind, opening, closing
