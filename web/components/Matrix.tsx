"use client";

// The matrix tab (D-124): the folders of the graph in rows and columns, the imports from the row to
// the column in each cell, and the cycles between folders in red. A click lists the imports.
import { useMemo, useState } from "react";
import { shortName } from "@/components/Graph";
import { useLanguage } from "@/lib/i18n";
import type { Model } from "@/lib/graph";
import { covers, cyclesOf, matrix, pairs, strength } from "@/lib/matrix";
import type { Report } from "@/lib/report.gen";

/** Imports listed under the matrix; the rest are counted. */
const SHOWN = 60;

export function Matrix({
  report,
  model,
  folder,
  onFile,
  onFolder,
}: {
  report: Report;
  model: Model;
  /** The folder selected in the explorer: its rows and columns light up. */
  folder: string | null;
  onFile: (path: string) => void;
  onFolder: (path: string) => void;
}) {
  const { t, n } = useLanguage();
  const m = useMemo(() => {
    const { cycles, typeOnly } = cyclesOf(report);
    return matrix(model, cycles, typeOnly);
  }, [report, model]);
  const [cell, setCell] = useState<{ row: number; column: number } | null>(null);
  const name = (group: string) => (group === "." ? t("root") : shortName(group));
  const lit = (group: string) => folder !== null && folder !== "." && covers(folder, group);

  if (m.groups.length < 2) return <p className="note">{t("noMatrix")}</p>;

  const from = cell ? m.groups[cell.row] : undefined;
  const to = cell ? m.groups[cell.column] : undefined;
  const list = from !== undefined && to !== undefined ? pairs(model, from, to) : [];

  return (
    <div className="graph-view">
      <p className="help">{t("matrixHelp")}</p>
      <div className="matrix-box">
        <table className="matrix">
          <thead>
            <tr>
              <th scope="col" className="corner">
                <span className="meta">{t("fromTo")}</span>
              </th>
              {m.groups.map((group, column) => (
                <th key={group} scope="col" title={group} className={lit(group) ? "lit" : undefined}>
                  {column + 1}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {m.groups.map((group, row) => (
              <tr key={group}>
                <th scope="row" className={lit(group) ? "lit" : undefined}>
                  <button type="button" className="link" title={group} onClick={() => onFolder(group)}>
                    <span className="index">{row + 1}</span>
                    {name(group)}
                  </button>
                </th>
                {m.groups.map((other, column) => {
                  const count = m.counts[row]?.[column] ?? 0;
                  const inside = row === column;
                  const tangled = m.tangled[row]?.[column] ?? false;
                  const level = inside ? 0 : strength(count, m.steps);
                  const pressed = cell?.row === row && cell.column === column;
                  const text = t(inside ? "cellInside" : "cell", { from: group, to: other, n: n(count) });
                  return (
                    <td key={other} className={[`s${level}`, inside ? "inside" : "", tangled ? "tangled" : ""].join(" ").trim()}>
                      {count > 0 ? (
                        <button
                          type="button"
                          aria-pressed={pressed}
                          aria-label={tangled ? `${text} · ${t("tangled")}` : text}
                          title={tangled ? `${text} · ${t("tangled")}` : text}
                          onClick={() => setCell(pressed ? null : { row, column })}
                        >
                          {count > 999 ? "999+" : count}
                        </button>
                      ) : null}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <ul className="legend" aria-label={t("legend")}>
        <li className="ramp matrix-ramp">
          <span>{t("fewImports")}</span>
          {[1, 2, 3, 4].map((level) => (
            <i key={level} className={`s${level}`} />
          ))}
          <span>{t("manyImports")}</span>
        </li>
        <li>
          <i className="tangled-key" />
          {t("tangled")}
        </li>
        <li>
          <i className="inside-key" />
          {t("insideFolder")}
        </li>
      </ul>

      <section className="pairs" aria-live="polite">
        {from === undefined || to === undefined ? (
          <p className="note">{t("pickCell")}</p>
        ) : (
          <>
            <h3>
              <code>{from === "." ? t("root") : `${from}/`}</code> → <code>{to === "." ? t("root") : `${to}/`}</code>
              <span className="meta"> · {t("linksN", { n: n(list.length) })}</span>
            </h3>
            <ul className="places">
              {list.slice(0, SHOWN).map(({ source, target }) => (
                <li key={`${source}\n${target}`} className="pair">
                  <button type="button" className="link" onClick={() => onFile(source)}>
                    {source}
                  </button>
                  <span className="meta">→</span>
                  <button type="button" className="link" onClick={() => onFile(target)}>
                    {target}
                  </button>
                </li>
              ))}
              {list.length > SHOWN && <li className="note">{t("andMore", { n: n(list.length - SHOWN) })}</li>}
            </ul>
          </>
        )}
      </section>
    </div>
  );
}
