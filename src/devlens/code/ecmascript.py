"""The JavaScript and TypeScript plugin: tree-sitter parsing, import resolution and function
metrics. One plugin serves both languages, which import each other.

What becomes an import (D-052): ``import ... from``, ``export ... from``, ``import x =
require()``, ``require()`` and ``import()`` whose argument is fixed text, type-only imports
included. An argument computed at run time (``require(name)``) cannot be followed without
running the code and is left out.

Functions and complexity (D-054) follow ESLint's ``complexity`` rule: every function is its own,
anonymous callbacks included (named ``<anonymous>`` inside their parent), and each ``if``,
ternary, loop, ``catch``, ``case``, ``&&`` / ``||`` / ``??`` (and their assignments), ``?.`` and
default value adds one. Declaration files (``.d.ts``) only declare, so they list no functions
(D-051).

Resolution (D-053) never guesses: an import becomes an edge only when it names a parsed file of
the repository, following what TypeScript and Node do -- relative paths with their extensions
and ``index`` files, ``paths`` and ``baseUrl`` of the nearest ``tsconfig.json`` or
``jsconfig.json`` (with ``extends`` and ``references``), and the packages of the repository
itself (monorepo workspaces). Otherwise it is ``stdlib`` (Node's built-in modules),
``third_party`` (a declared npm dependency) or ``unresolved``. An import of a repository file
that is not code (a stylesheet, an image, JSON) is neither an edge nor external.
"""

from __future__ import annotations

import json
import posixpath
import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import cache
from typing import Any

import tree_sitter_javascript
import tree_sitter_typescript
from tree_sitter import Language, Node, Parser, Query

from devlens.code.metrics import Span, code_line_counter, complexity
from devlens.code.plugin import ParsedFile, RawImport, Repository, Resolution, run_query
from devlens.code.tokens import TokenRules, read_tokens
from devlens.report import Dependency, Ecosystem, Function, ImportKind
from devlens.structure import languages

# ------------------------------------------------------------------------------------- parsing

_COMMON_QUERY = """
(import_statement source: (string) @source)
(export_statement source: (string) @source)
(call_expression function: [(identifier) (import)]) @call
[
  (function_declaration) (generator_function_declaration) (function_expression)
  (generator_function) (arrow_function) (method_definition)
] @function
[(class_declaration) (class)] @class
[
  (if_statement) (ternary_expression) (for_statement) (for_in_statement) (while_statement)
  (do_statement) (catch_clause) (switch_case) (optional_chain) (assignment_pattern)
  (object_assignment_pattern)
] @decision
(binary_expression) @binary
(augmented_assignment_expression operator: ["&&=" "||=" "??="] @decision)
"""

#: TypeScript adds ``import x = require()``, abstract classes, parameters with a default value
#: (``a = 1`` is a ``required_parameter`` there, an ``assignment_pattern`` in JavaScript) and
#: optional calls, whose ``?.`` is a bare token of the call instead of an ``optional_chain``.
_TYPESCRIPT_QUERY = """
(import_require_clause source: (string) @source)
(abstract_class_declaration) @class
(required_parameter value: (_)) @decision
(call_expression) @any_call
"""

_TYPESCRIPT_EXTENSIONS = (".ts", ".mts", ".cts")
_DECLARATION_SUFFIXES = (".d.ts", ".d.mts", ".d.cts")


@cache
def _grammar(kind: str) -> tuple[Language, Query]:
    if kind == "javascript":
        language = Language(tree_sitter_javascript.language())
        return language, Query(language, _COMMON_QUERY)
    raw = (
        tree_sitter_typescript.language_tsx()
        if kind == "tsx"
        else tree_sitter_typescript.language_typescript()
    )
    language = Language(raw)
    return language, Query(language, _COMMON_QUERY + _TYPESCRIPT_QUERY)


#: Operators that add a decision point, as ``&&`` does.
_LOGICAL = frozenset({"&&", "||", "??"})


