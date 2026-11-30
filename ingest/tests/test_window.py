from datetime import UTC, datetime

import pytest

from main import resolve_window

NOW = datetime(2026, 11, 30, 14, 37, 12, tzinfo=UTC)


def test_default_window_is_trailing_48_hours_on_the_hour():
    w = resolve_window(None, None, now=NOW)
    assert w.end == datetime(2026, 11, 30, 14, tzinfo=UTC)
    assert w.start == datetime(2026, 11, 28, 14, tzinfo=UTC)


def test_explicit_window_for_backfill():
    w = resolve_window("2024-01-01T00", "2024-02-01T00")
    assert w.start == datetime(2024, 1, 1, tzinfo=UTC)
    assert w.end == datetime(2024, 2, 1, tzinfo=UTC)


def test_start_must_be_before_end():
    with pytest.raises(ValueError):
        resolve_window("2024-02-01T00", "2024-01-01T00")


def test_same_window_gives_same_path():
    # Idempotency: a rerun overwrites the same object instead of adding one.
    a = resolve_window("2024-01-01T00", "2024-01-03T00")
    b = resolve_window("2024-01-01T00:59", "2024-01-03T00:10")
    assert a.object_path() == b.object_path()
    assert a.object_path() == "raw/eia/dt=2024-01-01/20240101T00_20240103T00.json"
