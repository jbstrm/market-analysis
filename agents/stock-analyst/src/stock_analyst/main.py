"""CLI entry point. Same command on a laptop, in docker compose, and as a cloud job.

stock-analyst DEMO-A --benchmark DEMO-IDX
stock-analyst --watchlist            # tickers from WATCHLIST env (scheduled jobs)
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from claude_agent_sdk import AssistantMessage, ResultMessage, TextBlock, query

from agentkit.config import claude_provider, env_list
from agentkit.grounding import check_grounding
from agentkit.storage import report_store_from_env

from .agent import audit_hooks, build_options

log = logging.getLogger("stock_analyst")


def _as_text(output) -> str:
    if output is None:
        return ""
    if isinstance(output, str):
        return output
    return json.dumps(output, default=str)


async def analyse(ticker: str, benchmark: str, question: str | None) -> dict:
    run_id = f"{ticker.upper()}-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}"
    workdir = Path(os.environ.get("AGENT_WORKDIR") or tempfile.mkdtemp(prefix="stock-agent-")) / run_id
    (workdir / "out").mkdir(parents=True, exist_ok=True)
    report_path = workdir / "out" / "report.md"

    audit: list[dict] = []
    options = build_options(str(workdir), hooks=audit_hooks(audit))
    task = (
        f"Analyse {ticker.upper()} against benchmark {benchmark.upper()}. "
        f"{('Focus question from the user: ' + question + ' ') if question else ''}"
        f"Write the final report to {report_path} following the report template exactly."
    )

    result: ResultMessage | None = None
    async for message in query(prompt=task, options=options):
        if isinstance(message, AssistantMessage):
            for block in message.content:
                if isinstance(block, TextBlock) and block.text.strip():
                    log.debug("assistant: %s", block.text[:300])
        elif isinstance(message, ResultMessage):
            result = message

    if not report_path.exists():
        raise RuntimeError(f"Agent finished without writing {report_path}. Result: {getattr(result, 'result', None)}")

    report = report_path.read_text(encoding="utf-8")
    grounding = check_grounding(report, [_as_text(a["output"]) for a in audit])

    store = report_store_from_env()
    day = datetime.now(UTC).strftime("%Y/%m/%d")
    report_loc = store.save(f"{day}/{run_id}/report.md", report.encode())
    store.save(
        f"{day}/{run_id}/audit.json",
        json.dumps(
            {
                "run_id": run_id,
                "provider": claude_provider(),
                "tool_calls": audit,
                "grounding": {"ratio": grounding.ratio, "checked": grounding.checked, "ungrounded": grounding.ungrounded},
            },
            default=str,
            indent=2,
        ).encode(),
    )

    summary = {
        "run_id": run_id,
        "report": report_loc,
        "provider": claude_provider(),
        "tool_calls": len(audit),
        "grounding_ratio": round(grounding.ratio, 3),
        "ungrounded_numbers": grounding.ungrounded[:20],
        "cost_usd": getattr(result, "total_cost_usd", None),
        "turns": getattr(result, "num_turns", None),
        "is_error": getattr(result, "is_error", None),
    }
    log.info("run complete %s", json.dumps(summary))
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Stock analysis agent")
    parser.add_argument("ticker", nargs="?", help="Ticker to analyse, e.g. DEMO-A or VOLV-B.ST")
    parser.add_argument("--benchmark", default=os.environ.get("BENCHMARK", "DEMO-IDX"))
    parser.add_argument("--question", help="Optional focus question")
    parser.add_argument("--watchlist", action="store_true", help="Analyse every ticker in WATCHLIST env")
    args = parser.parse_args(argv)

    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s %(message)s")
    tickers = env_list("WATCHLIST") if args.watchlist else [args.ticker] if args.ticker else []
    if not tickers:
        parser.error("give a ticker or --watchlist (with WATCHLIST set)")
    log.info("claude provider: %s", claude_provider())

    failures = 0
    min_grounding = float(os.environ.get("MIN_GROUNDING_RATIO", "0"))
    for ticker in tickers:
        try:
            summary = asyncio.run(analyse(ticker, args.benchmark, args.question))
            print(json.dumps(summary))
            if summary["grounding_ratio"] < min_grounding:
                log.error("%s: grounding %.2f below MIN_GROUNDING_RATIO %.2f", ticker, summary["grounding_ratio"], min_grounding)
                failures += 1
        except Exception:  # keep going through the watchlist; report failure via exit code
            log.exception("analysis failed for %s", ticker)
            failures += 1
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