def _picked(captures: dict[str, list[Node]]) -> dict[str, list[Node]]:
    """Add the decisions that the query leaves to Python.

    A tree-sitter pattern that checks a child after another one, as in ``(binary_expression
    operator: "&&")``, takes quadratic time on a long chain (``a + b + ... + z``, minified code
    has them): the query captures every binary expression and call, and they are picked here."""
    points = captures.setdefault("decision", [])
    for node in captures.pop("binary", []):
        operator = node.child_by_field_name("operator")
        if operator is not None and operator.type in _LOGICAL:
            points.append(operator)
    for node in captures.pop("any_call", []):
        points += (child for child in node.children if child.type == "?.")
    return captures


def _kind(path: str) -> str:
    lower = path.lower()
    if lower.endswith(".tsx"):
        return "tsx"
    if lower.endswith(_TYPESCRIPT_EXTENSIONS):
        return "typescript"
    return "javascript"


def _is_import(node: Node) -> bool:
    """``import ...``, ``export ... from``, ``require("x")`` alone and ``const a = require("x")``
    (also ``require("x").a``), when the statement does nothing else."""
    if node.type == "import_statement":
        return True
    if node.type == "export_statement":
        return node.child_by_field_name("source") is not None
    if node.type in ("lexical_declaration", "variable_declaration"):
        values = [
            child.child_by_field_name("value")
            for child in node.named_children
            if child.type == "variable_declarator"
        ]
        return bool(values) and all(_is_require(value) for value in values)
    if node.type == "expression_statement":
        return _is_require(node.named_children[0] if node.named_children else None)
    return False


def _is_require(node: Node | None) -> bool:
    while node is not None and node.type == "member_expression":
        node = node.child_by_field_name("object")
    if node is None or node.type != "call_expression":
        return False
    return _text(node.child_by_field_name("function")) == "require"


_TOKENS = TokenRules(
    literals=frozenset({"string", "template_string", "regex"}),
    is_import=_is_import,
    import_types=frozenset(
        {
            "import_statement",
            "export_statement",
            "lexical_declaration",
            "variable_declaration",
            "expression_statement",
        }
    ),
)


class EcmaScriptPlugin:
    languages: tuple[str, ...] = ("JavaScript", "TypeScript")

    def parse(self, path: str, source: bytes) -> ParsedFile:
        kind = _kind(path)
        grammar, query = _grammar(kind)
        tree = Parser(grammar).parse(source)
        captures = _picked(run_query(query, tree.root_node))
        declaration = path.lower().endswith(_DECLARATION_SUFFIXES)
        imports = [
            RawImport(
                module=module,
                names=(),
                line=node.start_point[0] + 1,
                type_only=declaration or _type_only_statement(node),
            )
            for node in captures.get("source", [])
            if (module := _literal(node)) is not None
        ]
        imports += (replace(i, type_only=True) if declaration else i for i in _calls(captures))
        imports.sort(key=lambda i: (i.line, i.module))
        if declaration:
            return ParsedFile(imports=imports)
        language = languages.by_name("JavaScript" if kind == "javascript" else "TypeScript")
        functions = _functions(source, language, captures)
        functions.sort(key=lambda f: (f.line, f.name))
        return ParsedFile(
            imports=imports, functions=functions, tokens=read_tokens(tree.root_node, _TOKENS)
        )

    def resolver(
        self,
        files: Mapping[str, ParsedFile],
        dependencies: Sequence[Dependency],
        repository: Repository,
    ) -> EcmaScriptResolver:
        return EcmaScriptResolver(list(files), dependencies, repository)


def _text(node: Node | None) -> str:
    return node.text.decode("utf-8", errors="replace") if node and node.text else ""


def _literal(node: Node) -> str | None:
    """The text of a string, or of a template literal without ``${}``; ``None`` otherwise."""
    if node.type == "string":
        return "".join(_text(c) for c in node.named_children if c.type == "string_fragment")
    if node.type == "template_string" and all(
        c.type == "string_fragment" for c in node.named_children
    ):
        return "".join(_text(c) for c in node.named_children)
    return None


def _type_only_statement(source: Node) -> bool:
    """``import type ... from``, ``export type ... from`` and ``import type x = require()``
    (D-064). ``import { type A } from`` is not: with ``verbatimModuleSyntax`` it still loads the
    module."""
    statement = source.parent
    while statement is not None and statement.type not in ("import_statement", "export_statement"):
        statement = statement.parent
    return statement is not None and any(c.type == "type" for c in statement.children)


