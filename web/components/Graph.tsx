"use client";

// The dependency graph on a canvas, laid out by d3-force (D-118): files clustered by folder, with
// the folders drawn as labelled hulls. Clicking a file lights its blast radius (D-121).
import {
  forceCollide,
  forceLink,
  forceManyBody,
  forceSimulation,
  forceX,
  forceY,
  type Simulation,
  type SimulationLinkDatum,
  type SimulationNodeDatum,
} from "d3-force";
import { polygonHull } from "d3-polygon";
import { select } from "d3-selection";
import "d3-transition";
import { zoom, zoomIdentity, type ZoomBehavior, type ZoomTransform } from "d3-zoom";
import { useEffect, useMemo, useRef, useState } from "react";
import { useLanguage } from "@/lib/i18n";
import {
  blastRadius,
  churn,
  layerOf,
  step as churnStep,
  topFolders,
  visible,
  type Model,
  type Node,
} from "@/lib/graph";
import type { Report } from "@/lib/report.gen";

export type ColourBy = "folder" | "churn" | "layer";

/** Dark slots of the validated categorical palette, in their fixed order. */
export const SERIES = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"];
export const OTHER = "#64708a";
/** Few commits to many: one hue, dim to bright (D-120). */
export const CHURN = ["#3a4556", "#5c4a33", "#8f5f2c", "#c7772c", "#f29433", "#ffc46b"];
const CLUSTER = "#a78bfa";
const EDGE = "#34d5c8";
const LINE = "#2a3646";
const TEXT = "#d8e1ec";
const MUTED = "#8a99ad";
const PRIMARY = "#2ef2a0";

type SimNode = Node & SimulationNodeDatum & { r: number };

/** A deep folder is named by its last two parts on the canvas; the tooltip has the whole path. */
export function shortName(folder: string): string {
  const parts = folder.split("/");
  return parts.length > 2 ? `…/${parts.slice(-2).join("/")}` : folder;
}
type SimLink = SimulationLinkDatum<SimNode> & { weight: number };

export interface Highlight {
  /** A file: its blast radius lights up. */
  file?: string;
  /** A folder of the explorer: its files light up. */
  folder?: string;
}

