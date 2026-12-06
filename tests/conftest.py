"""Make the monorepo's src folders importable without installing anything."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for src in [
    "packages/agentkit/src",
    "mcp-servers/market-data/src",
    "mcp-servers/filings/src",
    "agents/stock-analyst/src",
]:
    sys.path.insert(0, str(ROOT / src))

SAMPLE_DIR = ROOT / "data" / "sample"
FIXTURES = Path(__file__).parent / "fixtures"
