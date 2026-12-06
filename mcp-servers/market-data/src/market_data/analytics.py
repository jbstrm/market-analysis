"""Deterministic analytics. The model never computes these itself: it calls tools that run this code.

All functions are pure (DataFrame/dict in, dict out) so they are easy to unit-test.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

TRADING_DAYS = 252


def _r(x: float | None, nd: int = 4) -> float | None:
    if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))):
        return None
    return round(float(x), nd)


def _ret(close: pd.Series, n: int) -> float | None:
    if len(close) <= n:
        return None
    return close.iloc[-1] / close.iloc[-1 - n] - 1


def rsi(close: pd.Series, period: int = 14) -> float | None:
    """Wilder's RSI on closing prices."""
    if len(close) <= period:
        return None
    delta = close.diff().dropna()
    gain = delta.clip(lower=0).ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    last_gain, last_loss = gain.iloc[-1], loss.iloc[-1]
    if last_loss == 0:
        return 100.0
    return 100 - 100 / (1 + last_gain / last_loss)


def max_drawdown(close: pd.Series) -> float | None:
    if close.empty:
        return None
    running_peak = close.cummax()
    return float((close / running_peak - 1).min())


def technicals(prices: pd.DataFrame) -> dict[str, Any]:
    close = prices["close"].astype(float)
    if len(close) < 2:
        raise ValueError("Need at least 2 price points")
    last = close.iloc[-1]
    daily = close.pct_change().dropna()
    year = close.iloc[-TRADING_DAYS:]

    def sma(n: int) -> float | None:
        return close.iloc[-n:].mean() if len(close) >= n else None

    sma20, sma50, sma200 = sma(20), sma(50), sma(200)
    return {
        "last_close": _r(last, 2),
        "last_date": str(close.index[-1].date()),
        "return_1m": _r(_ret(close, 21)),
        "return_3m": _r(_ret(close, 63)),
        "return_6m": _r(_ret(close, 126)),
        "return_1y": _r(_ret(close, 252)),
        "sma_20": _r(sma20, 2),
        "sma_50": _r(sma50, 2),
        "sma_200": _r(sma200, 2),
        "price_vs_sma_50": _r(last / sma50 - 1) if sma50 else None,
        "price_vs_sma_200": _r(last / sma200 - 1) if sma200 else None,
        "golden_cross": bool(sma50 > sma200) if (sma50 and sma200) else None,
        "rsi_14": _r(rsi(close), 1),
        "volatility_20d_annualized": _r(daily.iloc[-20:].std() * math.sqrt(TRADING_DAYS)) if len(daily) >= 20 else None,
        "volatility_60d_annualized": _r(daily.iloc[-60:].std() * math.sqrt(TRADING_DAYS)) if len(daily) >= 60 else None,
        "high_52w": _r(year.max(), 2),
        "low_52w": _r(year.min(), 2),
        "pct_from_52w_high": _r(last / year.max() - 1),
        "max_drawdown_1y": _r(max_drawdown(year)),
        "avg_volume_20d": int(prices["volume"].iloc[-20:].mean()) if len(prices) >= 20 else None,
        "observations": int(len(close)),
    }


def risk_vs_benchmark(prices: pd.DataFrame, bench: pd.DataFrame, window: int = TRADING_DAYS) -> dict[str, Any]:
    joined = (
        pd.concat({"asset": prices["close"].astype(float), "bench": bench["close"].astype(float)}, axis=1, join="inner")
        .pct_change()
        .dropna()
        .iloc[-window:]
    )
    if len(joined) < 30:
        raise ValueError(f"Only {len(joined)} overlapping daily returns; need at least 30")
    cov = np.cov(joined["asset"], joined["bench"])
    beta = cov[0, 1] / cov[1, 1] if cov[1, 1] else None
    asset = joined["asset"]
    excess = asset - joined["bench"]
    return {
        "window_days": int(len(joined)),
        "beta": _r(beta, 3),
        "correlation": _r(joined["asset"].corr(joined["bench"]), 3),
        "volatility_annualized": _r(asset.std() * math.sqrt(TRADING_DAYS)),
        "benchmark_volatility_annualized": _r(joined["bench"].std() * math.sqrt(TRADING_DAYS)),
        "var_95_1d_historical": _r(float(np.percentile(asset, 5))),
        "cvar_95_1d_historical": _r(float(asset[asset <= np.percentile(asset, 5)].mean())),
        "tracking_error_annualized": _r(excess.std() * math.sqrt(TRADING_DAYS)),
        "worst_day": _r(float(asset.min())),
        "best_day": _r(float(asset.max())),
    }


def _sum(periods: list[dict], key: str, n: int = 4) -> float | None:
    vals = [p.get(key) for p in periods[:n]]
    if len(vals) < n or any(v is None for v in vals):
        return None
    return float(sum(vals))


def _div(a: float | None, b: float | None) -> float | None:
    if a is None or b in (None, 0):
        return None
    return a / b


def fundamental_ratios(fund: dict[str, Any], last_price: float, shares_outstanding: float | None) -> dict[str, Any]:
    """TTM ratios from quarterly statements (newest first) plus valuation at last_price."""
    periods = fund.get("periods", [])
    if not periods:
        raise ValueError("No fundamental periods")
    latest = periods[0]
    revenue_ttm = _sum(periods, "revenue")
    revenue_prior_ttm = _sum(periods[4:], "revenue") if len(periods) >= 8 else None
    net_income_ttm = _sum(periods, "net_income")
    fcf_ttm = None
    ocf, capex = _sum(periods, "operating_cash_flow"), _sum(periods, "capex")
    if ocf is not None and capex is not None:
        fcf_ttm = ocf - abs(capex)
    eps_ttm = _sum(periods, "eps_diluted")
    market_cap = last_price * shares_outstanding if shares_outstanding else None
    net_debt = None
    if latest.get("total_debt") is not None and latest.get("cash") is not None:
        net_debt = latest["total_debt"] - latest["cash"]
    ev = market_cap + net_debt if (market_cap is not None and net_debt is not None) else None

    return {
        "currency": fund.get("currency"),
        "latest_period_end": latest.get("period_end"),
        "periods_available": len(periods),
        "revenue_ttm": _r(revenue_ttm, 0),
        "revenue_growth_yoy_ttm": _r(_div(revenue_ttm, revenue_prior_ttm) - 1) if revenue_prior_ttm else None,
        "gross_margin_ttm": _r(_div(_sum(periods, "gross_profit"), revenue_ttm)),
        "operating_margin_ttm": _r(_div(_sum(periods, "operating_income"), revenue_ttm)),
        "net_margin_ttm": _r(_div(net_income_ttm, revenue_ttm)),
        "free_cash_flow_ttm": _r(fcf_ttm, 0),
        "fcf_margin_ttm": _r(_div(fcf_ttm, revenue_ttm)),
        "eps_diluted_ttm": _r(eps_ttm, 2),
        "market_cap": _r(market_cap, 0),
        "net_debt": _r(net_debt, 0),
        "enterprise_value": _r(ev, 0),
        "pe_ttm": _r(_div(last_price, eps_ttm), 2) if eps_ttm and eps_ttm > 0 else None,
        "ps_ttm": _r(_div(market_cap, revenue_ttm), 2),
        "ev_to_sales_ttm": _r(_div(ev, revenue_ttm), 2),
        "fcf_yield": _r(_div(fcf_ttm, market_cap)),
        "debt_to_equity": _r(_div(latest.get("total_debt"), latest.get("total_equity")), 3),
        "current_ratio": _r(_div(latest.get("current_assets"), latest.get("current_liabilities")), 3),
    }
