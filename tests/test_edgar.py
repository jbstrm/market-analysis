import json

import pytest

from conftest import FIXTURES
from filings import edgar


def load(name):
    return json.loads((FIXTURES / name).read_text())


def test_ticker_map():
    m = edgar.parse_ticker_map(load("company_tickers.json"))
    assert m["EXMP"] == {"cik": 1234567, "name": "Example Corp"}


def test_recent_filings_filters_and_builds_urls():
    rows = edgar.parse_recent_filings(load("submissions.json"), {"10-K", "10-Q"}, limit=10)
    assert [r["form"] for r in rows] == ["10-Q", "10-K"]
    assert rows[1]["url"] == "https://www.sec.gov/Archives/edgar/data/1234567/000123456726000002/exmp-20251231.htm"


def test_annual_facts_keep_full_fiscal_years_only():
    facts = edgar.parse_annual_facts(load("companyfacts.json"), ["Revenues", "Missing"], years=5)
    assert "Missing" not in facts
    assert [r["period_end"] for r in facts["Revenues"]] == ["2025-12-31", "2024-12-31"]
    assert facts["Revenues"][0]["value"] == 5000  # restated value from the later filing wins


def test_html_to_text_strips_markup_and_scripts():
    text = edgar.html_to_text(
        "<html><style>x{}</style><p>Item 1A.&nbsp;Risk Factors</p><script>bad()</script><div>Demand may fall.</div></html>"
    )
    assert "Risk Factors" in text and "Demand may fall." in text
    assert "bad()" not in text and "x{}" not in text


@pytest.mark.parametrize(
    "url", ["http://www.sec.gov/x", "https://evil.example/x", "file:///etc/passwd", "https://sec.gov.evil.example/"]
)
def test_only_sec_urls_are_fetched(url):
    with pytest.raises(edgar.EdgarError):
        edgar.check_sec_url(url)


def test_client_requires_contact_user_agent(monkeypatch):
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    with pytest.raises(edgar.EdgarError):
        edgar.EdgarClient()
