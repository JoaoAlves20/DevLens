"""The Ruby plugin: tree-sitter parsing, require and constant resolution, function metrics.

A Ruby file reaches another in two ways, and both become edges of the graph:

* ``require`` and ``require_relative`` name a file. ``require "a/b"`` is searched in every
  ``lib/``, ``test/`` and ``spec/`` folder of the repository (the load path of a gem, of Rails and
  of the test runners), the folder closest to the requiring file first.
* A constant (``User``, ``Admin::UsersController``) names a class or module that Rails and
  Zeitwerk load on demand from its *autoload roots* (D-055): every ``app/*`` folder of a Rails
  application or engine, ``lib/`` when ``config.autoload_lib`` or ``Zeitwerk::Loader.for_gem``
  says so, and the literal ``autoload_paths``. ``Admin::User`` lives in ``admin/user.rb`` under
  a root. A constant is looked up like Ruby does (D-056): ``User`` written inside
  ``module Admin`` is ``Admin::User`` if that exists, then ``User``. A constant defined in the
  repository outside the roots (a gem that uses ``require``) points to the file that defines it.

What is not in the repository is classified (D-057): Ruby's core and standard library are
``stdlib``, a gem of the ``Gemfile`` is ``third_party`` (``ActiveRecord`` comes from ``rails``),
the rest is ``unresolved``.

Complexity follows RuboCop's ``Metrics/CyclomaticComplexity`` (D-058).
"""

from __future__ import annotations

import posixpath
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import cache

import tree_sitter_ruby
from tree_sitter import Language, Node, Parser, Query

from devlens.code.metrics import code_line_counter
from devlens.code.plugin import ParsedFile, RawImport, Repository, Resolution, run_query
from devlens.code.tokens import TokenRules, read_tokens
from devlens.report import Dependency, Ecosystem, Function, ImportKind
from devlens.structure import languages

_RUBY = languages.by_name("Ruby")

# ------------------------------------------------------------------------------------- parsing

#: Everything the plugin needs from a syntax tree, found by tree-sitter in C. Each ``@decision``
#: is one of the nodes RuboCop counts (D-058); the others need a look at their surroundings.
_QUERY = """
(class) @class
(module) @module
(singleton_class) @singleton_class
(method) @method
(singleton_method) @singleton_method
(call) @call
(block_argument) @block_argument
[
  (if) (unless) (elsif) (if_modifier) (unless_modifier) (conditional) (while) (until) (for)
  (when) (in_clause) (rescue_modifier)
] @decision
(binary) @binary
(operator_assignment operator: ["||=" "&&="]) @decision
[(while_modifier) (until_modifier)] @loop_modifier
(rescue) @rescue
(assignment left: (identifier) @local)
(assignment left: (left_assignment_list (identifier) @local))
(operator_assignment left: (identifier) @local)
(exception_variable (identifier) @local)
(for pattern: (identifier) @local)
(method_parameters (identifier) @parameter)
(block_parameters (identifier) @parameter)
(lambda_parameters (identifier) @parameter)
(optional_parameter name: (identifier) @parameter)
(keyword_parameter name: (identifier) @parameter)
(splat_parameter name: (identifier) @parameter)
(hash_splat_parameter name: (identifier) @parameter)
(block_parameter name: (identifier) @parameter)
(destructured_parameter (identifier) @parameter)
((identifier) @implicit_parameter (#match? @implicit_parameter "^(_[1-9]|it)$"))
(constant) @constant
(scope_resolution) @scope_resolution
(assignment left: [(constant) (scope_resolution)] @constant_assignment)
((call
  !receiver
  method: (identifier) @_require
  arguments: (argument_list . (_) @require))
 (#any-of? @_require "require" "require_relative"))
"""

#: Methods whose block RuboCop counts as a loop (``Metrics::Utils::IteratingBlock``).
# fmt: off
ITERATING_METHODS = frozenset(
    {
        "all?", "any?", "chain", "chunk", "chunk_while", "collect", "collect_concat", "count",
        "cycle", "detect", "drop", "drop_while", "each", "each_cons", "each_entry",
        "each_slice", "each_with_index", "each_with_object", "entries", "filter", "filter_map",
        "find", "find_all", "find_index", "flat_map", "grep", "grep_v", "group_by", "inject",
        "lazy", "map", "max", "max_by", "min", "min_by", "minmax", "minmax_by", "none?", "one?",
        "partition", "reduce", "reject", "reverse_each", "select", "slice_after",
        "slice_before", "slice_when", "sort", "sort_by", "sum", "take", "take_while", "tally",
        "to_h", "uniq", "zip", "with_index", "with_object", "bsearch", "bsearch_index",
        "collect!", "combination", "d_permutation", "delete_if", "each_index", "keep_if",
        "map!", "permutation", "product", "reject!", "repeat", "repeated_combination",
        "select!", "sort!", "each_key", "each_pair", "each_value", "fetch", "fetch_values",
        "has_key?", "merge", "merge!", "transform_keys", "transform_keys!", "transform_values",
        "transform_values!",
    }
)
# fmt: on