def _calls(captures: dict[str, list[Node]]) -> Iterator[RawImport]:
    """``require('x')`` and ``import('x')`` with a fixed first argument."""
    for call in captures.get("call", []):
        callee = call.child_by_field_name("function")
        arguments = call.child_by_field_name("arguments")
        if callee is None or arguments is None:
            continue
        if callee.type != "import" and _text(callee) != "require":
            continue
        values = arguments.named_children
        module = _literal(values[0]) if values else None
        if module is not None:
            yield RawImport(module=module, names=(), line=call.start_point[0] + 1)


#: Where an unnamed function takes its name from: ``const f = () => {}``, ``{ f: () => {} }``,
#: ``class { f = () => {} }``, ``obj.f = function () {}``.
_NAMING_PARENTS = {
    "variable_declarator": "name",
    "pair": "key",
    "public_field_definition": "name",
    "field_definition": "property",
    "assignment_expression": "left",
}


def _name(node: Node) -> str:
    own = node.child_by_field_name("name")
    if own is not None:
        return _text(own)
    parent = node.parent
    while parent is not None and parent.type in ("parenthesized_expression", "as_expression"):
        parent = parent.parent
    if parent is None:
        return "<anonymous>"
    if parent.type == "export_statement":
        return "default"
    named = parent.child_by_field_name(_NAMING_PARENTS.get(parent.type, ""))
    if named is None:
        return "<anonymous>"
    if named.type == "member_expression":
        named = named.child_by_field_name("property")
    if named is None or named.type in ("object_pattern", "array_pattern"):
        return "<anonymous>"
    return _text(named)


def _functions(
    source: bytes, language: languages.Language, captures: dict[str, list[Node]]
) -> list[Function]:
    """Every function with its qualified name, size and complexity (ESLint's rule, D-054)."""
    scopes = sorted(
        [(node, True) for node in captures.get("function", [])]
        + [(node, False) for node in captures.get("class", [])],
        key=lambda item: (item[0].start_byte, -item[0].end_byte),
    )
    names: list[str] = []
    functions: list[Node] = []
    spans: list[Span] = []
    open_scopes: list[tuple[int, str]] = []
    for node, is_function in scopes:
        while open_scopes and open_scopes[-1][0] <= node.start_byte:
            open_scopes.pop()
        name = _name(node)
        qualified = ".".join([*(n for _, n in open_scopes), name])
        open_scopes.append((node.end_byte, name))
        if is_function:
            # Default values of the parameters count for the function: its span starts there.
            first = node.start_byte
            for part in ("parameters", "parameter", "body"):
                child = node.child_by_field_name(part)
                if child is not None:
                    first = child.start_byte
                    break
            spans.append(Span(first, node.end_byte, len(functions)))
            functions.append(node)
            names.append(qualified)
        else:
            body = node.child_by_field_name("body")
            if body is not None:
                spans.append(Span(body.start_byte, body.end_byte, None))

    points = [n.start_byte for n in captures.get("decision", [])]
    totals = complexity(len(functions), spans, points)
    code_lines = code_line_counter(source, language)
    return [
        Function(
            name=names[index],
            line=node.start_point[0] + 1,
            end_line=node.end_point[0] + 1,
            code_lines=code_lines(node.start_point[0], node.end_point[0]),
            complexity=totals[index],
        )
        for index, node in enumerate(functions)
    ]


# ---------------------------------------------------------------------------------- resolution

#: Node's built-in modules (``require('module').builtinModules``), imported with or without the
#: ``node:`` prefix; ``node:test``, ``node:sqlite`` and ``node:sea`` exist only with it.
NODE_BUILTINS = frozenset(
    {
        "assert", "async_hooks", "buffer", "child_process", "cluster", "console", "constants",
        "crypto", "dgram", "diagnostics_channel", "dns", "domain", "events", "fs", "http",
        "http2", "https", "inspector", "module", "net", "os", "path", "perf_hooks", "process",
        "punycode", "querystring", "readline", "repl", "stream", "string_decoder", "sys",
        "timers", "tls", "trace_events", "tty", "url", "util", "v8", "vm", "wasi",
        "worker_threads", "zlib",
    }
)  # fmt: skip

