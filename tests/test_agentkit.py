import pytest

from agentkit.config import claude_provider
from agentkit.grounding import check_grounding, extract_numbers
from agentkit.storage import LocalReportStore, report_store_from_env


def test_grounding_accepts_tool_numbers_and_percent_conversions():
    tools = ['{"pe_ttm": 23.41, "return_1y": 0.1834, "market_cap": 12345678901}']
    report = "P/E is 23.41, the stock rose 18.34% (18.3% rounded) over 1y; market cap 12,345,678,901 SEK."
    r = check_grounding(report, tools)
    assert r.ungrounded == []
    assert r.checked == 4


def test_grounding_flags_invented_numbers():
    r = check_grounding("Revenue grew 37.2% and P/E is 23.41", ['{"pe_ttm": 23.41, "growth": 0.05}'])
    assert r.ungrounded == ["37.2"]
    assert r.ratio == 0.5


def test_grounding_ignores_years_and_window_lengths():
    r = check_grounding("In 2026 the 50-day and 200 day averages over 52 weeks", [])
    assert r.checked == 0 and r.ratio == 1.0


def test_dates_are_not_claims():
    assert extract_numbers("Data as of 2026-11-28, filed 2026-10-30T07:30:00Z") == []


def test_extract_skips_identifiers():
    assert [raw for raw, _ in extract_numbers("Q3 10-K VOLV-B 1.5")] == ["1.5"]


def test_local_store_writes_and_blocks_traversal(tmp_path):
    store = LocalReportStore(tmp_path)
    loc = store.save("2026/12/06/run/report.md", b"hello")
    assert (tmp_path / "2026/12/06/run/report.md").read_bytes() == b"hello"
    assert loc.endswith("report.md")
    with pytest.raises(ValueError):
        store.save("../escape.md", b"x")


def test_store_from_env_defaults_to_local(monkeypatch, tmp_path):
    monkeypatch.setenv("REPORT_STORE_URL", f"file://{tmp_path}")
    assert isinstance(report_store_from_env(), LocalReportStore)


@pytest.mark.parametrize(
    "env,expected",
    [
        ({"CLAUDE_CODE_USE_FOUNDRY": "1"}, "microsoft-foundry"),
        ({"CLAUDE_CODE_USE_BEDROCK": "1"}, "amazon-bedrock"),
        ({"ANTHROPIC_API_KEY": "x"}, "anthropic-api"),
        ({}, "unconfigured"),
    ],
)
def test_provider_detection(monkeypatch, env, expected):
    for k in ["CLAUDE_CODE_USE_FOUNDRY", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "ANTHROPIC_API_KEY"]:
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    assert claude_provider() == expected
