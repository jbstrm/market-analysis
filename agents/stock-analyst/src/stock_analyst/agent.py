"""Builds the Claude Agent SDK options for the stock analyst.

Portability lives here:
  * Claude provider  -> chosen by env vars read by the SDK (Foundry / Bedrock / Vertex / Anthropic API).
  * Models           -> aliases (opus/sonnet/haiku); real deployment names pinned per environment
                        with ANTHROPIC_DEFAULT_{OPUS,SONNET,HAIKU}_MODEL.
  * Tools            -> MCP servers, either spawned locally over stdio or reached over HTTP.
"""

from __future__ import annotations

import os
import sys
from importlib.resources import files
from typing import Any

from claude_agent_sdk import AgentDefinition, ClaudeAgentOptions, HookMatcher

MARKET = "market"
FILINGS = "filings"
MARKET_TOOLS = [
    f"mcp__{MARKET}__{t}"
    for t in ("get_company_profile", "get_price_history", "get_technicals", "get_risk_metrics", "get_fundamentals", "get_news")
]
FILINGS_TOOLS = [f"mcp__{FILINGS}__{t}" for t in ("list_recent_filings", "get_annual_financial_facts", "read_filing")]
# The subagent tool is "Agent" in newer Claude Code releases and "Task" in older ones; allow both.
BUILTIN_TOOLS = ["Read", "Write", "Bash", "Glob", "Grep", "Agent", "Task"]


def prompt(name: str) -> str:
    return files("stock_analyst").joinpath("prompts", f"{name}.md").read_text(encoding="utf-8")


def _mcp_server(url_env: str, module: str) -> dict[str, Any]:
    """HTTP when a URL is configured (containers/cloud), otherwise spawn over stdio (laptop)."""
    url = os.environ.get(url_env)
    if url:
        return {"type": "http", "url": url}
    passthrough = {
        k: v
        for k, v in os.environ.items()
        if k.startswith(("MARKET_DATA_", "SEC_", "LOG_LEVEL", "PYTHONPATH", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "SSL_CERT"))
    }
    return {"type": "stdio", "command": sys.executable, "args": ["-m", module], "env": passthrough}


def filings_enabled() -> bool:
    return os.environ.get("ENABLE_FILINGS", "true").lower() in {"1", "true", "yes"}


def build_options(workdir: str, hooks: dict | None = None) -> ClaudeAgentOptions:
    mcp_servers: dict[str, Any] = {MARKET: _mcp_server("MARKET_MCP_URL", "market_data.server")}
    if filings_enabled():
        mcp_servers[FILINGS] = _mcp_server("FILINGS_MCP_URL", "filings.server")

    data_tools = MARKET_TOOLS + (FILINGS_TOOLS if filings_enabled() else [])
    fundamentals_tools = ["mcp__market__get_fundamentals", "mcp__market__get_company_profile", "Read", "Bash"]
    if filings_enabled():
        fundamentals_tools += FILINGS_TOOLS

    agents = {
        "fundamentals": AgentDefinition(
            description="Business quality, growth, margins, cash flow, balance sheet and valuation of one company.",
            prompt=prompt("fundamentals"),
            tools=fundamentals_tools,
            model=os.environ.get("FUNDAMENTALS_MODEL", "sonnet"),
        ),
        "technicals": AgentDefinition(
            description="Price trend, momentum, volatility and drawdowns for one ticker.",
            prompt=prompt("technicals"),
            tools=["mcp__market__get_technicals", "mcp__market__get_price_history", "Read", "Bash"],
            model=os.environ.get("TECHNICALS_MODEL", "sonnet"),
        ),
        "news": AgentDefinition(
            description="Summarises recent news and company announcements and flags catalysts.",
            prompt=prompt("news"),
            tools=["mcp__market__get_news"],
            model=os.environ.get("NEWS_MODEL", "haiku"),
        ),
        "risk": AgentDefinition(
            description="Builds the bear case and attacks the other analysts' conclusions. Run it last.",
            prompt=prompt("risk"),
            tools=["mcp__market__get_risk_metrics", "mcp__market__get_technicals", "mcp__market__get_fundamentals", "Read"],
            model=os.environ.get("RISK_MODEL", "sonnet"),
        ),
    }

    budget = os.environ.get("MAX_BUDGET_USD")
    return ClaudeAgentOptions(
        model=os.environ.get("ORCHESTRATOR_MODEL", "opus"),
        system_prompt=prompt("orchestrator"),
        mcp_servers=mcp_servers,
        agents=agents,
        tools=BUILTIN_TOOLS,
        allowed_tools=BUILTIN_TOOLS + data_tools,
        disallowed_tools=["WebFetch", "WebSearch"],  # every number must come from our audited tools
        permission_mode="dontAsk",  # headless: anything not pre-approved is denied, never prompted
        setting_sources=[],  # ignore ~/.claude settings on dev machines: same behaviour everywhere
        cwd=workdir,
        max_turns=int(os.environ.get("MAX_TURNS", "60")),
        max_budget_usd=float(budget) if budget else None,
        hooks=hooks,
    )


def audit_hooks(sink: list[dict]) -> dict[str, list[HookMatcher]]:
    """Record every data-tool and Bash result, including calls made inside subagents.

    The record is saved next to the report (audit trail) and feeds the grounding check.
    """

    async def record(input_data, tool_use_id, context):  # noqa: ARG001 - SDK hook signature
        sink.append(
            {
                "tool": input_data.get("tool_name"),
                "input": input_data.get("tool_input"),
                "output": input_data.get("tool_response"),
                "agent_id": input_data.get("agent_id"),
            }
        )
        return {}

    return {"PostToolUse": [HookMatcher(matcher="mcp__.*|Bash", hooks=[record])]}
