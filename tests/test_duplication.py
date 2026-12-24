"""Duplicated code: tokens, matching, groups and findings (Day 10)."""

from __future__ import annotations

import itertools
import random
from array import array
from collections import defaultdict
from pathlib import Path

import pytest

from devlens.analyze import analyze
from devlens.code import PLUGINS
from devlens.code.tokens import TokenStream
from devlens.duplication import _Corpus, analyze_duplication
from devlens.report import Clone, Duplication, DuplicationThresholds, Finding, Severity

SMALL = DuplicationThresholds(min_tokens=20, min_lines=3, medium=30)

BLOCK = """\
def total(user, items):
    result = 0
    for item in items:
        if item.owner == user:
            result = result + item.price * item.amount
    log("total", result)
    return result
"""


def tokens(path: str, source: str) -> TokenStream:
    language = {"py": "Python", "js": "JavaScript", "ts": "TypeScript", "rb": "Ruby"}[
        path.rpartition(".")[2]
    ]
    stream = PLUGINS[language].parse(path, source.encode()).tokens
    assert stream is not None
    return stream


def texts(path: str, source: str) -> list[str]:
    return [text.decode() for text in tokens(path, source).texts]


def find(
    files: dict[str, str], thresholds: DuplicationThresholds = SMALL
) -> tuple[Duplication, list[Finding]]:
    return analyze_duplication([{p: tokens(p, s) for p, s in files.items()}], thresholds)


def places(clone: Clone) -> list[tuple[str, int | None, int | None]]:
    return [(at.path, at.line, at.end_line) for at in clone.locations]


# -------------------------------------------------------------------------------------- tokens


def test_python_tokens_skip_comments_and_imports() -> None:
    source = 'import os\nfrom a import (\n    b,\n)\n# note\nx = f(os, "a b")  # why\n'
    assert texts("a.py", source) == ["x", "=", "f", "(", "os", ",", '"a b"', ")"]


def test_names_inside_an_interpolated_string_are_names() -> None:
    stream = tokens("a.py", 'x = f"hi {user}"\n')
    assert b"user" in stream.texts
    assert stream.names[stream.texts.index(b"user")]


def test_javascript_tokens_skip_every_kind_of_import() -> None:
    source = """\
import a from 'a'
export { b } from './b'
const c = require('c')
var d = require('d').x, e = require('e')
require('f')
const g = 1
"""
    assert texts("a.js", source) == ["const", "g", "=", "1"]


def test_a_require_that_does_something_is_code() -> None:
    assert "require" in texts("a.js", "const app = require('express')()\n")


def test_ruby_tokens_skip_requires_and_keep_symbols_as_literals() -> None:
    stream = tokens("a.rb", 'require "json"\nrequire_relative "b"\n@a = Foo.bar(:x)\n')
    assert stream.texts[0] == b"@a"
    names = {text for text, name in zip(stream.texts, stream.names, strict=True) if name}
    assert names == {b"@a", b"Foo", b"bar"}


def test_declaration_files_have_no_tokens() -> None:
    parsed = PLUGINS["TypeScript"].parse("a.d.ts", b"export declare const a: string\n")
    assert parsed.tokens is None


# ------------------------------------------------------------------------------------ matching


def test_an_exact_copy() -> None:
    result, findings = find({"a.py": BLOCK, "b.py": "\n\n" + BLOCK})
    [clone] = result.clones
    assert places(clone) == [("a.py", 1, 7), ("b.py", 3, 9)]
    assert not clone.renamed
    assert (result.compared_lines, result.duplicated_lines, result.ratio) == (14, 14, 1.0)
    [finding] = findings
    assert finding.rule_id == "duplication.clone"
    assert finding.severity is Severity.LOW
    assert finding.message == "7 lines at a.py:1 are repeated at b.py:3"
    assert finding.location == clone.locations[0]
    assert finding.related == clone.locations[1:]


def test_a_copy_with_consistently_renamed_names() -> None:
    copy = BLOCK.replace("user", "pet").replace("item", "toy").replace("result", "answer")
    result, findings = find({"a.py": BLOCK, "b.py": copy})
    [clone] = result.clones
    assert clone.renamed
    assert places(clone) == [("a.py", 1, 7), ("b.py", 1, 7)]
    assert "repeated with renamed identifiers at b.py:1" in findings[0].message


def test_an_inconsistent_renaming_is_not_a_copy() -> None:
    copy = BLOCK.replace("return result", "return items")
    result, _ = find({"a.py": BLOCK, "b.py": copy})
    [clone] = result.clones
    # Everything matches until the name that breaks the renaming.
    assert clone.locations[1].end_line == 7
    assert clone.tokens == len(tokens("a.py", BLOCK)) - 1


def test_names_far_apart_must_be_consistent_too() -> None:
    """The window alone would not notice: the two uses are further apart than its size."""
    middle = "".join(f"call_{n}({n})\n" for n in range(12))
    a = "first = 1\n" + middle + "use(first)\n"
    b = "first = 1\n" + middle + "use(other)\n"
    result, _ = find({"a.py": a, "b.py": b})
    [clone] = result.clones
    # The longest consistent piece leaves the first name out; the whole files do not match.
    assert clone.tokens == len(tokens("a.py", a)) - 1


def test_different_literals_are_not_a_copy() -> None:
    copy = BLOCK.replace("0", "1").replace('"total"', '"sum"').replace("*", "/")
    assert find({"a.py": BLOCK, "b.py": copy})[0].clones == []