#: Blocks that open the class methods of an ``ActiveSupport::Concern``.
_SINGLETON_BLOCKS = frozenset({"class_methods"})


@cache
def _language() -> Language:
    return Language(tree_sitter_ruby.language())


@cache
def _query() -> Query:
    return Query(_language(), _QUERY)


def _is_import(node: Node) -> bool:
    """``require "x"`` and ``require_relative "x"``."""
    return (
        node.type == "call"
        and node.child_by_field_name("receiver") is None
        and _text(node.child_by_field_name("method")) in ("require", "require_relative")
    )


_TOKENS = TokenRules(
    names=frozenset({"constant", "instance_variable", "class_variable", "global_variable"}),
    literals=frozenset({"string", "regex", "heredoc_body"}),
    is_import=_is_import,
    import_types=frozenset({"call"}),
)


#: Operators that add a decision point, as ``&&`` does.
_LOGICAL = frozenset({"and", "or", "&&", "||"})


def _picked(captures: dict[str, list[Node]]) -> dict[str, list[Node]]:
    """Find the blocks, safe navigations and ``&&`` that the query leaves to Python.

    A tree-sitter pattern that checks a child after another one, as in ``(call operator:
    "&.")``, takes quadratic time on a long chain (``a.b.c...``): the query captures every call
    and binary expression, and they are picked here."""
    blocks = captures.setdefault("block", [])
    safe = captures.setdefault("safe_navigation", [])
    for call in captures.pop("call", []):
        block = call.child_by_field_name("block")
        if block is not None and block.type in ("block", "do_block"):
            blocks.append(block)
        operator = call.child_by_field_name("operator")
        if operator is not None and operator.type == "&.":
            safe.append(call)
    blocks.sort(key=lambda node: node.start_byte)
    decisions = captures.setdefault("decision", [])
    for node in captures.pop("binary", []):
        operator = node.child_by_field_name("operator")
        if operator is not None and operator.type in _LOGICAL:
            decisions.append(node)
    return captures


class RubyPlugin:
    languages: tuple[str, ...] = ("Ruby",)

    def parse(self, path: str, source: bytes) -> ParsedFile:
        tree = Parser(_language()).parse(source)
        captures = _picked(run_query(_query(), tree.root_node))
        walk = _Walk(captures)
        walk.run()
        imports = [i for node in captures.get("require", []) if (i := _require(node))]
        imports += walk.constants
        imports.sort(key=lambda i: (i.line, i.module))
        code_lines = code_line_counter(source, _RUBY)
        functions = [
            Function(
                name=f.name,
                line=f.node.start_point[0] + 1,
                end_line=f.node.end_point[0] + 1,
                code_lines=code_lines(f.node.start_point[0], f.node.end_point[0]),
                complexity=f.complexity,
            )
            for f in walk.functions
        ]
        functions.sort(key=lambda f: (f.line, f.name))
        return ParsedFile(
            imports=imports,
            functions=functions,
            definitions=tuple(sorted(walk.definitions)),
            tokens=read_tokens(tree.root_node, _TOKENS),
        )

    def resolver(
        self,
        files: Mapping[str, ParsedFile],
        dependencies: Sequence[Dependency],
        repository: Repository,
    ) -> RubyResolver:
        return RubyResolver(files, dependencies, repository)


def _text(node: Node | None) -> str:
    return node.text.decode("utf-8", errors="replace") if node and node.text else ""


def _literal(node: Node | None) -> str | None:
    """The value of a plain string or symbol: ``"a/b"``, ``'a'``, ``:a``; ``None`` otherwise."""
    if node is None:
        return None
    if node.type == "simple_symbol":
        return _text(node)[1:]
    if node.type == "string" and all(
        c.type == "string_content" or not c.is_named for c in node.children
    ):
        return "".join(_text(c) for c in node.children if c.type == "string_content")
    return None