#: Tried, in this order, after a path written without its extension (TypeScript's order first).
_CODE_EXTENSIONS = (
    ".ts", ".tsx", ".d.ts", ".js", ".jsx", ".mts", ".cts", ".mjs", ".cjs", ".d.mts", ".d.cts",
)  # fmt: skip
#: A ``.js`` path written in TypeScript code names the ``.ts`` file it is compiled from.
_COMPILED_FROM = {
    ".js": (".ts", ".tsx", ".d.ts"),
    ".jsx": (".tsx",),
    ".mjs": (".mts", ".d.mts"),
    ".cjs": (".cts", ".d.cts"),
}
#: Folders where packages put their build output; their sources usually sit in ``src``.
_BUILD_FOLDERS = re.compile(r"^(?:\./)?(?:dist|build|lib|out|esm|cjs|es)/")
_CONFIG_NAMES = ("tsconfig.json", "jsconfig.json")
#: Conditions of ``package.json`` ``exports``, the ones closest to the source first.
_CONDITIONS = ("source", "types", "typescript", "import", "module", "default", "require", "node")


@dataclass
class _Config:
    """The resolution settings of one ``tsconfig.json`` / ``jsconfig.json``."""

    #: ``(pattern, substitutions)``, the substitutions already joined to their base folder.
    paths: list[tuple[str, list[str]]] = field(default_factory=list)
    base_url: str | None = None


@dataclass(frozen=True)
class _Workspace:
    folder: str
    manifest: dict[str, Any]


