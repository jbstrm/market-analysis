"""Provider interface. Swap data vendors without touching analytics, tools or agents."""

from __future__ import annotations

from typing import Any, Protocol

import pandas as pd

PRICE_COLUMNS = ["open", "high", "low", "close", "volume"]


class ProviderError(RuntimeError):
    """Raised for unknown tickers, vendor errors, missing data."""


class MarketDataProvider(Protocol):
    name: str

    def prices(self, ticker: str, lookback_days: int = 800) -> pd.DataFrame:
        """Daily bars, oldest first. DatetimeIndex named 'date'; columns PRICE_COLUMNS.
        `close` must be split/dividend adjusted."""
        ...

    def profile(self, ticker: str) -> dict[str, Any]:
        """At least: name, currency, exchange, sector, shares_outstanding."""
        ...

    def fundamentals(self, ticker: str) -> dict[str, Any]:
        """{"currency": str, "periods": [ {period_end, revenue, gross_profit, operating_income,
        net_income, eps_diluted, operating_cash_flow, capex, total_debt, cash, total_equity,
        current_assets, current_liabilities}, ... ]} quarterly, newest first."""
        ...

    def news(self, ticker: str, days: int = 30) -> list[dict[str, Any]]:
        """[{published, title, source, url, summary}], newest first."""
        ...
