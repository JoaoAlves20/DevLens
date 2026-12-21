"""The Python plugin: tree-sitter parsing, import resolution and function metrics.

Resolution (D-047) never guesses. An import becomes an edge only when it names a file of the
repository; otherwise it is classified as ``stdlib``, ``third_party`` (a declared dependency) or
``unresolved``.

Where modules are looked up. Every file belongs to a *root*: the folder above its top-level
package (the first parent folder without ``__init__.py``). That covers the ``src/`` layout,
monorepos with several projects and plain folders of scripts. An absolute import is searched
under every root, the root closest to the importing file first, plus the repository root.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator, Mapping, Sequence
from functools import cache
from pathlib import PurePosixPath

import tree_sitter_python
from tree_sitter import Language, Node, Parser, Query, QueryCursor

from devlens.code.metrics import Span, code_line_counter, complexity
from devlens.code.plugin import ParsedFile, RawImport, Repository, Resolution
from devlens.code.tokens import TokenRules, read_tokens
from devlens.report import Dependency, Ecosystem, Function, ImportKind
from devlens.structure import languages

_PYTHON = languages.by_name("Python")

# ------------------------------------------------------------------------------------- parsing

#: Everything the plugin needs from a syntax tree, found by tree-sitter in C. Each
#: ``@decision`` adds one point to the function around it (D-048); ``boolean_operator`` is
#: binary in tree-sitter, so ``a and b and c`` counts two, as in McCabe's definition.
_QUERY = """
(import_statement) @import
(import_from_statement) @from_import
(function_definition) @function
(class_definition) @class
(assert_statement) @assert
[
  (if_statement) (elif_clause) (conditional_expression) (for_statement) (while_statement)
  (except_clause) (boolean_operator) (for_in_clause) (if_clause) (case_clause)
] @decision
(for_statement (else_clause) @decision)
(while_statement (else_clause) @decision)
(try_statement (else_clause) @decision)
"""


_IMPORTS = frozenset({"import_statement", "import_from_statement", "future_import_statement"})
_TOKENS = TokenRules(is_import=lambda node: node.type in _IMPORTS)


@cache
def _language() -> Language:
    return Language(tree_sitter_python.language())


@cache
def _query() -> Query:
    return Query(_language(), _QUERY)


class PythonPlugin:
    languages: tuple[str, ...] = ("Python",)

    def parse(self, path: str, source: bytes) -> ParsedFile:
        tree = Parser(_language()).parse(source)
        captures = QueryCursor(_query()).captures(tree.root_node)
        imports = [i for node in captures.get("import", []) for i in _plain_imports(node)]
        imports += [_from_import(node) for node in captures.get("from_import", [])]
        imports.sort(key=lambda i: (i.line, i.module))
        functions = _functions(source, captures)
        functions.sort(key=lambda f: (f.line, f.name))
        return ParsedFile(
            imports=imports, functions=functions, tokens=read_tokens(tree.root_node, _TOKENS)
        )

    def resolver(
        self,
        files: Mapping[str, ParsedFile],
        dependencies: Sequence[Dependency],
        repository: Repository,
    ) -> PythonResolver:
        return PythonResolver(list(files), dependencies)


def _text(node: Node | None) -> str:
    return node.text.decode("utf-8", errors="replace") if node and node.text else ""


def _plain_imports(node: Node) -> Iterator[RawImport]:
    """``import a.b, c as d`` -> ``a.b`` and ``c``."""
    for child in node.children_by_field_name("name"):
        target = child.child_by_field_name("name") if child.type == "aliased_import" else child
        yield RawImport(
            module=_text(target),
            names=(),
            line=node.start_point[0] + 1,
            type_only=_under_type_checking(node),
        )


def _from_import(node: Node) -> RawImport:
    """``from ..pkg import a, b as c`` -> module ``..pkg``, names ``a`` and ``b``."""
    module = node.child_by_field_name("module_name")
    if module is not None and module.type == "relative_import":
        written = "".join(_text(c) for c in module.children)
    else:
        written = _text(module)
    names = []
    for child in node.children_by_field_name("name"):
        target = child.child_by_field_name("name") if child.type == "aliased_import" else child
        names.append(_text(target))
    if any(child.type == "wildcard_import" for child in node.children):
        names.append("*")
    return RawImport(
        module=written,
        names=tuple(names),
        line=node.start_point[0] + 1,
        type_only=_under_type_checking(node),
    )


def _under_type_checking(node: Node) -> bool:
    """Whether ``node`` only runs for the type checker (D-064): it is in the body of an
    ``if TYPE_CHECKING:`` (or ``if typing.TYPE_CHECKING:``), not in its ``elif`` / ``else``."""
    child, parent = node, node.parent
    while parent is not None:
        if parent.type == "if_statement" and child == parent.child_by_field_name("consequence"):
            condition = parent.child_by_field_name("condition")
            if (
                condition is not None
                and condition.type in ("identifier", "attribute")
                and _text(condition).rsplit(".", 1)[-1] == "TYPE_CHECKING"
            ):
                return True
        child, parent = parent, parent.parent
    return False


def _functions(source: bytes, captures: dict[str, list[Node]]) -> list[Function]:
    """Every function with its qualified name, size and complexity."""
    scopes = sorted(
        [(node, True) for node in captures.get("function", [])]
        + [(node, False) for node in captures.get("class", [])],
        key=lambda item: (item[0].start_byte, -item[0].end_byte),
    )
    # Qualified names: the enclosing classes and functions, found by nesting of byte ranges.
    names: list[str] = []
    functions: list[Node] = []
    bodies: list[Span] = []
    open_scopes: list[tuple[int, str]] = []
    for node, is_function in scopes:
        while open_scopes and open_scopes[-1][0] <= node.start_byte:
            open_scopes.pop()
        name = _text(node.child_by_field_name("name")) or "<anonymous>"
        qualified = ".".join([*(n for _, n in open_scopes), name])
        open_scopes.append((node.end_byte, name))
        body = node.child_by_field_name("body")
        span_start, span_end = (body.start_byte, body.end_byte) if body else (0, 0)
        index = None
        if is_function:
            index = len(functions)
            functions.append(node)
            names.append(qualified)
        bodies.append(Span(span_start, span_end, index))

    totals = _complexity(len(functions), bodies, captures)
    code_lines = code_line_counter(source, _PYTHON)
    result = []
    for index, node in enumerate(functions):
        first, last = node.start_point[0], node.end_point[0]
        result.append(
            Function(
                name=names[index],
                line=first + 1,
                end_line=last + 1,
                code_lines=code_lines(first, last),
                complexity=totals[index],
            )
        )
    return result


def _complexity(count: int, bodies: list[Span], captures: dict[str, list[Node]]) -> list[int]:
    """Points inside a nested function or class belong to it; as in Radon, an ``assert``
    counts once and nothing inside it counts (its own span, with no function, starts after it).
    """
    asserts = captures.get("assert", [])
    spans = [*bodies, *(Span(n.start_byte + 1, n.end_byte, None) for n in asserts)]
    points = [n.start_byte for n in (*captures.get("decision", []), *asserts)]
    return complexity(count, spans, points)


# ---------------------------------------------------------------------------------- resolution

#: ``sys.stdlib_module_names`` depends on the Python running DevLens; these modules were removed
#: in recent versions (or added in 3.11) but are the standard library for the code importing them.
_REMOVED_STDLIB = frozenset(
    {
        "aifc", "asynchat", "asyncore", "audioop", "cgi", "cgitb", "chunk", "crypt", "distutils",
        "imghdr", "imp", "lib2to3", "mailcap", "msilib", "nis", "nntplib", "ossaudiodev", "pipes",
        "smtpd", "sndhdr", "spwd", "sunau", "telnetlib", "tomllib", "uu", "xdrlib",
        # Exists only in the standard library's type stubs, imported under TYPE_CHECKING.
        "_typeshed",
    }
)  # fmt: skip
STDLIB = frozenset(sys.stdlib_module_names) | _REMOVED_STDLIB

#: Packages whose import name is not their distribution name (normalized, see :func:`_norm`).
_IMPORT_ALIASES = {
    "attr": "attrs",
    "bs4": "beautifulsoup4",
    "crypto": "pycryptodome",
    "cv2": "opencv_python",
    "dateutil": "python_dateutil",
    "docx": "python_docx",
    "dotenv": "python_dotenv",
    "git": "gitpython",
    "jose": "python_jose",
    "jwt": "pyjwt",
    "magic": "python_magic",
    "multipart": "python_multipart",
    "mysqldb": "mysqlclient",
    "openssl": "pyopenssl",
    "pil": "pillow",
    "pptx": "python_pptx",
    "serial": "pyserial",
    "skimage": "scikit_image",
    "sklearn": "scikit_learn",
    "slugify": "python_slugify",
    "socketio": "python_socketio",
    "usb": "pyusb",
    "yaml": "pyyaml",
    "zmq": "pyzmq",
}
#: Alternative distributions that provide the same import name.
_ALTERNATIVES = {
    "opencv_python": ("opencv_python_headless", "opencv_contrib_python"),
    "psycopg2": ("psycopg2_binary",),
    "pycryptodome": ("pycryptodomex",),
}

_SUFFIXES = (".py", "/__init__.py", ".pyi", "/__init__.pyi")


def _norm(name: str) -> str:
    return name.lower().replace("-", "_").replace(".", "_")


class PythonResolver:
    def __init__(self, paths: Sequence[str], dependencies: Sequence[Dependency]) -> None:
        self._files = frozenset(paths)
        packages = {
            str(PurePosixPath(p).parent) for p in paths if PurePosixPath(p).stem == "__init__"
        }
        self._roots: set[str] = {"."}
        self._folders: set[str] = set()
        for path in paths:
            parent = PurePosixPath(path).parent
            self._folders.update(str(d) for d in (parent, *parent.parents))
            while str(parent) in packages:
                parent = parent.parent
            self._roots.add(str(parent))
        self._order: dict[str, list[str]] = {}
        self._packages = {
            _norm(d.name): d.name
            for d in dependencies
            if d.ecosystem is Ecosystem.PYPI and not d.name.lower().startswith("types-")
        }

    # A root is "." or a folder path without a trailing slash.

    def resolve(self, importer: str, raw: RawImport) -> Resolution:
        if raw.module.startswith("."):
            return self._relative(importer, raw)
        top = raw.module.split(".", 1)[0]
        roots = self._roots_for(importer)
        if top in STDLIB:
            # A local file only shadows the standard library next to the importing file.
            roots = roots[:1]
        for root in roots:
            found = self._in_folder(root, raw.module, raw.names)
            if found is not None:
                return found
        if top in STDLIB:
            return Resolution(kind=ImportKind.STDLIB)
        package = self._package(top)
        if package:
            return Resolution(kind=ImportKind.THIRD_PARTY, package=package)
        return Resolution(kind=ImportKind.UNRESOLVED)

    def _relative(self, importer: str, raw: RawImport) -> Resolution:
        level = len(raw.module) - len(raw.module.lstrip("."))
        base = PurePosixPath(importer).parent
        for _ in range(level - 1):
            if str(base) == ".":
                return Resolution(kind=ImportKind.UNRESOLVED)
            base = base.parent
        found = self._in_folder(str(base), raw.module[level:], raw.names)
        return found if found is not None else Resolution(kind=ImportKind.UNRESOLVED)

    def _in_folder(self, folder: str, module: str, names: tuple[str, ...]) -> Resolution | None:
        """The files ``from <module> import <names>`` reaches when looked up in ``folder``."""
        base = _join(folder, module)
        targets: list[str] = []
        needs_module = not names
        for name in names:
            submodule = self._file(_join(base, name)) if name != "*" else None
            if submodule:
                targets.append(submodule)
            else:
                needs_module = True
        if needs_module and module:
            own = self._file(base)
            if own:
                targets.append(own)
            elif not targets and base not in self._folders:
                return None
        elif needs_module:
            # ``from . import x`` where ``x`` is not a submodule: it comes from ``__init__``.
            own = self._file(base + "/__init__") if base != "." else self._file("__init__")
            if own:
                targets.append(own)
            elif not targets:
                return None
        return Resolution(targets=tuple(dict.fromkeys(targets)))

    def _file(self, stem: str) -> str | None:
        for suffix in _SUFFIXES:
            candidate = stem + suffix
            if candidate in self._files:
                return candidate
        return None

    def _roots_for(self, importer: str) -> list[str]:
        folder = str(PurePosixPath(importer).parent)
        if folder not in self._order:
            self._order[folder] = self._closest_roots(folder)
        return self._order[folder]

    def _closest_roots(self, folder: str) -> list[str]:
        parts = () if folder == "." else PurePosixPath(folder).parts

        def closeness(root: str) -> tuple[int, str]:
            root_parts = () if root == "." else PurePosixPath(root).parts
            shared = 0
            for a, b in zip(root_parts, parts, strict=False):
                if a != b:
                    break
                shared += 1
            inside = shared == len(root_parts)
            return (-(shared if inside else -1), root)

        return sorted(self._roots, key=closeness)

    def _package(self, top: str) -> str | None:
        key = _norm(top)
        wanted = _IMPORT_ALIASES.get(key, key)
        for candidate in (wanted, *_ALTERNATIVES.get(wanted, ())):
            if candidate in self._packages:
                return self._packages[candidate]
        # Namespace distributions: ``google.cloud`` <- ``google-cloud-storage``.
        prefixed = sorted(n for n in self._packages if n.startswith(key + "_"))
        return self._packages[prefixed[0]] if prefixed else None


def _join(folder: str, module: str) -> str:
    path = module.replace(".", "/")
    if folder == ".":
        return path or "."
    return f"{folder}/{path}" if path else folder
