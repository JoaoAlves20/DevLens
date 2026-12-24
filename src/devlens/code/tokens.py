"""The tokens of a file, for the duplication analysis (D-078, D-083).

A token is a leaf of the syntax tree: a name, a keyword, an operator, a literal. Comments and
whitespace are not tokens, and neither are import statements: they repeat by nature. A string
without interpolation is one token, whatever its length; one with interpolation is read piece by
piece, so the names inside it are names.
"""

from __future__ import annotations

from array import array
from collections.abc import Callable
from dataclasses import dataclass, field

from tree_sitter import Node


@dataclass(frozen=True)
class TokenRules:
    """What the tokens of a grammar are."""

    #: Node types that are names, which a copy may rename. Every type ending in ``identifier``
    #: is one already.
    names: frozenset[str] = frozenset()
    #: Literals read as a single token when they have no interpolation.
    literals: frozenset[str] = frozenset({"string"})
    #: Whether a node is an import statement, left out with everything inside it.
    is_import: Callable[[Node], bool] = lambda _node: False
    #: The node types ``is_import`` is asked about: the others never are imports.
    import_types: frozenset[str] = frozenset()


@dataclass
class TokenStream:
    """The tokens of a file in source order, one entry per token in every sequence.

    Compact on purpose: the tokens of every file stay in memory until the duplication analysis,
    millions of them in a large repository."""

    texts: list[bytes] = field(default_factory=list)
    #: 1 when the token is a name, which a copy may rename consistently.
    names: bytearray = field(default_factory=bytearray)
    lines: array[int] = field(default_factory=lambda: array("i"))
    end_lines: array[int] = field(default_factory=lambda: array("i"))

    def __len__(self) -> int:
        return len(self.texts)


_COMMENTS = frozenset({"comment", "html_comment", "hash_bang_line"})
_INTERPOLATIONS = frozenset({"interpolation", "template_substitution"})


def read_tokens(root: Node, rules: TokenRules) -> TokenStream:
    stream = TokenStream()
    texts, names, lines, end_lines = stream.texts, stream.names, stream.lines, stream.end_lines
    # One object per distinct text: a file repeats the same few hundred tokens.
    known: dict[bytes, bytes] = {}
    # A cursor walks the tree without building the list of children of every node.
    cursor = root.walk()
    while True:
        node = cursor.node
        assert node is not None
        kind = node.type
        if kind not in _COMMENTS and not (kind in rules.import_types and rules.is_import(node)):
            if node.child_count and not (
                kind in rules.literals and all(c.type not in _INTERPOLATIONS for c in node.children)
            ):
                cursor.goto_first_child()
                continue
            text = node.text or b""
            if text.strip():  # Not a zero-width or newline token.
                texts.append(known.setdefault(text, text))
                names.append(kind.endswith("identifier") or kind in rules.names)
                start_row = node.start_point[0]
                lines.append(start_row + 1)
                # A token that ends with its line break (a heredoc) ends on the line before.
                end_row, end_column = node.end_point
                last = end_row if end_column or end_row == start_row else end_row - 1
                end_lines.append(last + 1)
        while not cursor.goto_next_sibling():
            if not cursor.goto_parent():
                return stream


__all__ = ["TokenRules", "TokenStream", "read_tokens"]
