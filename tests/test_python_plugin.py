from __future__ import annotations

from textwrap import dedent

import pytest

from devlens.code.plugin import RawImport
from devlens.code.python import PythonPlugin

PLUGIN = PythonPlugin()


def parse(source: str) -> tuple[list[RawImport], dict[str, tuple[int, int, int, int]]]:
    parsed = PLUGIN.parse("x.py", dedent(source).encode())
    functions = {f.name: (f.line, f.end_line, f.code_lines, f.complexity) for f in parsed.functions}
    return parsed.imports, functions


def complexity(body: str) -> int:
    source = "def f(a, b, c):\n" + "\n".join("    " + line for line in dedent(body).splitlines())
    _, functions = parse(source)
    return functions["f"][3]


def test_imports_as_written() -> None:
    imports, _ = parse(
        """\
        import a.b as c, d
        from . import x
        from ..m.n import (y as z, w)
        from .q import *
        from __future__ import annotations
        def f():
            import inside
        """
    )

    assert imports == [
        RawImport(module="a.b", names=(), line=1),
        RawImport(module="d", names=(), line=1),
        RawImport(module=".", names=("x",), line=2),
        RawImport(module="..m.n", names=("y", "w"), line=3),
        RawImport(module=".q", names=("*",), line=4),
        RawImport(module="inside", names=(), line=7),
    ]


def test_functions_are_qualified_and_measured() -> None:
    _, functions = parse(
        """\
        def top():
            # a comment
            return 1

        class Outer:
            @staticmethod
            def method():
                def helper():
                    pass

                return helper

            class Inner:
                async def run(self):
                    pass
        """
    )

    assert functions == {
        "top": (1, 3, 2, 1),
        "Outer.method": (7, 11, 4, 1),
        "Outer.method.helper": (8, 9, 2, 1),
        "Outer.Inner.run": (14, 15, 2, 1),
    }


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("pass", 1),
        ("if a:\n    pass\nelif b:\n    pass\nelse:\n    pass", 3),
        ("for x in a:\n    pass\nelse:\n    pass", 3),
        ("while a:\n    pass", 2),
        ("try:\n    pass\nexcept A:\n    pass\nexcept B:\n    pass\nelse:\n    pass", 4),
        ("return a and b or c", 3),
        ("return 1 if a else 2", 2),
        ("return [x for x in a if x for y in b]", 4),
        ("match a:\n    case 1:\n        pass\n    case _:\n        pass", 3),
        # As Radon: an assert counts once, whatever it contains.
        ("assert all(x for x in a if x)", 2),
        # Nested functions are measured on their own.
        ("def g():\n    if a:\n        pass\nreturn g", 1),
        ("with a:\n    pass", 1),
    ],
)
def test_cyclomatic_complexity(body: str, expected: int) -> None:
    assert complexity(body) == expected


def test_broken_source_still_parses() -> None:
    imports, functions = parse("import ok\ndef broken(:\n    pass\ndef fine():\n    pass\n")

    assert RawImport(module="ok", names=(), line=1) in imports
    assert "fine" in functions


def test_imports_under_type_checking_are_type_only() -> None:
    imports, _ = parse(
        """\
        from typing import TYPE_CHECKING
        if TYPE_CHECKING:
            from .app import App
            if sys.version_info >= (3, 11):
                import nested
        elif other:
            import elif_branch
        else:
            import else_branch
        if typing.TYPE_CHECKING:
            import qualified
        if not TYPE_CHECKING:
            import negated
        """
    )

    assert {i.module: i.type_only for i in imports} == {
        "typing": False,
        ".app": True,
        "nested": True,
        "elif_branch": False,
        "else_branch": False,
        "qualified": True,
        "negated": False,
    }