#: ``require File.expand_path("../x", __FILE__)`` and the other ways of writing
#: ``require_relative`` from before Ruby 1.9.2.
_HERE = r"(?:__dir__|File\.dirname\(\s*__FILE__\s*\)|File\.expand_path\(\s*__dir__\s*\))"
_EXPAND_FROM_FILE = re.compile(
    r"""File\.expand_path\(\s*["']\.\./([^"'#]+)["']\s*,\s*__FILE__\s*\)"""
)
_EXPAND_FROM_HERE = re.compile(rf"""File\.expand_path\(\s*["']([^"'#]+)["']\s*,\s*{_HERE}\s*\)""")
_JOIN_HERE = re.compile(rf"""File\.join\(\s*{_HERE}\s*,((?:\s*["'][^"'#]+["']\s*,?)+)\)""")
_PLUS_HERE = re.compile(rf"""{_HERE}\s*\+\s*["']/([^"'#]+)["']""")
_STRING = re.compile(r"""["']([^"']+)["']""")


def _require(argument: Node) -> RawImport | None:
    call = argument.parent.parent  # type: ignore[union-attr]
    method = _text(call.child_by_field_name("method"))  # type: ignore[union-attr]
    line = argument.start_point[0] + 1
    written = _literal(argument)
    if written is not None:
        return RawImport(module=written, names=(), line=line, form=method)
    if method != "require":
        return None
    text = " ".join(_text(argument).split())
    if (match := _EXPAND_FROM_FILE.fullmatch(text)) or (match := _EXPAND_FROM_HERE.fullmatch(text)):
        relative = match[1]
    elif match := _JOIN_HERE.fullmatch(text):
        relative = "/".join(_STRING.findall(match[1]))
    elif match := _PLUS_HERE.fullmatch(text):
        relative = match[1]
    else:
        return None  # Computed at run time: nothing to resolve.
    return RawImport(module=relative, names=(), line=line, form="require_relative")


@dataclass
class _Function:
    node: Node
    name: str
    #: Where the body starts: RuboCop does not count the parameters' default values.
    body_start: int
    complexity: int = 1
    #: The local variables known so far, and those already used with ``&.`` since their last
    #: assignment (RuboCop's ``RepeatedCsendDiscount``).
    locals: set[str] = field(default_factory=set)
    safe_navigated: set[str] = field(default_factory=set)


@dataclass
class _Scope:
    end: int
    #: ``namespace`` for a class or module, ``singleton`` for ``class << self``, ``function``.
    kind: str
    #: The qualified name of a namespace, or of the namespace a singleton belongs to.
    name: str = ""
    function: _Function | None = None


