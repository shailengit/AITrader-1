import json
from pathlib import Path
from app.services.date_manifest import generate_manifest, load_manifest, save_manifest


def test_deterministic_with_seed():
    a = generate_manifest(10, "2025-12-31", min_window_days=365, seed=42)
    b = generate_manifest(10, "2025-12-31", min_window_days=365, seed=42)
    assert a == b


def test_respects_min_window_and_floor():
    dates = generate_manifest(10, "2025-12-31", min_window_days=365, start_floor="2020-01-01", seed=7)
    assert len(dates) == 10
    assert all("2020-01-01" <= d <= "2024-12-31" for d in dates)  # end - 365d
    assert dates == sorted(dates)


def test_save_and_load_roundtrip(tmp_path):
    p = tmp_path / "manifest.json"
    dates = generate_manifest(5, "2025-12-31", min_window_days=365, seed=1)
    save_manifest(p, dates, seed=1)
    assert load_manifest(p) == dates
