"use client";

// The treemap tab (D-122, D-123): files sized by lines of code, nested by folder, coloured by a
// metric. A click on a folder zooms into it, a click on a file opens it in the inspector.
import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent, type MouseEvent } from "react";
import { CHURN, OTHER, SERIES } from "@/components/Graph";
import { useLanguage } from "@/lib/i18n";
import { churn, step } from "@/lib/graph";
import type { Report } from "@/lib/report.gen";
import { languageShares, SEVERITIES, type Severity } from "@/lib/summary";
import { complexitySteps, crumbs, HEADER, layout, nest, type Box, type Leaf, type Paint } from "@/lib/treemap";

/** The colours of the badges: high and critical are both red, as in the findings. */
export const SEVERITY: Record<Severity, string> = {
  critical: "#ff4d61",
  high: "#ff4d61",
  medium: "#f5c542",
  low: "#34d5c8",
  info: "#8a99ad",
};
const NONE = CHURN[0] ?? OTHER;
/** Width of a character of the 11 px monospace font. */
const CHAR = 6.7;

/** Dark text on light colours, light text on dark ones (WCAG relative luminance). */
export function ink(hex: string): string {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  const luminance = 0.2126 * (r ?? 0) + 0.7152 * (g ?? 0) + 0.0722 * (b ?? 0);
  // Where the contrast with black and with the light text of the page are equal.
  return luminance > 0.18 ? "#06080c" : "#d8e1ec";
}

