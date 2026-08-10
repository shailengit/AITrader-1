import pytest
from dataclasses import replace
from app.services.strategy_base import RotationConfig, Strategy, Signal, ExitCheck
from app.services.parameterized_strategy import ParameterizedStrategy


class _Dummy(Strategy):
    def get_name(self) -> str:
        return "Dummy"
    def get_signals(self, as_of_date, engine):
        return []
    def should_exit(self, ticker, as_of_date, engine, side="long"):
        return ExitCheck()
    @property
    def max_holdings(self) -> int:
        return 5
    @property
    def sizing_pcts(self):
        return [0.30, 0.25, 0.20, 0.15, 0.10]
    def get_rotation_config(self) -> RotationConfig:
        return RotationConfig(take_profit=0.30, trailing_stop=0.20, time_stop_days=60)


def test_rotation_config_overrides():
    wrapped = ParameterizedStrategy(_Dummy(), {"take_profit": 0.45, "time_stop_days": 90})
    cfg = wrapped.get_rotation_config()
    assert cfg.take_profit == 0.45
    assert cfg.time_stop_days == 90
    # untouched fields keep base values
    assert cfg.trailing_stop == 0.20


def test_max_holdings_and_sizing_override():
    wrapped = ParameterizedStrategy(_Dummy(), {"max_holdings": 3, "sizing_pcts": [0.5, 0.3, 0.2]})
    assert wrapped.max_holdings == 3
    assert wrapped.sizing_pcts == [0.5, 0.3, 0.2]


def test_empty_params_delegates_to_base():
    wrapped = ParameterizedStrategy(_Dummy(), {})
    assert wrapped.max_holdings == 5
    assert wrapped.get_name() == "Dummy"
    assert wrapped.get_rotation_config().take_profit == 0.30


def test_unknown_params_ignored():
    wrapped = ParameterizedStrategy(_Dummy(), {"bogus_key": 123})
    assert wrapped.get_rotation_config().take_profit == 0.30
