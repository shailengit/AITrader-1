"""Verify BUY trade records carry an `entry_reason` (rank + score at entry)."""
import pandas as pd
from unittest.mock import patch

from app.services.strategy_base import Strategy, Signal, ExitCheck
from app.services.strategy_backtest_adapter import StrategyBacktestAdapter

CALENDAR = pd.DataFrame({
    "Date": pd.to_datetime(["2023-01-03", "2023-01-04", "2023-01-05"]),
    "Close": [100.0, 101.0, 102.0],
})

# price_cache keyed by lowercase ticker -> {date: close}
PRICES = {
    "aapl": {"2023-01-03": 100.0, "2023-01-04": 101.0, "2023-01-05": 102.0},
    "msft": {"2023-01-03": 200.0, "2023-01-04": 202.0, "2023-01-05": 204.0},
}


class _TwoSig(Strategy):
    def get_name(self):
        return "TwoSig"

    def get_signals(self, as_of_date, engine):
        return [
            Signal(ticker="AAPL", score=0.9, price=100.0),
            Signal(ticker="MSFT", score=0.8, price=200.0),
        ]

    def should_exit(self, ticker, as_of_date, engine, side="long"):
        return ExitCheck()

    @property
    def max_holdings(self):
        return 2

    @property
    def sizing_pcts(self):
        return [0.6, 0.4]


@patch("pandas.read_sql", return_value=CALENDAR)
@patch("app.services.strategy_backtest_adapter.db_engine.connect")
def test_buy_trade_has_entry_reason(mock_connect, mock_read_sql):
    mock_connect.return_value.__enter__.return_value = object()  # non-None conn
    adapter = StrategyBacktestAdapter(_TwoSig())
    res = adapter.run(
        as_of="2023-01-03",
        end="2023-01-05",
        capital=100_000,
        price_cache=PRICES,
    )
    buys = [t for t in res["trades"] if t.get("side") == "BUY"]
    assert len(buys) == 2, f"expected 2 buys, got {len(buys)}"
    assert buys[0]["entry_reason"].startswith("rank 1/")
    assert buys[1]["entry_reason"].startswith("rank 2/")
