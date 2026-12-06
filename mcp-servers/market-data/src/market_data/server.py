"""Market-data MCP server.

Every tool response is JSON and carries `source` and `as_of`, so the agent can cite
provenance for every number. Tools are read-only by design: there is no order entry.

Run:
    python -m market_data.server                      # stdio (spawned by the agent locally)
    MCP_TRANSPORT=http python -m market_data.server   # streamable HTTP on :8000/mcp (containers)
"""

from __future__ import annotations

import json
import logging
import os
from datetime import UTC, datetime
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from . import analytics
from .providers import ProviderError, provider_from_env

log = logging.getLogger("market_data")

server = MCPServer(
    name="market-data",
    instructions=(
        "Read-only market data and deterministic analytics. Use these numbers verbatim; "
        "do not recompute them by hand. Cite `source` and `as_of` for every figure."
    ),
)
_provider = None


def provider():
    global _provider
    if _provider is None:
        _provider = provider_from_env()
    return _provider


def _envelope(ticker: str, payload: dict[str, Any], as_of: str | None = None) -> str:
    return json.dumps(
        {
            "ticker": ticker.upper(),
            "source": provider().name,
            "as_of": as_of,
            "retrieved_at": datetime.now(UTC).isoformat(timespec="seconds"),
            **payload,
        },
        default=str,
    )


def _error(ticker: str, exc: Exception) -> str:
    return json.dumps({"ticker": ticker.upper(), "error": str(exc)})


@server.tool()
def get_company_profile(ticker: str) -> str:
    """Company name, exchange, currency, sector and shares outstanding."""
    try:
        return _envelope(ticker, {"profile": provider().profile(ticker)})
    except (ProviderError, ValueError) as exc:
        return _error(ticker, exc)


@server.tool()
def get_price_history(ticker: str, days: int = 60) -> str:
    """Recent daily OHLCV bars as CSV (max 260 rows). For analysis prefer get_technicals."""
    try:
        df = provider().prices(ticker).tail(max(1, min(days, 260)))
        return _envelope(ticker, {"rows": len(df), "csv": df.round(4).to_csv()}, as_of=str(df.index[-1].date()))
    except (ProviderError, ValueError) as exc:
        return _error(ticker, exc)


@server.tool()
def get_technicals(ticker: str) -> str:
    """Trend, momentum and volatility: returns 1m-1y, SMA 20/50/200, RSI-14, realized vol,
    52-week range, max drawdown. Fractions, not percent (0.05 = 5%)."""
    try:
        df = provider().prices(ticker)
        return _envelope(ticker, {"technicals": analytics.technicals(df)}, as_of=str(df.index[-1].date()))
    except (ProviderError, ValueError) as exc:
        return _error(ticker, exc)


@server.tool()
def get_risk_metrics(ticker: str, benchmark: str) -> str:
    """Beta, correlation, tracking error, historical VaR/CVaR (95%, 1-day) vs a benchmark,
    over the last 252 trading days. Fractions, not percent."""
    try:
        a, b = provider().prices(ticker), provider().prices(benchmark)
        metrics = analytics.risk_vs_benchmark(a, b)
        return _envelope(ticker, {"benchmark": benchmark.upper(), "risk": metrics}, as_of=str(a.index[-1].date()))
    except (ProviderError, ValueError) as exc:
        return _error(ticker, exc)


@server.tool()
def get_fundamentals(ticker: str, quarters: int = 8) -> str:
    """Quarterly statements (newest first) plus computed TTM ratios and valuation at the
    last close: margins, growth, FCF, P/E, P/S, EV/sales, FCF yield, leverage."""
    try:
        p = provider()
        fund, profile, prices = p.fundamentals(ticker), p.profile(ticker), p.prices(ticker, lookback_days=10)
        last_close = float(prices["close"].iloc[-1])
        ratios = analytics.fundamental_ratios(fund, last_close, profile.get("shares_outstanding"))
        return _envelope(
            ticker,
            {
                "price_used": round(last_close, 2),
                "ratios": ratios,
                "quarters": fund["periods"][: max(1, min(quarters, 12))],
            },
            as_of=ratios["latest_period_end"],
        )
    except (ProviderError, ValueError, KeyError) as exc:
        return _error(ticker, exc)


@server.tool()
def get_news(ticker: str, days: int = 30) -> str:
    """Recent news and company announcements, newest first."""
    try:
        items = provider().news(ticker, days=max(1, min(days, 365)))
        as_of = items[0]["published"] if items else None
        return _envelope(ticker, {"count": len(items), "items": items[:25]}, as_of=as_of)
    except (ProviderError, ValueError) as exc:
        return _error(ticker, exc)


def main() -> None:
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
    transport = os.environ.get("MCP_TRANSPORT", "stdio")
    if transport == "stdio":
        server.run("stdio")
        return

    from starlette.requests import Request
    from starlette.responses import JSONResponse

    @server.custom_route("/healthz", methods=["GET"])
    async def healthz(_: Request) -> JSONResponse:  # liveness/readiness probe for any platform
        return JSONResponse({"status": "ok", "provider": provider().name})

    allowed = [h.strip() for h in os.environ.get("MCP_ALLOWED_HOSTS", "localhost:*,127.0.0.1:*").split(",") if h.strip()]
    server.run(
        "streamable-http",
        host=os.environ.get("MCP_HOST", "0.0.0.0"),
        port=int(os.environ.get("MCP_PORT", "8000")),
        stateless_http=True,  # no sticky sessions needed: scale out freely on any platform
        transport_security=TransportSecuritySettings(allowed_hosts=allowed),
    )


if __name__ == "__main__":
    main()
