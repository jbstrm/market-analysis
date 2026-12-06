"""Run the eval suite against whichever Claude provider the environment points at.

    MARKET_DATA_PROVIDER=local python evals/run_evals.py            # all cases
    python evals/run_evals.py --case growth-high-beta --repeat 3     # variance check

Run it on every prompt or model-version change, and once per provider you deploy to
(Foundry, Bedrock, Anthropic API), since model availability can differ between them.
Writes evals/results/<timestamp>.json and exits non-zero on any failure.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from agentkit.config import claude_provider  # noqa: E402
from scoring import score_report  # noqa: E402
from stock_analyst.main import analyse  # noqa: E402


async def run_case(case: dict) -> dict:
    record = {"id": case["id"], "ticker": case["ticker"]}
    try:
        summary = await analyse(case["ticker"], case["benchmark"], case.get("question"))
        report = Path(summary["report"]).read_text(encoding="utf-8")
        record.update(
            cost_usd=summary["cost_usd"],
            turns=summary["turns"],
            grounding=summary["grounding_ratio"],
            failures=score_report(report, case, summary["grounding_ratio"], summary["ungrounded_numbers"]),
        )
    except Exception as exc:  # a crash is a failed case, not a crashed suite
        record["failures"] = [f"run error: {exc}"]
    record["passed"] = not record["failures"]
    return record


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", action="append", help="case id(s) to run; default all")
    parser.add_argument("--repeat", type=int, default=1)
    args = parser.parse_args()

    # Evals always read from a local folder so results are comparable across runs.
    os.environ.setdefault("REPORT_STORE_URL", tempfile.mkdtemp(prefix="evals-"))
    cases = json.loads((HERE / "cases.json").read_text())
    if args.case:
        cases = [c for c in cases if c["id"] in set(args.case)]

    results = []
    for case in cases:
        for i in range(args.repeat):
            r = asyncio.run(run_case(case))
            r["repeat"] = i
            results.append(r)
            status = "PASS" if r["passed"] else "FAIL"
            print(f"{status} {r['id']}#{i} grounding={r.get('grounding')} cost=${r.get('cost_usd')} {r['failures'] or ''}")

    out = HERE / "results" / f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}-{claude_provider()}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"provider": claude_provider(), "results": results}, indent=2, default=str))
    passed = sum(r["passed"] for r in results)
    print(f"\n{passed}/{len(results)} passed on {claude_provider()} -> {out}")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
