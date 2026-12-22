"use client";

// The graph tab: the colour switch, the search, the graph and its legend (D-118 - D-121).
import { useId, useMemo } from "react";
import { CHURN, Graph, OTHER, SERIES, type ColourBy, type Highlight } from "@/components/Graph";
import { useLanguage } from "@/lib/i18n";
import { churn, topFolders, type Model } from "@/lib/graph";
import type { Report } from "@/lib/report.gen";

export function GraphView({
  report,
  model,
  open,
  colourBy,
  onColourBy,
  highlight,
  onFile,
  onGroup,
}: {
  report: Report;
  model: Model;
  open: Set<string>;
  colourBy: ColourBy;
  onColourBy: (colourBy: ColourBy) => void;
  highlight: Highlight;
  onFile: (path: string | null) => void;
  onGroup: (group: string) => void;
}) {
  const { t, n } = useLanguage();
  const list = useId();
  const layers = report.configuration?.layers ?? [];
  const busy = useMemo(() => churn(report), [report]);
  const tops = useMemo(() => topFolders(model), [model]);
  const paths = useMemo(() => [...model.groups.keys()].sort(), [model]);
  const choices: [ColourBy, string, string | null][] = [
    ["folder", t("byFolder"), null],
    ["churn", t("byChurn"), busy.commits.size ? null : t("noHistory")],
    ["layer", t("byLayer"), layers.length ? null : t("noLayers")],
  ];

  return (
    <div className="graph-view">
      <div className="graph-bar">
        <div className="segmented" role="group" aria-label={t("colourBy")}>
          <span className="label">{t("colourBy")}</span>
          {choices.map(([value, label, disabled]) => (
            <button
              key={value}
              type="button"
              aria-pressed={colourBy === value}
              disabled={disabled !== null}
              title={disabled ?? undefined}
              onClick={() => onColourBy(value)}
            >
              {label}
            </button>
          ))}
        </div>
        <input
          className="search"
          type="search"
          list={list}
          placeholder={t("search")}
          aria-label={t("search")}
          spellCheck={false}
          onChange={(event) => {
            if (model.groups.has(event.target.value)) onFile(event.target.value);
          }}
          onKeyDown={(event) => {
            if (event.key === "Escape") onFile(null);
          }}
        />
        <datalist id={list}>
          {paths.map((path) => (
            <option key={path} value={path} />
          ))}
        </datalist>
      </div>

      <Graph
        report={report}
        model={model}
        open={open}
        colourBy={colourBy}
        highlight={highlight}
        onFile={onFile}
        onGroup={onGroup}
      />

      <ul className="legend" aria-label={t("colourBy")}>
        {colourBy === "folder" &&
          tops.slice(0, SERIES.length).map((top, i) => (
            <li key={top}>
              <i style={{ background: SERIES[i] }} />
              {top === "." ? t("root") : `${top}/`}
            </li>
          ))}
        {colourBy === "folder" && tops.length > SERIES.length && (
          <li>
            <i style={{ background: OTHER }} />
            {t("other")} ({n(tops.length - SERIES.length)})
          </li>
        )}
        {colourBy === "churn" && (
          <li className="ramp">
            <span>{t("noCommits")}</span>
            {CHURN.map((colour) => (
              <i key={colour} style={{ background: colour }} />
            ))}
            <span>{t("more")}</span>
          </li>
        )}
        {colourBy === "layer" &&
          layers.map((layer, i) => (
            <li key={layer.name}>
              <i style={{ background: SERIES[i % SERIES.length] }} />
              {layer.name}
            </li>
          ))}
        {colourBy === "layer" && (
          <li>
            <i style={{ background: OTHER }} />
            {t("noLayer")}
          </li>
        )}
      </ul>
    </div>
  );
}