class _Walk:
    """One pass over the captures in source order, with the scopes open at each point: the
    names of the functions, their complexity and the nesting of each constant."""

    def __init__(self, captures: dict[str, list[Node]]) -> None:
        self.captures = captures
        self.functions: list[_Function] = []
        self.constants: list[RawImport] = []
        self.definitions: set[str] = set()
        self._stack: list[_Scope] = []
        self._seen_constants: set[tuple[str, tuple[str, ...]]] = set()

    # Scopes ------------------------------------------------------------------------------------

    def _scopes(self) -> list[tuple[int, int, Node, str]]:
        """(start, end, node, kind) of every scope, outer first."""
        found: list[tuple[int, int, Node, str]] = []
        for kind in ("class", "module"):
            found += [
                (n.start_byte, n.end_byte, n, "namespace") for n in self.captures.get(kind, [])
            ]
        for node in self.captures.get("singleton_class", []):
            found.append((node.start_byte, node.end_byte, node, "singleton"))
        for kind in ("method", "singleton_method"):
            for node in self.captures.get(kind, []):
                found.append((node.start_byte, node.end_byte, node, "function"))
        for block in self.captures.get("block", []):
            call = block.parent
            method = _text(call.child_by_field_name("method")) if call else ""
            if call is None or call.child_by_field_name("receiver") is not None:
                if call is not None and _assigned_constant(call):
                    found.append((block.start_byte, block.end_byte, block, "named_block"))
                continue
            if method == "define_method":
                found.append((block.start_byte, block.end_byte, block, "define_method"))
            elif method in _SINGLETON_BLOCKS:
                found.append((block.start_byte, block.end_byte, block, "singleton"))
            elif _assigned_constant(call):
                found.append((block.start_byte, block.end_byte, block, "named_block"))
        found.sort(key=lambda s: (s[0], -s[1]))
        return found

    def _namespace(self) -> _Scope | None:
        for scope in reversed(self._stack):
            if scope.kind in ("namespace", "singleton"):
                return scope
        return None

    def _nesting(self) -> tuple[str, ...]:
        return tuple(s.name for s in reversed(self._stack) if s.kind == "namespace")

    def _enclosing_functions(self) -> Iterable[_Function]:
        """The functions a point belongs to: the innermost and those around it, up to the class
        or module (RuboCop counts a nested ``define_method`` in the method around it too)."""
        for scope in reversed(self._stack):
            if scope.kind != "function":
                return
            yield scope.function  # type: ignore[misc]

    def _open(self, node: Node, kind: str) -> None:
        outer = self._namespace()
        prefix = outer.name if outer else ""
        if kind in ("namespace", "named_block"):
            written = _text(node.child_by_field_name("name")) if kind == "namespace" else ""
            if kind == "named_block":
                written = _assigned_constant(node.parent) or ""  # type: ignore[arg-type]
            name = _qualify(prefix, written)
            self.definitions.add(name)
            self._stack.append(_Scope(node.end_byte, "namespace", name))
        elif kind == "singleton":
            value = _text(node.child_by_field_name("value"))
            owner = prefix if value in ("self", "") else _join(prefix, value)
            self._stack.append(_Scope(node.end_byte, "singleton", owner))
        else:
            body = node.child_by_field_name("body")
            start = body.start_byte if body is not None else node.end_byte
            function = _Function(node, self._function_name(node, kind, outer), start)
            self.functions.append(function)
            end = body.end_byte if body is not None else node.end_byte
            self._stack.append(_Scope(end, "function", function=function))

    @staticmethod
    def _function_name(node: Node, kind: str, outer: _Scope | None) -> str:
        owner = outer.name if outer else ""
        separator = "." if outer is not None and outer.kind == "singleton" else "#"
        if kind == "define_method":
            arguments = node.parent.child_by_field_name("arguments")  # type: ignore[union-attr]
            first = arguments.named_children[0] if arguments and arguments.named_children else None
            name = _literal(first) or _text(first) or "<dynamic>"
        else:
            name = _text(node.child_by_field_name("name"))
        if node.type == "singleton_method":
            target = _text(node.child_by_field_name("object"))
            if target != "self":
                return f"{target}.{name}"
            separator = "."
        return f"{owner}{separator}{name}" if owner else name

    # The walk ----------------------------------------------------------------------------------

    def run(self) -> None:
        events: list[tuple[int, int, str, Node]] = []
        # Scopes open before the points at the same position (order 0).
        for start, _end, node, kind in self._scopes():
            events.append((start, 0, kind, node))
        for kind in ("decision", "safe_navigation", "local", "parameter"):
            events += [(n.start_byte, 1, kind, n) for n in self.captures.get(kind, [])]
        for node in self.captures.get("loop_modifier", []):
            body = node.child_by_field_name("body")
            # ``begin ... end while x`` is RuboCop's ``while_post``, not counted.
            if body is None or body.type != "begin":
                events.append((node.start_byte, 1, "decision", node))
        # One point per ``rescue``, however many clauses it has.
        first_rescues: dict[int, Node] = {}
        for node in self.captures.get("rescue", []):
            first_rescues.setdefault(node.parent.id if node.parent else node.id, node)
        events += [(n.start_byte, 1, "decision", n) for n in first_rescues.values()]
        implicit = {_owner_block(n) for n in self.captures.get("implicit_parameter", [])}
        for block in self.captures.get("block", []):
            if _iterating(block.parent) and block.id not in implicit:
                events.append((block.start_byte, 1, "decision", block))
        for node in self.captures.get("block_argument", []):
            call = node.parent.parent if node.parent else None
            if call is not None and _iterating(call):
                events.append((node.start_byte, 1, "decision", node))
        assigned = {n.id for n in self.captures.get("constant_assignment", [])}
        for node in self.captures.get("constant_assignment", []):
            events.append((node.start_byte, 1, "constant_definition", node))
        for kind in ("constant", "scope_resolution"):
            for node in self.captures.get(kind, []):
                if node.id not in assigned and _is_reference(node):
                    events.append((node.start_byte, 1, "reference", node))
        events.sort(key=lambda e: (e[0], e[1]))

        for position, order, kind, node in events:
            while self._stack and self._stack[-1].end <= position:
                self._stack.pop()
            if order == 0:
                self._open(node, kind)
            else:
                self._point(kind, node, position)

    def _point(self, kind: str, node: Node, position: int) -> None:
        if kind == "decision":
            for function in self._enclosing_functions():
                if position >= function.body_start:
                    function.complexity += 1
        elif kind in ("local", "parameter"):
            name = _text(node)
            for function in self._enclosing_functions():
                function.locals.add(name)
                if kind == "local":
                    function.safe_navigated.discard(name)
        elif kind == "safe_navigation":
            receiver = node.child_by_field_name("receiver")
            name = _text(receiver) if receiver is not None and receiver.type == "identifier" else ""
            for function in self._enclosing_functions():
                if position < function.body_start:
                    continue
                if name and name in function.locals:
                    if name in function.safe_navigated:
                        continue
                    function.safe_navigated.add(name)
                function.complexity += 1
        elif kind == "constant_definition":
            outer = self._namespace()
            prefix = outer.name if outer and outer.kind == "namespace" else ""
            self.definitions.add(_qualify(prefix, _text(node)))
        else:
            written = "".join(_text(node).split())
            nesting = () if written.startswith("::") else self._nesting()
            key = (written, nesting)
            if key not in self._seen_constants:
                self._seen_constants.add(key)
                self.constants.append(
                    RawImport(
                        module=written,
                        names=(),
                        line=node.start_point[0] + 1,
                        form="constant",
                        nesting=nesting,
                    )
                )


