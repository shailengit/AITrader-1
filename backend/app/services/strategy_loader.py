"""Load a Strategy ABC subclass instance from a strategy file path.

The harness and the Alpaca runner both resolve the active Strategy by
scanning a `.py` file for the Strategy subclass. This centralizes that
logic so the batch and deploy endpoints can consume a `strategy_path`
(the same path a harness verdict carries) directly.
"""
from __future__ import annotations

import importlib.util
import logging
import os
import sys
from typing import Optional

from app.services.strategy_base import Strategy

logger = logging.getLogger(__name__)


def load_strategy_from_path(path: str) -> Optional[Strategy]:
    """Import the module at `path` and return the first Strategy subclass instance.

    Returns None if the file cannot be imported or defines no Strategy subclass.
    """
    spec = importlib.util.spec_from_file_location(
        f"_tc_strategy_{os.path.basename(path)}", path
    )
    if spec is None or spec.loader is None:
        return None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        logger.exception("strategy import failed for %s", path)
        return None

    for name in dir(module):
        obj = getattr(module, name)
        if isinstance(obj, type) and issubclass(obj, Strategy) and obj is not Strategy:
            try:
                return obj()
            except Exception:
                logger.exception("strategy constructor failed for %s.%s", path, name)
                continue
    return None
