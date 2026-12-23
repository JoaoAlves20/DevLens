"use client";

// Home: analyze, follow the queue, and the saved analyses (D-113).
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { Panel, TopBar } from "@/components/ui";
import { api, ApiError, DEMO, href, LostError, reportFile, type AnalysisSummary, type Job } from "@/lib/api";
import { step, useLanguage } from "@/lib/i18n";
import { tone } from "@/lib/summary";

const ACTIVE = new Set(["queued", "running", "cancelling"]);

export default function Home() {
  const { t, language } = useLanguage();
  const [jobs, setJobs] = useState<Job[]>([]);
  const [analyses, setAnalyses] = useState<AnalysisSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [hidden, setHidden] = useState<Set<number>>(new Set());
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);

  const fail = useCallback(
    (problem: unknown) => {
      setError(problem instanceof LostError ? t("lost") : problem instanceof ApiError ? problem.message : String(problem));
    },
    [t],
  );

  const refresh = useCallback(async () => {
    clearTimeout(timer.current);
    try {
      const [found, saved] = await Promise.all([api.jobs(), api.analyses()]);
      setJobs(found);
      setAnalyses(saved);
      if (found.some((job) => ACTIVE.has(job.status))) timer.current = setTimeout(refresh, 800);
    } catch (problem) {
      fail(problem);
    }
  }, [fail]);

  useEffect(() => {
    refresh();
    return () => clearTimeout(timer.current);
  }, [refresh]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const source = String(data.get("source") ?? "").trim().replace(/^"(.*)"$/, "$1");
    setError(null);
    setBusy(true);
    try {
      await api.start(source, data.has("offline"), data.has("no_cache"));
      (form.elements.namedItem("source") as HTMLInputElement).value = "";
      await refresh();
    } catch (problem) {
      fail(problem);
    }
    setBusy(false);
  }

  const shown = jobs.filter((job) => job.status !== "done" && !hidden.has(job.id));

  return (
    <div className="page">
      <TopBar />
      <main className="home">
        {DEMO ? (
          <Panel title={t("demo")}>
            <p className="note">{t("demoText")}</p>
            <pre className="install">
              <code>{"pip install devlens-analyzer\ndevlens serve"}</code>
            </pre>
            <p className="note">
              <a href="https://github.com/JoaoAlves20/DevLens">{t("demoSource")}</a>
            </p>
          </Panel>
        ) : (
          <Panel title={t("analyze")}>
            <form onSubmit={submit}>
              <div className="row">
                <input
                  name="source"
                  className="source"
                  required
                  maxLength={4096}
                  autoComplete="off"
                  spellCheck={false}
                  autoFocus
                  placeholder={t("source")}
                  aria-label={t("source")}
                />
                <button className="go" disabled={busy}>
                  {t("analyze")}
                </button>
              </div>
              <div className="options">
                <label>
                  <input type="checkbox" name="offline" />
                  {t("offline")}
                </label>
                <label>
                  <input type="checkbox" name="no_cache" />
                  {t("noCache")}
                </label>
              </div>
              {error && (
                <p className="error" role="alert">
                  {error}
                </p>
              )}
            </form>
          </Panel>
        )}

        {shown.length > 0 && (
          <Panel title={t("queue")}>
            <ul className="jobs" aria-live="polite">
              {shown.map((job) => (
                <li key={job.id} className={`job ${job.status}`}>
                  <span className="dot" />
                  <div className="what">
                    <span className="name">{job.source}</span>
                    <span className={job.status === "failed" ? "step error" : "step"}>
                      {job.status === "failed"
                        ? `${t("failed")}: ${job.error}`
                        : job.status === "running" && job.step
                          ? `${step(language, job.step)}...`
                          : t(job.status)}
                    </span>
                  </div>
                  {job.status === "queued" || job.status === "running" ? (
                    <button
                      type="button"
                      className="quiet"
                      onClick={() => api.cancel(job.id).then(refresh, fail)}
                    >
                      {t("stop")}
                    </button>
                  ) : job.status !== "cancelling" ? (
                    <button
                      type="button"
                      className="quiet"
                      onClick={() => setHidden(new Set(hidden).add(job.id))}
                    >
                      {t("dismiss")}
                    </button>
                  ) : null}
                </li>
              ))}
            </ul>
          </Panel>
        )}

        <Panel title={t(DEMO ? "demoProjects" : "saved")}>
          {analyses === null ? null : analyses.length === 0 ? (
            <p className="note">{t("none")}</p>
          ) : (
            <Saved analyses={analyses} onDelete={(id) => api.remove(id).then(refresh, fail)} />
          )}
        </Panel>
      </main>
    </div>
  );
}

function Saved({
  analyses,
  onDelete,
}: {
  analyses: AnalysisSummary[];
  onDelete: (id: number) => void;
}) {
  const { t, n, date } = useLanguage();
  const [confirm, setConfirm] = useState<number | null>(null);
  return (
    <table className="saved">
      <thead>
        <tr>
          <th>{t("project")}</th>
          <th>{t("score")}</th>
          <th>{t("findings")}</th>
          <th>{t("when")}</th>
          <th />
        </tr>
      </thead>
      <tbody>
        {analyses.map((a) => (
          <tr key={a.id}>
            <td>
              <a className="name" href={href(`/analysis/?id=${a.id}`)}>
                {a.name}
              </a>
              <span className="meta">
                {[a.kind === "local" ? a.location : a.branch, a.commit?.slice(0, 7)]
                  .filter(Boolean)
                  .join(" · ")}
              </span>
            </td>
            <td>
              <span className={`score ${tone(a.score)}`}>
                {a.score === null ? "-" : `${a.score} (${a.grade})`}
              </span>
              {a.change ? (
                <span
                  className={a.change > 0 ? "up" : "down"}
                  title={t("changeSince", { n: (a.change > 0 ? "+" : "") + a.change })}
                >
                  {a.change > 0 ? " ▲ " : " ▼ "}
                  {Math.abs(a.change)}
                </span>
              ) : null}
              {a.partial && <span className="meta">{t("partial")}</span>}
            </td>
            <td data-label={t("findings")}>{n(a.findings)}</td>
            <td>{date(a.analyzed_at)}</td>
            <td className="actions">
              {(["json", "md", "sarif"] as const).map((format) => (
                <a
                  key={format}
                  className="file"
                  href={reportFile(a.id, format)}
                  download={DEMO ? `devlens-${a.name.replace(/[^\w.-]+/g, "-")}.${format}` : undefined}
                >
                  {format.toUpperCase()}
                </a>
              ))}
              {!DEMO && (
                <button
                  type="button"
                  className={confirm === a.id ? "quiet sure" : "quiet"}
                  onClick={() => (confirm === a.id ? onDelete(a.id) : setConfirm(a.id))}
                  onBlur={() => setConfirm(null)}
                >
                  {t(confirm === a.id ? "sure" : "remove")}
                </button>
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