def _join(namespace: str, name: str) -> str:
    return f"{namespace}::{name}" if namespace else name


def _qualify(namespace: str, written: str) -> str:
    """The full name of a class or constant defined as ``written`` inside ``namespace``. In
    ``module Shop``, ``class Shop::Cart`` is ``Shop::Cart``: Ruby finds ``Shop`` around it."""
    written = "".join(written.split())
    if written.startswith("::"):
        return written[2:]
    first, _, rest = written.partition("::")
    if rest:
        segments = namespace.split("::")
        if first in segments:
            return _join("::".join(segments[: segments.index(first) + 1]), rest)
    return _join(namespace, written)


def _assigned_constant(call: Node) -> str | None:
    """``Point = Struct.new(:x) do ... end``: the constant a block's call is assigned to."""
    parent = call.parent
    if parent is not None and parent.type == "assignment":
        left = parent.child_by_field_name("left")
        if left is not None and left.type in ("constant", "scope_resolution"):
            return _text(left)
    return None


def _iterating(call: Node | None) -> bool:
    return (
        call is not None
        and call.type == "call"
        and _text(call.child_by_field_name("method")) in ITERATING_METHODS
    )


def _owner_block(identifier: Node) -> int | None:
    """The block without parameters that ``_1`` or ``it`` belongs to: RuboCop's ``numblock``
    and ``itblock`` (Ruby 3.4), which are not counted as loops."""
    parent = identifier.parent
    if (
        parent is not None
        and parent.type == "call"
        and parent.child_by_field_name("method") == identifier
    ):
        return None  # ``it "works" do`` is a call to a method named ``it``.
    node = parent
    while node is not None:
        if node.type in ("block", "do_block"):
            return node.id if node.child_by_field_name("parameters") is None else None
        if node.type in ("method", "singleton_method", "lambda", "class", "module"):
            return None
        node = node.parent
    return None


def _is_reference(node: Node) -> bool:
    """A constant read by the code: not the name of a class, module or constant being defined,
    and not a piece of a longer ``A::B::C`` (the whole of it is the reference)."""
    parent = node.parent
    if parent is None:
        return True
    if parent.type == "scope_resolution":
        return False
    if parent.type in ("class", "module") and parent.child_by_field_name("name") == node:
        return False
    if parent.type == "call" and parent.child_by_field_name("method") == node:
        return False  # ``Integer("1")`` and ``Fabricate(:user)`` are methods.
    if node.type == "scope_resolution":
        scope = node.child_by_field_name("scope")
        # ``foo::Bar`` and ``self.class::BAR`` depend on a value: nothing to look up.
        return scope is None or scope.type in ("constant", "scope_resolution")
    return True


# ---------------------------------------------------------------------------------- resolution

