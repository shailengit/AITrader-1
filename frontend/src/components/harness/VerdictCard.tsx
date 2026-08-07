import { Link, useNavigate } from "react-router-dom";
import type { Verdict } from "../../pages/QuantGen/hooks/useHarnessVerdicts";

interface Props {
  verdict: Verdict;
}

function nameFromPath(path: string): string {
  const stem = path.split("/").pop()?.replace(/\.py$/, "") ?? path;
  return stem
    .split("_")
    .map((w) => (w.length <= 2 ? w.toUpperCase() : w[0].toUpperCase() + w.slice(1)))
    .join(" ");
}

function stemFromPath(path: string): string {
  return path.split("/").pop()?.replace(/\.py$/, "") ?? path;
}

export function VerdictCard({ verdict }: Props) {
  const navigate = useNavigate();
  const stem = stemFromPath(verdict.path);

  if (verdict.status === "failed") {
    return (
      <div
        className="rounded-xl border p-4 flex flex-col gap-2"
        style={{
          background: "rgba(239,68,68,.04)",
          borderColor: "rgba(239,68,68,.4)",
        }}
      >
        <div className="flex items-start justify-between">
          <div>
            <div className="text-sm font-semibold">{nameFromPath(verdict.path)}</div>
            <div className="text-xs text-zinc-500">{stem}</div>
          </div>
          <span
            className="text-xs px-2 py-0.5 rounded-full border"
            style={{
              background: "rgba(239,68,68,.15)",
              borderColor: "#ef4444",
              color: "#ef4444",
            }}
          >
            ✗ Failed
          </span>
        </div>
        <ul className="text-xs text-red-400 list-disc pl-4 space-y-0.5">
          {verdict.reasons.map((r, i) => (
            <li key={i}>{r}</li>
          ))}
        </ul>
        <Link to="/terminal" className="text-xs text-red-400 underline self-start">
          Fix in terminal →
        </Link>
      </div>
    );
  }

  const m = verdict.smoke_metrics;

  function runWithMode(mode: "simple" | "wfo" | "true_wfo") {
    navigate(`/quantgen/build?strategy=${stem}&mode=${mode}`);
  }

  return (
    <div
      className="rounded-xl border p-4 flex flex-col gap-3"
      style={{
        background: "rgba(16,185,129,.04)",
        borderColor: "rgba(16,185,129,.4)",
      }}
    >
      <div className="flex items-start justify-between">
        <div>
          <div className="text-sm font-semibold">{nameFromPath(verdict.path)}</div>
          <div className="text-xs text-zinc-500">{stem}</div>
        </div>
        <span
          className="text-xs px-2 py-0.5 rounded-full border"
          style={{
            background: "rgba(16,185,129,.15)",
            borderColor: "#10b981",
            color: "#10b981",
          }}
        >
          ✓ Verified
        </span>
      </div>

      {m ? (
        <div className="grid grid-cols-3 gap-2 text-xs">
          <Metric label="Return" value={`${m.return_pct.toFixed(1)}%`} accent="emerald" />
          <Metric label="Sharpe" value={m.sharpe.toFixed(2)} />
          <Metric label="Max DD" value={`${m.max_dd_pct.toFixed(1)}%`} accent="red" />
        </div>
      ) : (
        <div className="text-xs text-zinc-500 italic">Smoke run unavailable</div>
      )}

      <div className="flex gap-2">
        <details className="relative flex-1">
          <summary
            className="list-none cursor-pointer text-center text-xs font-semibold py-2 rounded-md"
            style={{ background: "#10b981", color: "#000" }}
          >
            ▶ Run ▾
          </summary>
          <div
            className="absolute top-full left-0 right-0 mt-1 rounded-md p-1 z-10 flex flex-col gap-1"
            style={{ background: "#1a1a1a", border: "1px solid #333" }}
          >
            <button
              type="button"
              onClick={() => runWithMode("simple")}
              className="text-left text-xs px-2 py-1 rounded hover:bg-zinc-800"
            >
              <div className="font-semibold">▶ Single Backtest</div>
              <div className="text-zinc-500">Run once on the full date range.</div>
            </button>
            <button
              type="button"
              onClick={() => runWithMode("wfo")}
              className="text-left text-xs px-2 py-1 rounded hover:bg-emerald-900/40"
              style={{ color: "#10b981" }}
            >
              <div className="font-semibold">◆ Walk-Forward Optimization</div>
              <div className="text-zinc-500">Optimize on past, trade next day.</div>
            </button>
            <button
              type="button"
              onClick={() => runWithMode("true_wfo")}
              className="text-left text-xs px-2 py-1 rounded hover:bg-zinc-800"
            >
              <div className="font-semibold">⚡ True WFO</div>
              <div className="text-zinc-500">Continuous trading, no future data.</div>
            </button>
          </div>
        </details>
        <button
          type="button"
          className="text-xs px-3 py-2 rounded-md border"
          style={{ borderColor: "#333", color: "#aaa", background: "transparent" }}
          onClick={() => alert(`peek: ${verdict.path}`)}
        >
          Peek code
        </button>
      </div>
    </div>
  );
}

function Metric({
  label,
  value,
  accent,
}: {
  label: string;
  value: string;
  accent?: "emerald" | "red";
}) {
  const color =
    accent === "emerald" ? "#10b981" : accent === "red" ? "#ef4444" : "#fff";
  return (
    <div className="rounded p-1" style={{ background: "#0a0a0a" }}>
      <div className="text-zinc-600">{label}</div>
      <div className="font-semibold" style={{ color }}>
        {value}
      </div>
    </div>
  );
}