# Build from the repo root:  docker build -f agents/stock-analyst/Dockerfile .
#
# STORAGE_EXTRAS picks the object-store backend baked into the image:
#   azure (default) | aws | gcp | "" (local filesystem only)
FROM python:3.12-slim

ARG STORAGE_EXTRAS=azure

RUN useradd --create-home --uid 10001 agent
COPY packages/agentkit /src/agentkit
COPY agents/stock-analyst /src/stock-analyst
# The claude-agent-sdk wheel bundles the Claude Code CLI, so no Node.js is needed.
RUN if [ -n "$STORAGE_EXTRAS" ]; then KIT="/src/agentkit[$STORAGE_EXTRAS]"; else KIT="/src/agentkit"; fi \
 && pip install --no-cache-dir "$KIT" /src/stock-analyst \
 && rm -rf /src

ENV AGENT_WORKDIR=/work \
    REPORT_STORE_URL=/reports \
    PYTHONUNBUFFERED=1
RUN mkdir -p /work /reports && chown agent:agent /work /reports

USER agent
WORKDIR /work
ENTRYPOINT ["stock-analyst"]
CMD ["--watchlist"]
