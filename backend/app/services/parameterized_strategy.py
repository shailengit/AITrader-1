"""Wrap a Strategy so a params dict overrides config without editing code.

The batch runner uses this so batch B can differ from batch A purely via
`params.json` — the strategy file itself is unchanged.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Any, Dict, List

from app.services.strategy_base import RotationConfig, Strategy

# Strategy-level knobs the wrapper recognizes beyond RotationConfig fields.
_STRATEGY_KNOBS = {"max_holdings", "sizing_pcts"}


class ParameterizedStrategy:
    """Delegates all Strategy methods to a base instance, overriding config knobs."""

    def __init__(self, strategy: Strategy, params: Dict[str, Any]):
        self._base = strategy
        self._params = params or {}

    def get_rotation_config(self) -> RotationConfig:
        cfg = self._base.get_rotation_config()
        rc_fields = RotationConfig.__dataclass_fields__
        rc_overrides = {k: v for k, v in self._params.items() if k in rc_fields}
        return replace(cfg, **rc_overrides) if rc_overrides else cfg

    @property
    def max_holdings(self) -> int:
        return self._params.get("max_holdings", self._base.max_holdings)

    @property
    def sizing_pcts(self) -> List[float]:
        return self._params.get("sizing_pcts", self._base.sizing_pcts)

    def __getattr__(self, name: str):
        # Called only when normal lookup fails; delegate everything else.
        return getattr(self._base, name)
