/* Generated from schema/report.schema.json by npm run types: do not edit. */

/**
 * Whether a file can be parsed by the analyzers.
 */
export type FileStatus = "ok" | "binary" | "too_large" | "lfs_pointer";
/**
 * Who wrote a file (D-037). Only ``authored`` files count in the line totals.
 */
export type FileOrigin = "authored" | "generated" | "vendored";
/**
 * Why something in the repository was not read at all (ADR 0006).
 */
export type SkipReason =
  | "symlink"
  | "symlink_outside_root"
  | "submodule"
  | "excluded_directory"
  | "gitignored"
  | "unreadable";
/**
 * Language families, as in GitHub Linguist. The main language is always ``programming``.
 */
export type LanguageType = "programming" | "markup" | "data" | "prose";
export type HygieneStatus = "present" | "missing" | "not_applicable";
export type TechnologyCategory =
  | "framework"
  | "library"
  | "database"
  | "testing"
  | "quality"
  | "build"
  | "package_manager"
  | "ci"
  | "container"
  | "infrastructure";
/**
 * Package registries, named as in OSV.dev (used by the vulnerability checks of Day 11).
 */
export type Ecosystem = "PyPI" | "npm" | "RubyGems" | "Go" | "crates.io" | "Packagist";
export type DependencyScope = "runtime" | "dev" | "optional" | "peer";
/**
 * What an import that is not a file of the repository refers to (D-047).
 */
export type ImportKind = "stdlib" | "third_party" | "unresolved";
/**
 * Whether an online check was done (D-084): no result only means "nothing found" when it
 * is ``complete``.
 */
export type CheckStatus = "complete" | "partial" | "failed" | "offline";
/**
 * How urgent a finding is (D-032). Maps to SARIF levels and to the UI badges.
 */
export type Severity = "info" | "low" | "medium" | "high" | "critical";
/**
 * The first part of the version that changed.
 */
export type UpdateKind = "major" | "minor" | "patch";
/**
 * Why a declared dependency was not checked (D-087).
 */
export type UncheckedReason =
  "no_exact_version" | "not_from_registry" | "private_registry" | "unsupported_ecosystem";
/**
 * Whether the Git history of the period was read.
 */
export type HistoryStatus = "complete" | "partial" | "failed";
/**
 * The health score as a letter (D-099).
 */
export type Grade = "A" | "B" | "C" | "D" | "E";

/**
 * The full result of ``devlens analyze``.
 */
export interface Report {
  schema_version?: "1.9";
  tool: ToolInfo;
  generated_at: string;
  source: Source;
  limits: Limits;
  totals: Totals;
  files: FileEntry[];
  skipped: SkippedItem[];
  structure?: Structure | null;
  stack?: Stack | null;
  graph?: Graph | null;
  architecture?: Architecture | null;
  configuration?: Configuration | null;
  duplication?: Duplication | null;
  dependencies?: DependencyAnalysis | null;
  history?: History | null;
  health?: Health | null;
  findings?: Finding[];
}
export interface ToolInfo {
  name?: "devlens";
  version: string;
}
/**
 * What was analyzed.
 */
export interface Source {
  kind: "remote" | "local";
  location: string;
  commit?: string | null;
  branch?: string | null;
}
/**
 * Ingestion limits in effect for this analysis (ADR 0006, D-034).
 */
export interface Limits {
  max_repo_bytes: number;
  max_files: number;
  timeout_seconds: number;
  max_file_bytes: number;
}
export interface Totals {
  files: number;
  bytes: number;
  skipped: number;
}
export interface FileEntry {
  path: string;
  size_bytes: number;
  status: FileStatus;
  language?: string | null;
  origin?: FileOrigin;
  lines?: LineCounts | null;
  functions?: Function[] | null;
}
/**
 * Lines of a file or a group of files (D-036).
 */
export interface LineCounts {
  code: number;
  comment: number;
  blank: number;
}
/**
 * A function or method defined in a file (D-024, D-048).
 */
export interface Function {
  name: string;
  line: number;
  end_line: number;
  code_lines: number;
  complexity: number;
}
export interface SkippedItem {
  path: string;
  reason: SkipReason;
}
/**
 * Day 3: what the repository is made of.
 */
export interface Structure {
  lines: LineCounts;
  main_language: string | null;
  languages: LanguageStats[];
  directories: DirectoryStats[];
  largest_files: RankedFile[];
  hygiene: HygieneCheck[];
}
/**
 * Authored files of one language.
 */
export interface LanguageStats {
  name: string;
  type: LanguageType;
  files: number;
  lines: LineCounts;
}
/**
 * One folder, with the totals of everything below it. The root is ``"."``.
 */
