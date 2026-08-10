from app.services.run_viewer_generator import _build_detail_row


def test_detail_row_renders_full_trade_ledger():
    exp = {
        "key": "run-1",
        "status": "completed",
        "kpis": {"total_trades": 2, "exit_reasons": {"Time Stop": 1}},
        "summary": {"total_trades": 2},
        "trades": [
            {"ticker": "AAPL", "side": "BUY", "entry_date": "2023-04-12",
             "exit_date": "", "entry_price": 165.2, "exit_price": None,
             "return_pct": None, "pnl_dollars": None, "exit_reason": "",
             "entry_reason": "rank 2/5"},
            {"ticker": "AAPL", "side": "SELL", "entry_date": "2023-04-12",
             "exit_date": "2023-08-30", "entry_price": 165.2, "exit_price": 181.4,
             "return_pct": 9.8, "pnl_dollars": 4860.0, "exit_reason": "Time Stop",
             "entry_reason": "rank 2/5"},
        ],
    }
    html = _build_detail_row(exp)
    assert "Trade Ledger" in html
    assert "AAPL" in html
    assert "Time Stop" in html


def test_detail_row_empty_trades_no_crash():
    exp = {"key": "run-2", "status": "completed", "kpis": {"total_trades": 0},
           "summary": {"total_trades": 0}, "trades": []}
    html = _build_detail_row(exp)
    assert "No trades" in html
