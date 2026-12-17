"""The languages DevLens recognizes and how their comments look (D-036).

Detection order: exact file name, then extension, then the shebang of extension-less files.
The table is deliberately small and explicit; adding a language is one entry plus a test.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import PurePosixPath

from devlens.report import LanguageType

P, M, D, T = LanguageType.PROGRAMMING, LanguageType.MARKUP, LanguageType.DATA, LanguageType.PROSE

C_BLOCK = (("/*", "*/"),)
HTML_BLOCK = (("<!--", "-->"),)


@dataclass(frozen=True)
class Language:
    name: str
    type: LanguageType
    extensions: tuple[str, ...] = ()
    filenames: tuple[str, ...] = ()
    #: Interpreters named in a shebang (``#!/usr/bin/env python3`` -> ``python``).
    interpreters: tuple[str, ...] = ()
    line_comments: tuple[str, ...] = ()
    block_comments: tuple[tuple[str, str], ...] = ()
    #: Comment blocks that only count when they open a line: docstrings, ``=begin``.
    line_start_blocks: tuple[tuple[str, str], ...] = ()
    #: String delimiters that may span lines; comment markers inside them are ignored.
    multiline_strings: tuple[str, ...] = ()


def _c_like(
    name: str, *extensions: str, strings: tuple[str, ...] = (), interpreters: tuple[str, ...] = ()
) -> Language:
    return Language(
        name,
        P,
        extensions,
        interpreters=interpreters,
        line_comments=("//",),
        block_comments=C_BLOCK,
        multiline_strings=strings,
    )


LANGUAGES: tuple[Language, ...] = (
    # ------------------------------------------------------------------ programming
    Language(
        "Python",
        P,
        (".py", ".pyi", ".pyw"),
        interpreters=("python",),
        line_comments=("#",),
        line_start_blocks=(('"""', '"""'), ("'''", "'''")),
        multiline_strings=('"""', "'''"),
    ),
    _c_like("JavaScript", ".js", ".mjs", ".cjs", ".jsx", strings=("`",), interpreters=("node",)),
    _c_like("TypeScript", ".ts", ".mts", ".cts", ".tsx", strings=("`",), interpreters=("deno",)),
    Language(
        "Ruby",
        P,
        (".rb", ".rake", ".gemspec", ".ru"),
        filenames=("Gemfile", "Rakefile", "Guardfile", "Vagrantfile", "Brewfile"),
        interpreters=("ruby",),
        line_comments=("#",),
        line_start_blocks=(("=begin", "=end"),),
    ),
    _c_like("Go", ".go", strings=("`",)),
    _c_like("Rust", ".rs"),
    _c_like("Java", ".java"),
    _c_like("Kotlin", ".kt", ".kts"),
    _c_like("Scala", ".scala", ".sc"),
    _c_like("Groovy", ".groovy", ".gradle"),
    _c_like("C", ".c", ".h"),
    _c_like("C++", ".cpp", ".cc", ".cxx", ".hpp", ".hh", ".hxx"),
    _c_like("C#", ".cs"),
    _c_like("Objective-C", ".m", ".mm"),
    _c_like("Swift", ".swift"),
    _c_like("Dart", ".dart"),
    _c_like("Zig", ".zig"),
    _c_like("Protocol Buffers", ".proto"),
    Language(
        "PHP",
        P,
        (".php",),
        interpreters=("php",),
        line_comments=("//", "#"),
        block_comments=C_BLOCK,
    ),
    Language(
        "Shell",
        P,
        (".sh", ".bash", ".zsh", ".fish"),
        filenames=(".bashrc", ".zshrc"),
        interpreters=("sh", "bash", "zsh", "dash", "fish"),
        line_comments=("#",),
    ),
    Language(
        "PowerShell",
        P,
        (".ps1", ".psm1", ".psd1"),
        interpreters=("pwsh",),
        line_comments=("#",),
        block_comments=(("<#", "#>"),),
    ),
    Language(
        "Batchfile", P, (".bat", ".cmd"), line_comments=("::", "REM ", "rem ", "@REM ", "@rem ")
    ),
    Language("SQL", P, (".sql",), line_comments=("--",), block_comments=C_BLOCK),
    Language(
        "Lua",
        P,
        (".lua",),
        interpreters=("lua",),
        line_comments=("--",),
        block_comments=(("--[[", "]]"),),
    ),
    Language("Perl", P, (".pl", ".pm"), interpreters=("perl",), line_comments=("#",)),
    Language("R", P, (".r",), interpreters=("rscript",), line_comments=("#",)),
    Language("Elixir", P, (".ex", ".exs"), interpreters=("elixir",), line_comments=("#",)),
    Language("Erlang", P, (".erl", ".hrl"), line_comments=("%",)),
    Language("Haskell", P, (".hs",), line_comments=("--",), block_comments=(("{-", "-}"),)),
    Language("Clojure", P, (".clj", ".cljs", ".cljc", ".edn"), line_comments=(";",)),
    Language("F#", P, (".fs", ".fsx"), line_comments=("//",), block_comments=(("(*", "*)"),)),
    Language(
        "Julia",
        P,
        (".jl",),
        interpreters=("julia",),
        line_comments=("#",),
        block_comments=(("#=", "=#"),),
    ),
    Language("Vue", P, (".vue",), line_comments=("//",), block_comments=(*HTML_BLOCK, *C_BLOCK)),
    Language(
        "Svelte", P, (".svelte",), line_comments=("//",), block_comments=(*HTML_BLOCK, *C_BLOCK)
    ),
    Language(
        "HCL", P, (".tf", ".tfvars", ".hcl"), line_comments=("#", "//"), block_comments=C_BLOCK
    ),
    Language(
        "Dockerfile",
        P,
        (".dockerfile",),
        filenames=("Dockerfile", "Containerfile"),
        line_comments=("#",),
    ),
    Language(
        "Makefile",
        P,
        (".mk", ".mak"),
        filenames=("Makefile", "GNUmakefile", "makefile"),
        line_comments=("#",),
    ),
    Language("CMake", P, (".cmake",), filenames=("CMakeLists.txt",), line_comments=("#",)),
    # ------------------------------------------------------------------ markup
    Language("HTML", M, (".html", ".htm", ".xhtml"), block_comments=HTML_BLOCK),
    Language("ERB", M, (".erb",), block_comments=(("<%#", "%>"), *HTML_BLOCK)),
    Language("CSS", M, (".css",), block_comments=C_BLOCK),
    Language("SCSS", M, (".scss",), line_comments=("//",), block_comments=C_BLOCK),
    Language("Sass", M, (".sass",), line_comments=("//",), block_comments=C_BLOCK),
    Language("Less", M, (".less",), line_comments=("//",), block_comments=C_BLOCK),
    Language("XML", M, (".xml", ".xsd", ".xsl", ".svg", ".plist"), block_comments=HTML_BLOCK),
    # ------------------------------------------------------------------ data
    Language("JSON", D, (".json", ".jsonc", ".json5", ".webmanifest")),
    Language("YAML", D, (".yml", ".yaml"), line_comments=("#",)),
    Language("TOML", D, (".toml",), filenames=("Pipfile",), line_comments=("#",)),
    Language("INI", D, (".ini", ".cfg", ".conf", ".properties"), line_comments=(";", "#")),
    Language("GraphQL", D, (".graphql", ".gql"), line_comments=("#",)),
    Language("CSV", D, (".csv", ".tsv")),
    # ------------------------------------------------------------------ prose
    Language("Markdown", T, (".md", ".markdown", ".mdx"), block_comments=HTML_BLOCK),
    Language("reStructuredText", T, (".rst",)),
    Language("Text", T, (".txt",)),
)

