"use client";

// The inspector of one file (D-028): details, blast radius, connections, ownership, functions.
import { useMemo } from "react";
import { Badge, Meter, Panel } from "@/components/ui";
import { useLanguage } from "@/lib/i18n";
import { blastRadius, type Model } from "@/lib/graph";
import type { Report } from "@/lib/report.gen";
import { bySeverity, bytes, fileUrl, type Indexed } from "@/lib/summary";

/** Files listed in each part; the rest are counted. */
const SHOWN = 12;

export function FileDetails({
  report,
  model,
  path,
  findings,
  title,
  onFile,
  onFinding,
  onClose,
}: {
  report: Report;
  model: Model;
  path: string;
  findings: Indexed[];
  title: (ruleId: string) => string;
  onFile: (path: string) => void;
  onFinding: (index: number) => void;
  onClose: () => void;
}) {
  const { t, n, date } = useLanguage();
  const entry = report.files.find((f) => f.path === path);
  const history = report.history?.files.find((f) => f.path === path);
  const radius = useMemo(() => blastRadius(model, path), [model, path]);
  const affected = [...radius].filter(([file]) => file !== path).sort((a, b) => a[1] - b[1] || (a[0] < b[0] ? -1 : 1));
  const total = Math.max(model.groups.size - 1, 1);
  const share = affected.length / total;
  const imports = model.imports.get(path) ?? [];
  const importers = model.importers.get(path) ?? [];
  const functions = [...(entry?.functions ?? [])].sort((a, b) => b.complexity - a.complexity);
  // Defaults of src/devlens/report.py: ComplexFunctionThresholds.
  const given = report.configuration?.thresholds?.complex_function;
  const limits = { medium: given?.medium ?? 20, high: given?.high ?? 40 };
  const here = bySeverity(findings.map((f) => f.finding)).map((sorted) => findings[sorted.index] as Indexed);
  const url = fileUrl(report.source, { path });
  // Files of the treemap without imports of their own (HTML, CSS) are not in the graph.
  const inGraph = model.groups.has(path);

  const files = (list: string[]) => (
    <ul className="places">
      {list.slice(0, SHOWN).map((file) => (
        <li key={file}>
          <button type="button" className="link" onClick={() => onFile(file)}>
            {file}
          </button>
        </li>
      ))}
      {list.length > SHOWN && <li className="note">{t("andMore", { n: n(list.length - SHOWN) })}</li>}
    </ul>
  );

  return (
    <>
      <Panel
        title={t("file")}
        aside={
          <button type="button" className="icon" title={t("close")} aria-label={t("close")} onClick={onClose}>
            ×
          </button>
        }
      >
        <h3 className="path">{url ? <a href={url} target="_blank" rel="noopener noreferrer">{path}</a> : path}</h3>
        <dl>
          {entry?.language && (
            <>
              <dt>{t("language")}</dt>
              <dd>{entry.language}</dd>
            </>
          )}
          {entry?.lines && (
            <>
              <dt>{t("codeLines")}</dt>
              <dd>{n(entry.lines.code)}</dd>
            </>
          )}
          {entry && (
            <>
              <dt>{t("size")}</dt>
              <dd>{bytes(entry.size_bytes, n)}</dd>
            </>
          )}
          {entry?.origin && entry.origin !== "authored" && (
            <>
              <dt>{t("origin")}</dt>
              <dd>{t(entry.origin)}</dd>
            </>
          )}
        </dl>
      </Panel>

      {inGraph && (
        <Panel title={t("blastRadius")} collapsible>
          <p className="help">{t("blastHelp")}</p>
          {affected.length === 0 ? (
            <p className="note">{t("noneAffected")}</p>
          ) : (
            <>
              <div className="impact">
                <b>{n(affected.length)}</b>
                <Meter value={Math.max(share * 100, 1.5)} tone={share >= 0.25 ? "poor" : share >= 0.1 ? "fair" : "good"} />
                <span className="meta">{t("ofFiles", { share: n(share, { style: "percent", maximumFractionDigits: 1 }) })}</span>
              </div>
              {files(affected.map(([file]) => file))}
            </>
          )}
        </Panel>
      )}

      {inGraph && (
        <Panel title={t("connections")} collapsible>
          <h4>{t("importedByList", { n: n(importers.length) })}</h4>
          {files([...importers].sort())}
          <h4>{t("importsList", { n: n(imports.length) })}</h4>
          {files([...imports].sort())}
        </Panel>
      )}

      {report.history && report.history.status !== "failed" && (
        <Panel title={t("ownership")} collapsible>
          {history ? (
            <>
              <dl>
                <dt>{t("commits")}</dt>
                <dd>{n(history.commits)}</dd>
                <dt>{t("authors")}</dt>
                <dd>{n(history.authors)}</dd>
                <dt>{t("lastChange")}</dt>
                <dd>{date(history.last_change)}</dd>
              </dl>
              <ul className="owners">
                {history.top_authors.map((author) => (
                  <li key={author.name}>
                    <span className="name">{author.name}</span>
                    <Meter value={author.share * 100} tone="good" />
                    <span className="meta">{n(author.share, { style: "percent", maximumFractionDigits: 0 })}</span>
                  </li>
                ))}
              </ul>
            </>
          ) : (
            <p className="note">{t("ownershipNone")}</p>
          )}
        </Panel>
      )}

      {functions.length > 0 && (
        <Panel title={`${t("functions")} (${n(functions.length)})`} collapsible>
          <ul className="functions">
            {functions.slice(0, SHOWN * 2).map((f) => (
              <li key={`${f.name}:${f.line}`}>
                <span className="name" title={t("linesRange", { from: f.line, to: f.end_line })}>
                  {f.name}
                  <span className="meta"> :{f.line}</span>
                </span>
                <span
                  className={`pill ${f.complexity >= limits.high ? "poor" : f.complexity >= limits.medium ? "fair" : ""}`}
                  title={t("complexity", { n: f.complexity })}
                >
                  {f.complexity}
                </span>
              </li>
            ))}
            {functions.length > SHOWN * 2 && <li className="note">{t("andMore", { n: n(functions.length - SHOWN * 2) })}</li>}
          </ul>
        </Panel>
      )}

      {here.length > 0 && (
        <Panel title={`${t("findingsHere")} (${n(here.length)})`} collapsible>
          <ul className="file-findings">
            {here.map(({ finding, index }) => (
              <li key={index}>
                <button type="button" className="link" onClick={() => onFinding(index)}>
                  <Badge severity={finding.severity} />
                  <span>{title(finding.rule_id)}</span>
                </button>
              </li>
            ))}
          </ul>
        </Panel>
      )}
    </>
  );
}
