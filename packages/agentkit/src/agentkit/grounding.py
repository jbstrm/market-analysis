"""Check that numbers in a generated report trace back to tool outputs.

A finance report is only as good as its numbers. This module extracts numeric
claims from the report and checks each against the numbers that actually came
back from data tools during the run. A number counts as grounded if some tool
number matches it after rounding to the report's precision, or within a small
relative tolerance (to allow "12.3%" vs 0.1234 style conversions).

It is deliberately conservative and simple: it will not catch a correct number
attached to the wrong label, but it reliably catches invented figures.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# 1,234.56 | -0.5 | 12.3% | 1.2e6 ; ignores identifiers like "Q3", "10-K", "50-day"
_NUM = re.compile(
    r"(?<![A-Za-z0-9_.])[-+]?\d{1,3}(?:,\d{3})+(?:\.\d+)?(?![A-Za-z0-9_-])|"
    r"(?<![A-Za-z0-9_.])[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?(?![A-Za-z0-9_-])"
)

# Numbers that are structure, not claims: years, small ordinals, window lengths.
_TRIVIAL = {float(n) for n in range(0, 13)} | {14.0, 20.0, 30.0, 50.0, 52.0, 60.0, 90.0, 100.0, 200.0, 250.0, 252.0}


_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}(?:[T ][\d:.]+Z?)?\b")


def extract_numbers(text: str) -> list[tuple[str, float]]:
    out: list[tuple[str, float]] = []
    for match in _NUM.finditer(_DATE.sub(" ", text)):
        raw = match.group(0)
        try:
            out.append((raw, float(raw.replace(",", ""))))
        except ValueError:
            continue
    return out


def _decimals(raw: str) -> int:
    raw = raw.replace(",", "")
    return len(raw.split(".", 1)[1]) if "." in raw and "e" not in raw.lower() else 0


def _is_year(value: float, raw: str) -> bool:
    return "." not in raw and "," not in raw and 1900 <= value <= 2100


@dataclass
class GroundingResult:
    checked: int = 0
    grounded: int = 0
    ungrounded: list[str] = field(default_factory=list)

    @property
    def ratio(self) -> float:
        return 1.0 if self.checked == 0 else self.grounded / self.checked


def check_grounding(report: str, tool_outputs: list[str], rel_tol: float = 0.005) -> GroundingResult:
    source_values = [v for text in tool_outputs for _, v in extract_numbers(text)]
    # Allow percent <-> fraction conversions in both directions.
    candidates = set(source_values) | {v * 100 for v in source_values} | {v / 100 for v in source_values}

    result = GroundingResult()
    for raw, value in extract_numbers(report):
        if abs(value) in _TRIVIAL or _is_year(value, raw):
            continue
        result.checked += 1
        places = _decimals(raw)
        ok = any(
            round(c, places) == round(value, places) or (value != 0 and abs(c - value) / abs(value) <= rel_tol)
            for c in candidates
        )
        if ok:
            result.grounded += 1
        else:
            result.ungrounded.append(raw)
    return result
