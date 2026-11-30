"""fetch_eia against a fake HTTP session. No network, no real API key."""

from __future__ import annotations

import pytest
import requests

from main import EiaError, fetch_eia, make_session, resolve_window

KEY = "SECRET-KEY-123"
WINDOW = resolve_window("2024-01-01T00", "2024-01-03T00")


class FakeResponse:
    def __init__(self, status: int, body: dict | None = None):
        self.status_code = status
        self._body = body or {}

    def json(self) -> dict:
        return self._body


class FakeSession:
    """Serves canned pages in order and records the params of every call."""

    def __init__(self, responses: list[FakeResponse]):
        self.responses = list(responses)
        self.calls: list[dict] = []

    def get(self, url: str, params: dict, timeout: float) -> FakeResponse:
        self.calls.append(params)
        return self.responses.pop(0)


def page(total: int, n: int, start: int = 0) -> FakeResponse:
    rows = [
        {"period": "2024-01-01T00", "respondent": "ERCO", "value": str(i)}
        for i in range(start, start + n)
    ]
    return FakeResponse(200, {"response": {"total": str(total), "data": rows}})


def test_sends_end_one_hour_early_because_eia_end_is_inclusive():
    session = FakeSession([page(total=1, n=1)])
    fetch_eia(WINDOW, KEY, session=session)
    params = session.calls[0]
    assert params["start"] == "2024-01-01T00"
    assert params["end"] == "2024-01-02T23"
    assert params["frequency"] == "hourly"


def test_sorts_results_so_offset_paging_is_stable():
    session = FakeSession([page(total=1, n=1)])
    fetch_eia(WINDOW, KEY, session=session)
    params = session.calls[0]
    assert params["sort[0][column]"] == "period"
    assert params["sort[1][column]"] == "respondent"
    assert params["sort[2][column]"] == "type"


def test_pages_with_offset_until_total_is_reached():
    session = FakeSession([page(7, 3, 0), page(7, 3, 3), page(7, 1, 6)])
    rows = fetch_eia(WINDOW, KEY, session=session, page_size=3)
    assert [r["value"] for r in rows] == [str(i) for i in range(7)]
    assert [c["offset"] for c in session.calls] == [0, 3, 6]
    assert all(c["length"] == 3 for c in session.calls)


def test_stops_on_an_empty_page_even_if_total_says_more():
    session = FakeSession([page(10, 3, 0), page(10, 0)])
    rows = fetch_eia(WINDOW, KEY, session=session, page_size=3)
    assert len(rows) == 3
    assert len(session.calls) == 2


def test_error_message_does_not_leak_the_api_key():
    session = FakeSession([FakeResponse(403, {"error": f"bad key {KEY}"})])
    with pytest.raises(EiaError) as exc:
        fetch_eia(WINDOW, KEY, session=session)
    assert "403" in str(exc.value)
    assert KEY not in str(exc.value)


def test_network_error_does_not_leak_the_api_key():
    class BrokenSession:
        def get(self, url, params, timeout):
            raise requests.ConnectionError(f"Max retries exceeded with url: {url}?api_key={KEY}")

    with pytest.raises(EiaError) as exc:
        fetch_eia(WINDOW, KEY, session=BrokenSession())
    assert KEY not in str(exc.value)
    assert exc.value.__cause__ is None  # chained exception would print the key in tracebacks
    assert exc.value.__suppress_context__


def test_session_retries_rate_limits_and_server_errors():
    session = make_session()
    retry = session.get_adapter("https://api.eia.gov").max_retries
    assert retry.total >= 3
    assert {429, 500, 502, 503, 504} <= set(retry.status_forcelist)
    assert retry.backoff_factor > 0
    assert isinstance(session, requests.Session)
