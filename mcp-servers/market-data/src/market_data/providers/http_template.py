"""Template for a real market-data vendor.

Copy this file (e.g. to `myvendor.py`), implement the four methods against your
vendor's REST API, and register it in providers/__init__.py. Keep vendor-specific
field names INSIDE this module: everything it returns must match base.py, so the
analytics, MCP tools, prompts and evals keep working unchanged.

Things to check before picking a vendor for Nordic stocks:
  - Coverage of Nasdaq Stockholm / Nordic tickers and the symbol format (e.g. VOLV-B.ST)
  - Adjusted prices (splits + dividends)
  - Quarterly fundamentals for non-US issuers (IFRS)
  - Licence terms: may the data be fed to an LLM and stored in reports?
"""

from __future__ import annotations

import os
from typing import Any

import pandas as pd

from .base import ProviderError


class HttpVendorProvider:
    name = "my-vendor"  # shown to the model and in reports as the data source

    def __init__(self) -> None:
        self.base_url = os.environ.get("MARKET_DATA_BASE_URL", "")
        # Injected by the platform: Key Vault reference on Azure, .env locally.
        self.api_key = os.environ.get("MARKET_DATA_API_KEY", "")
        if not self.base_url or not self.api_key:
            raise ProviderError("Set MARKET_DATA_BASE_URL and MARKET_DATA_API_KEY for the HTTP provider")

    def _get(self, path: str, **params: Any) -> Any:
        import httpx  # lazy: only needed when this provider is used

        resp = httpx.get(
            f"{self.base_url.rstrip('/')}/{path.lstrip('/')}",
            params={**params, "apikey": self.api_key},  # TODO: vendor's auth scheme
            timeout=30,
        )
        if resp.status_code == 404:
            raise ProviderError(f"Vendor has no data for {path}")
        resp.raise_for_status()
        return resp.json()

    def prices(self, ticker: str, lookback_days: int = 800) -> pd.DataFrame:
        raise NotImplementedError("TODO: map vendor daily bars to columns open, high, low, close(adjusted), volume")

    def profile(self, ticker: str) -> dict[str, Any]:
        raise NotImplementedError("TODO: name, currency, exchange, sector, shares_outstanding")

    def fundamentals(self, ticker: str) -> dict[str, Any]:
        raise NotImplementedError("TODO: quarterly periods, newest first, keys as in base.py")

    def news(self, ticker: str, days: int = 30) -> list[dict[str, Any]]:
        raise NotImplementedError("TODO: published, title, source, url, summary")