#: Ruby's core classes and modules and those of its standard library (default and bundled gems),
#: listed with Ruby 3.4.
# fmt: off
_RUBY_CONSTANTS = frozenset(
    {
        "ARGF", "ARGV", "ArgumentError", "Array", "BasicObject", "Binding", "Class",
        "ClosedQueueError", "Comparable", "Complex", "ConditionVariable", "DATA", "Data", "Dir",
        "ENV", "EOFError", "Encoding", "EncodingError", "Enumerable", "Enumerator", "Errno",
        "Exception", "FalseClass", "Fiber", "FiberError", "File", "FileTest", "Float",
        "FloatDomainError", "FrozenError", "GC", "Hash", "IO", "IOError", "IndexError",
        "Integer", "Interrupt", "Kernel", "KeyError", "LoadError", "LocalJumpError", "Marshal",
        "MatchData", "Math", "Method", "Module", "Mutex", "NameError", "NilClass",
        "NoMatchingPatternError", "NoMatchingPatternKeyError", "NoMemoryError", "NoMethodError",
        "NotImplementedError", "Numeric", "Object", "ObjectSpace", "Proc", "Process", "Queue",
        "RUBY_COPYRIGHT", "RUBY_DESCRIPTION", "RUBY_ENGINE", "RUBY_ENGINE_VERSION",
        "RUBY_PATCHLEVEL", "RUBY_PLATFORM", "RUBY_RELEASE_DATE", "RUBY_REVISION",
        "RUBY_VERSION", "Ractor", "Random", "Range", "RangeError", "Rational", "Refinement",
        "Regexp", "RegexpError", "RubyVM", "RuntimeError", "STDERR", "STDIN", "STDOUT",
        "ScriptError", "SecurityError", "Set", "Signal", "SignalException", "SizedQueue",
        "StandardError", "StopIteration", "String", "Struct", "Symbol", "SyntaxError",
        "SystemCallError", "SystemExit", "SystemStackError", "TOPLEVEL_BINDING", "Thread",
        "ThreadError", "ThreadGroup", "Time", "TracePoint", "TrueClass", "TypeError",
        "UnboundMethod", "UncaughtThrowError", "UnicodeNormalize", "Warning",
        "ZeroDivisionError", "Bundler", "DidYouMean", "ErrorHighlight", "Gem", "Monitor",
        "MonitorMixin", "Prism", "RbConfig", "SyntaxSuggest", "Abbrev", "Addrinfo", "Base64",
        "BasicSocket", "Benchmark", "BigDecimal", "BigMath", "CGI", "CSV", "Coverage", "DRb",
        "Date", "DateTime", "Delegator", "Digest", "ERB", "Etc", "Fcntl", "Fiddle", "FileList",
        "FileUtils", "Find", "Forwardable", "GetoptLong", "IPAddr", "IPSocket", "IRB", "JSON",
        "Logger", "Matrix", "Minitest", "Mutex_m", "NKF", "Net", "Observable", "Open3",
        "OpenSSL", "OpenStruct", "OpenURI", "OptParse", "OptionParser", "PP", "PStore",
        "Pathname", "PrettyPrint", "Prime", "Psych", "REXML", "RSS", "Racc", "Rake",
        "RakeFileUtils", "Reline", "Resolv", "Rinda", "Ripper", "SecureRandom", "Shellwords",
        "SimpleDelegator", "SingleForwardable", "Singleton", "Socket", "SocketError",
        "StringIO", "StringScanner", "TCPServer", "TCPSocket", "TSort", "Tempfile", "Test",
        "Timeout", "UDPSocket", "UNIXServer", "UNIXSocket", "URI", "Vector", "WeakRef", "YAML",
        "Zlib",
    }
)
# fmt: on

#: What ``require`` finds in Ruby itself: the first folder of the path (``net/http`` -> ``net``),
#: listed with Ruby 3.4, default and bundled gems included.
# fmt: off
_RUBY_FEATURES = frozenset(
    {
        "English", "abbrev", "base64", "benchmark", "bigdecimal", "bundler", "cgi",
        "continuation", "coverage", "csv", "date", "debug", "delegate", "did_you_mean",
        "digest", "drb", "erb", "error_highlight", "etc", "fcntl", "fiddle", "fileutils",
        "find", "forwardable", "getoptlong", "io", "ipaddr", "irb", "json", "kconv", "logger",
        "matrix", "minitest", "mkmf", "monitor", "mutex_m", "net", "nkf", "objspace",
        "observer", "open-uri", "open3", "openssl", "optionparser", "optparse", "ostruct",
        "pathname", "pp", "prettyprint", "prime", "prism", "pstore", "psych", "racc", "rake",
        "rbconfig", "rdoc", "readline", "reline", "resolv", "resolv-replace", "rexml", "rinda",
        "ripper", "rss", "ruby2_keywords", "rubygems", "securerandom", "set", "shellwords",
        "singleton", "socket", "stringio", "strscan", "syntax_suggest", "syslog", "tempfile",
        "test", "time", "timeout", "tmpdir", "tsort", "un", "unicode_normalize", "uri",
        "weakref", "win32", "win32ole", "yaml", "zlib",
    }
)
# fmt: on

