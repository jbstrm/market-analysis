"""SEC EDGAR client (free, no key). Covers US issuers and foreign issuers filing 20-F/6-K.

SEC requires a descriptive User-Agent with contact details: set SEC_USER_AGENT,
e.g. "Acme Research research@acme.example". Keep request rates modest (SEC asks for
at most 10 requests/second).

Parsing is separated from fetching so it can be unit-tested with fixtures.
"""

from __future__ import annotations

import os
import re
from datetime import date
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urlparse

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
ARCHIVE_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/{doc}"
ALLOWED_HOSTS = {"www.sec.gov", "data.sec.gov"}

DEFAULT_CONCEPTS = [
    "Revenues",
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "GrossProfit",
    "OperatingIncomeLoss",
    "NetIncomeLoss",
    "EarningsPerShareDiluted",
    "NetCashProvidedByUsedInOperatingActivities",
    "PaymentsToAcquirePropertyPlantAndEquipment",
    "LongTermDebt",
    "CashAndCashEquivalentsAtCarryingValue",
    "StockholdersEquity",
]


class EdgarError(RuntimeError):
    pass


# ---------- parsing (pure) ----------


def parse_ticker_map(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {row["ticker"].upper(): {"cik": int(row["cik_str"]), "name": row["title"]} for row in payload.values()}


def parse_recent_filings(payload: dict[str, Any], forms: set[str], limit: int) -> list[dict[str, Any]]:
    recent = payload.get("filings", {}).get("recent", {})
    cik = int(payload["cik"])
    out = []
    for i, form in enumerate(recent.get("form", [])):
        if forms and form not in forms:
            continue
        acc = recent["accessionNumber"][i]
        doc = recent["primaryDocument"][i]
        out.append(
            {
                "form": form,
                "filing_date": recent["filingDate"][i],
                "report_date": recent.get("reportDate", [None] * (i + 1))[i] or None,
                "description": (recent.get("primaryDocDescription") or [""] * (i + 1))[i],
                "url": ARCHIVE_URL.format(cik=cik, acc=acc.replace("-", ""), doc=doc),
            }
        )
        if len(out) >= limit:
            break
    return out


def parse_annual_facts(payload: dict[str, Any], concepts: list[str], years: int) -> dict[str, list[dict]]:
    """Annual (10-K / 20-F, fiscal-year) values per concept, newest first, de-duplicated by period end."""
    taxonomy = payload.get("facts", {}).get("us-gaap", {})
    result: dict[str, list[dict]] = {}
    for concept in concepts:
        node = taxonomy.get(concept)
        if not node:
            continue
        unit, rows = next(iter(node.get("units", {}).items()), (None, []))
        annual = [r for r in rows if r.get("fp") == "FY" and r.get("form") in {"10-K", "20-F", "10-K/A", "20-F/A"}]
        by_end: dict[str, dict] = {}
        for r in sorted(annual, key=lambda r: r.get("filed", "")):
            if "start" in r and not 330 <= (date.fromisoformat(r["end"]) - date.fromisoformat(r["start"])).days <= 400:
                continue  # 10-Ks also tag quarterly/comparative durations with fp=FY; keep full years only
            by_end[r["end"]] = {
                "period_end": r["end"],
                "value": r["val"],
                "unit": unit,
                "filed": r.get("filed"),
                "form": r.get("form"),
            }
        result[concept] = sorted(by_end.values(), key=lambda r: r["period_end"], reverse=True)[:years]
    return result


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "ix:header"}:
            self._skip += 1
        elif tag in {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in {"script", "style", "ix:header"} and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    parser = _TextExtractor()
    parser.feed(html)
    text = "".join(parser.parts).replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


def check_sec_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS:
        raise EdgarError("Only https://www.sec.gov and https://data.sec.gov URLs are allowed")


# ---------- fetching ----------


class EdgarClient:
    def __init__(self, user_agent: str | None = None) -> None:
        self.user_agent = user_agent or os.environ.get("SEC_USER_AGENT", "")
        if not self.user_agent or "@" not in self.user_agent:
            raise EdgarError('Set SEC_USER_AGENT to "<org or name> <contact email>" (required by SEC)')
        self._tickers: dict[str, dict[str, Any]] | None = None

    def _get(self, url: str) -> Any:
        import httpx

        check_sec_url(url)
        resp = httpx.get(url, headers={"User-Agent": self.user_agent, "Accept-Encoding": "gzip"}, timeout=30)
        if resp.status_code == 404:
            raise EdgarError(f"Not found on EDGAR: {url}")
        resp.raise_for_status()
        return resp

    def lookup(self, ticker: str) -> dict[str, Any]:
        if self._tickers is None:
            self._tickers = parse_ticker_map(self._get(TICKERS_URL).json())
        hit = self._tickers.get(ticker.upper())
        if not hit:
            raise EdgarError(f"{ticker} is not an SEC registrant (Nordic-only listings are not on EDGAR)")
        return hit

    def recent_filings(self, ticker: str, forms: set[str], limit: int) -> tuple[dict, list[dict]]:
        company = self.lookup(ticker)
        payload = self._get(SUBMISSIONS_URL.format(cik=company["cik"])).json()
        return company, parse_recent_filings(payload, forms, limit)

    def annual_facts(self, ticker: str, concepts: list[str], years: int) -> tuple[dict, dict]:
        company = self.lookup(ticker)
        payload = self._get(FACTS_URL.format(cik=company["cik"])).json()
        return company, parse_annual_facts(payload, concepts, years)

    def document_text(self, url: str) -> str:
        return html_to_text(self._get(url).text)
