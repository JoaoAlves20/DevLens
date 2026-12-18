"""Function metrics shared by the language plugins: complexity and lines of code.

A plugin finds, in its own syntax, the *spans* (byte ranges where decision points belong to a
function, a class or nothing) and the decision *points*; :func:`complexity` assigns every point
to the innermost span around it.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from itertools import accumulate

from devlens.structure.languages import Language
from devlens.structure.lines import line_kinds


@dataclass(frozen=True)
class Span:
    """A byte range of the tree. ``function`` is the index of a function, ``None`` otherwise."""

    start: int
    end: int
    function: int | None


def complexity(count: int, spans: Sequence[Span], points: Sequence[int]) -> list[int]:
    """1 + the decision points whose innermost enclosing span is the function's own.

    Points inside a nested function or class belong to it; points in a span without a function
    (a class body, or what a plugin wants ignored) count for nobody.
    """
    ordered = sorted(spans, key=lambda s: (s.start, -s.end))
    totals = [1] * count
    stack: list[Span] = []
    next_span = 0
    for point in sorted(points):
        while next_span < len(ordered) and ordered[next_span].start <= point:
            span = ordered[next_span]
            while stack and stack[-1].end <= span.start:
                stack.pop()
            stack.append(span)
            next_span += 1
        while stack and stack[-1].end <= point:
            stack.pop()
        if stack and stack[-1].function is not None:
            totals[stack[-1].function] += 1
    return totals


def code_line_counter(source: bytes, language: Language) -> Callable[[int, int], int]:
    """A function giving the lines of code between two 0-based lines, both included."""
    kinds = line_kinds(source.decode("utf-8", errors="replace").split("\n"), language)
    before = [0, *accumulate(kind == "code" for kind in kinds)]
    return lambda first, last: before[last + 1] - before[first]
