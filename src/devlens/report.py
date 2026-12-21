"""The report contract (D-022).

Every adapter (CLI, web UI, GitHub Action, SARIF export) consumes these models, so they are
versioned with :data:`SCHEMA_VERSION` and exported as a JSON Schema in ``schema/``.

Rules for changing this module:

- Adding an optional field is a *minor* schema change (``1.0`` -> ``1.1``).
- Removing or renaming a field, or changing its meaning, is a *major* change (``1.x`` -> ``2.0``).
- After any change, regenerate the schema: ``uv run python -m devlens.schema``.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = "1.9"

#: Rule ids are grouped by area (D-032): ``structure.large-file``, ``architecture.cycle``.
RULE_ID_PATTERN = r"^[a-z]+(\.[a-z0-9]+(-[a-z0-9]+)*)+$"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Severity(StrEnum):
    """How urgent a finding is (D-032). Maps to SARIF levels and to the UI badges."""

    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class Location(_Model):
    """A place in the analyzed repository. Paths are relative and always use ``/``."""

    path: str
    line: Annotated[int, Field(ge=1)] | None = None
    end_line: Annotated[int, Field(ge=1)] | None = None


class Finding(_Model):
    """One problem or observation, always pointing at evidence."""

    rule_id: Annotated[str, Field(pattern=RULE_ID_PATTERN)]
    severity: Severity
    message: str
    location: Location | None = None
    #: The other places involved, such as the other copies of duplicated code (schema 1.6).
    related: list[Location] = Field(default_factory=list)


class ToolInfo(_Model):
    name: Literal["devlens"] = "devlens"
    version: str


class Source(_Model):
    """What was analyzed."""

    kind: Literal["remote", "local"]
    #: The HTTPS URL that was cloned, or the absolute local path.
    location: str
    #: Full commit SHA, when the source is a Git repository.
    commit: str | None = None
    branch: str | None = None


class Limits(_Model):
    """Ingestion limits in effect for this analysis (ADR 0006, D-034)."""

    max_repo_bytes: Annotated[int, Field(ge=1)]
    max_files: Annotated[int, Field(ge=1)]
    timeout_seconds: Annotated[int, Field(ge=1)]
    max_file_bytes: Annotated[int, Field(ge=1)]


class FileStatus(StrEnum):
    """Whether a file can be parsed by the analyzers."""

    OK = "ok"
    #: Contains NUL bytes: listed, never parsed.
    BINARY = "binary"
    #: Larger than ``max_file_bytes``: listed, never parsed.
    TOO_LARGE = "too_large"
    #: A Git LFS pointer whose content was not downloaded.
    LFS_POINTER = "lfs_pointer"


class FileOrigin(StrEnum):
    """Who wrote a file (D-037). Only ``authored`` files count in the line totals."""

    AUTHORED = "authored"
    #: Produced by a tool: lockfiles, minified bundles, ``dist/``, files marked ``@generated``.
    GENERATED = "generated"
    #: Third-party code copied into the repository: ``vendor/``, ``third_party/``.
    VENDORED = "vendored"


class LineCounts(_Model):
    """Lines of a file or a group of files (D-036)."""

    code: Annotated[int, Field(ge=0)]
    comment: Annotated[int, Field(ge=0)]
    blank: Annotated[int, Field(ge=0)]


class Function(_Model):
    """A function or method defined in a file (D-024, D-048)."""

    #: Qualified by the enclosing classes and functions: ``Parser.parse``, ``main.helper``.
    name: str
    line: Annotated[int, Field(ge=1)]
    end_line: Annotated[int, Field(ge=1)]
    #: Code lines of its body, counted like the file's ``lines.code`` (D-036).
    code_lines: Annotated[int, Field(ge=0)]
    #: Cyclomatic (McCabe) complexity: 1 + one per decision point (D-048).
    complexity: Annotated[int, Field(ge=1)]


class FileEntry(_Model):
    path: str
    size_bytes: Annotated[int, Field(ge=0)]
    status: FileStatus
    #: Detected from the file name, the extension or the shebang; ``None`` when unknown.
    language: str | None = None
    origin: FileOrigin = FileOrigin.AUTHORED
    #: Present for ``ok`` files in a known language.
    lines: LineCounts | None = None
    #: Present for the files a language plugin parsed (schema 1.3, D-049), sorted by line.
    functions: list[Function] | None = None


class SkipReason(StrEnum):
    """Why something in the repository was not read at all (ADR 0006)."""

    SYMLINK = "symlink"
    SYMLINK_OUTSIDE_ROOT = "symlink_outside_root"
    SUBMODULE = "submodule"
    EXCLUDED_DIRECTORY = "excluded_directory"
    #: Ignored by the repository's ``.gitignore`` (D-050); folders are listed once.
    GITIGNORED = "gitignored"
    UNREADABLE = "unreadable"


class SkippedItem(_Model):
    path: str
    reason: SkipReason


class Totals(_Model):
    files: Annotated[int, Field(ge=0)]
    bytes: Annotated[int, Field(ge=0)]
    skipped: Annotated[int, Field(ge=0)]


class LanguageType(StrEnum):
    """Language families, as in GitHub Linguist. The main language is always ``programming``."""

    PROGRAMMING = "programming"
    MARKUP = "markup"
    DATA = "data"
    PROSE = "prose"


class LanguageStats(_Model):
    """Authored files of one language."""

    name: str
    type: LanguageType
    files: Annotated[int, Field(ge=0)]
    lines: LineCounts


class DirectoryStats(_Model):
    """One folder, with the totals of everything below it. The root is ``"."``."""

    path: str
    files: Annotated[int, Field(ge=0)]
    bytes: Annotated[int, Field(ge=0)]
    #: Code lines of the authored files below this folder.
    code_lines: Annotated[int, Field(ge=0)]


class RankedFile(_Model):
    path: str
    language: str
    code_lines: Annotated[int, Field(ge=0)]


class HygieneStatus(StrEnum):
    PRESENT = "present"
    MISSING = "missing"
    #: The check does not apply, such as a lockfile in a project with no package manifest.
    NOT_APPLICABLE = "not_applicable"


HygieneId = Literal[
    "readme", "license", "tests", "ci", "lockfile", "docs", "changelog", "contributing"
]


class HygieneCheck(_Model):
    """One item of the project hygiene checklist (D-038)."""

    id: HygieneId
    status: HygieneStatus
    #: Paths that prove the item is present (at most five).
    evidence: list[str] = Field(default_factory=list)


class Structure(_Model):
    """Day 3: what the repository is made of."""

    #: Totals of the authored files in a known language.
    lines: LineCounts
    #: The ``programming`` language with the most code lines.
    main_language: str | None
    #: Sorted by code lines, most first.
    languages: list[LanguageStats]
    #: Every folder that holds files, sorted by path.
    directories: list[DirectoryStats]
    #: The ten authored ``programming`` or ``markup`` files with the most code lines (D-039).
    largest_files: list[RankedFile]
    hygiene: list[HygieneCheck]


class Ecosystem(StrEnum):
    """Package registries, named as in OSV.dev (used by the vulnerability checks of Day 11)."""

    PYPI = "PyPI"
    NPM = "npm"
    RUBYGEMS = "RubyGems"
    GO = "Go"
    CRATES_IO = "crates.io"
    PACKAGIST = "Packagist"


class DependencyScope(StrEnum):
    RUNTIME = "runtime"
    #: Development and test dependencies (``devDependencies``, ``[dependency-groups]``...).
    DEV = "dev"
    #: Extras and ``optionalDependencies``.
    OPTIONAL = "optional"
    #: ``peerDependencies``.
    PEER = "peer"


class Dependency(_Model):
    """A package declared in a manifest (D-043). Nothing is resolved or installed."""

    name: str
    ecosystem: Ecosystem
    #: The version or range exactly as declared (``>=2.9``, ``^19.0.0``); ``None`` when absent.
    version: str | None = None
    scope: DependencyScope
    #: The manifest that declares it.
    manifest: str
    #: The exact version installed, from the lockfile of the manifest (schema 1.5, D-072):
    #: npm, yarn, pnpm, uv, Poetry and Bundler lockfiles (D-085).
    locked: str | None = None


class TechnologyCategory(StrEnum):
    FRAMEWORK = "framework"
    LIBRARY = "library"
    DATABASE = "database"
    TESTING = "testing"
    QUALITY = "quality"
    BUILD = "build"
    PACKAGE_MANAGER = "package_manager"
    CI = "ci"
    CONTAINER = "container"
    INFRASTRUCTURE = "infrastructure"


class Technology(_Model):
    """A framework, tool or service the repository uses, always with evidence (D-042)."""

    name: str
    category: TechnologyCategory
    #: The version range declared for it, when it comes from a dependency.
    version: str | None = None
    #: Files that prove it (at most five).
    evidence: list[str]


class Stack(_Model):
    """Day 4: what the repository is built with."""

    #: Sorted by category, then name.
    technologies: list[Technology]
    #: Every declared dependency, sorted by manifest, then name.
    dependencies: list[Dependency]


class ImportRef(_Model):
    """One import statement, written as in the source (``devlens.report``, ``..utils``)."""

    module: str
    line: Annotated[int, Field(ge=1)]
    #: Needed only by the type checker (schema 1.4, D-064): Python under ``if TYPE_CHECKING:``,
    #: TypeScript's ``import type`` / ``export type``, any import of a ``.d.ts`` file.
    type_only: bool = False


class Edge(_Model):
    """``source`` imports ``target``: both are files of the repository."""

    source: str
    target: str
    #: The statements that create the edge, sorted by line.
    imports: list[ImportRef]


class ImportKind(StrEnum):
    """What an import that is not a file of the repository refers to (D-047)."""

    #: The Python standard library.
    STDLIB = "stdlib"
    #: A dependency declared in a manifest (``stack.dependencies``).
    THIRD_PARTY = "third_party"
    #: Neither: not found in the repository, the standard library or the declared dependencies.
    UNRESOLVED = "unresolved"


class ExternalImport(_Model):
    """An import that does not point to a file of the repository; one per file and module."""

    path: str
    line: Annotated[int, Field(ge=1)]
    module: str
    kind: ImportKind
    #: The declared dependency that provides it, for ``third_party`` imports.
    package: str | None = None


class Graph(_Model):
    """Day 5: who imports whom (D-049)."""

    #: Every parsed file, sorted by path.
    nodes: list[str]
    #: Sorted by source, then target.
    edges: list[Edge]
    #: Sorted by path, then line.
    external: list[ExternalImport]


class FileMetrics(_Model):
    """Day 8: how one file of the import graph is coupled (D-065, D-066)."""

    path: str
    #: Files that import it (afferent coupling, Ca): its direct dependents.
    fan_in: Annotated[int, Field(ge=0)]
    #: Files it imports (efferent coupling, Ce).
    fan_out: Annotated[int, Field(ge=0)]
    #: ``Ce / (Ca + Ce)``, from 0 (stable: only depended upon) to 1 (unstable: only depends on
    #: others); ``None`` for a file with no edge at all.
    instability: Annotated[float, Field(ge=0, le=1)] | None
    #: Functions listed in ``files[].functions`` (none for generated files, D-060).
    functions: Annotated[int, Field(ge=0)]
    #: Sum and maximum of the complexity of its functions (0 without functions).
    complexity: Annotated[int, Field(ge=0)]
    max_complexity: Annotated[int, Field(ge=0)]
    #: Blast radius (D-066): every file that depends on it, directly or through other files.
    dependents: Annotated[int, Field(ge=0)]
    #: The longest chain of imports from one of those files to it (1 = direct dependents only,
    #: 0 = none).
    depth: Annotated[int, Field(ge=0)]


class FolderMetrics(_Model):
    """Day 8: the coupling of a folder with the rest of the repository, as Robert C. Martin
    defines it for packages: imports between its own files do not count."""

    path: str
    #: Graph files below it.
    files: Annotated[int, Field(ge=1)]
    #: Files outside that import a file inside.
    fan_in: Annotated[int, Field(ge=0)]
    #: Files outside that a file inside imports.
    fan_out: Annotated[int, Field(ge=0)]
    instability: Annotated[float, Field(ge=0, le=1)] | None


class Cycle(_Model):
    """Files that import each other in a circle (D-063): a strongly connected component of the
    graph without its type-only edges (D-064)."""

    #: Every file of the component, sorted by path.
    files: list[str]
    #: The shortest circle among them, as evidence: each file imports the next, and the last
    #: one imports the first.
    shortest: list[str]


class Architecture(_Model):
    """Day 8: metrics computed from the import graph."""

    #: One entry per graph node, sorted by path.
    files: list[FileMetrics]
    #: Every folder that holds graph files, sorted by path; the root is ``"."``.
    folders: list[FolderMetrics]
    #: Largest first, then by first file.
    cycles: list[Cycle]


class Clone(_Model):
    """A piece of code found in two or more places (D-078)."""

    #: Lines of the longest copy, from its first token to its last.
    lines: Annotated[int, Field(ge=1)]
    tokens: Annotated[int, Field(ge=1)]
    #: Whether some copy uses other names; ``False`` when all are identical.
    renamed: bool
    #: Every copy, by path and line.
    locations: Annotated[list[Location], Field(min_length=2)]


class Duplication(_Model):
    """Code repeated inside the repository (schema 1.6, D-081): Python, JavaScript / TypeScript
    and Ruby files, tests included; not imports, comments, generated or vendored files, nor
    declaration files (D-083)."""

    #: Lines with code to compare.
    compared_lines: Annotated[int, Field(ge=0)]
    #: How many of them belong to some copy in ``clones``.
    duplicated_lines: Annotated[int, Field(ge=0)]
    #: ``duplicated_lines / compared_lines``.
    ratio: Annotated[float, Field(ge=0, le=1)]
    #: Largest first.
    clones: list[Clone]


class CheckStatus(StrEnum):
    """Whether an online check was done (D-084): no result only means "nothing found" when it
    is ``complete``."""

    COMPLETE = "complete"
    #: Some answers are missing.
    PARTIAL = "partial"
    #: The service could not be used.
    FAILED = "failed"
    #: ``--offline``.
    OFFLINE = "offline"


class Check(_Model):
    status: CheckStatus
    #: What went wrong, for ``partial`` and ``failed``.
    problem: str | None = None


class Vulnerability(_Model):
    """A known vulnerability of one package version, from OSV.dev."""

    #: The OSV.dev id (``GHSA-...`` when there is one): https://osv.dev/vulnerability/<id>.
    id: str
    #: Other ids of the same vulnerability, such as its CVE.
    aliases: list[str] = Field(default_factory=list)
    severity: Severity
    summary: str | None = None
    #: The first version without it in the installed line; ``None`` when there is no fix.
    fixed: str | None = None


class UpdateKind(StrEnum):
    """The first part of the version that changed."""

    MAJOR = "major"
    MINOR = "minor"
    PATCH = "patch"


class Package(_Model):
    """One exact version of a package the repository uses (schema 1.7, D-085, D-086)."""

    name: str
    ecosystem: Ecosystem
    version: str
    #: Declared in a manifest; ``False`` when only another package needs it.
    direct: bool
    #: Where it is pinned: every lockfile (or manifest, without one) that has it.
    locations: Annotated[list[Location], Field(min_length=1)]
    #: Most severe first.
    vulnerabilities: list[Vulnerability] = Field(default_factory=list)
    #: The latest release and its license, as the registry states them: direct packages only
    #: (D-088).
    latest: str | None = None
    license: str | None = None
    #: How far ``latest`` is ahead; ``None`` when up to date or unknown.
    update: UpdateKind | None = None


class UncheckedReason(StrEnum):
    """Why a declared dependency was not checked (D-087)."""

    #: A range and no lockfile that resolves it: the installed version is unknown.
    NO_EXACT_VERSION = "no_exact_version"
    #: Installed from Git, a URL or a file.
    NOT_FROM_REGISTRY = "not_from_registry"
    #: From a registry other than the public one: its name is not sent to any service.
    PRIVATE_REGISTRY = "private_registry"
    #: Go, Rust and PHP packages, for now.
    UNSUPPORTED_ECOSYSTEM = "unsupported_ecosystem"


class UncheckedDependency(_Model):
    name: str
    ecosystem: Ecosystem
    manifest: str
    reason: UncheckedReason


class DependencyAnalysis(_Model):
    """Day 11: the exact versions in use and what is known about them."""

    #: Known vulnerabilities, from OSV.dev.
    vulnerabilities: Check
    #: Latest versions and licenses, from PyPI, npm and RubyGems.
    registries: Check
    #: Sorted by ecosystem, name and version.
    packages: list[Package]
    #: Declared dependencies that were not checked, sorted by manifest, then name.
    unchecked: list[UncheckedDependency]


class HistoryStatus(StrEnum):
    """Whether the Git history of the period was read."""

    COMPLETE = "complete"
    #: A local shallow clone without all the commits of the period.
    PARTIAL = "partial"
    #: The history could not be downloaded or read.
    FAILED = "failed"


class AuthorShare(_Model):
    """One author of a file. Reports have names, never e-mail addresses (D-093)."""

    name: str
    commits: Annotated[int, Field(ge=1)]
    #: Of the commits that changed the file.
    share: Annotated[float, Field(ge=0, le=1)]


class FileHistory(_Model):
    """How often a file changed in the period, and who changed it (D-091, D-093)."""

    path: str
    commits: Annotated[int, Field(ge=1)]
    last_change: datetime
    #: How many people changed it.
    authors: Annotated[int, Field(ge=1)]
    #: The ones with the most commits, at most three.
    top_authors: list[AuthorShare]


class Hotspot(_Model):
    """A file with functions that changed in the period (D-092)."""

    path: str
    commits: Annotated[int, Field(ge=1)]
    #: Of its most complex function.
    max_complexity: Annotated[int, Field(ge=1)]
    #: ``commits * max_complexity``.
    score: Annotated[int, Field(ge=1)]


class History(_Model):
    """Day 12: the Git history of a period that ends at the analyzed commit (D-090). Merges do
    not count."""

    status: HistoryStatus
    #: What went wrong, for ``partial`` and ``failed``.
    problem: str | None = None
    #: Start of the period; ``None`` for the whole history.
    since: datetime | None = None
    #: The date of the analyzed commit.
    until: datetime | None = None
    #: Commits of people, and of bots, which count nowhere else (D-095).
    commits: Annotated[int, Field(ge=0)]
    bot_commits: Annotated[int, Field(ge=0)]
    authors: Annotated[int, Field(ge=0)]
    #: The files that exist today and changed in the period, sorted by path.
    files: list[FileHistory]
    #: Highest score first.
    hotspots: list[Hotspot]


class SizeLimits(_Model):
    """``lines`` code lines or ``methods`` methods: a class above either one is reported."""

    lines: Annotated[int, Field(ge=1)]
    methods: Annotated[int, Field(ge=1)]


class LargeFileThresholds(_Model):
    """``structure.large-file`` from this many code lines (D-039)."""

    low: Annotated[int, Field(ge=1)] = 500
    medium: Annotated[int, Field(ge=1)] = 1000


class GodModuleThresholds(_Model):
    """``architecture.god-module`` from these fan-in *and* fan-out (D-067)."""

    fan_in: Annotated[int, Field(ge=1)] = 10
    fan_out: Annotated[int, Field(ge=1)] = 10


class ComplexFunctionThresholds(_Model):
    """``code.complex-function`` above these complexities (D-068)."""

    medium: Annotated[int, Field(ge=1)] = 20
    high: Annotated[int, Field(ge=1)] = 40


class ComplexActionThresholds(_Model):
    """``rails.complex-action`` above this complexity (D-074)."""

    low: Annotated[int, Field(ge=1)] = 10


class FatClassThresholds(_Model):
    """``rails.fat-controller`` / ``rails.fat-model`` above these sizes (D-073)."""

    low: SizeLimits
    medium: SizeLimits


class DuplicationThresholds(_Model):
    """``duplication.clone`` for copies of at least ``min_tokens`` tokens and ``min_lines``
    lines (D-079); ``medium`` from this many lines, ``low`` below (D-082)."""

    min_tokens: Annotated[int, Field(ge=20)] = 75
    min_lines: Annotated[int, Field(ge=1)] = 8
    medium: Annotated[int, Field(ge=1)] = 30


class HotspotLimits(_Model):
    """At least ``commits`` commits in the period *and* a function above ``complexity``."""

    commits: Annotated[int, Field(ge=1)]
    complexity: Annotated[int, Field(ge=1)]


class HotspotThresholds(_Model):
    """``history.hotspot`` (D-092)."""

    low: HotspotLimits = HotspotLimits(commits=10, complexity=15)
    medium: HotspotLimits = HotspotLimits(commits=20, complexity=20)


class Thresholds(_Model):
    """When a rule reports a finding; every value can be set in ``devlens.toml`` (D-071)."""

    large_file: LargeFileThresholds = LargeFileThresholds()
    god_module: GodModuleThresholds = GodModuleThresholds()
    complex_function: ComplexFunctionThresholds = ComplexFunctionThresholds()
    complex_action: ComplexActionThresholds = ComplexActionThresholds()
    duplication: DuplicationThresholds = DuplicationThresholds()
    hotspot: HotspotThresholds = HotspotThresholds()
    fat_controller: FatClassThresholds = FatClassThresholds(
        low=SizeLimits(lines=200, methods=20), medium=SizeLimits(lines=400, methods=40)
    )
    fat_model: FatClassThresholds = FatClassThresholds(
        low=SizeLimits(lines=300, methods=30), medium=SizeLimits(lines=600, methods=60)
    )


class Layer(_Model):
    """One layer of the architecture (D-069). Layers are listed top first: a layer may import
    the ones below it, never the ones above."""

    name: Annotated[str, Field(min_length=1)]
    #: Glob patterns relative to the repository root: ``*`` within a folder, ``**`` across
    #: folders (``app/models/**``, ``**/app/models/**``).
    paths: Annotated[list[str], Field(min_length=1)]


class Configuration(_Model):
    """What the analysis was configured with (schema 1.5, D-071)."""

    #: ``default`` (no file), ``repository`` (``devlens.toml`` of the analyzed repository) or
    #: ``option`` (a file given with ``--config``).
    origin: Literal["default", "repository", "option"]
    #: The file, relative to the repository for ``repository``, as given for ``option``.
    path: str | None = None
    thresholds: Thresholds = Thresholds()
    layers: list[Layer] = Field(default_factory=list)
    #: ``config`` when the layers come from the file, ``rails`` for the minimal Rails rule used
    #: when the file declares none (D-070), ``None`` without layers.
    layers_from: Literal["config", "rails"] | None = None


class Grade(StrEnum):
    """The health score as a letter (D-099)."""

    A = "A"
    B = "B"
    C = "C"
    D = "D"
    E = "E"


HealthAreaId = Literal["architecture", "code", "dependencies", "duplication", "hygiene"]


class HealthArea(_Model):
    """One part of the health score."""

    id: HealthAreaId
    #: Its share of the health score when every area is measured, in percent.
    weight: Annotated[int, Field(ge=1, le=100)]
    #: ``None`` when it could not be measured (D-098).
    score: Annotated[int, Field(ge=0, le=100)] | None
    #: What the score comes from, or why there is none.
    detail: str


class Health(_Model):
    """Day 13: how healthy the repository is, from 0 to 100 (docs/health-score.md)."""

    #: The weighted mean of the measured areas; ``None`` when none but hygiene could be measured.
    score: Annotated[int, Field(ge=0, le=100)] | None
    grade: Grade | None
    #: Some area is missing, so the score cannot be compared with a complete one.
    partial: bool
    areas: list[HealthArea]


class Report(_Model):
    """The full result of ``devlens analyze``."""

    schema_version: Literal["1.9"] = "1.9"
    tool: ToolInfo
    generated_at: datetime
    source: Source
    limits: Limits
    totals: Totals
    #: Every regular file, sorted by path.
    files: list[FileEntry]
    #: Everything that was not read, sorted by path (D-035).
    skipped: list[SkippedItem]
    #: Added in schema 1.1 (Day 3).
    structure: Structure | None = None
    #: Added in schema 1.2 (Day 4).
    stack: Stack | None = None
    #: Added in schema 1.3 (Day 5).
    graph: Graph | None = None
    #: Added in schema 1.4 (Day 8).
    architecture: Architecture | None = None
    #: Added in schema 1.5 (Day 9).
    configuration: Configuration | None = None
    #: Added in schema 1.6 (Day 10).
    duplication: Duplication | None = None
    #: Added in schema 1.7 (Day 11).
    dependencies: DependencyAnalysis | None = None
    #: Added in schema 1.8 (Day 12); ``None`` outside a Git repository or with ``--history off``.
    history: History | None = None
    #: Added in schema 1.9 (Day 13).
    health: Health | None = None
    findings: list[Finding] = Field(default_factory=list)
