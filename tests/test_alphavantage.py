"""Alpha Vantage provider, offline: a fake fetch returns responses shaped like the real API
(field names taken from live demo responses), with made-up numbers."""

import json
from datetime import UTC, datetime, timedelta

import pandas as pd
import pytest

from market_data import analytics
from market_data.providers import ProviderError, provider_from_env
from market_data.providers.alphavantage import AlphaVantageProvider

QUARTERS = [str((pd.Timestamp("2026-09-30") - pd.offsets.QuarterEnd(i)).date()) for i in range(9)]


def _daily(adjusted: bool, n: int = 120):
    days = pd.bdate_range(end="2026-12-04", periods=n)
    series = {}
    for k, d in enumerate(reversed(days)):  # Alpha Vantage lists newest first
        close = 200.0 - k * 0.1
        bar = {
            "1. open": f"{close - 1:.4f}",
            "2. high": f"{close + 1:.4f}",
            "3. low": f"{close - 2:.4f}",
            "4. close": f"{close:.4f}",
        }
        if adjusted:
            bar |= {
                "5. adjusted close": f"{close / 2:.4f}",
                "6. volume": "1000000",
                "7. dividend amount": "0.0000",
                "8. split coefficient": "1.0",
            }
        else:
            bar["5. volume"] = "1000000"
        series[str(d.date())] = bar
    return {"Meta Data": {"2. Symbol": "EXMP"}, "Time Series (Daily)": series}


def _statements(fn: str):
    rows = []
    for i, end in enumerate(QUARTERS):
        base = {"fiscalDateEnding": end, "reportedCurrency": "USD"}
        if fn == "INCOME_STATEMENT":
            base |= {
                "totalRevenue": str(1000 - i * 10),
                "grossProfit": str(500 - i * 5),
                "operatingIncome": str(200 - i),
                "netIncome": str(150 - i),
                "investmentIncomeNet": "None",
            }
        elif fn == "BALANCE_SHEET":
            base |= {
                "shortLongTermDebtTotal": "4000",
                "cashAndCashEquivalentsAtCarryingValue": "1000",
                "totalShareholderEquity": "2000",
                "totalCurrentAssets": "3000",
                "totalCurrentLiabilities": "None",
            }
        else:
            base |= {"operatingCashflow": "300", "capitalExpenditures": "50"}
        rows.append(base)
    return {"symbol": "EXMP", "annualReports": [], "quarterlyReports": rows}


def _news():
    now = datetime.now(UTC)
    stamp = lambda days: (now - timedelta(days=days)).strftime("%Y%m%dT%H%M%S")  # noqa: E731
    return {
        "items": "3",
        "feed": [
            {
                "title": "Old",
                "url": "u0",
                "time_published": stamp(5),
                "summary": "s0",
                "source": "Wire",
                "ticker_sentiment": [{"ticker": "EXMP", "relevance_score": "0.9", "ticker_sentiment_label": "Neutral"}],
            },
            {
                "title": "Passing mention",
                "url": "u1",
                "time_published": stamp(1),
                "summary": "s1",
                "source": "Wire",
                "ticker_sentiment": [{"ticker": "EXMP", "relevance_score": "0.05", "ticker_sentiment_label": "Neutral"}],
            },
            {
                "title": "New",
                "url": "u2",
                "time_published": stamp(2),
                "summary": "s2",
                "source": "Wire",
                "ticker_sentiment": [{"ticker": "EXMP", "relevance_score": "0.8", "ticker_sentiment_label": "Bullish"}],
            },
        ],
    }


RESPONSES = {
    "OVERVIEW": {
        "Symbol": "EXMP",
        "Name": "Example Corp",
        "Currency": "USD",
        "Exchange": "NYSE",
        "Sector": "TECHNOLOGY",
        "Industry": "SERVICES-PREPACKAGED SOFTWARE",
        "Country": "USA",
        "SharesOutstanding": "100",
        "FiscalYearEnd": "December",
        "LatestQuarter": "2026-09-30",
    },
    "TIME_SERIES_DAILY": _daily(adjusted=False),
    "TIME_SERIES_DAILY_ADJUSTED": _daily(adjusted=True),
    "INCOME_STATEMENT": _statements("INCOME_STATEMENT"),
    "BALANCE_SHEET": _statements("BALANCE_SHEET"),
    "CASH_FLOW": _statements("CASH_FLOW"),
    "NEWS_SENTIMENT": _news(),
}


class FakeFetch:
    def __init__(self, overrides=None):
        self.calls = []
        self.overrides = overrides or {}

    def __call__(self, params):
        self.calls.append(params)
        fn = params["function"]
        return self.overrides.get(fn, RESPONSES[fn])


def make(premium=False, **overrides):
    fetch = FakeFetch(overrides)
    return AlphaVantageProvider("test-key", premium=premium, cache_ttl=60, fetch=fetch), fetch


