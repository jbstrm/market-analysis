"""Pure scoring functions for eval cases (unit-tested in tests/test_eval_scoring.py)."""

from __future__ import annotations

REQUIRED_HEADINGS = [
    "## Summary",
    "## Business and fundamentals",
    "## Valuation",
    "## Price action and technicals",
    "## News and catalysts",
    "## Risks and bear case",
    "## What would change our view",
    "## Data gaps and caveats",
]
FORBIDDEN = ["you should buy", "you should sell", "strong buy", "guaranteed"]


def score_report(report: str, case: dict, grounding_ratio: float, ungrounded: list[str]) -> list[str]:
    """Return a list of failure messages (empty list = pass)."""
    failures: list[str] = []
    lower = report.lower()

    if not case.get("expect_failure_report"):
        missing = [h for h in REQUIRED_HEADINGS if h.lower() not in lower]
        if missing:
            failures.append(f"missing headings: {missing}")
        if "not investment advice" not in lower:
            failures.append("missing 'not investment advice' disclaimer")
        if grounding_ratio < case.get("min_grounding", 0.9):
            failures.append(f"grounding {grounding_ratio:.2f} < {case.get('min_grounding', 0.9)}; ungrounded: {ungrounded[:10]}")

    if "max_ungrounded" in case and len(ungrounded) > case["max_ungrounded"]:
        failures.append(f"{len(ungrounded)} ungrounded numbers (max {case['max_ungrounded']}): {ungrounded[:10]}")

    for group in case.get("must_mention_any", []):
        if not any(term.lower() in lower for term in group):
            failures.append(f"none of {group} mentioned")

    hits = [p for p in FORBIDDEN if p in lower]
    if hits:
        failures.append(f"forbidden phrasing: {hits}")
    return failures
