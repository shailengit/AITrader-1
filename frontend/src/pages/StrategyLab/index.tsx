import { useEffect, useMemo, useState } from "react";
import { useHarnessVerdicts, type Verdict } from "../QuantGen/hooks/useHarnessVerdicts";
import {
  runBatch,
  runAb,
  deployPaper,
  openHtmlInTab,
  openReportInTab,
  type BatchRunResponse,
} from "../../lib/batch";

function todayISO(): string {
  return new Date().toISOString().slice(0, 10);
}

function parseParams(text: string): Record<string, unknown> {
  try {
    const v = text.trim() ? JSON.parse(text) : {};
    return v && typeof v === "object" ? v : {};
  } catch {
    return {};
  }
}

function stemFromPath(path: string): string {
  return path.split("/").pop()?.replace(/\.py$/, "") ?? path;
}

function num(s: Record<string, unknown> | null, key: string): number | null {
  const v = s?.[key];
  return typeof v === "number" ? v : null;
}

function fmtPct(v: number | null): string {
  return v == null ? "—" : `${v.toFixed(1)}%`;
}

function fmtNum(v: number | null, digits = 2): string {
  return v == null ? "—" : v.toFixed(digits);
}

export default function StrategyLab() {
  const { verdicts, loading, error } = useHarnessVerdicts();
  const verified = useMemo(() => verdicts.filter((v) => v.status === "verified"), [verdicts]);

  const [selectedPath, setSelectedPath] = useState<string>("");
  const [n, setN] = useState(100);
  const [seed, setSeed] = useState<string>("42");
  const [endDate, setEndDate] = useState<string>(todayISO());
  const [paramsText, setParamsText] = useState<string>("");
  const [batchResult, setBatchResult] = useState<BatchRunResponse | null>(null);
  const [busy, setBusy] = useState<false | "run" | "ab" | "deploy">(false);
  const [message, setMessage] = useState<string>("");

  // Auto-select the first verified strategy once available.
  useEffect(() => {
    if (!selectedPath && verified.length > 0) {
      setSelectedPath(verified[0].path);
    }
  }, [verified, selectedPath]);

  const selected = verified.find((v) => v.path === selectedPath);

  async function handleRunBatch() {
    if (!selected) return;
    setBusy("run");
    setMessage("");
    try {
      const res = await runBatch({
        strategy_path: selected.path,
        params: parseParams(paramsText),
        n: Math.max(1, n),
        end_date: endDate,
        seed: seed.trim() === "" ? null : Number(seed),
      });
      setBatchResult(res);
      const okCount = res.runs.filter((r) => r.status === "ok").length;
      setMessage(`Batch ran: ${okCount}/${res.runs.length} windows OK · manifest pinned (${res.manifest.length} dates)`);
    } catch (e) {
      setMessage(`Run failed: ${e instanceof Error ? e.message : String(e)}`);
    } finally {
      setBusy(false);
    }
  }

  async function handleRunAb(paramsBText: string) {
    if (!selected || !batchResult) {
      setMessage("Run a batch first — the A/B comparison reuses its manifest.");
      return;
    }
    setBusy("ab");
    setMessage("");
    try {
      const res = await runAb({
        strategy_path: selected.path,
        params_a: parseParams(paramsText),
        params_b: parseParams(paramsBText),
        manifest: batchResult.manifest,
        end_date: endDate,
      });
      openHtmlInTab(res.ab_diff_html, "Paired A/B Diff");
      setMessage(`A/B verdict: ${res.ab_diff_json.verdict} · mean return Δ ${res.ab_diff_json.mean_delta.toFixed(2)}%`);
    } catch (e) {
      setMessage(`A/B failed: ${e instanceof Error ? e.message : String(e)}`);
    } finally {
      setBusy(false);
    }
  }

  async function handleDeploy(v: Verdict) {
    setBusy("deploy");
    setMessage("");
    try {
      const res = await deployPaper(v.path);
      setMessage(`Deployed "${res.strategy}" to paper trading.`);
    } catch (e) {
      setMessage(`Deploy failed: ${e instanceof Error ? e.message : String(e)}`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="p-6 max-w-[1280px] mx-auto space-y-6">
      <header className="flex items-baseline justify-between">
        <div>
          <h1 className="text-2xl font-bold">Strategy Lab</h1>
          <p className="text-sm text-zinc-500">
            Verify with Claude Code → run a batch → tune params → re-run same dates → deploy to paper.
          </p>
        </div>
        <div className="text-xs text-zinc-500">
          {verified.length} verified strategies
        </div>
      </header>

      <div
        className="rounded-xl p-4 text-sm"
        style={{ background: "rgba(16,185,129,.06)", border: "1px dashed rgba(16,185,129,.3)", color: "#10b981" }}
      >
        💡 Open the <strong>AI Terminal</strong> (top bar) and use the strategy-crafter skill to write a
        strategy. Successful builds appear below as verified verdicts.
      </div>

      {loading && <div className="text-sm text-zinc-500">Loading verdicts…</div>}
      {error && <div className="text-sm text-red-400">Failed to load verdicts: {error}</div>}

      {!loading && verified.length === 0 && (
        <div className="text-sm text-zinc-500">
          No verified strategies yet. The harness watches{" "}
          <code className="px-1 rounded bg-zinc-800">backend/app/services/strategies/</code>.
        </div>
      )}

      {verified.length > 0 && (
        <div className="grid lg:grid-cols-3 gap-4">
          {/* Strategy picker + gallery */}
          <div className="lg:col-span-1 space-y-2">
            <label className="block text-xs uppercase tracking-wider text-zinc-500">Strategy</label>
            <select
              value={selectedPath}
              onChange={(e) => setSelectedPath(e.target.value)}
              className="w-full rounded-md border border-zinc-700 bg-zinc-900 px-3 py-2 text-sm"
            >
              {verified.map((v) => (
                <option key={v.path} value={v.path}>{stemFromPath(v.path)}</option>
              ))}
            </select>
            <div className="space-y-2 mt-2">
              {verified.map((v) => (
                <div key={v.path} className="rounded-xl border p-3 text-sm" style={{ borderColor: "rgba(16,185,129,.4)" }}>
                  <div className="font-semibold">{stemFromPath(v.path)}</div>
                  <div className="text-xs text-zinc-500 break-all">{v.path}</div>
                  <button
                    type="button"
                    onClick={() => handleDeploy(v)}
                    disabled={busy === "deploy"}
                    className="mt-2 w-full text-xs font-semibold py-2 rounded-md"
                    style={{ background: "#10b981", color: "#000" }}
                  >
                    {busy === "deploy" ? "Deploying…" : "Deploy to Paper"}
                  </button>
                </div>
              ))}
            </div>
          </div>

          {/* Batch + A/B controls */}
          <div className="lg:col-span-2 space-y-4">
            <div className="rounded-xl border border-zinc-800 p-4 space-y-3">
              <div className="text-sm font-semibold">▶ Run Batch Backtest</div>
              <div className="grid grid-cols-3 gap-3 text-sm">
                <label className="space-y-1">
                  <span className="text-xs text-zinc-500">N windows</span>
                  <input type="number" value={n} onChange={(e) => setN(Number(e.target.value))}
                    className="w-full rounded-md border border-zinc-700 bg-zinc-900 px-2 py-1" />
                </label>
                <label className="space-y-1">
                  <span className="text-xs text-zinc-500">Seed</span>
                  <input value={seed} onChange={(e) => setSeed(e.target.value)}
                    className="w-full rounded-md border border-zinc-700 bg-zinc-900 px-2 py-1" />
                </label>
                <label className="space-y-1">
                  <span className="text-xs text-zinc-500">End date</span>
                  <input type="date" value={endDate} onChange={(e) => setEndDate(e.target.value)}
                    className="w-full rounded-md border border-zinc-700 bg-zinc-900 px-2 py-1" />
                </label>
              </div>
              <label className="block space-y-1">
                <span className="text-xs text-zinc-500">params.json overrides</span>
                <textarea value={paramsText} onChange={(e) => setParamsText(e.target.value)}
                  rows={3} placeholder='{ "take_profit": 0.40, "trailing_stop": 0.25 }'
                  className="w-full font-mono text-xs rounded-md border border-zinc-700 bg-zinc-900 px-2 py-1" />
              </label>
              <button type="button" onClick={handleRunBatch} disabled={busy === "run" || !selected}
                className="px-4 py-2 rounded-md text-sm font-semibold disabled:opacity-40"
                style={{ background: "#10b981", color: "#000" }}>
                {busy === "run" ? "Running…" : "Run Batch"}
              </button>
            </div>

            <div className="rounded-xl border border-zinc-800 p-4 space-y-3">
              <div className="text-sm font-semibold">◆ A/B Compare (same dates, new params)</div>
              <p className="text-xs text-zinc-500">
                Batch A uses the params above. Enter Batch B params below — it re-runs the{" "}
                {batchResult ? `${batchResult.manifest.length}` : "pinned"} manifest dates.
              </p>
              <label className="block space-y-1">
                <span className="text-xs text-zinc-500">params.json (Batch B)</span>
                <textarea id="params-b" rows={3} placeholder='{ "take_profit": 0.45, "trailing_stop": 0.20 }'
                  className="w-full font-mono text-xs rounded-md border border-zinc-700 bg-zinc-900 px-2 py-1" />
              </label>
              <button
                type="button"
                onClick={() => {
                  const b = (document.getElementById("params-b") as HTMLTextAreaElement | null)?.value ?? "";
                  void handleRunAb(b);
                }}
                disabled={busy === "ab" || !selected}
                className="px-4 py-2 rounded-md text-sm font-semibold disabled:opacity-40"
                style={{ background: "#10b981", color: "#000" }}
              >
                {busy === "ab" ? "Comparing…" : "Run A/B Diff"}
              </button>
            </div>

            {message && <div className="text-sm text-emerald-400">{message}</div>}

            {batchResult && (
              <div className="rounded-xl border border-zinc-800 p-4 space-y-3">
                <div className="flex items-center justify-between">
                  <div className="text-sm font-semibold">📊 Batch Results</div>
                  <button
                    type="button"
                    onClick={() => void openReportInTab(batchResult.report_path)}
                    className="px-3 py-1.5 rounded-md text-xs font-semibold"
                    style={{ background: "#10b981", color: "#000" }}
                  >
                    Open Full Report
                  </button>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-xs">
                    <thead>
                      <tr className="text-zinc-500 text-left">
                        <th className="py-1 pr-3">Start</th>
                        <th className="py-1 pr-3">Status</th>
                        <th className="py-1 pr-3">Return</th>
                        <th className="py-1 pr-3">Sharpe</th>
                        <th className="py-1 pr-3">Max DD</th>
                        <th className="py-1 pr-3">Win %</th>
                        <th className="py-1">Trades</th>
                      </tr>
                    </thead>
                    <tbody>
                      {batchResult.runs.map((r) => {
                        const ret = num(r.summary, "total_return_pct");
                        return (
                          <tr key={r.start_date} className="border-t border-zinc-800">
                            <td className="py-1.5 pr-3">{r.start_date}</td>
                            <td className="py-1.5 pr-3">
                              <span style={{ color: r.status === "ok" ? "#10b981" : "#ef4444" }}>
                                {r.status}
                              </span>
                            </td>
                            <td className="py-1.5 pr-3" style={{ color: (ret ?? 0) >= 0 ? "#10b981" : "#ef4444" }}>
                              {fmtPct(ret)}
                            </td>
                            <td className="py-1.5 pr-3">{fmtNum(num(r.summary, "sharpe_ratio"))}</td>
                            <td className="py-1.5 pr-3">{fmtPct(num(r.summary, "max_drawdown_pct"))}</td>
                            <td className="py-1.5 pr-3">{fmtPct(num(r.summary, "win_rate"))}</td>
                            <td className="py-1.5">{num(r.summary, "total_trades") ?? "—"}</td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
                <div className="text-xs text-zinc-500">
                  {batchResult.runs.filter((r) => r.status === "ok").length} OK /{" "}
                  {batchResult.runs.length} windows · manifest pinned ({batchResult.manifest.length} dates)
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
