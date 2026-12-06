"""Alpha Vantage (https://www.alphavantage.co/documentation/).

Settings (env):
    MARKET_DATA_PROVIDER=alphavantage
    MARKET_DATA_API_KEY=<your key>          Key Vault secret 'market-data-api-key' on Azure
    ALPHAVANTAGE_PREMIUM=false              true = adjusted daily prices with full history
    MARKET_DATA_BASE_URL=                   optional, defaults to https://www.alphavantage.co/query
    ALPHAVANTAGE_CACHE_TTL=3600             seconds to reuse identical responses in this process

Endpoints used: OVERVIEW, TIME_SERIES_DAILY[_ADJUSTED], INCOME_STATEMENT, BALANCE_SHEET,
CASH_FLOW, NEWS_SENTIMENT. One analysis of one ticker costs about 7 calls when nothing is
cached, and the free tier allows 25 calls a day. Use a premium key for a real watchlist.

Limitations, on purpose:
  - Free keys get TIME_SERIES_DAILY with `compact` output only: the last 100 bars, and
    prices that are NOT adjusted for splits or dividends. The source name then says
    "unadjusted-100d", so reports show it. Technicals that need longer history
    (SMA-200, 1y return, 52-week range) come back empty.
  - `eps_diluted` is left empty. The EARNINGS endpoint's `reportedEPS` is often the company's
    adjusted (non-GAAP) EPS, not diluted GAAP EPS, so P/E is not computed from it.
  - Symbols use Alpha Vantage's format: IBM, TSCO.LON, SHOP.TRT. Fundamentals are mainly
    available for US listings.
  - Values Alpha Vantage reports as "None" become null; nothing is filled in or estimated.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pandas as pd

from .base import PRICE_COLUMNS, ProviderError

DEFAULT_BASE_URL = "https://www.alphavantage.co/query"
MIN_NEWS_RELEVANCE = 0.3  # drop articles that only mention the ticker in passing

Fetch = Callable[[dict[str, str]], Any]


def _num(value: Any) -> float | None:
    if value in (None, "", "None", "-"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _neg(value: float | None) -> float | None:
    """Capex as a cash outflow (negative), the convention used by the sample data."""
    return -abs(value) if value is not None else None


class AlphaVantageProvider:
    def __init__(
        self,
        api_key: str | None = None,
        *,
        premium: bool | None = None,
        base_url: str | None = None,
        cache_ttl: float | None = None,
        fetch: Fetch | None = None,
    ) -> None:
        self.api_key = api_key if api_key is not None else os.environ.get("MARKET_DATA_API_KEY", "")
        if not self.api_key:
            raise ProviderError("Set MARKET_DATA_API_KEY to your Alpha Vantage API key")
        if premium is None:
            premium = os.environ.get("ALPHAVANTAGE_PREMIUM", "false").strip().lower() in ("1", "true", "yes")
        self.premium = premium
        self.base_url = base_url or os.environ.get("MARKET_DATA_BASE_URL") or DEFAULT_BASE_URL
        self.cache_ttl = cache_ttl if cache_ttl is not None else float(os.environ.get("ALPHAVANTAGE_CACHE_TTL", "3600"))
        self._fetch = fetch or self._http_fetch
        self._cache: dict[tuple, tuple[float, Any]] = {}
        self.name = "alphavantage" if premium else "alphavantage:unadjusted-100d"

    # -- transport --------------------------------------------------------------------

    def _http_fetch(self, params: dict[str, str]) -> Any:
        import httpx  # lazy: only needed when this provider is used

        resp = httpx.get(self.base_url, params={**params, "apikey": self.api_key}, timeout=30)
        resp.raise_for_status()
        return resp.json()

    def _get(self, **params: str) -> Any:
        key = tuple(sorted(params.items()))
        hit = self._cache.get(key)
        if hit and time.monotonic() - hit[0] < self.cache_ttl:
            return hit[1]
        try:
            data = self._fetch(params)
        except ProviderError:
            raise
        except Exception as exc:  # network/HTTP errors: report, never leak the key in the URL
            raise ProviderError(f"Alpha Vantage request {params.get('function')} failed: {type(exc).__name__}") from None
        if isinstance(data, dict):
            # Alpha Vantage answers HTTP 200 and puts errors, rate limits and premium-only
            # refusals in one of these keys.
            for k in ("Error Message", "Information", "Note"):
                if k in data and len(data) <= 2:
                    raise ProviderError(f"Alpha Vantage {params.get('function')}: {data[k]}")
        self._cache[key] = (time.monotonic(), data)
        return data

    @staticmethod
    def _symbol(ticker: str) -> str:
        s = ticker.strip().upper()
        if not s or len(s) > 20 or not all(c.isalnum() or c in ".-:" for c in s):
            raise ProviderError(f"Invalid ticker: {ticker!r}")
        return s

    # -- MarketDataProvider -----------------------------------------------------------

    def prices(self, ticker: str, lookback_days: int = 800) -> pd.DataFrame:
        sym = self._symbol(ticker)
        if self.premium:
            data = self._get(function="TIME_SERIES_DAILY_ADJUSTED", symbol=sym, outputsize="full")
            fields = {
                "1. open": "open",
                "2. high": "high",
                "3. low": "low",
                "4. close": "raw_close",
                "5. adjusted close": "close",
                "6. volume": "volume",
            }
        else:
            data = self._get(function="TIME_SERIES_DAILY", symbol=sym, outputsize="compact")
            fields = {"1. open": "open", "2. high": "high", "3. low": "low", "4. close": "close", "5. volume": "volume"}
        series = data.get("Time Series (Daily)") if isinstance(data, dict) else None
        if not series:
            raise ProviderError(f"Alpha Vantage has no daily prices for {sym}")
        df = pd.DataFrame.from_dict(series, orient="index").rename(columns=fields)
        df.index = pd.to_datetime(df.index)
        df.index.name = "date"
        df = df.sort_index().astype(float)
        if self.premium:
            # Scale open/high/low by the same factor as close, so the bars stay consistent.
            factor = df["close"] / df["raw_close"]
            for col in ("open", "high", "low"):
                df[col] = df[col] * factor
        cutoff = df.index.max() - timedelta(days=lookback_days)
        return df.loc[df.index >= cutoff, PRICE_COLUMNS]

    def profile(self, ticker: str) -> dict[str, Any]:
        sym = self._symbol(ticker)
        o = self._get(function="OVERVIEW", symbol=sym)
        if not isinstance(o, dict) or not o.get("Name"):
            raise ProviderError(f"Alpha Vantage has no company overview for {sym}")
        shares = _num(o.get("SharesOutstanding"))
        return {
            "name": o["Name"],
            "currency": o.get("Currency"),
            "exchange": o.get("Exchange"),
            "sector": (o.get("Sector") or "").title() or None,
            "industry": (o.get("Industry") or "").title() or None,
            "country": o.get("Country"),
            "shares_outstanding": int(shares) if shares else None,
            "fiscal_year_end": o.get("FiscalYearEnd"),
            "latest_quarter": o.get("LatestQuarter"),
        }

    def fundamentals(self, ticker: str) -> dict[str, Any]:
        sym = self._symbol(ticker)
        reports = {}
        for fn in ("INCOME_STATEMENT", "BALANCE_SHEET", "CASH_FLOW"):
            data = self._get(function=fn, symbol=sym)
            rows = data.get("quarterlyReports") if isinstance(data, dict) else None
            if not rows:
                raise ProviderError(f"Alpha Vantage has no quarterly {fn.lower()} for {sym}")
            reports[fn] = {r["fiscalDateEnding"]: r for r in rows}

        income, balance, cash = reports["INCOME_STATEMENT"], reports["BALANCE_SHEET"], reports["CASH_FLOW"]
        currency = next(iter(income.values())).get("reportedCurrency")
        periods = []
        for end in sorted(income, reverse=True):  # newest first; only quarters with an income statement
            i, b, c = income[end], balance.get(end, {}), cash.get(end, {})
            periods.append(
                {
                    "period_end": end,
                    "revenue": _num(i.get("totalRevenue")),
                    "gross_profit": _num(i.get("grossProfit")),
                    "operating_income": _num(i.get("operatingIncome")),
                    "net_income": _num(i.get("netIncome")),
                    "eps_diluted": None,  # see module docstring
                    "operating_cash_flow": _num(c.get("operatingCashflow")),
                    "capex": _neg(_num(c.get("capitalExpenditures"))),
                    "total_debt": _num(b.get("shortLongTermDebtTotal")),
                    "cash": _num(b.get("cashAndCashEquivalentsAtCarryingValue")),
                    "total_equity": _num(b.get("totalShareholderEquity")),
                    "current_assets": _num(b.get("totalCurrentAssets")),
                    "current_liabilities": _num(b.get("totalCurrentLiabilities")),
                }
            )
        return {"currency": currency, "periods": periods}

    def news(self, ticker: str, days: int = 30) -> list[dict[str, Any]]:
        sym = self._symbol(ticker)
        since = (datetime.now(UTC) - timedelta(days=days)).strftime("%Y%m%dT%H%M")
        data = self._get(function="NEWS_SENTIMENT", tickers=sym, time_from=since, sort="LATEST", limit="50")
        items = []
        for f in data.get("feed", []) if isinstance(data, dict) else []:
            mention = next((t for t in f.get("ticker_sentiment", []) if t.get("ticker", "").upper() == sym), None)
            if mention is None or (_num(mention.get("relevance_score")) or 0) < MIN_NEWS_RELEVANCE:
                continue
            try:
                published = datetime.strptime(f["time_published"], "%Y%m%dT%H%M%S").isoformat()
            except (KeyError, ValueError):
                continue
            items.append(
                {
                    "published": published,
                    "title": f.get("title"),
                    "source": f.get("source"),
                    "url": f.get("url"),
                    "summary": f.get("summary"),
                    "sentiment": mention.get("ticker_sentiment_label"),
                }
            )
        return sorted(items, key=lambda i: i["published"], reverse=True)
