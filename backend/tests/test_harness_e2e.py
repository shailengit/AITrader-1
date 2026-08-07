"""End-to-end harness test.

Writes a known-good and known-broken .py to a temp directory,
runs the watcher pointed at it, and asserts verdicts appear.

This test is additive — it does NOT depend on the dev server or DB.
"""

import shutil
import tempfile
import time
from pathlib import Path

from app.services.strategy_harness.store import VerdictStore
from app.services.strategy_harness.watcher import HarnessWatcher


GOOD_SOURCE = '''
class S:
    def get_name(self):
        return "Good"
    def get_signals(self, d, e):
        return []
    def should_exit(self, t, d, e, side="long"):
        from app.services.strategy_base import ExitCheck
        return ExitCheck()
    def get_rotation_config(self):
        from app.services.strategy_base import RotationConfig
        return RotationConfig(take_profit=0.30, time_stop_days=60, min_hold_days=14)
    def holding_score(self, t, d, h, st):
        if h.ret > 0.10: return 0.9
        if h.ret < -0.05: return 0.1
        return 0.5
'''

BROKEN_SOURCE = '''
class S:
    def get_name(self): return "Bad"
    def get_signals(self, d, e): return []
    def should_exit(self, t, d, e, side="long"): return None
    def holding_score(self, t, d, h, st): return 1.0
    def get_rotation_config(self):
        from app.services.strategy_base import RotationConfig
        return RotationConfig(take_profit=999.0, time_stop_days=9999, min_hold_days=3)
'''


def test_watcher_picks_up_good_file():
    tmp = Path(tempfile.mkdtemp())
    db = Path(tempfile.mkdtemp()) / "v.sqlite"
    try:
        (tmp / "good.py").write_text(GOOD_SOURCE)
        store = VerdictStore(str(db))
        w = HarnessWatcher(str(tmp), store)
        w.start()
        try:
            time.sleep(0.5)
            (tmp / "good.py").write_text(GOOD_SOURCE)
            deadline = time.time() + 3.0
            v = None
            while time.time() < deadline:
                v = store.get(str((tmp / "good.py").resolve()))
                if v is not None:
                    break
                time.sleep(0.1)
            assert v is not None, "watcher did not produce a verdict within 3s"
            assert v.status == "verified"
        finally:
            w.stop()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        db.unlink(missing_ok=True)


def test_watcher_picks_up_broken_file():
    tmp = Path(tempfile.mkdtemp())
    db = Path(tempfile.mkdtemp()) / "v.sqlite"
    try:
        (tmp / "bad.py").write_text(BROKEN_SOURCE)
        store = VerdictStore(str(db))
        w = HarnessWatcher(str(tmp), store)
        w.start()
        try:
            time.sleep(0.5)
            (tmp / "bad.py").write_text(BROKEN_SOURCE)
            deadline = time.time() + 3.0
            v = None
            while time.time() < deadline:
                v = store.get(str((tmp / "bad.py").resolve()))
                if v is not None:
                    break
                time.sleep(0.1)
            assert v is not None
            assert v.status == "failed"
            assert len(v.reasons) >= 1
        finally:
            w.stop()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        db.unlink(missing_ok=True)