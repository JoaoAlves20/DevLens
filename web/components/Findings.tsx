"use client";

// The findings tab (D-125): every finding, with filters by severity, area, rule, folder and text.
// The filters are kept in the address, so a link opens the same view.
import { useEffect, useMemo, useState } from "react";
import { Badge } from "@/components/ui";
import { active, AREAS, counts, filter, folders, NO_FILTERS, readFilters, writeFilters, type Filters } from "@/lib/explore";
import { useLanguage, type Word } from "@/lib/i18n";
import { place, SEVERITIES, type Indexed } from "@/lib/summary";

/** Rows drawn at first and at each "show more". */
const PAGE = 100;

export function Findings({
  findings,
  title,
  message,
  english,
  selected,
  onFinding,
}: {
  /** Every finding, most severe first. */
  findings: Indexed[];
  title: (ruleId: string) => string;
  /** The message in the language of the page. */
  message: (index: number) => string;
  /** The title of the rule in English, so both languages are searched. */
  english: (ruleId: string) => string;
  selected: number | null;
  onFinding: (index: number) => void;
}) {
  const { t, n } = useLanguage();
  const [filters, setFilters] = useState<Filters>(NO_FILTERS);
  const [shown, setShown] = useState(PAGE);

  // The address is read once and written at every change; the other parameters stay.
  useEffect(() => setFilters(readFilters(location.search)), []);
  const change = (next: Filters) => {
    setFilters(next);
    setShown(PAGE);
    history.replaceState(null, "", `${location.pathname}${writeFilters(location.search, next)}`);
  };

  const words = (item: Indexed) => [
    item.finding.message,
    message(item.index),
    title(item.finding.rule_id),
    english(item.finding.rule_id),
  ];
  const found = filter(findings, filters, words);
  const all = useMemo(() => counts(findings), [findings]);
  const places = useMemo(() => folders(findings), [findings]);
  const rules = [...all.rules.keys()].sort((a, b) => (title(a) < title(b) ? -1 : 1));

  const toggle = (severity: (typeof SEVERITIES)[number]) => {
    const has = filters.severities.includes(severity);
    change({
      ...filters,
      severities: has ? filters.severities.filter((s) => s !== severity) : [...filters.severities, severity],
    });
  };

  if (findings.length === 0) return <p className="note">{t("noFindings")}</p>;

  return (
    <div className="graph-view">
      <div className="filters" role="group" aria-label={t("filters")}>
        <div className="segmented severities" role="group" aria-label={t("severity")}>
          <span className="label">{t("severity")}</span>
          {SEVERITIES.map((severity) => (
            <button
              key={severity}
              type="button"
              className={severity}
              aria-pressed={filters.severities.includes(severity)}
              disabled={!all.severities.get(severity)}
              onClick={() => toggle(severity)}
            >
              {t(severity)} <span className="count">{n(all.severities.get(severity) ?? 0)}</span>
            </button>
          ))}
        </div>
        <select
          aria-label={t("area")}
          value={filters.area ?? ""}
          onChange={(event) => change({ ...filters, area: (event.target.value || null) as Filters["area"] })}
        >
          <option value="">{t("allAreas")}</option>
          {AREAS.filter((area) => all.areas.get(area)).map((area) => (
            <option key={area} value={area}>
              {t(area === "other" ? "otherArea" : (area as Word))} ({n(all.areas.get(area) ?? 0)})
            </option>
          ))}
        </select>
        <select
          aria-label={t("rule")}
          value={filters.rule ?? ""}
          onChange={(event) => change({ ...filters, rule: event.target.value || null })}
        >
          <option value="">{t("allRules")}</option>
          {rules.map((rule) => (
            <option key={rule} value={rule}>
              {title(rule)} ({n(all.rules.get(rule) ?? 0)})
            </option>
          ))}
        </select>
        {places.length > 0 && (
          <select
            aria-label={t("folder")}
            value={filters.folder ?? ""}
            onChange={(event) => change({ ...filters, folder: event.target.value || null })}
          >
            <option value="">{t("allFolders")}</option>
            {places.map((folder) => (
              <option key={folder} value={folder}>
                {folder.includes("/") ? `  ${folder}/` : `${folder}/`}
              </option>
            ))}
          </select>
        )}
        <input
          className="search"
          type="search"
          placeholder={t("filterText")}
          aria-label={t("filterText")}
          spellCheck={false}
          value={filters.text}
          onChange={(event) => change({ ...filters, text: event.target.value })}
        />
      </div>

      <div className="filter-status" aria-live="polite">
        <span className="meta">{t("shownOf", { shown: n(found.length), total: n(findings.length) })}</span>
        {active(filters) && (
          <button type="button" className="link" onClick={() => change(NO_FILTERS)}>
            {t("clearFilters")}
          </button>
        )}
      </div>

      {found.length === 0 ? (
        <p className="note">{t("noMatch")}</p>
      ) : (
        <ul className="findings">
          {found.slice(0, shown).map(({ finding, index }) => (
            <li key={index}>
              <button type="button" aria-pressed={selected === index} onClick={() => onFinding(index)}>
                <Badge severity={finding.severity} />
                <span className="text">
                  <strong>{title(finding.rule_id)}</strong>
                  <span>{message(index)}</span>
                </span>
                {finding.location && <code>{place(finding.location)}</code>}
              </button>
            </li>
          ))}
        </ul>
      )}
      {found.length > shown && (
        <button type="button" className="quiet wide" onClick={() => setShown(shown + PAGE)}>
          {t("showMore", { n: n(Math.min(PAGE, found.length - shown)) })}
        </button>
      )}
    </div>
  );
}