class EcmaScriptResolver:
    def __init__(
        self, paths: Sequence[str], dependencies: Sequence[Dependency], repository: Repository
    ) -> None:
        self._nodes = frozenset(paths)
        self._repository = repository
        self._packages = {d.name for d in dependencies if d.ecosystem is Ecosystem.NPM}
        self._configs: dict[str, _Config | None] = {}
        self._chains: dict[str, list[_Config]] = {}
        self._workspaces: dict[str, _Workspace] = {}
        #: Every ``package.json`` of the repository, by folder.
        self._manifests: dict[str, dict[str, Any]] = {}
        for path in sorted(repository.readable):
            if posixpath.basename(path) != "package.json":
                continue
            manifest = _load_json(repository.read(path))
            if not isinstance(manifest, dict):
                continue
            folder = posixpath.dirname(path) or "."
            self._manifests[folder] = manifest
            name = manifest.get("name")
            if isinstance(name, str) and name and name not in self._workspaces:
                self._workspaces[name] = _Workspace(folder, manifest)

    def resolve(self, importer: str, raw: RawImport) -> Resolution:
        # Bundlers accept a query after a path (Vite's ``./icon.svg?url``); it names the file.
        spec = raw.module.split("?", 1)[0]
        if spec.startswith(("./", "../")) or spec in (".", ".."):
            found = self._probe(_join(posixpath.dirname(importer), spec))
            return found if found is not None else Resolution(kind=ImportKind.UNRESOLVED)
        if not spec or spec.startswith("/") or "://" in spec:
            return Resolution(kind=ImportKind.UNRESOLVED)
        # The closest configuration first; test folders are often covered by one higher up.
        for config in self._configs_for(importer):
            found = self._through_config(config, spec)
            if found is not None:
                return found
        if spec.startswith("#"):
            found = self._subpath_import(importer, spec)
            return found if found is not None else Resolution(kind=ImportKind.UNRESOLVED)
        if spec.startswith("node:") or spec.split("/", 1)[0] in NODE_BUILTINS:
            return Resolution(kind=ImportKind.STDLIB)
        spec = spec.removeprefix("npm:")
        package, _, subpath = _split_package(spec)
        workspace = self._workspaces.get(package)
        if workspace is not None:
            found = self._in_workspace(workspace, subpath)
            if found is not None:
                return found
        if package in self._packages:
            return Resolution(kind=ImportKind.THIRD_PARTY, package=package)
        return Resolution(kind=ImportKind.UNRESOLVED)

    # -- files

    def _probe(self, base: str | None) -> Resolution | None:
        """What the path ``base`` names: a parsed file, another file of the repository, or
        nothing (``None``)."""
        if base is None:
            return None
        if base in self._nodes:
            return Resolution(targets=(base,))
        stem, extension = posixpath.splitext(base)
        for replacement in _COMPILED_FROM.get(extension, ()):
            if stem + replacement in self._nodes:
                return Resolution(targets=(stem + replacement,))
        if base in self._repository.paths:
            return Resolution()
        for candidate in (base, posixpath.join(base, "index") if base != "." else "index"):
            for extension in _CODE_EXTENSIONS:
                if candidate + extension in self._nodes:
                    return Resolution(targets=(candidate + extension,))
            if candidate + ".json" in self._repository.paths:
                return Resolution()
        return None

    # -- tsconfig.json / jsconfig.json

    def _through_config(self, config: _Config, spec: str) -> Resolution | None:
        best: tuple[int, list[str], str] | None = None
        for pattern, substitutions in config.paths:
            matched = _match(pattern, spec)
            if matched is not None and (best is None or len(pattern) > best[0]):
                best = (len(pattern), substitutions, matched)
        if best is not None:
            for substitution in best[1]:
                found = self._probe(_normalize(substitution.replace("*", best[2], 1)))
                if found is not None:
                    return found
        if config.base_url is not None:
            return self._probe(_join(config.base_url, spec))
        return None

    def _configs_for(self, importer: str) -> list[_Config]:
        """The configurations of the folders above ``importer``, the closest first."""
        folder = posixpath.dirname(importer) or "."
        if folder not in self._chains:
            own = None
            for name in _CONFIG_NAMES:
                path = name if folder == "." else f"{folder}/{name}"
                if path in self._repository.readable:
                    own = self._load_config(path, ())
                    break
            above = self._configs_for(folder) if folder != "." else []
            self._chains[folder] = [own, *above] if own is not None else above
        return self._chains[folder]

    def _load_config(self, path: str, seen: tuple[str, ...]) -> _Config | None:
        """The settings of ``path`` merged over the configurations it ``extends``; when it sets
        no ``paths`` itself, the ones of its ``references`` (Vite and Angular projects keep them
        in ``tsconfig.app.json``)."""
        if path in self._configs:
            return self._configs[path]
        if path in seen:
            return None
        seen = (*seen, path)
        data = _load_jsonc(self._repository.read(path))
        if not isinstance(data, dict):
            self._configs[path] = None
            return None
        folder = posixpath.dirname(path) or "."
        config = _Config()
        extends = data.get("extends")
        for parent_path in extends if isinstance(extends, list) else [extends]:
            parent = self._load_config(self._config_path(folder, parent_path), seen)
            if parent is not None:
                config = _Config(paths=list(parent.paths), base_url=parent.base_url)
        options = data.get("compilerOptions")
        options = options if isinstance(options, dict) else {}
        if isinstance(options.get("baseUrl"), str):
            config.base_url = _join(folder, options["baseUrl"])
        if isinstance(options.get("paths"), dict):
            base = config.base_url or folder
            config.paths = [
                (pattern, [_join(base, t) or "" for t in targets if isinstance(t, str)])
                for pattern, targets in options["paths"].items()
                if isinstance(targets, list)
            ]
        if not config.paths and isinstance(data.get("references"), list):
            for reference in data["references"]:
                target = reference.get("path") if isinstance(reference, dict) else None
                if isinstance(target, str):
                    other = self._load_config(self._config_path(folder, target, True), seen)
                    if other is not None:
                        config.paths += other.paths
        self._configs[path] = config
        return config

    def _config_path(self, folder: str, written: Any, directory: bool = False) -> str:
        """The repository path of an ``extends`` or ``references`` entry; configurations shared
        through npm packages are not in the repository and are skipped."""
        if not isinstance(written, str) or not written.startswith("."):
            return ""
        path = _join(folder, written) or ""
        if path in self._repository.readable:
            return path
        if directory or not path.endswith(".json"):
            for candidate in (f"{path}/tsconfig.json", f"{path}.json"):
                if candidate in self._repository.readable:
                    return candidate
        return path

    # -- package.json: subpath imports and monorepo workspaces

    def _subpath_import(self, importer: str, spec: str) -> Resolution | None:
        """``#types/x``: the ``imports`` field of the closest ``package.json`` (Node)."""
        folder = posixpath.dirname(importer) or "."
        while folder not in self._manifests:
            if folder == ".":
                return None
            folder = posixpath.dirname(folder) or "."
        imports = self._manifests[folder].get("imports")
        if not isinstance(imports, dict):
            return None
        return self._in_package(folder, _mapped(imports, spec))

    def _in_workspace(self, workspace: _Workspace, subpath: str) -> Resolution | None:
        folder, manifest = workspace.folder, workspace.manifest
        written: list[str] = []
        exports = manifest.get("exports")
        key = f"./{subpath}" if subpath else "."
        if isinstance(exports, dict) and any(k.startswith(".") for k in exports):
            written += _mapped(exports, key)
        elif not subpath:
            written += _export_targets(exports)
        if not subpath:
            written += [manifest[k] for k in ("source", "module", "main", "types", "typings")
                        if isinstance(manifest.get(k), str)]  # fmt: skip
            written += ["src/index", "index"]
        else:
            written += [subpath, f"src/{subpath}"]
        return self._in_package(folder, written)

    def _in_package(self, folder: str, written: list[str]) -> Resolution | None:
        """The first of the paths ``written`` in a ``package.json`` that names a file; a path
        into the build output also tries the matching source under ``src``."""
        for target in written:
            for candidate in (target, _BUILD_FOLDERS.sub("src/", target)):
                stem, extension = posixpath.splitext(candidate)
                for option in (candidate, stem) if extension in _COMPILED_FROM else (candidate,):
                    found = self._probe(_join(folder, option))
                    if found is not None:
                        return found
        return None


