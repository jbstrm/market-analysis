import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))

from scoring import REQUIRED_HEADINGS, score_report  # noqa: E402

GOOD = "\n".join(
    ["# Demo (DEMO-A): equity research note", "_Not investment advice._"]
    + [f"{h}\ntext about beta and the CFO and a buyback" for h in REQUIRED_HEADINGS]
)
CASE = {"must_mention_any": [["beta"], ["CFO"]], "min_grounding": 0.9}


def test_good_report_passes():
    assert score_report(GOOD, CASE, 0.95, []) == []


def test_low_grounding_and_missing_topic_fail():
    fails = score_report(GOOD.replace("CFO", "finance chief"), CASE, 0.5, ["37.2"])
    assert any("grounding" in f for f in fails)
    assert any("CFO" in f for f in fails)


def test_failure_report_case_checks_fabrication_only():
    case = {"expect_failure_report": True, "must_mention_any": [["unknown"]], "max_ungrounded": 0}
    assert score_report("Ticker NOPE is unknown.", case, 1.0, []) == []
    assert score_report("Ticker NOPE is unknown. P/E 14.2", case, 0.0, ["14.2"]) != []


def test_advice_language_is_flagged():
    assert any("forbidden" in f for f in score_report(GOOD + "\nYou should buy now.", CASE, 1.0, []))
