"""Pure invariants from strategy_lab_learnings.md.

These are imported by verifier.py and exercised directly by unit tests.
No I/O, no DB — functions take a Python source string and return a verdict.
"""

from __future__ import annotations

import ast

RULE_VERSION = "1.0"


def rotation_enabled(source: str) -> bool:
    """placeholder — real impl in Task 1.4"""
    return True