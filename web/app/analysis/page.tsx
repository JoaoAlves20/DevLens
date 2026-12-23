"use client";

// The dashboard of one analysis: sidebar, canvas and inspector (D-028, D-113, D-114, D-118), with
// the graph, the treemap, the matrix, the findings and the overview in tabs (D-122 - D-125).
import { useEffect, useMemo, useRef, useState } from "react";
import { FileDetails } from "@/components/FileDetails";
import { Findings } from "@/components/Findings";
import type { ColourBy } from "@/components/Graph";
import { GraphView } from "@/components/GraphView";
import { Matrix } from "@/components/Matrix";
import { Treemap } from "@/components/Treemap";
import { Badge, LanguageBar, Meter, Panel, Ring, Scanning, TopBar, Tree } from "@/components/ui";
import { api, ApiError, DEMO, href, LostError, reportFile, type Portuguese, type Rules } from "@/lib/api";
import { model as graphModel } from "@/lib/graph";
import { covers } from "@/lib/matrix";
import { useLanguage, type Word } from "@/lib/i18n";
import type { Finding, Report } from "@/lib/report.gen";
import {
  bySeverity,
  bytes,
  displayName,
  fileUrl,
  folderTree,
  languageShares,
  place,
  tiles,
  webUrl,
  type Folder,
} from "@/lib/summary";
import { leaves, rootFor, type Paint } from "@/lib/treemap";

/** Findings listed in the overview; all of them are in the reports. */
const TOP = 12;

/** Problems shown in the language of the moment, not of when they happened. */
const MISSING = "missing";
const LOST = "lost";

const VIEWS = ["graph", "treemap", "matrix", "findings", "overview"] as const;
type View = (typeof VIEWS)[number];

type Selection =
  | { kind: "project" }
  | { kind: "finding"; index: number }
  | { kind: "folder"; path: string }
  | { kind: "file"; path: string };

export default function Analysis() {
  const { language } = useLanguage();
  const [id, setId] = useState<number | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  const [rules, setRules] = useState<Rules | null>(null);
  const [portuguese, setPortuguese] = useState<Portuguese | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [selection, setSelection] = useState<Selection>({ kind: "project" });

  useEffect(() => {
    const found = Number(new URLSearchParams(location.search).get("id"));
    if (!Number.isSafeInteger(found) || found < 1) {
      setProblem(MISSING);
      return;
    }
    setId(found);
    Promise.all([api.report(found), api.rules()]).then(
      ([loaded, known]) => {
        setReport(loaded);
        setRules(known);
        document.title = `${displayName(loaded.source)} · DevLens`;
      },
      (error: unknown) => {
        if (error instanceof LostError) setProblem(LOST);
        else if (error instanceof ApiError && error.message === "There is no such analysis.") setProblem(MISSING);
        else setProblem(error instanceof Error ? error.message : String(error));
      },
    );
  }, []);

  useEffect(() => {
    if (language === "pt" && id && report && !portuguese) {
      api.portuguese(id).then(setPortuguese, () => undefined);
    }
  }, [language, id, report, portuguese]);

  if (problem) return <Problem problem={problem} />;
  if (!report || !rules || id === null) return <Loading />;
  return (
    <Dashboard
      id={id}
      report={report}
      rules={rules[language]}
      english={rules.en}
      portuguese={language === "pt" ? portuguese : null}
      selection={selection}
      onSelect={setSelection}
    />
  );
}

/** The name of a downloaded report, as devlens serve gives it. */
function fileName(name: string) {
  return `devlens-${name.replace(/[^\w.-]+/g, "-").replace(/^[-.]+|[-.]+$/g, "") || "report"}`;
}

function Loading() {
  const { t } = useLanguage();
  return (
    <div className="page">
      <TopBar />
      <Scanning label={t("loading")} />
    </div>
  );
}

function Problem({ problem }: { problem: string }) {
  const { t } = useLanguage();
  return (
    <div className="page">
      <TopBar>
        <a className="back" href={href("/")}>
          ← {t("back")}
        </a>
      </TopBar>
      <p className="error page-error" role="alert">
        {problem === MISSING ? t("missing") : problem === LOST ? t("lost") : problem}
      </p>
    </div>
  );
}