export interface DirectoryStats {
  path: string;
  files: number;
  bytes: number;
  code_lines: number;
}
export interface RankedFile {
  path: string;
  language: string;
  code_lines: number;
}
/**
 * One item of the project hygiene checklist (D-038).
 */
export interface HygieneCheck {
  id: "readme" | "license" | "tests" | "ci" | "lockfile" | "docs" | "changelog" | "contributing";
  status: HygieneStatus;
  evidence?: string[];
}
/**
 * Day 4: what the repository is built with.
 */
export interface Stack {
  technologies: Technology[];
  dependencies: Dependency[];
}
/**
 * A framework, tool or service the repository uses, always with evidence (D-042).
 */
export interface Technology {
  name: string;
  category: TechnologyCategory;
  version?: string | null;
  evidence: string[];
}
/**
 * A package declared in a manifest (D-043). Nothing is resolved or installed.
 */
export interface Dependency {
  name: string;
  ecosystem: Ecosystem;
  version?: string | null;
  scope: DependencyScope;
  manifest: string;
  locked?: string | null;
}
/**
 * Day 5: who imports whom (D-049).
 */
export interface Graph {
  nodes: string[];
  edges: Edge[];
  external: ExternalImport[];
}
/**
 * ``source`` imports ``target``: both are files of the repository.
 */
export interface Edge {
  source: string;
  target: string;
  imports: ImportRef[];
}
/**
 * One import statement, written as in the source (``devlens.report``, ``..utils``).
 */
export interface ImportRef {
  module: string;
  line: number;
  type_only?: boolean;
}
/**
 * An import that does not point to a file of the repository; one per file and module.
 */
export interface ExternalImport {
  path: string;
  line: number;
  module: string;
  kind: ImportKind;
  package?: string | null;
}
/**
 * Day 8: metrics computed from the import graph.
 */
export interface Architecture {
  files: FileMetrics[];
  folders: FolderMetrics[];
  cycles: Cycle[];
}
/**
 * Day 8: how one file of the import graph is coupled (D-065, D-066).
 */
export interface FileMetrics {
  path: string;
  fan_in: number;
  fan_out: number;
  instability: number | null;
  functions: number;
  complexity: number;
  max_complexity: number;
  dependents: number;
  depth: number;
}
/**
 * Day 8: the coupling of a folder with the rest of the repository, as Robert C. Martin
 * defines it for packages: imports between its own files do not count.
 */
export interface FolderMetrics {
  path: string;
  files: number;
  fan_in: number;
  fan_out: number;
  instability: number | null;
}
/**
 * Files that import each other in a circle (D-063): a strongly connected component of the
 * graph without its type-only edges (D-064).
 */
export interface Cycle {
  files: string[];
  shortest: string[];
}
/**
 * What the analysis was configured with (schema 1.5, D-071).
 */
export interface Configuration {
  origin: "default" | "repository" | "option";
  path?: string | null;
  thresholds?: Thresholds;
  layers?: Layer[];
  layers_from?: ("config" | "rails") | null;
}
/**
 * When a rule reports a finding; every value can be set in ``devlens.toml`` (D-071).
 */
export interface Thresholds {
  large_file?: LargeFileThresholds;
  god_module?: GodModuleThresholds;
  complex_function?: ComplexFunctionThresholds;
  complex_action?: ComplexActionThresholds;
  duplication?: DuplicationThresholds;
  hotspot?: HotspotThresholds;
  fat_controller?: FatClassThresholds;
  fat_model?: FatClassThresholds1;
}
/**
 * ``structure.large-file`` from this many code lines (D-039).
 */
export interface LargeFileThresholds {
  low?: number;
  medium?: number;
}
/**
 * ``architecture.god-module`` from these fan-in *and* fan-out (D-067).
 */
export interface GodModuleThresholds {
  fan_in?: number;
  fan_out?: number;
}
/**
 * ``code.complex-function`` above these complexities (D-068).
 */
export interface ComplexFunctionThresholds {
  medium?: number;
  high?: number;
}
/**
 * ``rails.complex-action`` above this complexity (D-074).
 */
export interface ComplexActionThresholds {
  low?: number;
}
/**
 * ``duplication.clone`` for copies of at least ``min_tokens`` tokens and ``min_lines``
 * lines (D-079); ``medium`` from this many lines, ``low`` below (D-082).
 */
export interface DuplicationThresholds {
  min_tokens?: number;
  min_lines?: number;
  medium?: number;
}
/**
 * ``history.hotspot`` (D-092).
 */
