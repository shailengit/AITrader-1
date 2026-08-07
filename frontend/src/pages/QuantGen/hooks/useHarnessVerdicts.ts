import { useCallback, useEffect, useState } from "react";

export interface SmokeMetrics {
  return_pct: number;
  sharpe: number;
  max_dd_pct: number;
  smoke_run_at: string;
}

export interface Verdict {
  path: string;
  file_hash: string;
  status: "verified" | "failed";
  reasons: string[];
  smoke_metrics: SmokeMetrics | null;
  built_at: string;
}

interface State {
  verdicts: Verdict[];
  loading: boolean;
  error: string | null;
  refresh: () => void;
}

export function useHarnessVerdicts(): State {
  const [verdicts, setVerdicts] = useState<Verdict[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      setLoading(true);
      const res = await fetch("/api/harness/verdicts");
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = (await res.json()) as Verdict[];
      setVerdicts(data);
      setError(null);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  return { verdicts, loading, error, refresh };
}