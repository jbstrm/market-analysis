# Build from the repo root:  docker build -f mcp-servers/market-data/Dockerfile .
FROM python:3.12-slim

RUN useradd --create-home --uid 10001 app
COPY mcp-servers/market-data /src/market-data
RUN pip install --no-cache-dir "/src/market-data[http]" && rm -rf /src

# Synthetic sample data so the image works out of the box (MARKET_DATA_PROVIDER=local).
COPY data/sample /data/sample

ENV MCP_TRANSPORT=http \
    MCP_HOST=0.0.0.0 \
    MCP_PORT=8000 \
    MARKET_DATA_PROVIDER=local \
    MARKET_DATA_DIR=/data/sample \
    PYTHONUNBUFFERED=1

USER app
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=10s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2)"
CMD ["market-data-mcp"]
