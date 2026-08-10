import os
from app.services.strategy_loader import load_strategy_from_path
from app.services.strategy_base import Strategy

HERE = os.path.dirname(__file__)
STRATEGY_PATH = os.path.join(HERE, "..", "app", "services", "strategies", "daily_golden_cross.py")


def test_loads_strategy_subclass():
    strat = load_strategy_from_path(os.path.realpath(STRATEGY_PATH))
    assert strat is not None
    assert isinstance(strat, Strategy)
    assert strat.get_name()


def test_missing_file_returns_none():
    assert load_strategy_from_path("/nonexistent/path.py") is None
