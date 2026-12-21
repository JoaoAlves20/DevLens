"""The tokens of a file, for the duplication analysis (D-078, D-083).

A token is a leaf of the syntax tree: a name, a keyword, an operator, a literal. Comments and
whitespace are not tokens, and neither are import statements: they repeat by nature. A string
without interpolation is one token, whatever its length; one with interpolation is read piece by
piece, so the names inside it are names.
"""

from __future__ import annotations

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


@dataclass
class TokenStream:
    """The tokens of a file in source order, one entry per token in every list."""

    texts: list[bytes] = field(default_factory=list)
    #: Whether the token is a name, which a copy may rename consistently.
    names: list[bool] = field(default_factory=list)
    lines: list[int] = field(default_factory=list)
    end_lines: list[int] = field(default_factory=list)

    def __len__(self) -> int:
        return len(self.texts)


_COMMENTS = frozenset({"comment", "html_comment", "hash_bang_line"})
_INTERPOLATIONS = frozenset({"interpolation", "template_substitution"})


def read_tokens(root: Node, rules: TokenRules) -> TokenStream:
    stream = TokenStream()
    # One object per distinct text: a file repeats the same few hundred tokens.
    known: dict[bytes, bytes] = {}
    stack = [root]
    while stack:
        node = stack.pop()
        kind = node.type
        if kind in _COMMENTS or rules.is_import(node):
            continue
        children = node.children
        whole = kind in rules.literals and all(c.type not in _INTERPOLATIONS for c in children)
        if children and not whole:
            stack.extend(reversed(children))
            continue
        text = node.text or b""
        if not text.strip():
            continue  # Zero-width and newline tokens.
        stream.texts.append(known.setdefault(text, text))
        stream.names.append(kind.endswith("identifier") or kind in rules.names)
        stream.lines.append(node.start_point[0] + 1)
        # A token that ends with its line break (a heredoc) ends on the line before.
        end_row, end_column = node.end_point
        last = end_row if end_column or end_row == node.start_point[0] else end_row - 1
        stream.end_lines.append(last + 1)
    return stream


__all__ = ["TokenRules", "TokenStream", "read_tokens"]