def _mapped(mapping: dict[str, Any], key: str) -> list[str]:
    """The paths an ``exports`` or ``imports`` map gives to ``key``, best match first (Node
    prefers the longest pattern)."""
    matches = [
        (len(pattern), matched, value)
        for pattern, value in mapping.items()
        if (matched := _match(pattern, key)) is not None
    ]
    matches.sort(key=lambda m: -m[0])
    return [
        t.replace("*", matched) for _, matched, value in matches for t in _export_targets(value)
    ]


def _export_targets(value: Any) -> list[str]:
    """The paths of an ``exports`` entry, the conditions closest to the source first."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [t for item in value for t in _export_targets(item)]
    if isinstance(value, dict):
        keys = [k for k in _CONDITIONS if k in value] + [k for k in value if k not in _CONDITIONS]
        return [t for k in keys for t in _export_targets(value[k])]
    return []


def _match(pattern: str, spec: str) -> str | None:
    """What ``*`` stands for when ``spec`` matches ``pattern`` ("" for an exact match)."""
    if "*" not in pattern:
        return "" if pattern == spec else None
    prefix, _, suffix = pattern.partition("*")
    if spec.startswith(prefix) and spec.endswith(suffix) and len(spec) >= len(prefix + suffix):
        return spec[len(prefix) : len(spec) - len(suffix)]
    return None


def _split_package(spec: str) -> tuple[str, str, str]:
    """``@scope/name/sub/path`` -> ``@scope/name``, ``/``, ``sub/path``."""
    parts = spec.split("/")
    count = 2 if spec.startswith("@") else 1
    return "/".join(parts[:count]), "/", "/".join(parts[count:])


def _normalize(path: str) -> str | None:
    """A repository path, or ``None`` when it leaves the repository."""
    normalized = posixpath.normpath(path)
    if normalized == ".." or normalized.startswith("../") or posixpath.isabs(normalized):
        return None
    return normalized


def _join(folder: str, path: str) -> str | None:
    return _normalize(posixpath.join(folder, path) if folder != "." else path)


def _load_json(content: bytes | None) -> Any:
    if content is None:
        return None
    try:
        return json.loads(content.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError):
        return None


_JSONC_TOKENS = re.compile(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/|,(?=\s*[}\]])', re.DOTALL)


def _load_jsonc(content: bytes | None) -> Any:
    """JSON with comments and trailing commas, as ``tsconfig.json`` allows."""
    if content is None:
        return None
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None
    cleaned = _JSONC_TOKENS.sub(lambda m: m.group() if m.group().startswith('"') else "", text)
    try:
        return json.loads(cleaned)
    except ValueError:
        return None