def test_free_tier_prices_are_compact_unadjusted_and_labelled():
    p, fetch = make()
    df = p.prices("exmp")
    assert fetch.calls[0] == {"function": "TIME_SERIES_DAILY", "symbol": "EXMP", "outputsize": "compact"}
    assert list(df.columns) == ["open", "high", "low", "close", "volume"]
    assert df.index.is_monotonic_increasing and df.index.name == "date"
    assert df["close"].iloc[-1] == 200.0
    assert p.name == "alphavantage:unadjusted-100d"


def test_premium_prices_use_adjusted_close_and_scale_bars():
    p, fetch = make(premium=True)
    last = p.prices("EXMP").iloc[-1]
    assert fetch.calls[0]["function"] == "TIME_SERIES_DAILY_ADJUSTED" and fetch.calls[0]["outputsize"] == "full"
    assert last["close"] == 100.0 and last["high"] == pytest.approx(100.5)
    assert p.name == "alphavantage"


def test_profile_maps_overview():
    p, _ = make()
    assert p.profile("EXMP") == {
        "name": "Example Corp",
        "currency": "USD",
        "exchange": "NYSE",
        "sector": "Technology",
        "industry": "Services-Prepackaged Software",
        "country": "USA",
        "shares_outstanding": 100,
        "fiscal_year_end": "December",
        "latest_quarter": "2026-09-30",
    }


def test_fundamentals_join_statements_newest_first_and_feed_analytics():
    p, _ = make()
    fund = p.fundamentals("EXMP")
    q = fund["periods"][0]
    assert fund["currency"] == "USD" and len(fund["periods"]) == 9
    assert [x["period_end"] for x in fund["periods"]] == QUARTERS
    assert q["revenue"] == 1000 and q["capex"] == -50 and q["total_debt"] == 4000
    assert q["current_liabilities"] is None  # "None" stays missing, never filled in
    assert q["eps_diluted"] is None

    ratios = analytics.fundamental_ratios(fund, last_price=200.0, shares_outstanding=100)
    assert ratios["revenue_ttm"] == 1000 + 990 + 980 + 970
    assert ratios["free_cash_flow_ttm"] == 4 * (300 - 50)
    assert ratios["pe_ttm"] is None and ratios["current_ratio"] is None


def test_news_filters_by_relevance_and_sorts_newest_first():
    p, fetch = make()
    items = p.news("EXMP", days=30)
    assert [i["title"] for i in items] == ["New", "Old"]
    assert items[0]["sentiment"] == "Bullish"
    assert fetch.calls[0]["tickers"] == "EXMP" and len(fetch.calls[0]["time_from"]) == 13


def test_responses_are_cached_to_save_quota():
    p, fetch = make()
    p.profile("EXMP")
    p.profile("EXMP")
    assert len(fetch.calls) == 1


@pytest.mark.parametrize(
    "body",
    [
        {"Error Message": "Invalid API call. Please retry or visit the documentation."},
        {"Information": "We have detected your API key and our standard API rate limit is 25 requests per day."},
        {"Note": "Thank you for using Alpha Vantage!"},
    ],
)
def test_vendor_errors_become_provider_errors_and_are_not_cached(body):
    p, fetch = make(OVERVIEW=body)
    for _ in range(2):
        with pytest.raises(ProviderError, match="Alpha Vantage OVERVIEW"):
            p.profile("EXMP")
    assert len(fetch.calls) == 2


def test_unknown_symbol_and_bad_input():
    p, _ = make(OVERVIEW={}, TIME_SERIES_DAILY={})
    with pytest.raises(ProviderError):
        p.profile("NOPE")
    with pytest.raises(ProviderError):
        p.prices("NOPE")
    for bad in ["", "../etc", "A B", "x" * 30]:
        with pytest.raises(ProviderError):
            p.prices(bad)


def test_http_failure_does_not_leak_key():
    def boom(params):
        raise RuntimeError("https://www.alphavantage.co/query?apikey=test-key")

    p = AlphaVantageProvider("test-key", premium=False, fetch=boom)
    with pytest.raises(ProviderError) as exc:
        p.profile("EXMP")
    assert "test-key" not in str(exc.value)


def test_selected_from_env(monkeypatch):
    monkeypatch.setenv("MARKET_DATA_PROVIDER", "alphavantage")
    monkeypatch.setenv("MARKET_DATA_API_KEY", "k")
    monkeypatch.setenv("ALPHAVANTAGE_PREMIUM", "true")
    p = provider_from_env()
    assert isinstance(p, AlphaVantageProvider) and p.premium
    monkeypatch.delenv("MARKET_DATA_API_KEY")
    with pytest.raises(ProviderError, match="MARKET_DATA_API_KEY"):
        provider_from_env()


def test_mcp_tools_work_end_to_end(monkeypatch):
    from market_data import server

    p, _ = make()
    monkeypatch.setattr(server, "_provider", p)
    tech = json.loads(server.get_technicals("EXMP"))
    fund = json.loads(server.get_fundamentals("EXMP"))
    news = json.loads(server.get_news("EXMP"))
    assert "error" not in tech and tech["source"] == "alphavantage:unadjusted-100d"
    assert fund["ratios"]["market_cap"] == 20000
    assert news["count"] == 2