#: Namespaces of a gem that are not its own name, among them those of the gems it depends on
#: that a Rails application uses without declaring them.
_GEM_NAMESPACES = {
    "rails": (
        "Rails AbstractController ActionCable ActionController ActionDispatch ActionMailbox "
        "ActionMailer ActionPack ActionText ActionView ActiveJob ActiveModel ActiveRecord "
        "ActiveStorage ActiveSupport Arel GlobalID I18n Concurrent Rack Zeitwerk Mail Thor TZInfo "
        "Nokogiri Loofah Marcel MiniMime Erubi Builder"
    ),
    "railties": "Rails",
    "actionpack": "ActionController ActionDispatch AbstractController Rack",
    "activerecord": "ActiveRecord Arel",
    "activesupport": "ActiveSupport I18n Concurrent TZInfo",
    "globalid": "GlobalID",
    "rspec": "RSpec",
    "rspec-core": "RSpec",
}


def _norm(segments: Iterable[str]) -> str:
    """``Admin::ActivityPub`` and ``admin/activity_pub`` compare equal, whatever the
    inflections (``ActivityPub`` for ``activitypub``)."""
    return "::".join(s.replace("_", "").replace("-", "").lower() for s in segments)


class RubyResolver:
    def __init__(
        self,
        files: Mapping[str, ParsedFile],
        dependencies: Sequence[Dependency],
        repository: Repository,
    ) -> None:
        self._files = frozenset(files)
        load_path: set[str] = set()
        for path in self._files:
            parts = path.split("/")[:-1]
            load_path.update(
                "/".join(parts[: i + 1]) + "/"
                for i, part in enumerate(parts)
                if part in ("lib", "test", "spec")
            )
        self._load_path = sorted(load_path)
        self._autoload: dict[str, str] = {}
        self._namespaces: set[str] = set()
        self._index_roots(_autoload_roots(self._files, repository))
        self._definitions: dict[str, list[str]] = defaultdict(list)
        for path, parsed in sorted(files.items()):
            for name in parsed.definitions:
                self._definitions[_norm(name.split("::"))].append(path)
        self._gems: dict[str, str] = {}
        for dependency in sorted(dependencies, key=lambda d: d.name):
            if dependency.ecosystem is Ecosystem.RUBYGEMS:
                for key in _gem_keys(dependency.name):
                    self._gems.setdefault(key, dependency.name)

    def _index_roots(self, roots: Mapping[str, frozenset[str]]) -> None:
        """Every file under a root is the constant of its path; a folder, a namespace."""
        ordered = sorted(roots)
        for path in sorted(self._files):
            if not path.endswith(".rb"):
                continue
            # The deepest root wins: ``app/models/concerns/x.rb`` is ``X``.
            root = max((r for r in ordered if path.startswith(r)), key=len, default=None)
            if root is None:
                continue
            relative = path[len(root) : -3].split("/")
            if relative[0] in roots[root]:
                continue
            for depth in range(1, len(relative)):
                self._namespaces.add(_norm(relative[:depth]))
            self._autoload.setdefault(_norm(relative), path)

    def resolve(self, importer: str, raw: RawImport) -> Resolution:
        if raw.form == "constant":
            return self._constant(raw)
        if raw.form == "require_relative":
            folder = posixpath.dirname(importer)
            target = posixpath.normpath(posixpath.join(folder, raw.module))
            target = target if target.endswith(".rb") else target + ".rb"
            if target in self._files:
                return Resolution(targets=(target,))
            return Resolution(kind=ImportKind.UNRESOLVED)
        return self._require(importer, raw.module)

    def _require(self, importer: str, feature: str) -> Resolution:
        feature = feature.removesuffix(".rb")
        if not feature.startswith((".", "/")):
            roots = sorted(
                self._load_path,
                key=lambda r: (-len(posixpath.commonprefix([r, importer])), len(r)),
            )
            for root in roots:
                if (target := f"{root}{feature}.rb") in self._files:
                    return Resolution(targets=(target,))
        segments = feature.split("/")
        if package := self._gem(segments):
            return Resolution(kind=ImportKind.THIRD_PARTY, package=package)
        if segments[0] in _RUBY_FEATURES:
            return Resolution(kind=ImportKind.STDLIB)
        return Resolution(kind=ImportKind.UNRESOLVED)

    def _constant(self, raw: RawImport) -> Resolution:
        written = raw.module.removeprefix("::").split("::")
        nesting = () if raw.module.startswith("::") else raw.nesting
        for scope in nesting:
            if (found := self._lookup(scope.split("::"), written)) is not None:
                return found
        if (found := self._lookup([], written)) is not None:
            return found
        if package := self._gem(written):
            return Resolution(kind=ImportKind.THIRD_PARTY, package=package)
        if written[0] in _RUBY_CONSTANTS:
            return Resolution(kind=ImportKind.STDLIB)
        return Resolution(kind=ImportKind.UNRESOLVED)

    def _lookup(self, scope: list[str], written: list[str]) -> Resolution | None:
        """``written`` inside ``scope``, if its first name exists there; then the file of the
        longest part of it that has one (``Foo::BAR`` is defined in ``foo.rb``)."""
        first = _norm([*scope, written[0]])
        if all(
            first not in known for known in (self._autoload, self._namespaces, self._definitions)
        ):
            return None
        for depth in range(len(written), 0, -1):
            key = _norm([*scope, *written[:depth]])
            if key in self._autoload:
                return Resolution(targets=(self._autoload[key],))
            if key in self._definitions:
                return Resolution(targets=self._defined_in(key))
        return Resolution()

    def _defined_in(self, key: str) -> tuple[str, ...]:
        """The file defining a constant; a namespace reopened in many files is no one file's,
        unless one of them is named after it (``lib/sidekiq.rb`` for ``Sidekiq``)."""
        paths = self._definitions[key]
        if len(paths) == 1:
            return (paths[0],)
        suffix = key.replace("::", "/")
        named = [p for p in paths if f"/{_path_key(p)}".endswith(f"/{suffix}")]
        return tuple(named[:1])

    def _gem(self, segments: Sequence[str]) -> str | None:
        for depth in range(len(segments), 0, -1):
            if package := self._gems.get(_norm(segments[:depth])):
                return package
        return None


