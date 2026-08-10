"""End-to-end smoke: batch A (default) vs batch B (params tweak) on identical dates.

Proves the closed-loop composition: date-manifest (pinned) → batch runner → ledger →
paired A/B diff. The batch doubles as the screener (each start date is a screening date).
"""
import os
import sys
import tempfile

# Add backend/ to the path so `app` resolves regardless of cwd.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.batch_runner import run_batch
from app.services.strategies.daily_golden_cross import DailyGoldenCrossRotation
from app.services.paired_ab_diff import pair_by_start_date, compute_deltas, verdict


def main() -> None:
    END = "2024-12-31"
    out = tempfile.mkdtemp(prefix="tc_ab_")
    # Pin the date windows so batch B is apples-to-apples with batch A.
    manifest = ["2020-01-15", "2021-06-01", "2022-03-03"]

    a = run_batch(DailyGoldenCrossRotation(), {}, END, n=3,
                  manifest=manifest, out_dir=out + "/a")
    b = run_batch(DailyGoldenCrossRotation(),
                  {"take_profit": 0.40, "trailing_stop": 0.25}, END,
                  n=3, manifest=manifest, out_dir=out + "/b")

    ok_a = sum(1 for r in a["runs"] if r["status"] == "ok")
    ok_b = sum(1 for r in b["runs"] if r["status"] == "ok")
    pairs = pair_by_start_date(a["runs"], b["runs"])
    deltas = compute_deltas(pairs)
    mean = sum(d["total_return"]["delta"] for d in deltas) / len(deltas) if deltas else 0.0

    print(f"manifest dates: {a['manifest']}")
    print(f"batch A ok runs: {ok_a}/{len(a['runs'])}")
    print(f"batch B ok runs: {ok_b}/{len(b['runs'])}")
    print(f"paired windows: {len(pairs)}")
    print(f"VERDICT: {verdict(deltas)}")
    print(f"mean return delta: {mean:+.2f}%")
    print(f"ledger: {a['out_dir']}/performance-ledger.json")


if __name__ == "__main__":
    main()