export function Treemap({
  report,
  files,
  root,
  paint,
  onPaint,
  selected,
  onFile,
  onFolder,
}: {
  report: Report;
  files: Leaf[];
  root: string;
  paint: Paint;
  onPaint: (paint: Paint) => void;
  selected: string | null;
  onFile: (path: string | null) => void;
  onFolder: (path: string) => void;
}) {
  const { t, n } = useLanguage();
  const list = useId();
  const box = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState<{ width: number; height: number } | null>(null);
  const [hover, setHover] = useState<{ box: Box; x: number; y: number } | null>(null);

  useEffect(() => {
    const element = box.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => {
      if (!entry) return;
      setSize({ width: Math.floor(entry.contentRect.width), height: Math.floor(entry.contentRect.height) });
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const tree = useMemo(() => nest(files, root), [files, root]);
  const boxes = useMemo(() => (size ? layout(tree, size.width, size.height) : []), [tree, size]);
  const byPath = useMemo(() => new Map(boxes.map((b) => [b.path, b])), [boxes]);
  const paths = useMemo(() => files.map((f) => f.path).sort(), [files]);
  const busy = useMemo(() => churn(report), [report]);
  const steps = useMemo(() => complexitySteps(report), [report]);
  const shares = useMemo(() => languageShares(report), [report]);
  const languages = useMemo(() => shares.filter((s) => !s.other).map((s) => s.name), [shares]);
  const measured = files.some((f) => f.complexity > 0);
  const located = files.some((f) => f.findings > 0);

  const colour = (leaf: Leaf): string => {
    if (paint === "complexity") return CHURN[step(leaf.complexity, steps)] ?? NONE;
    if (paint === "churn") return CHURN[step(leaf.commits, busy.steps)] ?? NONE;
    if (paint === "findings") return leaf.worst ? SEVERITY[leaf.worst] : NONE;
    const index = languages.indexOf(leaf.language);
    return index >= 0 ? (SERIES[index] ?? OTHER) : OTHER;
  };

  const choices: [Paint, string, string | null][] = [
    ["complexity", t("byComplexity"), measured ? null : t("noFunctions")],
    ["churn", t("byChurn"), busy.commits.size ? null : t("noHistory")],
    ["findings", t("findings"), located ? null : t("noFileFindings")],
    ["language", t("language"), null],
  ];

  const target = (event: MouseEvent | KeyboardEvent): Box | null => {
    const path = (event.target as Element).closest("[data-path]")?.getAttribute("data-path");
    return path ? (byPath.get(path) ?? null) : null;
  };
  const open = (found: Box | null) => {
    setHover(null);
    if (!found) onFile(null);
    else if (found.leaf) onFile(found.path);
    else onFolder(found.path);
  };

  const label = (b: Box, room: number) => {
    const fits = Math.floor((room - 8) / CHAR);
    if (fits < 3) return null;
    return b.name.length > fits ? `${b.name.slice(0, fits - 1)}…` : b.name;
  };

  return (
    <div className="graph-view">
      <div className="graph-bar">
        <div className="segmented" role="group" aria-label={t("colourBy")}>
          <span className="label">{t("colourBy")}</span>
          {choices.map(([value, text, disabled]) => (
            <button
              key={value}
              type="button"
              aria-pressed={paint === value}
              disabled={disabled !== null}
              title={disabled ?? undefined}
              onClick={() => onPaint(value)}
            >
              {text}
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
            if (paths.includes(event.target.value)) onFile(event.target.value);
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

      <nav className="crumbs" aria-label={t("trail")}>
        {crumbs(root).map((path, i, all) => (
          <span key={path}>
            {i > 0 && <span className="sep">›</span>}
            {i === all.length - 1 ? (
              <b aria-current="location">{path === "." ? t("project") : path.split("/").pop()}</b>
            ) : (
              <button type="button" className="link" onClick={() => onFolder(path)}>
                {path === "." ? t("project") : path.split("/").pop()}
              </button>
            )}
          </span>
        ))}
      </nav>

      <div className="graph treemap" ref={box}>
        {size && boxes.length === 0 && <p className="note centered">{t("noCode")}</p>}
        {size && boxes.length > 0 && (
          <svg
            width={size.width}
            height={size.height}
            role="group"
            aria-label={t("treemapLabel", { folder: root === "." ? t("project") : root, files: n(files.length) })}
            onClick={(event) => open(target(event))}
            onKeyDown={(event) => {
              if (event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                open(target(event));
              }
            }}
            onMouseMove={(event) => {
              const found = target(event);
              const rect = event.currentTarget.getBoundingClientRect();
              setHover(found ? { box: found, x: event.clientX - rect.left, y: event.clientY - rect.top } : null);
            }}
            onMouseLeave={() => setHover(null)}
          >
            {boxes.map((b) => {
              const width = b.x1 - b.x0;
              const height = b.y1 - b.y0;
              // What is directly in the root can be reached with the keyboard; the rest by zooming.
              const focus = b.depth === 1 ? { tabIndex: 0, role: "button", "aria-label": b.path } : {};
              if (!b.leaf) {
                const text = height >= HEADER && label(b, width);
                return (
                  <g key={b.path} className="folder" data-path={b.path} {...focus}>
                    <rect x={b.x0 + 0.5} y={b.y0 + 0.5} width={width - 1} height={height - 1} rx={3} />
                    {text && (
                      <text x={b.x0 + 5} y={b.y0 + 12.5}>
                        {text}/
                      </text>
                    )}
                  </g>
                );
              }
              const text = height >= 16 && label(b, width);
              const fill = colour(b.leaf);
              return (
                <g key={b.path} className={b.path === selected ? "tile selected" : "tile"} data-path={b.path} {...focus}>
                  <rect x={b.x0} y={b.y0} width={width} height={height} rx={Math.min(3, width / 3, height / 3)} fill={fill} />
                  {text && (
                    <text x={b.x0 + 4} y={b.y0 + 12.5} fill={ink(fill)}>
                      {text}
                    </text>
                  )}
                </g>
              );
            })}
          </svg>
        )}
        {hover && (
          <div className="tooltip" style={{ left: Math.min(hover.x + 14, (size?.width ?? 0) - 240), top: hover.y + 10 }}>
            <b>
              {hover.box.path}
              {hover.box.leaf ? "" : "/"}
            </b>
            <span>
              {t("linesN", { n: n(hover.box.lines) })}
              {hover.box.leaf ? (
                <>
                  {hover.box.leaf.complexity > 0 && ` · ${t("maxComplexity", { n: hover.box.leaf.complexity })}`}
                  {busy.commits.size > 0 && ` · ${t("commitsN", { n: n(hover.box.leaf.commits) })}`}
                  {hover.box.leaf.findings > 0 && ` · ${t("findingsN", { n: n(hover.box.leaf.findings) })}`}
                </>
              ) : (
                ` · ${t("clickToZoom")}`
              )}
            </span>
          </div>
        )}
      </div>

      <ul className="legend" aria-label={t("colourBy")}>
        {(paint === "complexity" || paint === "churn") && (
          <li className="ramp">
            <span>{paint === "complexity" ? t("noFunctionsShort") : t("noCommits")}</span>
            {CHURN.map((c) => (
              <i key={c} style={{ background: c }} />
            ))}
            <span>
              {paint === "complexity"
                ? t("aboveComplexity", { n: steps[steps.length - 1] ?? 40 })
                : t("more")}
            </span>
          </li>
        )}
        {paint === "findings" && (
          <>
            {SEVERITIES.filter((s) => s !== "high").map((s) => (
              <li key={s}>
                <i style={{ background: SEVERITY[s] }} />
                {s === "critical" ? `${t("critical")} / ${t("high")}` : t(s)}
              </li>
            ))}
            <li>
              <i style={{ background: NONE }} />
              {t("noFinding")}
            </li>
          </>
        )}
        {paint === "language" &&
          shares.map((s, i) => (
            <li key={s.other ? "" : s.name}>
              <i style={{ background: s.other ? OTHER : SERIES[i] }} />
              {s.other ? t("other") : s.name}
            </li>
          ))}
      </ul>
    </div>
  );
}
