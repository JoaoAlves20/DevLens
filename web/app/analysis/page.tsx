"use client";

// The dashboard of one analysis: sidebar, canvas and inspector (D-028, D-113, D-114).
import { useEffect, useMemo, useRef, useState } from "react";
import { Badge, LanguageBar, Meter, Panel, Ring, Scanning, TopBar, Tree } from "@/components/ui";
import { api, ApiError, LostError, reportFile, type Portuguese, type Rules } from "@/lib/api";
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

/** Findings listed in the overview; all of them are in the reports. */
const TOP = 12;

/** Problems shown in the language of the moment, not of when they happened. */
const MISSING = "missing";
const LOST = "lost";

type Selection = { kind: "project" } | { kind: "finding"; index: number } | { kind: "folder"; path: string };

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
        <a className="back" href="/">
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

  return (
    <div className="page dashboard">
      <TopBar>
        <a className="back" href="/">← {t("back")}</a>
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
            <a key={format} href={reportFile(id, format)}>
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
            <button type="button" role="tab" aria-selected="true">
              {t("overview")}
            </button>
          </div>
          <Areas report={report} portuguese={portuguese} />
          <Panel
            title={t("mostSevere")}
            aside={
              findings.length > TOP ? (
                <span className="meta">{t("ofTotal", { shown: TOP, total: n(findings.length) })}</span>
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
          ) : selection.kind === "folder" && tree ? (
            <FolderDetails report={report} folder={find(tree, selection.path)} onClose={() => onSelect({ kind: "project" })} />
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

function FolderDetails({ report, folder, onClose }: { report: Report; folder: Folder; onClose: () => void }) {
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