_BY_FILENAME = {name: lang for lang in LANGUAGES for name in lang.filenames}
_BY_EXTENSION = {ext: lang for lang in LANGUAGES for ext in lang.extensions}
_BY_INTERPRETER = {name: lang for lang in LANGUAGES for name in lang.interpreters}
_BY_NAME = {lang.name: lang for lang in LANGUAGES}


def by_name(name: str) -> Language:
    return _BY_NAME[name]


def detect(path: str, first_line: str | None = None) -> Language | None:
    """The language of ``path`` (relative, ``/``-separated); ``first_line`` enables shebangs."""
    name = PurePosixPath(path).name
    if name in _BY_FILENAME:
        return _BY_FILENAME[name]
    if name.startswith(("Dockerfile.", "Containerfile.")):
        return _BY_FILENAME["Dockerfile"]
    suffix = PurePosixPath(name).suffix.lower()
    if suffix:
        return _BY_EXTENSION.get(suffix)
    if first_line is not None and first_line.startswith("#!"):
        return _from_shebang(first_line)
    return None


def needs_first_line(path: str) -> bool:
    """Whether :func:`detect` can only decide with the file's first line (no extension)."""
    name = PurePosixPath(path).name
    return (
        name not in _BY_FILENAME
        and not name.startswith(("Dockerfile.", "Containerfile."))
        and not PurePosixPath(name).suffix
    )


def _from_shebang(line: str) -> Language | None:
    words = line[2:].strip().split()
    if not words:
        return None
    program = PurePosixPath(words[0]).name
    if program == "env":
        rest = [w for w in words[1:] if not w.startswith("-")]
        if not rest:
            return None
        program = rest[0]
    # python3.12 -> python, ruby2.7 -> ruby
    base = program.rstrip("0123456789.").lower()
    return _BY_INTERPRETER.get(base)
