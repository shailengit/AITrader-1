"""Compare two batches (identical start dates) to judge a params change."""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

_METRICS = ("total_return", "sharpe", "max_drawdown", "win_rate", "profit_factor")


def pair_by_start_date(runs_a: List[Dict], runs_b: List[Dict]) -> List[Tuple[Dict, Dict]]:
    by_date_b = {r["start_date"]: r for r in runs_b}
    pairs = []
    for ra in runs_a:
        rb = by_date_b.get(ra["start_date"])
        if rb is not None:
            pairs.append((ra, rb))
    return pairs


def _num(summary: Optional[Dict], key: str) -> float:
    v = summary.get(key) if summary else None
    return float(v) if isinstance(v, (int, float)) else 0.0


def compute_deltas(pairs: List[Tuple[Dict, Dict]]) -> List[Dict]:
    out = []
    for ra, rb in pairs:
        # Skip windows where either run errored (summary is None) — pairing a
        # failed window against 0 would fake a delta.
        if ra.get("summary") is None or rb.get("summary") is None:
            continue
        row = {"start_date": ra["start_date"]}
        for m in _METRICS:
            before = _num(ra["summary"], m)
            after = _num(rb["summary"], m)
            row[m] = {"before": before, "after": after, "delta": round(after - before, 4)}
        out.append(row)
    return out


def verdict(deltas: List[Dict], metric: str = "total_return") -> str:
    vals = [d[metric]["delta"] for d in deltas]
    mean = sum(vals) / len(vals) if vals else 0.0
    return "IMPROVED" if mean > 0 else "NO_IMPROVEMENT"


def _escape(s: str) -> str:
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def render_html(deltas: List[Dict], runs_a: List[Dict], runs_b: List[Dict]) -> str:
    v = verdict(deltas)
    helped = sum(1 for d in deltas if d["total_return"]["delta"] > 0)
    hurt = sum(1 for d in deltas if d["total_return"]["delta"] < 0)
    mean_delta = sum(d["total_return"]["delta"] for d in deltas) / len(deltas) if deltas else 0.0
    rows = ""
    for d in deltas:
        r = d["total_return"]
        color = "#10B981" if r["delta"] > 0 else "#EF4444"
        rows += (
            f"<tr><td>{_escape(d['start_date'])}</td>"
            f"<td>{r['before']:.2f}%</td><td>{r['after']:.2f}%</td>"
            f"<td style='color:{color}'>{r['delta']:+.2f}%</td></tr>"
        )
    badge = "✅ IMPROVED" if v == "IMPROVED" else "❌ NO IMPROVEMENT"
    return f"""<!doctype html><html><head><meta charset="utf-8">
<title>Paired A/B Diff</title><style>
body{{font-family:-apple-system,sans-serif;background:#0a0a0a;color:#fff;padding:24px;}}
table{{border-collapse:collapse;width:100%;font-size:13px;}}
td,th{{border:1px solid #2a2a2a;padding:6px 10px;text-align:left;}}
h1{{font-size:22px;}}</style></head><body>
<h1>Paired A/B Diff <span>{badge}</span></h1>
<p>Windows: {len(deltas)} · Helped: {helped} · Hurt: {hurt} · Mean return Δ: {mean_delta:+.2f}%</p>
<table><thead><tr><th>Start</th><th>Before</th><th>After</th><th>Δ</th></tr></thead>
<tbody>{rows}</tbody></table></body></html>"""


def render_json(deltas: List[Dict], verdict_str: str) -> Dict:
    return {
        "verdict": verdict_str,
        "windows": len(deltas),
        "mean_delta": round(sum(d["total_return"]["delta"] for d in deltas) / len(deltas), 4) if deltas else 0.0,
        "deltas": deltas,
    }
