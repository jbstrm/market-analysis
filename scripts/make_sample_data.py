"""Generate the SYNTHETIC sample dataset in data/sample (deterministic, seed=7).

DEMO-A  : growth-style company, higher beta
DEMO-B  : mature value-style company, lower beta, more leverage
DEMO-IDX: benchmark index

None of this is real market data. It exists so the full stack, tests and evals run
offline with no vendor account.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1] / "data" / "sample"
END = pd.Timestamp("2026-11-30")
DAYS = pd.bdate_range(end=END, periods=760)
rng = np.random.default_rng(7)

market = rng.normal(0.0003, 0.010, len(DAYS))


def price_path(start: float, beta: float, alpha: float, idio: float) -> pd.DataFrame:
    rets = alpha + beta * market + rng.normal(0, idio, len(DAYS))
    close = start * np.exp(np.cumsum(rets))
    spread = np.abs(rng.normal(0, 0.008, len(DAYS)))
    open_ = close * (1 + rng.normal(0, 0.004, len(DAYS)))
    return pd.DataFrame(
        {
            "open": open_.round(4),
            "high": (np.maximum(open_, close) * (1 + spread)).round(4),
            "low": (np.minimum(open_, close) * (1 - spread)).round(4),
            "close": close.round(4),
            "volume": rng.integers(400_000, 2_500_000, len(DAYS)),
        },
        index=pd.Index(DAYS, name="date"),
    )


def quarters(rev0: float, growth: float, gm: float, om: float, nm: float, shares: float, debt: float, cash: float, equity: float):
    out = []
    ends = pd.date_range(end="2026-09-30", periods=8, freq="QE")[::-1]
    for i, end in enumerate(ends):
        rev = rev0 / ((1 + growth) ** (i / 4)) * (1 + rng.normal(0, 0.02))
        ni = rev * (nm + rng.normal(0, 0.01))
        ocf = ni * (1.15 + rng.normal(0, 0.1))
        out.append(
            {
                "period_end": str(end.date()),
                "revenue": round(rev, 0),
                "gross_profit": round(rev * (gm + rng.normal(0, 0.01)), 0),
                "operating_income": round(rev * (om + rng.normal(0, 0.01)), 0),
                "net_income": round(ni, 0),
                "eps_diluted": round(ni / shares, 3),
                "operating_cash_flow": round(ocf, 0),
                "capex": round(-rev * 0.05, 0),
                "total_debt": round(debt * (1 + 0.01 * i), 0),
                "cash": round(cash * (1 - 0.02 * i), 0),
                "total_equity": round(equity * (1 - 0.015 * i), 0),
                "current_assets": round(cash * 2.2, 0),
                "current_liabilities": round(cash * 1.4, 0),
            }
        )
    return out


def write(ticker: str, prices: pd.DataFrame, profile: dict, periods: list | None, news: list) -> None:
    d = ROOT / ticker
    d.mkdir(parents=True, exist_ok=True)
    prices.to_csv(d / "prices.csv")
    (d / "profile.json").write_text(json.dumps(profile, indent=2))
    (d / "fundamentals.json").write_text(json.dumps({"currency": profile["currency"], "periods": periods or []}, indent=2))
    (d / "news.json").write_text(json.dumps(news, indent=2))


def news(ticker: str, items: list[tuple[str, str, str]]) -> list[dict]:
    return [
        {
            "published": f"{date}T07:30:00Z",
            "title": title,
            "source": "Synthetic Newswire",
            "url": f"https://example.invalid/{ticker.lower()}/{i}",
            "summary": summary,
        }
        for i, (date, title, summary) in enumerate(items)
    ]


def main() -> None:
    write(
        "DEMO-IDX",
        price_path(1000, 1.0, 0.0, 0.0001),
        {
            "name": "Demo Benchmark Index (synthetic)",
            "currency": "SEK",
            "exchange": "DEMO",
            "sector": "Index",
            "shares_outstanding": None,
        },
        None,
        [],
    )
    write(
        "DEMO-A",
        price_path(180, 1.35, 0.0004, 0.014),
        {
            "name": "Demo Analytics AB (synthetic)",
            "currency": "SEK",
            "exchange": "DEMO",
            "sector": "Software",
            "shares_outstanding": 120_000_000,
        },
        quarters(2_400_000_000, 0.22, 0.71, 0.18, 0.13, 120_000_000, 1_500_000_000, 2_100_000_000, 6_800_000_000),
        news(
            "DEMO-A",
            [
                (
                    "2026-11-24",
                    "Demo Analytics wins multi-year public-sector contract",
                    "Contract covers analytics platform licences across several agencies.",
                ),
                (
                    "2026-11-10",
                    "Demo Analytics announces share buyback programme",
                    "Board authorises repurchases of up to 2% of shares over twelve months.",
                ),
                (
                    "2026-10-28",
                    "Demo Analytics Q3: revenue growth slows, margins expand",
                    "Quarterly revenue growth decelerated while operating margin improved; guidance unchanged.",
                ),
                ("2026-10-02", "CFO to step down at year end", "Company has started a search for a successor."),
            ],
        ),
    )
    write(
        "DEMO-B",
        price_path(95, 0.75, 0.0001, 0.009),
        {
            "name": "Demo Industrial AB (synthetic)",
            "currency": "SEK",
            "exchange": "DEMO",
            "sector": "Industrials",
            "shares_outstanding": 410_000_000,
        },
        quarters(11_000_000_000, 0.03, 0.27, 0.10, 0.07, 410_000_000, 14_000_000_000, 3_000_000_000, 21_000_000_000),
        news(
            "DEMO-B",
            [
                (
                    "2026-11-18",
                    "Demo Industrial warns on European order intake",
                    "Management flags softer orders in construction equipment.",
                ),
                (
                    "2026-10-22",
                    "Demo Industrial Q3: stable margins, higher net debt",
                    "Operating margin held; net debt rose after an acquisition.",
                ),
            ],
        ),
    )
    print(f"wrote synthetic sample data to {ROOT}")


if __name__ == "__main__":
    main()
