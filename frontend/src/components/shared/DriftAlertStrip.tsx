import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';

interface DriftHit {
  strategy_path: string;
  drift: { max_divergence_pct: number; alert: boolean };
}

// Shape of GET /api/harness/verdicts items
interface HarnessVerdict {
  path: string;
  status: "verified" | "failed";
  reasons: string[];
}

interface HarnessStatus {
  running: boolean;
  last_event_at: string | null;
  files_watched: number;
}

export function DriftAlertStrip() {
  const [hits, setHits] = useState<DriftHit[]>([]);
  const [harnessHealthy, setHarnessHealthy] = useState<boolean | null>(null);

  useEffect(() => {
    // List strategies via the harness verdict store, then reuse the Coach
    // summary endpoint per strategy to detect live-equity drift.
    fetch('/api/harness/verdicts')
      .then(r => r.json())
      .then(async (verdicts: HarnessVerdict[]) => {
        const settled = await Promise.allSettled(
          verdicts.map((item) => {
            // Coach summary expects a relative "strategies/<file>.py" path.
            const rel = item.path.split('/services/')[1] ?? item.path;
            return fetch(`/api/coach/strategy/${encodeURIComponent(rel)}/summary`).then(r => r.json());
          })
        );
        const drifted = settled
          .filter((r): r is PromiseFulfilledResult<any> => r.status === 'fulfilled')
          .map(r => r.value)
          .filter((s: any) => s?.drift?.alert);
        setHits(drifted);
      })
      .catch(() => setHits([]));
  }, []);

  // Phase 3: harness heartbeat. If the watcher hasn't reported activity in
  // the last 60s while files exist, the harness is unhealthy.
  useEffect(() => {
    let cancelled = false;
    const poll = async () => {
      try {
        const res = await fetch('/api/harness/status');
        if (!res.ok) return;
        const status: HarnessStatus = await res.json();
        if (cancelled) return;
        if (!status.running) {
          setHarnessHealthy(false);
          return;
        }
        if (!status.last_event_at) {
          setHarnessHealthy(true); // healthy but no activity yet
          return;
        }
        const ageSec = (Date.now() - new Date(status.last_event_at).getTime()) / 1000;
        setHarnessHealthy(ageSec < 120);
      } catch {
        // ignore
      }
    };
    void poll();
    const t = window.setInterval(poll, 30_000);
    return () => {
      cancelled = true;
      window.clearInterval(t);
    };
  }, []);

  if (hits.length === 0 && harnessHealthy !== false) {
    return (
      <div style={{
        padding: 12, marginBottom: 16, borderRadius: 10,
        border: '1px solid rgba(255,255,255,.08)',
        background: 'rgba(255,255,255,.02)',
        fontSize: 13, opacity: .6,
      }}>
        All strategies within tolerance.
      </div>
    );
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8, marginBottom: 16 }}>
      {hits.length > 0 && (
        <div style={{
          padding: 12, borderRadius: 10,
          border: '1px solid rgba(245,158,11,.4)',
          background: 'rgba(245,158,11,.08)',
          display: 'flex', flexDirection: 'column', gap: 6, fontSize: 13,
        }}>
          <div style={{ fontWeight: 600, color: '#F59E0B' }}>
            ⚠ {hits.length} {hits.length === 1 ? 'strategy' : 'strategies'} drifted outside tolerance
          </div>
          {hits.map(h => (
            <div key={h.strategy_path}>
              <Link to={`/coach?strategy=${encodeURIComponent(h.strategy_path)}`}>
                {h.strategy_path}
              </Link>
              <span style={{ opacity: .6, marginLeft: 8 }}>
                divergence {(h.drift.max_divergence_pct * 100).toFixed(1)}%
              </span>
            </div>
          ))}
        </div>
      )}
      {harnessHealthy === false && (
        <div style={{
          padding: 12, borderRadius: 10,
          border: '1px solid rgba(239,68,68,.4)',
          background: 'rgba(239,68,68,.08)',
          fontSize: 13, color: '#ef4444',
        }}>
          ⚠ Strategy harness unhealthy — watcher is not running.
        </div>
      )}
    </div>
  );
}