def test_comments_and_layout_do_not_matter() -> None:
    copy = BLOCK.replace("    result = 0\n", "    # start\n\n    result = 0\n")
    [clone] = find({"a.py": BLOCK, "b.py": copy})[0].clones
    assert places(clone) == [("a.py", 1, 7), ("b.py", 1, 9)]
    assert clone.lines == 9


def test_copies_inside_one_file() -> None:
    [clone] = find({"a.py": BLOCK + "\n\n" + BLOCK})[0].clones
    assert places(clone) == [("a.py", 1, 7), ("a.py", 10, 16)]


def test_a_repetitive_list_does_not_overlap_itself() -> None:
    result, _ = find({"a.py": "".join(f"add(name_{n}, 1)\n" for n in range(40))})
    for clone in result.clones:
        spans = [(at.line or 0, at.end_line or 0) for at in clone.locations]
        assert all(a[1] <= b[0] for a, b in itertools.pairwise(spans))


# -------------------------------------------------------------------------------------- groups


def test_several_copies_are_one_group_and_one_finding() -> None:
    result, findings = find({f"{name}.py": BLOCK for name in "abcdef"})
    [clone] = result.clones
    assert len(clone.locations) == 6
    assert findings[0].message.endswith("at b.py:1, c.py:1, d.py:1 and 2 more")
    assert len(findings[0].related) == 5


def test_a_partial_third_copy_gets_its_own_group() -> None:
    extra = 'def other(a, b):\n    c = a - b\n    save("x", c, a)\n    return c - a - b\n'
    long = BLOCK + extra
    result, _ = find({"a.py": long, "b.py": long, "c.py": BLOCK})
    assert [len(c.locations) for c in result.clones] == [2, 3]
    assert result.clones[0].lines == 11
    assert result.duplicated_lines == 11 + 11 + 7


def test_small_copies_are_left_out() -> None:
    assert find({"a.py": BLOCK, "b.py": BLOCK}, DuplicationThresholds())[0].clones == []
    tall = DuplicationThresholds(min_tokens=20, min_lines=8)
    assert find({"a.py": BLOCK, "b.py": BLOCK}, tall)[0].clones == []


def test_severity_grows_with_the_size() -> None:
    thresholds = SMALL.model_copy(update={"medium": 7})
    assert find({"a.py": BLOCK, "b.py": BLOCK}, thresholds)[1][0].severity is Severity.MEDIUM


def test_languages_of_different_groups_are_not_compared() -> None:
    a, b = {"a.py": tokens("a.py", BLOCK)}, {"b.py": tokens("b.py", BLOCK)}
    assert analyze_duplication([a, b], SMALL)[0].clones == []
    assert len(analyze_duplication([a | b], SMALL)[0].clones) == 1


def test_no_code() -> None:
    result, findings = analyze_duplication([])
    assert (result.ratio, result.clones, findings) == (0.0, [], [])


# ---------------------------------------------------------------------- against a naive version


def _encode(stream: TokenStream, start: int, size: int) -> tuple[object, ...]:
    """The definition itself: names numbered by order of appearance inside the piece."""
    numbers: dict[bytes, int] = {}
    return tuple(
        numbers.setdefault(text, len(numbers)) if name else text
        for text, name in zip(
            stream.texts[start : start + size], stream.names[start : start + size], strict=True
        )
    )


@pytest.mark.parametrize("seed", range(12))
def test_the_rolling_hash_finds_what_the_definition_finds(seed: int) -> None:
    rng = random.Random(seed)
    window = 6
    files = {}
    for path in ("a", "b", "c"):
        size = rng.randrange(4, 160)
        names = [rng.random() < 0.6 for _ in range(size)]
        files[path] = TokenStream(
            texts=[rng.choice([b"x", b"y", b"z"] if n else [b"(", b")"]) for n in names],
            names=bytearray(names),
            lines=array("i", range(1, size + 1)),
            end_lines=array("i", range(1, size + 1)),
        )
    naive: dict[tuple[object, ...], list[int]] = defaultdict(list)
    offset = 0
    for path in sorted(files):
        for at in range(len(files[path]) - window + 1):
            naive[_encode(files[path], at, window)].append(offset + at)
        offset += len(files[path])
    seeds, _ = _Corpus(files)._seeds(window)
    assert sorted(seeds.values()) == sorted(p for p in naive.values() if len(p) > 1)

    thresholds = DuplicationThresholds.model_construct(min_tokens=window, min_lines=1, medium=30)
    for clone in analyze_duplication([files], thresholds)[0].clones:
        pieces = {
            _encode(files[at.path], (at.line or 0) - 1, clone.tokens) for at in clone.locations
        }
        assert len(pieces) == 1


# ------------------------------------------------------------------------------------ pipeline


def test_analyze_compares_tests_but_not_generated_or_vendored_code(tmp_path: Path) -> None:
    for path in ("src/a.py", "tests/test_a.py", "dist/a.py", "vendor/a.py"):
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(BLOCK, encoding="utf-8")
    (tmp_path / "devlens.toml").write_text(
        "[thresholds]\nduplication = { min_tokens = 20, min_lines = 3, medium = 5 }\n",
        encoding="utf-8",
    )
    report = analyze(str(tmp_path))
    assert report.duplication is not None
    [clone] = report.duplication.clones
    assert [at.path for at in clone.locations] == ["src/a.py", "tests/test_a.py"]
    [finding] = [f for f in report.findings if f.rule_id == "duplication.clone"]
    assert finding.severity is Severity.MEDIUM
