import json

import pytest

from conftest import SAMPLE_DIR


@pytest.fixture(autouse=True)
def local_provider(monkeypatch):
    monkeypatch.setenv("MARKET_DATA_PROVIDER", "local")
    monkeypatch.setenv("MARKET_DATA_DIR", str(SAMPLE_DIR))
    from market_data import server

    server._provider = None
    yield server
    server._provider = None


def call(fn, *args, **kwargs):
    return json.loads(fn(*args, **kwargs))


def test_every_tool_reports_source_and_as_of(local_provider):
    s = local_provider
    for payload in [
        call(s.get_company_profile, "DEMO-A"),
        call(s.get_price_history, "DEMO-A", days=5),
        call(s.get_technicals, "DEMO-A"),
        call(s.get_risk_metrics, "DEMO-A", "DEMO-IDX"),
        call(s.get_fundamentals, "DEMO-A"),
        call(s.get_news, "DEMO-A"),
    ]:
        assert "error" not in payload, payload
        assert payload["source"].startswith("local-files")
        assert "retrieved_at" in payload


def test_price_history_is_capped(local_provider):
    payload = call(local_provider.get_price_history, "DEMO-A", days=10_000)
    assert payload["rows"] == 260
    assert payload["as_of"] == "2026-11-30"


def test_risk_metrics_reflect_synthetic_betas(local_provider):
    high = call(local_provider.get_risk_metrics, "DEMO-A", "DEMO-IDX")["risk"]["beta"]
    low = call(local_provider.get_risk_metrics, "DEMO-B", "DEMO-IDX")["risk"]["beta"]
    assert high > 1.1 and low < 0.95


def test_fundamentals_include_valuation(local_provider):
    payload = call(local_provider.get_fundamentals, "DEMO-B")
    assert payload["ratios"]["pe_ttm"] > 0
    assert payload["ratios"]["currency"] == "SEK"
    assert len(payload["quarters"]) == 8


@pytest.mark.parametrize("bad", ["NOPE", "../etc", ""])
def test_unknown_or_unsafe_ticker_returns_error_not_exception(local_provider, bad):
    payload = call(local_provider.get_technicals, bad)
    assert "error" in payload
