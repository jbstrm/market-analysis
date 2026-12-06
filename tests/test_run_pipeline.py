"""End-to-end run pipeline with Claude replaced by a fake: hooks -> report -> grounding -> storage."""

import asyncio
import json
import re
from dataclasses import dataclass
from pathlib import Path

from conftest import SAMPLE_DIR
from stock_analyst import main as run


@dataclass
class FakeResult:
    total_cost_usd: float = 0.42
    num_turns: int = 7
    is_error: bool = False
    result: str = "done"


def fake_query_factory(report_text_fn):
    async def fake_query(prompt, options):
        from market_data import server

        server._provider = None
        tool_output = server.get_technicals("DEMO-A")
        # Fire the audit hook exactly as the SDK would after a tool call.
        for matcher in options.hooks["PostToolUse"]:
            assert re.fullmatch(matcher.matcher, "mcp__market__get_technicals")
            for hook in matcher.hooks:
                await hook(
                    {
                        "tool_name": "mcp__market__get_technicals",
                        "tool_input": {"ticker": "DEMO-A"},
                        "tool_response": tool_output,
                    },
                    "tu_1",
                    None,
                )
        report_path = Path(re.search(r"Write the final report to (\S+report\.md)", prompt).group(1))
        report_path.write_text(report_text_fn(json.loads(tool_output)["technicals"]))
        yield FakeResult()

    return fake_query


def test_pipeline_stores_report_and_audit(monkeypatch, tmp_path):
    monkeypatch.setenv("MARKET_DATA_DIR", str(SAMPLE_DIR))
    monkeypatch.setenv("REPORT_STORE_URL", str(tmp_path / "store"))
    monkeypatch.setenv("AGENT_WORKDIR", str(tmp_path / "work"))
    monkeypatch.setattr(run, "ResultMessage", FakeResult)
    monkeypatch.setattr(
        run,
        "query",
        fake_query_factory(lambda t: f"# Report\nLast close {t['last_close']}, RSI {t['rsi_14']}, invented 77.77\n"),
    )

    summary = asyncio.run(run.analyse("DEMO-A", "DEMO-IDX", None))

    assert summary["tool_calls"] == 1
    assert summary["ungrounded_numbers"] == ["77.77"]
    assert summary["grounding_ratio"] == round(2 / 3, 3)
    assert summary["cost_usd"] == 0.42
    stored = Path(summary["report"])
    assert stored.read_text().startswith("# Report")
    audit = json.loads((stored.parent / "audit.json").read_text())
    assert audit["tool_calls"][0]["tool"] == "mcp__market__get_technicals"
    assert audit["grounding"]["ungrounded"] == ["77.77"]


def test_cli_exit_code_respects_grounding_threshold(monkeypatch, tmp_path):
    monkeypatch.setenv("MARKET_DATA_DIR", str(SAMPLE_DIR))
    monkeypatch.setenv("REPORT_STORE_URL", str(tmp_path / "store"))
    monkeypatch.setenv("AGENT_WORKDIR", str(tmp_path / "work"))
    monkeypatch.setenv("MIN_GROUNDING_RATIO", "0.9")
    monkeypatch.setattr(run, "ResultMessage", FakeResult)
    monkeypatch.setattr(run, "query", fake_query_factory(lambda t: f"Close {t['last_close']} and made-up 12.34\n"))
    assert run.main(["DEMO-A"]) == 1
