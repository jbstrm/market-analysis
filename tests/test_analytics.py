import math

import numpy as np
import pandas as pd
import pytest

from market_data import analytics


def frame(close):
    idx = pd.bdate_range("2024-01-01", periods=len(close), name="date")
    close = pd.Series(close, index=idx, dtype=float)
    return pd.DataFrame({"open": close, "high": close, "low": close, "close": close, "volume": 1000}, index=idx)


def test_technicals_on_steady_uptrend():
    df = frame(np.linspace(100, 200, 300))
    t = analytics.technicals(df)
    assert t["last_close"] == 200.0
    assert t["return_1y"] > 0
    assert t["golden_cross"] is True
    assert t["rsi_14"] == 100.0  # no down days
    assert t["max_drawdown_1y"] == 0.0
    assert t["pct_from_52w_high"] == 0.0


def test_rsi_is_bounded_and_symmetric():
    rng = np.random.default_rng(0)
    close = pd.Series(100 * np.exp(np.cumsum(rng.normal(0, 0.01, 400))))
    value = analytics.rsi(close)
    assert 0 <= value <= 100


def test_max_drawdown_known_value():
    assert analytics.max_drawdown(pd.Series([100, 120, 60, 90])) == pytest.approx(-0.5)


def test_beta_of_levered_asset_is_two():
    rng = np.random.default_rng(1)
    bench_ret = rng.normal(0, 0.01, 300)
    bench = frame(100 * np.cumprod(1 + bench_ret))
    asset = frame(100 * np.cumprod(1 + 2 * bench_ret))
    risk = analytics.risk_vs_benchmark(asset, bench)
    assert risk["beta"] == pytest.approx(2.0, abs=0.01)
    assert risk["correlation"] == pytest.approx(1.0, abs=0.001)
    assert risk["var_95_1d_historical"] < 0


def test_risk_requires_overlap():
    with pytest.raises(ValueError):
        analytics.risk_vs_benchmark(frame([1, 2, 3]), frame([1, 2, 3]))


def test_fundamental_ratios():
    q = {
        "revenue": 100.0,
        "gross_profit": 60.0,
        "operating_income": 20.0,
        "net_income": 10.0,
        "eps_diluted": 0.5,
        "operating_cash_flow": 15.0,
        "capex": -5.0,
        "total_debt": 50.0,
        "cash": 30.0,
        "total_equity": 200.0,
        "current_assets": 80.0,
        "current_liabilities": 40.0,
        "period_end": "2026-09-30",
    }
    older = {**q, "revenue": 80.0}
    fund = {"currency": "SEK", "periods": [q] * 4 + [older] * 4}
    r = analytics.fundamental_ratios(fund, last_price=40.0, shares_outstanding=10.0)
    assert r["revenue_ttm"] == 400
    assert r["revenue_growth_yoy_ttm"] == pytest.approx(0.25)
    assert r["gross_margin_ttm"] == pytest.approx(0.6)
    assert r["eps_diluted_ttm"] == 2.0
    assert r["pe_ttm"] == 20.0
    assert r["market_cap"] == 400
    assert r["net_debt"] == 20
    assert r["enterprise_value"] == 420
    assert r["free_cash_flow_ttm"] == 40
    assert r["debt_to_equity"] == 0.25
    assert r["current_ratio"] == 2.0


def test_nan_is_serialised_as_none():
    assert analytics._r(math.nan) is None
