"use client";

// The HUD components (docs/design/visual-direction.md).
import { useState, type ReactNode } from "react";
import { href } from "@/lib/api";
import { useLanguage, type Language } from "@/lib/i18n";
import { tone, type Folder, type Share, type Severity, type Tone } from "@/lib/summary";

export function Panel({
  title,
  children,
  className = "",
  aside,
  collapsible = false,
}: {
  title: string;
  children: ReactNode;
  className?: string;
  aside?: ReactNode;
  collapsible?: boolean;
}) {
  const { t } = useLanguage();
  const [open, setOpen] = useState(true);
  return (
    <section className={`panel ${className}`}>
      <header className="panel-title">
        <h2>{title}</h2>
        {aside}
        {collapsible && (
          <button
            type="button"
            className="icon"
            aria-expanded={open}
            title={t(open ? "collapse" : "expand")}
            onClick={() => setOpen(!open)}
          >
            {open ? "−" : "+"}
          </button>
        )}
      </header>
      {open && children}
    </section>
  );
}

export function Badge({ severity }: { severity: Severity }) {
  const { t } = useLanguage();
  return <span className={`badge ${severity}`}>{t(severity)}</span>;
}

const RING = 2 * Math.PI * 52;

export function Ring({ score, label }: { score: number | null; label: string }) {
  return (
    <svg className={`ring ${tone(score)}`} viewBox="0 0 120 120" role="img" aria-label={label}>
      <circle className="track" cx="60" cy="60" r="52" />
      {score ? (
        <circle
          className="value"
          cx="60"
          cy="60"
          r="52"
          transform="rotate(-90 60 60)"
          strokeDasharray={`${((RING * score) / 100).toFixed(1)} ${RING.toFixed(1)}`}
        />
      ) : null}
      <text className="number" x="60" y="68">
        {score ?? "-"}
      </text>
      <text className="of" x="60" y="86">
        /100
      </text>
    </svg>
  );
}

export function Meter({ value, tone: chosen }: { value: number | null; tone?: Tone }) {
  return (
    <span className={`meter ${chosen ?? tone(value)}`}>
      <i style={{ width: `${value ?? 0}%` }} />
    </span>
  );
}

/** Dark slots of the validated categorical palette, in their fixed order; then the rest. */
const SERIES = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b"];
const OTHER = "#64708a";

export function LanguageBar({ shares }: { shares: (Share & { other?: true })[] }) {
  const { t, n } = useLanguage();
  const percent = (share: number) => n(share, { style: "percent", maximumFractionDigits: 1 });
  return (
    <div className="languages">
      <div className="bar" role="img" aria-label={shares.map((s) => `${s.name || t("other")} ${percent(s.share)}`).join(", ")}>
        {shares.map((s, i) => (
          <i
            key={s.name || "other"}
            style={{ flexGrow: s.share, background: s.other ? OTHER : SERIES[i] }}
            title={`${s.name || t("other")}: ${percent(s.share)} · ${n(s.lines)}`}
          />
        ))}
      </div>
      <ul>
        {shares.map((s, i) => (
          <li key={s.name || "other"}>
            <span className="swatch" style={{ background: s.other ? OTHER : SERIES[i] }} />
            <span className="name">{s.name || t("other")}</span>
            <span className="value">{percent(s.share)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function Tree({
  root,
  selected,
  onSelect,
}: {
  root: Folder;
  selected: string | null;
  onSelect: (folder: Folder) => void;
}) {
  return (
    <ul className="tree" role="tree">
      <TreeItem folder={root} depth={0} selected={selected} onSelect={onSelect} open />
    </ul>
  );
}

function TreeItem({
  folder,
  depth,
  selected,
  onSelect,
  open: initiallyOpen = false,
}: {
  folder: Folder;
  depth: number;
  selected: string | null;
  onSelect: (folder: Folder) => void;
  open?: boolean;
}) {
  const { t, n } = useLanguage();
  const [open, setOpen] = useState(initiallyOpen);
  const parent = folder.children.length > 0;
  return (
    <li role="treeitem" aria-expanded={parent ? open : undefined} aria-selected={selected === folder.path}>
      <div className="row" style={{ paddingLeft: depth * 14 }}>
        {parent ? (
          <button
            type="button"
            className="toggle"
            aria-label={t(open ? "collapse" : "expand")}
            onClick={() => setOpen(!open)}
          >
            {open ? "▾" : "▸"}
          </button>
        ) : (
          <span className="toggle" />
        )}
        <button type="button" className="folder" onClick={() => onSelect(folder)}>
          <span className="name">{folder.name || t("root")}</span>
          <span className="pill">{n(folder.code_lines)}</span>
        </button>
      </div>
      {parent && open && (
        <ul role="group">
          {folder.children.map((child) => (
            <TreeItem
              key={child.path}
              folder={child}
              depth={depth + 1}
              selected={selected}
              onSelect={onSelect}
            />
          ))}
        </ul>
      )}
    </li>
  );
}

export function Scanning({ label }: { label: string }) {
  return (
    <div className="scanning" role="status">
      <div className="beam" />
      <p>{label}...</p>
    </div>
  );
}

export function LanguageSwitch() {
  const { language, setLanguage } = useLanguage();
  const choices: [Language, string, string][] = [
    ["en", "EN", "English"],
    ["pt", "PT", "Português"],
  ];
  return (
    <div className="language" role="group" aria-label="Language / Idioma">
      {choices.map(([value, label, title]) => (
        <button
          key={value}
          type="button"
          lang={value === "pt" ? "pt-BR" : "en"}
          title={title}
          aria-pressed={language === value}
          onClick={() => setLanguage(value)}
        >
          {label}
        </button>
      ))}
    </div>
  );
}

export function TopBar({ children }: { children?: ReactNode }) {
  return (
    <header className="topbar">
      <a className="brand" href={href("/")}>
        DEVLENS
      </a>
      {children}
      <LanguageSwitch />
    </header>
  );
}
