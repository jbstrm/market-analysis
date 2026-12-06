"""Pick the data provider from MARKET_DATA_PROVIDER (default: local sample data)."""

from __future__ import annotations

import os
from pathlib import Path

from .base import MarketDataProvider, ProviderError
from .local_files import LocalFileProvider

__all__ = ["MarketDataProvider", "ProviderError", "provider_from_env"]


def provider_from_env() -> MarketDataProvider:
    kind = os.environ.get("MARKET_DATA_PROVIDER", "local").lower()
    if kind == "local":
        default_root = Path(__file__).resolve().parents[5] / "data" / "sample"
        return LocalFileProvider(os.environ.get("MARKET_DATA_DIR", str(default_root)))
    if kind == "http":
        from .http_template import HttpVendorProvider

        return HttpVendorProvider()
    if kind == "alphavantage":
        from .alphavantage import AlphaVantageProvider

        return AlphaVantageProvider()
    raise ProviderError(f"Unknown MARKET_DATA_PROVIDER={kind!r} (expected 'local', 'alphavantage' or 'http')")