function Dashboard({
  id,
  report,
  rules,
  english,
  portuguese,
  selection,
  onSelect,
}: {
  id: number;
  report: Report;
  rules: Rules["en"];
  english: Rules["en"];
  portuguese: Portuguese | null;
  selection: Selection;
  onSelect: (selection: Selection) => void;
}) {
  const { t, n, date } = useLanguage();
  const name = displayName(report.source);
  const url = webUrl(report.source);
  const all = useMemo(() => report.findings ?? [], [report]);
  const findings = useMemo(() => bySeverity(all), [all]);
  const tree = useMemo(() => folderTree(report.structure?.directories ?? []), [report]);
  const shares = useMemo(() => languageShares(report), [report]);
  const message = (index: number) => portuguese?.findings[index] ?? all[index]?.message ?? "";
  const inspector = useRef<HTMLElement>(null);
  // On narrow screens the inspector is below everything else.
  useEffect(() => {
    if (selection.kind !== "project" && matchMedia("(max-width: 1100px)").matches) {
      inspector.current?.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }, [selection]);
  const rule = (ruleId: string) => rules[ruleId] ?? english[ruleId] ?? { title: ruleId, help: "" };
  const graph = useMemo(() => graphModel(report), [report]);
  const hasGraph = graph.groups.size > 0;
  const files = useMemo(() => leaves(report), [report]);
  const hasMatrix = new Set(graph.groups.values()).size > 1;
  const available = (view: View) =>
    view === "graph" ? hasGraph : view === "treemap" ? files.length > 0 : view === "matrix" ? hasMatrix : true;
  const [tab, setTabState] = useState<View>(hasGraph ? "graph" : "overview");
  // The tab is kept in the address, with the filters of the findings, so a link opens the same view.
  useEffect(() => {
    const asked = new URLSearchParams(location.search).get("view") as View | null;
    if (asked && VIEWS.includes(asked) && available(asked)) setTabState(asked);
    // Only when the page opens.
  }, []);
  const setTab = (view: View) => {
    setTabState(view);
    const params = new URLSearchParams(location.search);
    params.set("view", view);
    history.replaceState(null, "", `${location.pathname}?${params}`);
  };
  const [paint, setPaint] = useState<Paint>(() => (files.some((f) => f.complexity > 0) ? "complexity" : "language"));
  const [mapRoot, setMapRoot] = useState(".");
  // The treemap follows the explorer, and shows the folder of a file chosen elsewhere.
  useEffect(() => {
    if (selection.kind === "folder") setMapRoot(rootFor(files, selection.path));
    if (selection.kind === "file") {
      setMapRoot((root) =>
        root === "." || selection.path.startsWith(`${root}/`) ? root : rootFor(files, selection.path),
      );
    }
  }, [selection, files]);
  const [colourBy, setColourBy] = useState<ColourBy>("folder");
  const [open, setOpen] = useState<Set<string>>(new Set());
  const groupNames = useMemo(() => new Set(graph.groups.values()), [graph]);
  const toggle = (group: string) => {
    const next = new Set(open);
    if (next.has(group)) next.delete(group);
    else next.add(group);
    setOpen(next);
  };
  // The closed folders of the graph a folder of the explorer stands for: itself, the ones inside
  // it, or the one it is inside.
  const groupsOf = (folder: string): string[] => [...groupNames].filter((g) => covers(folder, g));
  const toggleAll = (groups: string[]) => {
    const next = new Set(open);
    const close = groups.every((g) => next.has(g));
    for (const g of groups) {
      if (close) next.delete(g);
      else next.add(g);
    }
    setOpen(next);
  };
  const byFile = useMemo(() => {
    const found = new Map<string, typeof findings>();
    for (const item of findings) {
      const path = item.finding.location?.path;
      if (path) found.set(path, [...(found.get(path) ?? []), item]);
    }
    return found;
  }, [findings]);

  return (
    <div className="page dashboard">
      <TopBar>
        <a className="back" href={href("/")}>← {t("back")}</a>
        <h1>{url ? <a href={url}>{name}</a> : name}</h1>
        <span className="meta">
          {report.source.commit?.slice(0, 7)}
          {report.source.commit ? " · " : ""}
          {date(report.generated_at)}
        </span>
        <nav className="exports" aria-label={t("report")}>
          <a href={reportFile(id, "html")} target="_blank" rel="noopener">
            HTML
          </a>
          {(["json", "md", "sarif"] as const).map((format) => (
            <a key={format} href={reportFile(id, format)} download={DEMO ? `${fileName(name)}.${format}` : undefined}>
              {format.toUpperCase()}
            </a>
          ))}
        </nav>
      </TopBar>

      <div className="hud">
        <aside className="sidebar">
          <Score report={report} />
          <Panel title={t("numbers")} collapsible>
            <div className="tiles">
              {tiles(report).map((tile) => (
                <div className="tile" key={tile.word}>
                  <b>{tile.percent ? n(tile.value, { style: "percent", maximumFractionDigits: 1 }) : n(tile.value)}</b>
                  <span>{t(tile.word)}</span>
                </div>
              ))}
            </div>
          </Panel>
          {shares.length > 0 && (
            <Panel title={t("languages")} collapsible>
              <LanguageBar shares={shares} />
            </Panel>
          )}
          {tree && (
            <Panel title={t("explorer")} collapsible className="explorer">
              <Tree
                root={tree}
                selected={selection.kind === "folder" ? selection.path : null}
                onSelect={(folder) => onSelect({ kind: "folder", path: folder.path })}
              />
            </Panel>
          )}
        </aside>

        <main className="canvas">
          <div className="tabs" role="tablist">
            {VIEWS.filter(available).map((view) => (
              <button key={view} type="button" role="tab" aria-selected={tab === view} onClick={() => setTab(view)}>
                {t(view)}
                {view === "findings" && <span className="pill">{n(findings.length)}</span>}
              </button>
            ))}
          </div>
          {tab === "treemap" && files.length > 0 ? (
            <Treemap
              report={report}
              files={files}
              root={mapRoot}
              paint={paint}
              onPaint={setPaint}
              selected={selection.kind === "file" ? selection.path : null}
              onFile={(path) => onSelect(path ? { kind: "file", path } : { kind: "project" })}
              onFolder={(path) => {
                setMapRoot(path);
                onSelect(path === "." ? { kind: "project" } : { kind: "folder", path });
              }}
            />
          ) : tab === "matrix" && hasMatrix ? (
            <Matrix
              report={report}
              model={graph}
              folder={selection.kind === "folder" ? selection.path : null}
              onFile={(path) => onSelect({ kind: "file", path })}
              onFolder={(path) => onSelect({ kind: "folder", path })}
            />
          ) : tab === "findings" ? (
            <Findings
              findings={findings}
              title={(ruleId) => rule(ruleId).title}
              english={(ruleId) => english[ruleId]?.title ?? ruleId}
              message={message}
              selected={selection.kind === "finding" ? selection.index : null}
              onFinding={(index) => onSelect({ kind: "finding", index })}
            />
          ) : tab === "graph" && hasGraph ? (
            <GraphView
              report={report}
              model={graph}
              open={open}
              colourBy={colourBy}
              onColourBy={setColourBy}
              highlight={
                selection.kind === "file"
                  ? { file: selection.path }
                  : selection.kind === "folder"
                    ? { folder: selection.path }
                    : {}
              }
              onFile={(path) => onSelect(path ? { kind: "file", path } : { kind: "project" })}
              onGroup={(group) => {
                toggle(group);
                onSelect({ kind: "folder", path: group });
              }}
            />
          ) : (
          <>
          {!hasGraph && <p className="note">{t("noGraph")}</p>}
          <Areas report={report} portuguese={portuguese} />
          <Panel
            title={t("mostSevere")}
            aside={
              findings.length > TOP ? (
                <button type="button" className="link" onClick={() => setTab("findings")}>
                  {t("ofTotal", { shown: TOP, total: n(findings.length) })} · {t("seeAll")}
                </button>
              ) : null
            }
          >
            {findings.length === 0 ? (
              <p className="note">{t("noFindings")}</p>
            ) : (
              <ul className="findings">
                {findings.slice(0, TOP).map(({ finding, index }) => (
                  <li key={index}>
                    <button
                      type="button"
                      aria-pressed={selection.kind === "finding" && selection.index === index}
                      onClick={() => onSelect({ kind: "finding", index })}
                    >
                      <Badge severity={finding.severity} />
                      <span className="text">
                        <strong>{rule(finding.rule_id).title}</strong>
                        <span>{message(index)}</span>
                      </span>
                      {finding.location && <code>{place(finding.location)}</code>}
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
          </>
          )}
        </main>

        <aside className="inspector" aria-live="polite" ref={inspector}>
          {selection.kind === "finding" && all[selection.index] ? (
            <FindingDetails
              report={report}
              finding={all[selection.index] as Finding}
              message={message(selection.index)}
              rule={rule(all[selection.index]?.rule_id ?? "")}
              onClose={() => onSelect({ kind: "project" })}
            />
          ) : selection.kind === "file" && report.files.some((f) => f.path === selection.path) ? (
            <FileDetails
              report={report}
              model={graph}
              path={selection.path}
              findings={byFile.get(selection.path) ?? []}
              title={(ruleId) => rule(ruleId).title}
              onFile={(path) => onSelect({ kind: "file", path })}
              onFinding={(index) => onSelect({ kind: "finding", index })}
              onClose={() => onSelect({ kind: "project" })}
            />
          ) : selection.kind === "folder" && tree ? (
            <FolderDetails
              report={report}
              folder={find(tree, selection.path)}
              graph={(() => {
                const groups = graph.large ? groupsOf(selection.path) : [];
                return groups.length
                  ? { open: groups.every((g) => open.has(g)), toggle: () => toggleAll(groups) }
                  : null;
              })()}
              onClose={() => onSelect({ kind: "project" })}
            />
          ) : (
            <ProjectDetails report={report} />
          )}
        </aside>
      </div>
    </div>
  );
}

function find(root: Folder, path: string): Folder {
  if (root.path === path) return root;
  for (const child of root.children) {
    if (path === child.path || path.startsWith(`${child.path}/`)) return find(child, path);
  }
  return root;
}

function Score({ report }: { report: Report }) {
  const { t } = useLanguage();
  const health = report.health;
  if (!health) return null;
  const missing = health.areas.filter((a) => a.score === null).map((a) => t(a.id as Word));
  return (
    <Panel title={t("healthScore")} className="score">
      <Ring score={health.score ?? null} label={`${t("healthScore")}: ${health.score ?? "-"}/100`} />
      {health.grade && <div className="grade">{t("grade", { grade: health.grade })}</div>}
      {health.partial && (
        <p className="note">
          {t("notMeasured")} {missing.join(", ")}.
        </p>
      )}
    </Panel>
  );
}

function Areas({ report, portuguese }: { report: Report; portuguese: Portuguese | null }) {
  const { t } = useLanguage();
  if (!report.health) return null;
  return (
    <Panel title={t("areas")}>
      <div className="areas">
        {report.health.areas.map((area) => (
          <div className="area" key={area.id}>
            <span className="name">
              {t(area.id as Word)}
              <span className="weight">{t("weight", { n: area.weight })}</span>
            </span>
            <Meter value={area.score ?? null} />
            <span className="value">{area.score ?? "-"}</span>
            <span className="detail">{portuguese?.areas[area.id] ?? area.detail}</span>
          </div>
        ))}
      </div>
    </Panel>
  );
}

function Close({ onClose }: { onClose: () => void }) {
  const { t } = useLanguage();
  return (
    <button type="button" className="icon" title={t("close")} aria-label={t("close")} onClick={onClose}>
      ×
    </button>
  );
}

function Place({ report, location }: { report: Report; location: NonNullable<Finding["location"]> }) {
  const url = fileUrl(report.source, location);
  const text = <code>{place(location)}</code>;
  return url ? (
    <a href={url} target="_blank" rel="noopener noreferrer">
      {text}
    </a>
  ) : (
    text
  );
}

function FindingDetails({
  report,
  finding,
  message,
  rule,
  onClose,
}: {
  report: Report;
  finding: Finding;
  message: string;
  rule: { title: string; help: string };
  onClose: () => void;
}) {
  const { t } = useLanguage();
  const related = finding.related ?? [];
  return (
    <Panel title={t("finding")} aside={<Close onClose={onClose} />}>
      <div className="detail-head">
        <Badge severity={finding.severity} />
        <code className="rule">{finding.rule_id}</code>
      </div>
      <h3>{rule.title}</h3>
      <p>{message}</p>
      {rule.help && <p className="help">{rule.help}</p>}
      {finding.location && (
        <dl>
          <dt>{t("where")}</dt>
          <dd>
            <Place report={report} location={finding.location} />
          </dd>
        </dl>
      )}
      {related.length > 0 && (
        <>
          <h4>
            {t("otherPlaces")} ({related.length})
          </h4>
          <ul className="places">
            {related.slice(0, 50).map((location, i) => (
              <li key={i}>
                <Place report={report} location={location} />
              </li>
            ))}
          </ul>
        </>
      )}
    </Panel>
  );
}

function FolderDetails({
  report,
  folder,
  graph,
  onClose,
}: {
  report: Report;
  folder: Folder;
  graph: { open: boolean; toggle: () => void } | null;
  onClose: () => void;
}) {
  const { t, n } = useLanguage();
  const metrics = report.architecture?.folders.find((f) => f.path === folder.path);
  return (
    <Panel title={t("folder")} aside={<Close onClose={onClose} />}>
      <h3 className="path">{folder.path === "." ? t("root") : folder.path}</h3>
      <dl>
        <dt>{t("files")}</dt>
        <dd>{n(folder.files)}</dd>
        <dt>{t("codeLines")}</dt>
        <dd>{n(folder.code_lines)}</dd>
        <dt>{t("size")}</dt>
        <dd>{bytes(folder.bytes, n)}</dd>
        {metrics && folder.path !== "." && (
          <>
            <dt>{t("fanIn")}</dt>
            <dd>{n(metrics.fan_in)}</dd>
            <dt>{t("fanOut")}</dt>
            <dd>{n(metrics.fan_out)}</dd>
          </>
        )}
      </dl>
      {graph && (
        <button type="button" className="quiet wide" onClick={graph.toggle}>
          {t(graph.open ? "closeFolder" : "openFolder")}
        </button>
      )}
    </Panel>
  );
}

function ProjectDetails({ report }: { report: Report }) {
  const { t, n, date } = useLanguage();
  const { source, history } = report;
  const technologies = report.stack?.technologies ?? [];
  return (
    <>
      <Panel title={t("analysis")}>
        <dl>
          {source.branch && (
            <>
              <dt>{t("branch")}</dt>
              <dd>{source.branch}</dd>
            </>
          )}
          {source.commit && (
            <>
              <dt>{t("commit")}</dt>
              <dd>
                <code>{source.commit.slice(0, 12)}</code>
              </dd>
            </>
          )}
          <dt>{t("analyzedAt")}</dt>
          <dd>{date(report.generated_at)}</dd>
          <dt>{t("version")}</dt>
          <dd>{report.tool.version}</dd>
          <dt>{t("size")}</dt>
          <dd>{bytes(report.totals.bytes, n)}</dd>
          {report.totals.skipped > 0 && (
            <>
              <dt>{t("skipped")}</dt>
              <dd>{n(report.totals.skipped)}</dd>
            </>
          )}
          {history && history.status !== "failed" && (
            <>
              <dt>{t("authors")}</dt>
              <dd>{n(history.authors)}</dd>
            </>
          )}
        </dl>
      </Panel>
      {technologies.length > 0 && (
        <Panel title={t("technologies")}>
          <ul className="chips">
            {technologies.map((technology) => (
              <li key={technology.name} title={technology.evidence.join("\n")}>
                {technology.name}
              </li>
            ))}
          </ul>
        </Panel>
      )}
    </>
  );
}
