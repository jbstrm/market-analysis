"""Filings MCP server (SEC EDGAR). Same transport conventions as market-data."""

from __future__ import annotations

import json
import logging
import os
from datetime import UTC, datetime

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from .edgar import DEFAULT_CONCEPTS, EdgarClient, EdgarError

server = MCPServer(
    name="filings",
    instructions=(
        "Regulatory filings from SEC EDGAR (US registrants and foreign issuers filing 20-F). "
        "Cite the filing URL for anything you take from a filing."
    ),
)
_client: EdgarClient | None = None


def client() -> EdgarClient:
    global _client
    if _client is None:
        _client = EdgarClient()
    return _client


def _ok(payload: dict) -> str:
    return json.dumps(
        {"source": "SEC EDGAR", "retrieved_at": datetime.now(UTC).isoformat(timespec="seconds"), **payload},
        default=str,
    )


@server.tool()
def list_recent_filings(ticker: str, forms: str = "10-K,10-Q,8-K,20-F,6-K", limit: int = 15) -> str:
    """Most recent filings of the given form types, with direct document URLs."""
    try:
        wanted = {f.strip().upper() for f in forms.split(",") if f.strip()}
        company, filings = client().recent_filings(ticker, wanted, max(1, min(limit, 50)))
        return _ok({"ticker": ticker.upper(), "company": company, "filings": filings})
    except EdgarError as exc:
        return json.dumps({"ticker": ticker.upper(), "error": str(exc)})


@server.tool()
def get_annual_financial_facts(ticker: str, years: int = 5, concepts: str = "") -> str:
    """Audited annual XBRL facts (us-gaap) from 10-K/20-F filings, newest first.
    `concepts` is an optional comma-separated list of us-gaap concept names."""
    try:
        wanted = [c.strip() for c in concepts.split(",") if c.strip()] or DEFAULT_CONCEPTS
        company, facts = client().annual_facts(ticker, wanted, max(1, min(years, 10)))
        return _ok({"ticker": ticker.upper(), "company": company, "facts": facts})
    except EdgarError as exc:
        return json.dumps({"ticker": ticker.upper(), "error": str(exc)})


@server.tool()
def read_filing(url: str, start: int = 0, max_chars: int = 20000) -> str:
    """Plain text of a filing document (sec.gov URLs only), paged by character offset.
    Use list_recent_filings first to get URLs. Search for sections like 'Risk Factors' or 'Item 7'."""
    try:
        text = client().document_text(url)
        chunk = text[max(0, start) : max(0, start) + max(1000, min(max_chars, 50000))]
        return _ok({"url": url, "total_chars": len(text), "start": start, "text": chunk})
    except EdgarError as exc:
        return json.dumps({"url": url, "error": str(exc)})


def main() -> None:
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
    if os.environ.get("MCP_TRANSPORT", "stdio") == "stdio":
        server.run("stdio")
        return

    from starlette.requests import Request
    from starlette.responses import JSONResponse

    @server.custom_route("/healthz", methods=["GET"])
    async def healthz(_: Request) -> JSONResponse:
        return JSONResponse({"status": "ok"})

    allowed = [h.strip() for h in os.environ.get("MCP_ALLOWED_HOSTS", "localhost:*,127.0.0.1:*").split(",") if h.strip()]
    server.run(
        "streamable-http",
        host=os.environ.get("MCP_HOST", "0.0.0.0"),
        port=int(os.environ.get("MCP_PORT", "8000")),
        stateless_http=True,
        transport_security=TransportSecuritySettings(allowed_hosts=allowed),
    )


if __name__ == "__main__":
    main()