def _path_key(path: str) -> str:
    return _norm(path.removesuffix(".rb").split("/")).replace("::", "/")


def _gem_keys(name: str) -> list[str]:
    """How a gem's constants and requires are written: ``rack-attack`` is ``Rack::Attack`` and
    ``rack/attack``, ``redis-client`` is also ``RedisClient``, ``factory_bot_rails`` is
    ``FactoryBot``, ``rails`` is also ``ActiveRecord``."""
    parts = name.lower().split("-")
    keys = [_norm(parts), _norm([name.lower()]), _norm(parts[:1])]
    for suffix in ("_rails", "-rails"):
        if name.lower().endswith(suffix):
            keys.append(_norm(name.lower().removesuffix(suffix).split("-")))
    keys += [_norm([n]) for n in _GEM_NAMESPACES.get(name.lower(), "").split()]
    return keys


_AUTOLOAD_LIB = re.compile(r"autoload_lib\s*\(([^)]*)\)", re.S)
_AUTOLOAD_PATHS = re.compile(r"(?:autoload|eager_load)_paths\b[^\n]*")
_ROOT_STRING = re.compile(r"#\{(?:config\.)?root\}/([\w/]+)")
_ROOT_JOIN = re.compile(r"root\.join\(([^)]*)\)")


def _autoload_roots(files: frozenset[str], repository: Repository) -> dict[str, frozenset[str]]:
    """The autoload roots, each with the folders it ignores (D-055)."""
    roots: dict[str, frozenset[str]] = {}
    apps = {
        "" if path.startswith("app/") else path[: path.index("/app/") + 1]
        for path in files
        if path.startswith("app/") or "/app/" in path
    }
    for app in apps:
        is_rails = (
            f"{app}config/application.rb" in files
            or f"{app}config/routes.rb" in repository.paths
            or any(p.startswith(f"{app}lib/") and p.endswith("/engine.rb") for p in files)
        )
        if not is_rails:
            continue
        for path in files:
            if path.startswith(f"{app}app/") and path.count("/") > app.count("/") + 2:
                folder = path[: path.index("/", len(app) + 4) + 1]
                roots[folder] = frozenset()
                if path.startswith(f"{folder}concerns/"):
                    roots[f"{folder}concerns/"] = frozenset()
        config = repository.read(f"{app}config/application.rb")
        if config is None:
            continue
        text = config.decode("utf-8", errors="replace")
        if match := _AUTOLOAD_LIB.search(text):
            roots[f"{app}lib/"] = frozenset(re.findall(r"\w+", match[1].split("ignore", 1)[-1]))
        for line in _AUTOLOAD_PATHS.findall(text):
            for folder in _ROOT_STRING.findall(line):
                roots[f"{app}{folder.strip('/')}/"] = frozenset()
            for arguments in _ROOT_JOIN.findall(line):
                folder = "/".join(_STRING.findall(arguments))
                if folder:
                    roots[f"{app}{folder.strip('/')}/"] = frozenset()
    for path in files:
        parts = path.split("/")
        if len(parts) >= 2 and parts[-2] == "lib" and path.endswith(".rb"):
            content = repository.read(path)
            if content is not None and b"Zeitwerk::Loader.for_gem" in content:
                roots[path[: path.rindex("/") + 1]] = frozenset()
    return roots
