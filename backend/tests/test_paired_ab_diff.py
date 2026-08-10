from app.services.paired_ab_diff import pair_by_start_date, compute_deltas, verdict, render_json

A = [
    {"start_date": "2020-01-15", "summary": {"total_return": 10.0, "sharpe": 1.2}},
    {"start_date": "2021-06-01", "summary": {"total_return": 5.0, "sharpe": 0.9}},
]
B = [
    {"start_date": "2020-01-15", "summary": {"total_return": 14.0, "sharpe": 1.5}},
    {"start_date": "2021-06-01", "summary": {"total_return": 3.0, "sharpe": 0.7}},
]


def test_pair_by_start_date_1to1():
    pairs = pair_by_start_date(A, B)
    assert len(pairs) == 2
    assert all(p[0]["start_date"] == p[1]["start_date"] for p in pairs)


def test_compute_deltas_and_verdict():
    deltas = compute_deltas(pair_by_start_date(A, B))
    assert deltas[0]["total_return"]["delta"] == 4.0
    assert verdict(deltas) == "IMPROVED"  # mean delta = (4.0 + -2.0)/2 = 1.0 > 0


def test_verdict_no_improvement():
    flat = [
        {"start_date": "2020-01-15", "total_return": {"delta": -1.0}},
        {"start_date": "2021-06-01", "total_return": {"delta": 0.5}},
    ]
    assert verdict(flat) == "NO_IMPROVEMENT"  # mean delta = -0.25


def test_render_json_shape():
    deltas = compute_deltas(pair_by_start_date(A, B))
    j = render_json(deltas, verdict(deltas))
    assert j["verdict"] in ("IMPROVED", "NO_IMPROVEMENT")
    assert "mean_delta" in j


def test_compute_deltas_skips_error_windows():
    # A run whose summary is None (error window) is paired but must be skipped.
    C = [{"start_date": "2020-01-15", "summary": None},
         {"start_date": "2021-06-01", "summary": {"total_return": 5.0}}]
    D = [{"start_date": "2020-01-15", "summary": {"total_return": 14.0}},
         {"start_date": "2021-06-01", "summary": {"total_return": 3.0}}]
    deltas = compute_deltas(pair_by_start_date(C, D))
    assert len(deltas) == 1  # only the healthy window survives
    assert deltas[0]["start_date"] == "2021-06-01"
