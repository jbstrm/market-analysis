"""Reads data from a folder. Used for local development, tests, evals and offline demos.

Layout (one folder per ticker):
    <root>/<TICKER>/prices.csv          date,open,high,low,close,volume
    <root>/<TICKER>/profile.json
    <root>/<TICKER>/fundamentals.json
    <root>/<TICKER>/news.json

The bundled data/sample set is SYNTHETIC (tickers DEMO-A, DEMO-B, DEMO-IDX) so the
whole stack runs with no vendor account. You can also drop real exports in here.
"""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from .base import PRICE_COLUMNS, ProviderError


class LocalFileProvider:
    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.name = f"local-files:{self.root.name}"

    def _dir(self, ticker: str) -> Path:
        safe = ticker.strip().upper()
        if not safe or "/" in safe or ".." in safe:
            raise ProviderError(f"Invalid ticker: {ticker!r}")
        path = self.root / safe
        if not path.is_dir():
            known = sorted(p.name for p in self.root.iterdir() if p.is_dir()) if self.root.exists() else []
            raise ProviderError(f"Unknown ticker {safe}. Available: {', '.join(known) or 'none'}")
        return path

    def _json(self, ticker: str, name: str) -> Any:
        path = self._dir(ticker) / name
        if not path.exists():
            raise ProviderError(f"No {name} for {ticker}")
        return json.loads(path.read_text())

    def prices(self, ticker: str, lookback_days: int = 800) -> pd.DataFrame:
        df = pd.read_csv(self._dir(ticker) / "prices.csv", parse_dates=["date"]).set_index("date").sort_index()
        cutoff = df.index.max() - timedelta(days=lookback_days)
        return df.loc[df.index >= cutoff, PRICE_COLUMNS]

    def profile(self, ticker: str) -> dict[str, Any]:
        return self._json(ticker, "profile.json")

    def fundamentals(self, ticker: str) -> dict[str, Any]:
        return self._json(ticker, "fundamentals.json")

    def news(self, ticker: str, days: int = 30) -> list[dict[str, Any]]:
        items = self._json(ticker, "news.json")
        if not items:
            return []
        latest = max(pd.Timestamp(i["published"]) for i in items)
        cutoff = latest - timedelta(days=days)
        return sorted(
            (i for i in items if pd.Timestamp(i["published"]) >= cutoff),
            key=lambda i: i["published"],
            reverse=True,
        )
