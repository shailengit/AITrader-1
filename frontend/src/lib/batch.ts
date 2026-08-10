// Typed client for the closed-loop batch backtest + deploy endpoints.
// strategy_path is the harness verdict path (a .py file under
// backend/app/services/strategies/).

export interface BatchRunParams {
  strategy_path: string;
  params: Record<string, unknown>;
  n: number;
  end_date: string;
  capital?: number;
  seed?: number | null;
}

export interface AbParams {
  strategy_path: string;
  params_a: Record<string, unknown>;
  params_b: Record<string, unknown>;
  manifest: string[];
  end_date: string;
  capital?: number;
}

export interface Run {
  start_date: string;
  end_date: string;
  status: "ok" | "error";
  summary: Record<string, unknown> | null;
  trades: Array<Record<string, unknown>>;
  daily_equity: Array<Record<string, unknown>>;
}

export interface BatchRunResponse {
  out_dir: string;
  runs: Run[];
  manifest: string[];
  report_path: string;
}

export interface AbResponse {
  ab_diff_html: string;
  ab_diff_json: { verdict: string; windows: number; mean_delta: number; deltas: unknown[] };
  report_a: string;
  report_b: string;
}

export interface DeployResponse {
  ok: boolean;
  strategy: string;
  mode: "paper";
  path: string;
}

async function postJson<T>(url: string, body: unknown): Promise<T> {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const err = await res.json();
      if (err?.detail) detail = String(err.detail);
    } catch {
      /* ignore parse errors */
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export function runBatch(body: BatchRunParams): Promise<BatchRunResponse> {
  return postJson<BatchRunResponse>("/api/batch/run", body);
}

export function runAb(body: AbParams): Promise<AbResponse> {
  return postJson<AbResponse>("/api/batch/ab", body);
}

export function deployPaper(strategy_path: string): Promise<DeployResponse> {
  return postJson<DeployResponse>("/api/deploy/paper", { strategy_path });
}

/** Open a raw HTML string (e.g. the A/B diff) in a new browser tab. */
export function openHtmlInTab(html: string, title = "report"): void {
  const blob = new Blob([html], { type: "text/html" });
  const url = URL.createObjectURL(blob);
  const w = window.open(url, `_blank`, "noopener");
  setTimeout(() => URL.revokeObjectURL(url), 30_000);
  if (w) w.document.title = title;
}

/** Fetch a generated run-viewer report (by its backend path) and open it in a tab. */
export async function openReportInTab(reportPath: string): Promise<void> {
  const res = await fetch(`/api/batch/report?path=${encodeURIComponent(reportPath)}`);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const html = await res.text();
  openHtmlInTab(html, "Run Viewer Report");
}
