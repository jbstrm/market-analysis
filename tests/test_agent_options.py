import sys

from stock_analyst import agent


def test_prompts_load():
    for name in ["orchestrator", "fundamentals", "technicals", "news", "risk"]:
        assert len(agent.prompt(name)) > 200


def test_stdio_mcp_locally(monkeypatch, tmp_path):
    monkeypatch.delenv("MARKET_MCP_URL", raising=False)
    monkeypatch.delenv("FILINGS_MCP_URL", raising=False)
    monkeypatch.setenv("MARKET_DATA_DIR", "/data")
    opts = agent.build_options(str(tmp_path))
    market = opts.mcp_servers["market"]
    assert market["type"] == "stdio"
    assert market["command"] == sys.executable
    assert market["env"]["MARKET_DATA_DIR"] == "/data"


def test_http_mcp_in_cloud(monkeypatch, tmp_path):
    monkeypatch.setenv("MARKET_MCP_URL", "http://market-data/mcp")
    monkeypatch.setenv("FILINGS_MCP_URL", "http://filings/mcp")
    opts = agent.build_options(str(tmp_path))
    assert opts.mcp_servers["market"] == {"type": "http", "url": "http://market-data/mcp"}
    assert opts.mcp_servers["filings"]["type"] == "http"


def test_guardrails(monkeypatch, tmp_path):
    monkeypatch.setenv("ENABLE_FILINGS", "false")
    opts = agent.build_options(str(tmp_path))
    assert "filings" not in opts.mcp_servers
    assert opts.permission_mode == "dontAsk"
    assert {"WebFetch", "WebSearch"} <= set(opts.disallowed_tools)
    assert opts.setting_sources == []
    assert set(opts.agents) == {"fundamentals", "technicals", "news", "risk"}
    assert opts.agents["news"].model == "haiku"
    # subagents only get the data tools they need
    assert all("filings" not in t for t in opts.agents["fundamentals"].tools)
    assert opts.agents["news"].tools == ["mcp__market__get_news"]