export function Graph({
  report,
  model,
  open,
  colourBy,
  highlight,
  onFile,
  onGroup,
}: {
  report: Report;
  model: Model;
  open: Set<string>;
  colourBy: ColourBy;
  highlight: Highlight;
  onFile: (path: string | null) => void;
  onGroup: (group: string) => void;
}) {
  const { t, n } = useLanguage();
  const box = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const simulation = useRef<Simulation<SimNode, SimLink>>(null);
  const zoomer = useRef<ZoomBehavior<HTMLCanvasElement, unknown>>(null);
  const transform = useRef<ZoomTransform>(zoomIdentity);
  const nodes = useRef<SimNode[]>([]);
  const links = useRef<SimLink[]>([]);
  const lit = useRef<{ at: number; distance: Map<string, number> | null }>({ at: 0, distance: null });
  const frame = useRef(0);
  const [hover, setHover] = useState<{ node: SimNode; x: number; y: number } | null>(null);
  const [affected, setAffected] = useState(0);
  const reduced = useRef(false);
  // A canvas does not read CSS variables: the font is resolved once from the page.
  const mono = useRef("monospace");

  const tops = useMemo(() => topFolders(model), [model]);
  const busy = useMemo(() => churn(report), [report]);
  const layers = report.configuration?.layers ?? [];
  const dependents = useMemo(
    () => new Map((report.architecture?.files ?? []).map((f) => [f.path, f.dependents])),
    [report],
  );

  // ------------------------------------------------------------------ colours
  const colour = useRef<(node: SimNode) => string>(() => OTHER);
  colour.current = (node) => {
    if (colourBy === "layer" && layers.length) {
      const index = node.kind === "file" ? layerOf(node.id, layers) : layerOf(`${node.group}/x`, layers);
      return index === null ? OTHER : (SERIES[index % SERIES.length] ?? OTHER);
    }
    if (colourBy === "churn" && busy.commits.size) {
      if (node.kind === "group") {
        let most = 0;
        for (const [path, group] of model.groups) {
          if (group === node.group) most = Math.max(most, busy.commits.get(path) ?? 0);
        }
        return CHURN[churnStep(most, busy.steps)] ?? OTHER;
      }
      return CHURN[churnStep(busy.commits.get(node.id) ?? 0, busy.steps)] ?? OTHER;
    }
    const index = tops.indexOf(node.top);
    return index >= 0 && index < SERIES.length ? (SERIES[index] ?? OTHER) : OTHER;
  };

  // ------------------------------------------------------------------ drawing
  const draw = useRef<() => void>(() => undefined);
  draw.current = () => {
    const element = canvas.current;
    const context = element?.getContext("2d");
    if (!element || !context) return;
    const ratio = window.devicePixelRatio || 1;
    const { k, x, y } = transform.current;
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    context.clearRect(0, 0, element.width, element.height);
    context.translate(x, y);
    context.scale(k, k);

    const elapsed = performance.now() - lit.current.at;
    const distance = lit.current.distance;
    const folderPrefix = highlight.folder && highlight.folder !== "." ? `${highlight.folder}/` : null;
    const shown = (node: SimNode): boolean | null => {
      if (distance) {
        if (node.kind === "file") {
          const d = distance.get(node.id);
          return d !== undefined && (reduced.current || d * 140 <= elapsed);
        }
        for (const [path, group] of model.groups) {
          const d = group === node.group ? distance.get(path) : undefined;
          if (d !== undefined && (reduced.current || d * 140 <= elapsed)) return true;
        }
        return false;
      }
      if (folderPrefix) {
        const path = node.kind === "file" ? node.id : `${node.group}/`;
        return path.startsWith(folderPrefix) || folderPrefix.startsWith(`${node.group}/`);
      }
      return null;
    };
    const state = new Map(nodes.current.map((node) => [node.id, shown(node)]));
    const dim = distance !== null || folderPrefix !== null;

    // Labels never cover each other: one that would is left out, the more important drawn first.
    const placed: [number, number, number, number][] = [];
    // Nor the other nodes, in world units.
    const covers = (left: number, top: number, width: number, height: number, own?: SimNode): boolean =>
      nodes.current.some((node) => {
        if (node === own || node.r * k < 2.5) return false;
        const cx = Math.max(left, Math.min(node.x ?? 0, left + width));
        const cy = Math.max(top, Math.min(node.y ?? 0, top + height));
        return Math.hypot(cx - (node.x ?? 0), cy - (node.y ?? 0)) < node.r;
      });
    const room = (left: number, top: number, width: number, height: number, own?: SimNode): boolean => {
      const [sx, sy] = [left * k + x, top * k + y];
      const [w, h] = [width * k, height * k];
      if (placed.some(([a, b, c, d]) => sx < a + c + 4 && a < sx + w + 4 && sy < b + d && b < sy + h)) return false;
      if (covers(left, top, width, height, own)) return false;
      placed.push([sx, sy, w, h]);
      return true;
    };

    // Hulls of the folders: only for files, a closed folder is its own node.
    const byGroup = new Map<string, SimNode[]>();
    for (const node of nodes.current) {
      if (node.kind !== "file") continue;
      const list = byGroup.get(node.group) ?? [];
      list.push(node);
      byGroup.set(node.group, list);
    }
    context.lineJoin = "round";
    for (const [group, members] of byGroup) {
      if (members.length < 2 || group === ".") continue;
      const points: [number, number][] = [];
      for (const m of members) {
        const pad = m.r + 10;
        for (const [dx, dy] of [[pad, 0], [-pad, 0], [0, pad], [0, -pad]] as const) {
          points.push([(m.x ?? 0) + dx, (m.y ?? 0) + dy]);
        }
      }
      const hull = polygonHull(points);
      if (!hull) continue;
      context.beginPath();
      hull.forEach(([px, py], i) => (i ? context.lineTo(px, py) : context.moveTo(px, py)));
      context.closePath();
      context.fillStyle = "rgba(167, 139, 250, 0.045)";
      context.strokeStyle = "rgba(167, 139, 250, 0.28)";
      context.lineWidth = 1 / k;
      context.fill();
      context.stroke();
      const top = hull.reduce((a, b) => (b[1] < a[1] ? b : a));
      const size = 11 / Math.max(k, 0.6);
      context.font = `${size}px ${mono.current}`;
      const name = shortName(group);
      const width = context.measureText(name).width;
      if (!room(top[0] - width / 2, top[1] - 4 / k - size, width, size * 1.2)) continue;
      context.fillStyle = CLUSTER;
      context.globalAlpha = dim ? 0.45 : 0.9;
      context.textAlign = "center";
      context.fillText(name, top[0], top[1] - 4 / k);
      context.globalAlpha = 1;
    }

    // Links: an import points from the importer to the imported file.
    for (const link of links.current) {
      const s = link.source as SimNode;
      const d = link.target as SimNode;
      const on = state.get(s.id) && state.get(d.id);
      context.strokeStyle = on ? EDGE : LINE;
      context.globalAlpha = on ? 0.85 : dim ? 0.12 : 0.55;
      context.lineWidth = (on ? 1.4 : Math.min(3, 0.6 + Math.log2(link.weight) * 0.5)) / k;
      context.beginPath();
      context.moveTo(s.x ?? 0, s.y ?? 0);
      context.lineTo(d.x ?? 0, d.y ?? 0);
      context.stroke();
    }
    context.globalAlpha = 1;

    // Nodes, with a ring of the surface around each, so overlapping ones stay apart.
    for (const node of nodes.current) {
      const on = state.get(node.id);
      const selected = node.id === highlight.file;
      context.globalAlpha = dim && !on ? 0.18 : 1;
      context.beginPath();
      context.arc(node.x ?? 0, node.y ?? 0, node.r, 0, 2 * Math.PI);
      context.fillStyle = colour.current(node);
      if (selected || (on && distance)) {
        context.shadowColor = selected ? PRIMARY : EDGE;
        context.shadowBlur = selected ? 18 : 8;
      }
      context.fill();
      context.shadowBlur = 0;
      context.lineWidth = (selected ? 2.5 : 1.5) / k;
      context.strokeStyle = selected ? PRIMARY : node.kind === "group" ? CLUSTER : "#0b1017";
      context.stroke();
    }
    context.globalAlpha = 1;

    // Labels: closed folders, then files when zoomed in, lit, or few; the selected one first,
    // then the biggest.
    context.textAlign = "left";
    const order = [...nodes.current].sort(
      (a, b) => Number(b.id === highlight.file) - Number(a.id === highlight.file) || b.r - a.r,
    );
    for (const node of order) {
      const on = state.get(node.id);
      const label =
        node.kind === "group" ||
        node.id === highlight.file ||
        k > 1.8 ||
        (on && distance && distance.size <= 25) ||
        nodes.current.length <= 40;
      if (!label || (dim && !on && node.kind === "file")) continue;
      const name =
        node.kind === "group" ? `${shortName(node.group)}/ (${node.files})` : (node.id.split("/").pop() ?? node.id);
      const size = (node.kind === "group" ? 12 : 11) / Math.max(k, 0.7);
      context.font = `${size}px ${mono.current}`;
      const left = (node.x ?? 0) + node.r + 4 / k;
      const width = context.measureText(name).width;
      if (node.id !== highlight.file && !room(left, (node.y ?? 0) - size * 0.6, width, size * 1.2, node)) continue;
      context.fillStyle = node.kind === "group" ? TEXT : MUTED;
      context.globalAlpha = dim && !on ? 0.4 : 1;
      context.fillText(name, left, (node.y ?? 0) + 4 / k);
    }
    context.globalAlpha = 1;
  };

  const redraw = () => {
    cancelAnimationFrame(frame.current);
    frame.current = requestAnimationFrame(() => draw.current());
  };

  // ------------------------------------------------------------------ layout
  useEffect(() => {
    reduced.current = matchMedia("(prefers-reduced-motion: reduce)").matches;
    mono.current = getComputedStyle(document.body).getPropertyValue("--mono").trim() || "monospace";
    const element = canvas.current;
    if (!element) return;
    const behaviour = zoom<HTMLCanvasElement, unknown>()
      .scaleExtent([0.08, 8])
      .on("zoom", (event: { transform: ZoomTransform }) => {
        transform.current = event.transform;
        redraw();
      });
    zoomer.current = behaviour;
    select(element).call(behaviour).on("dblclick.zoom", null);
    const resize = new ResizeObserver(() => {
      const ratio = window.devicePixelRatio || 1;
      element.width = element.clientWidth * ratio;
      element.height = element.clientHeight * ratio;
      redraw();
    });
    resize.observe(element);
    return () => {
      resize.disconnect();
      select(element).on(".zoom", null);
      simulation.current?.stop();
    };
  }, []);

  const first = useRef(true);
  useEffect(() => {
    const { nodes: shownNodes, links: shownLinks } = visible(model, open);
    const old = new Map(nodes.current.map((node) => [node.id, node]));
    const groupAt = new Map(nodes.current.filter((node) => node.kind === "group").map((node) => [node.group, node]));
    const groups = [...new Set(shownNodes.map((node) => node.group))];
    const anchor = new Map(
      groups.map((group, i) => {
        const angle = (2 * Math.PI * i) / Math.max(groups.length, 1);
        const radius = 60 + 14 * Math.sqrt(shownNodes.length);
        return [group, [Math.cos(angle) * radius, Math.sin(angle) * radius] as const];
      }),
    );
    let seed = 1;
    const random = () => ((seed = (seed * 16807) % 2147483647) - 1) / 2147483646;
    const next: SimNode[] = shownNodes.map((node) => {
      const kept = old.get(node.id);
      const from = kept ?? groupAt.get(node.group);
      const [ax, ay] = anchor.get(node.group) ?? [0, 0];
      const r =
        node.kind === "group"
          ? 6 + Math.sqrt(node.files) * 1.6
          : 3 + Math.min(7, Math.sqrt(model.importers.get(node.id)?.length ?? 0) * 1.3);
      return {
        ...node,
        r,
        x: from?.x ?? ax + (random() - 0.5) * 40,
        y: from?.y ?? ay + (random() - 0.5) * 40,
        vx: kept?.vx ?? 0,
        vy: kept?.vy ?? 0,
      };
    });
    const ids = new Set(next.map((node) => node.id));
    const nextLinks: SimLink[] = shownLinks
      .filter((link) => ids.has(link.source) && ids.has(link.target))
      .map((link) => ({ ...link }));
    nodes.current = next;
    links.current = nextLinks;

    simulation.current?.stop();
    const many = next.length;
    const sim = forceSimulation<SimNode, SimLink>(next)
      .randomSource(random)
      .force(
        "link",
        forceLink<SimNode, SimLink>(nextLinks)
          .id((node) => node.id)
          .distance((link) => ((link.source as SimNode).group === (link.target as SimNode).group ? 24 : 70))
          .strength((link) =>
            (link.source as SimNode).group === (link.target as SimNode).group ? 0.5 : 0.05,
          ),
      )
      .force("charge", forceManyBody<SimNode>().strength(many > 600 ? -22 : -45).distanceMax(400))
      .force("collide", forceCollide<SimNode>((node) => node.r + 2))
      .force("x", forceX<SimNode>((node) => anchor.get(node.group)?.[0] ?? 0).strength(0.12))
      .force("y", forceY<SimNode>((node) => anchor.get(node.group)?.[1] ?? 0).strength(0.12))
      .alphaDecay(0.035)
      .stop();
    simulation.current = sim;

    const fit = () => fitView(false);
    if (reduced.current) {
      sim.tick(300);
      fit();
      redraw();
    } else {
      // A head start, so the frame is already readable and framed; then it settles on screen.
      sim.tick(120);
      if (first.current) fit();
      else fitView();
      sim.on("tick", redraw).restart();
    }
    first.current = false;
  }, [model, open]);

  // ------------------------------------------------------------------ highlight
  useEffect(() => {
    const distance = highlight.file ? blastRadius(model, highlight.file) : null;
    lit.current = { at: performance.now(), distance };
    setAffected(distance ? distance.size - 1 : 0);
    if (!distance || reduced.current) {
      redraw();
      return;
    }
    const longest = Math.max(...distance.values());
    const until = performance.now() + longest * 140 + 50;
    const animate = () => {
      draw.current();
      if (performance.now() < until) frame.current = requestAnimationFrame(animate);
    };
    animate();
  }, [highlight.file, highlight.folder, model]);

  useEffect(redraw, [colourBy]);

  // ------------------------------------------------------------------ interaction
  function fitView(animated = true) {
    const element = canvas.current;
    const behaviour = zoomer.current;
    if (!element || !behaviour || !nodes.current.length) return;
    const xs = nodes.current.map((node) => node.x ?? 0);
    const ys = nodes.current.map((node) => node.y ?? 0);
    const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
    const width = element.clientWidth || 800;
    const height = element.clientHeight || 600;
    const k = Math.min(2, 0.9 / Math.max((x1 - x0 + 80) / width, (y1 - y0 + 80) / height));
    const target = zoomIdentity
      .translate(width / 2, height / 2)
      .scale(k)
      .translate(-(x0 + x1) / 2, -(y0 + y1) / 2);
    const selection = select(element);
    if (animated && !reduced.current) selection.transition().duration(400).call(behaviour.transform, target);
    else selection.call(behaviour.transform, target);
  }

  function nodeAt(clientX: number, clientY: number): SimNode | null {
    const element = canvas.current;
    if (!element) return null;
    const rect = element.getBoundingClientRect();
    const [x, y] = transform.current.invert([clientX - rect.left, clientY - rect.top]);
    let best: SimNode | null = null;
    let bestDistance = Infinity;
    for (const node of nodes.current) {
      const d = Math.hypot((node.x ?? 0) - x, (node.y ?? 0) - y);
      if (d <= node.r + 6 / transform.current.k && d < bestDistance) {
        best = node;
        bestDistance = d;
      }
    }
    return best;
  }

  const zoomBy = (factor: number) => {
    const element = canvas.current;
    if (element && zoomer.current) select(element).transition().duration(200).call(zoomer.current.scaleBy, factor);
  };

  const files = model.groups.size;
  return (
    <div className="graph" ref={box}>
      <canvas
        ref={canvas}
        role="img"
        aria-label={t("graphLabel", { files: n(files), links: n(report.graph?.edges.length ?? 0) })}
        onClick={(event) => {
          const node = nodeAt(event.clientX, event.clientY);
          setHover(null);
          if (!node) onFile(null);
          else if (node.kind === "group") onGroup(node.group);
          else onFile(node.id);
        }}
        onMouseMove={(event) => {
          const node = nodeAt(event.clientX, event.clientY);
          const rect = event.currentTarget.getBoundingClientRect();
          setHover(node ? { node, x: event.clientX - rect.left, y: event.clientY - rect.top } : null);
          event.currentTarget.style.cursor = node ? "pointer" : "grab";
        }}
        onMouseLeave={() => setHover(null)}
      />
      <div className="graph-tools" role="group" aria-label={t("zoom")}>
        <button type="button" className="icon" title={t("zoomIn")} aria-label={t("zoomIn")} onClick={() => zoomBy(1.4)}>
          +
        </button>
        <button type="button" className="icon" title={t("zoomOut")} aria-label={t("zoomOut")} onClick={() => zoomBy(1 / 1.4)}>
          −
        </button>
        <button type="button" className="icon" title={t("fit")} aria-label={t("fit")} onClick={() => fitView()}>
          ⤢
        </button>
      </div>
      {hover && (
        <div className="tooltip" style={{ left: hover.x + 14, top: hover.y + 10 }}>
          {hover.node.kind === "group" ? (
            <>
              <b>{hover.node.group}/</b>
              <span>
                {t("filesInFolder", { n: n(hover.node.files) })} · {t("clickToOpen")}
              </span>
            </>
          ) : (
            <>
              <b>{hover.node.id}</b>
              <span>
                {t("importedBy", { n: n(model.importers.get(hover.node.id)?.length ?? 0) })} ·{" "}
                {t("reaches", { n: n(dependents.get(hover.node.id) ?? 0) })}
                {busy.commits.has(hover.node.id) ? ` · ${t("commitsN", { n: n(busy.commits.get(hover.node.id) ?? 0) })}` : ""}
              </span>
            </>
          )}
        </div>
      )}
      <div className="chips status" aria-live="polite">
        <span>{t("filesN", { n: n(files) })}</span>
        <span>{t("linksN", { n: n(report.graph?.edges.length ?? 0) })}</span>
        {highlight.file && <span className="lit">{t("affectedN", { n: n(affected) })}</span>}
      </div>
    </div>
  );
}
