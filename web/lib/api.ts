// The API of devlens serve (src/devlens/server/app.py, docs/serve.md).
import type { Report } from "./report.gen";

export type Grade = "A" | "B" | "C" | "D" | "E";

export interface AnalysisSummary {
  id: number;
  name: string;
  kind: "remote" | "local";
  location: string;
  commit: string | null;
  branch: string | null;
  analyzed_at: string;
  devlens: string;
  score: number | null;
  grade: Grade | null;
  partial: boolean;
  findings: number;
  change: number | null;
}

export type JobStatus = "queued" | "running" | "cancelling" | "cancelled" | "done" | "failed";

export interface Job {
  id: number;
  source: string;
  status: JobStatus;
  created_at: string;
  step: string | null;
  error: string | null;
  analysis_id: number | null;
}

export interface Rule {
  title: string;
  help: string;
}

export interface Rules {
  en: Record<string, Rule>;
  pt: Record<string, Rule>;
}

/** The Portuguese sentences of one report; null where the shape is not known. */
export interface Portuguese {
  findings: (string | null)[];
  areas: Record<string, string | null>;
}

export class ApiError extends Error {}

export class LostError extends ApiError {}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let answer: Response;
  try {
    answer = await fetch(path, init);
  } catch {
    throw new LostError("lost");
  }
  if (answer.status === 204) return undefined as T;
  const data: unknown = await answer.json().catch(() => ({}));
  if (answer.ok) return data as T;
  const detail = (data as { detail?: unknown }).detail;
  const text =
    typeof detail === "string"
      ? detail
      : Array.isArray(detail) && typeof detail[0]?.msg === "string"
        ? detail[0].msg
        : `HTTP ${answer.status}`;
  throw new ApiError(text);
}

export const api = {
  jobs: () => call<Job[]>("/api/jobs"),
  start: (source: string, offline: boolean, noCache: boolean) =>
    call<Job>("/api/jobs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ source, offline, no_cache: noCache }),
    }),
  cancel: (id: number) => call<Job>(`/api/jobs/${id}`, { method: "DELETE" }),
  analyses: () => call<AnalysisSummary[]>("/api/analyses"),
  report: (id: number) => call<Report>(`/api/analyses/${id}`),
  portuguese: (id: number) => call<Portuguese>(`/api/analyses/${id}/portuguese`),
  remove: (id: number) => call<void>(`/api/analyses/${id}`, { method: "DELETE" }),
  rules: () => call<Rules>("/api/rules"),
};

export const reportFile = (id: number, format: "html" | "json" | "md" | "sarif") =>
  `/api/analyses/${id}/report.${format}`;