export interface HotspotThresholds {
  low?: HotspotLimits;
  medium?: HotspotLimits1;
}
/**
 * At least ``commits`` commits in the period *and* a function above ``complexity``.
 */
export interface HotspotLimits {
  commits: number;
  complexity: number;
}
/**
 * At least ``commits`` commits in the period *and* a function above ``complexity``.
 */
export interface HotspotLimits1 {
  commits: number;
  complexity: number;
}
/**
 * ``rails.fat-controller`` / ``rails.fat-model`` above these sizes (D-073).
 */
export interface FatClassThresholds {
  low: SizeLimits;
  medium: SizeLimits;
}
/**
 * ``lines`` code lines or ``methods`` methods: a class above either one is reported.
 */
export interface SizeLimits {
  lines: number;
  methods: number;
}
/**
 * ``rails.fat-controller`` / ``rails.fat-model`` above these sizes (D-073).
 */
export interface FatClassThresholds1 {
  low: SizeLimits;
  medium: SizeLimits;
}
/**
 * One layer of the architecture (D-069). Layers are listed top first: a layer may import
 * the ones below it, never the ones above.
 */
export interface Layer {
  name: string;
  /**
   * @minItems 1
   */
  paths: [string, ...string[]];
}
/**
 * Code repeated inside the repository (schema 1.6, D-081): Python, JavaScript / TypeScript
 * and Ruby files, tests included; not imports, comments, generated or vendored files, nor
 * declaration files (D-083).
 */
export interface Duplication {
  compared_lines: number;
  duplicated_lines: number;
  ratio: number;
  clones: Clone[];
}
/**
 * A piece of code found in two or more places (D-078).
 */
export interface Clone {
  lines: number;
  tokens: number;
  renamed: boolean;
  /**
   * @minItems 2
   */
  locations: [Location, Location, ...Location[]];
}
/**
 * A place in the analyzed repository. Paths are relative and always use ``/``.
 */
export interface Location {
  path: string;
  line?: number | null;
  end_line?: number | null;
}
/**
 * Day 11: the exact versions in use and what is known about them.
 */
export interface DependencyAnalysis {
  vulnerabilities: Check;
  registries: Check;
  packages: Package[];
  unchecked: UncheckedDependency[];
}
export interface Check {
  status: CheckStatus;
  problem?: string | null;
}
/**
 * One exact version of a package the repository uses (schema 1.7, D-085, D-086).
 */
export interface Package {
  name: string;
  ecosystem: Ecosystem;
  version: string;
  direct: boolean;
  /**
   * @minItems 1
   */
  locations: [Location, ...Location[]];
  vulnerabilities?: Vulnerability[];
  latest?: string | null;
  license?: string | null;
  update?: UpdateKind | null;
}
/**
 * A known vulnerability of one package version, from OSV.dev.
 */
export interface Vulnerability {
  id: string;
  aliases?: string[];
  severity: Severity;
  summary?: string | null;
  fixed?: string | null;
}
export interface UncheckedDependency {
  name: string;
  ecosystem: Ecosystem;
  manifest: string;
  reason: UncheckedReason;
}
/**
 * Day 12: the Git history of a period that ends at the analyzed commit (D-090). Merges do
 * not count.
 */
export interface History {
  status: HistoryStatus;
  problem?: string | null;
  since?: string | null;
  until?: string | null;
  commits: number;
  bot_commits: number;
  authors: number;
  files: FileHistory[];
  hotspots: Hotspot[];
}
/**
 * How often a file changed in the period, and who changed it (D-091, D-093).
 */
export interface FileHistory {
  path: string;
  commits: number;
  last_change: string;
  authors: number;
  top_authors: AuthorShare[];
}
/**
 * One author of a file. Reports have names, never e-mail addresses (D-093).
 */
export interface AuthorShare {
  name: string;
  commits: number;
  share: number;
}
/**
 * A file with functions that changed in the period (D-092).
 */
export interface Hotspot {
  path: string;
  commits: number;
  max_complexity: number;
  score: number;
}
/**
 * Day 13: how healthy the repository is, from 0 to 100 (docs/health-score.md).
 */
export interface Health {
  score: number | null;
  grade: Grade | null;
  partial: boolean;
  areas: HealthArea[];
}
/**
 * One part of the health score.
 */
export interface HealthArea {
  id: "architecture" | "code" | "dependencies" | "duplication" | "hygiene";
  weight: number;
  score: number | null;
  detail: string;
}
/**
 * One problem or observation, always pointing at evidence.
 */
export interface Finding {
  rule_id: string;
  severity: Severity;
  message: string;
  location?: Location | null;
  related?: Location[];
}
