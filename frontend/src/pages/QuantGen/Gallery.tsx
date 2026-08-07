import { useCallback } from "react";
import { VerdictCard } from "../../components/harness/VerdictCard";
import { useHarnessEvents } from "./hooks/useHarnessEvents";
import { useHarnessVerdicts } from "./hooks/useHarnessVerdicts";

export default function Gallery() {
  const { verdicts, loading, error, refresh } = useHarnessVerdicts();

  const onChange = useCallback(
    (_path: string) => {
      void refresh();
    },
    [refresh],
  );
  useHarnessEvents(onChange);

  const verified = verdicts.filter((v) => v.status === "verified");
  const failed = verdicts.filter((v) => v.status === "failed");

  return (
    <div className="p-6 space-y-6">
      <div className="flex items-baseline justify-between">
        <h1 className="text-2xl font-bold">Your strategies</h1>
        <div className="text-xs text-zinc-500">
          {verdicts.length} total · {verified.length} verified
        </div>
      </div>

      <div
        className="rounded-xl p-4 text-sm"
        style={{
          background: "rgba(16,185,129,.06)",
          border: "1px dashed rgba(16,185,129,.3)",
          color: "#10b981",
        }}
      >
        💡 Want a new strategy? Open the AI Terminal (top bar) and ask Claude Code.
        Successful builds appear here automatically.
      </div>

      {loading && <div className="text-sm text-zinc-500">Loading verdicts…</div>}

      {error && (
        <div className="text-sm text-red-400">
          Failed to load verdicts: {error}
        </div>
      )}

      {!loading && verdicts.length === 0 && (
        <div className="text-sm text-zinc-500">
          No strategies yet. The harness is watching
          <code className="mx-1 px-1 rounded bg-zinc-800">
            backend/app/services/strategies/
          </code>
          — save a file there to see it appear.
        </div>
      )}

      {verified.length > 0 && (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
          {verified.map((v) => (
            <VerdictCard key={v.path} verdict={v} />
          ))}
        </div>
      )}

      {failed.length > 0 && (
        <>
          <div className="text-xs uppercase tracking-wider text-zinc-500">
            Needs attention ({failed.length})
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
            {failed.map((v) => (
              <VerdictCard key={v.path} verdict={v} />
            ))}
          </div>
        </>
      )}
    </div>
  );
}