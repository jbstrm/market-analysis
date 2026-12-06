SHELL := /bin/bash
PY ?= python3
VENV := .venv
BIN := $(VENV)/bin
TICKER ?= DEMO-A
BENCHMARK ?= DEMO-IDX
TF := terraform -chdir=infra/azure
TAG ?= $(shell git rev-parse --short HEAD 2>/dev/null || echo latest)

.PHONY: dev test lint sample-data run-local run-azure up analyse down evals tf-init deploy-azure run-job

## --- local development -------------------------------------------------------
dev:            ## create .venv with every component installed in editable mode
	$(PY) -m venv $(VENV)
	$(BIN)/pip install -U pip
	$(BIN)/pip install -e "packages/agentkit[azure]" -e "mcp-servers/market-data[http]" \
		-e mcp-servers/filings -e agents/stock-analyst pytest ruff

test:
	$(BIN)/pytest -q tests

lint:
	$(BIN)/ruff check . && $(BIN)/ruff format --check .

sample-data:
	$(BIN)/python scripts/make_sample_data.py

run-local:      ## agent on your machine, MCP servers spawned over stdio, config/local.env
	set -a; source config/local.env; set +a; $(BIN)/stock-analyst $(TICKER) --benchmark $(BENCHMARK)

run-azure:      ## agent on your machine against the deployed Foundry resource (az login first)
	set -a; source config/local.env; source config/azure.env; set +a; $(BIN)/stock-analyst $(TICKER) --benchmark $(BENCHMARK)

evals:
	set -a; source config/local.env; set +a; $(BIN)/python evals/run_evals.py

## --- containers ---------------------------------------------------------------
up:             ## start the MCP servers in Docker
	docker compose up -d --build market-data filings

analyse: up     ## run the agent container once
	docker compose run --rm --build stock-analyst $(TICKER) --benchmark $(BENCHMARK)

down:
	docker compose down

## --- Azure ----------------------------------------------------------------------
tf-init:
	$(TF) init

deploy-azure: tf-init  ## bootstrap-safe: registry -> images -> everything else
	$(TF) apply -target=azurerm_container_registry.main
	ACR=$$($(TF) state show -no-color azurerm_container_registry.main | sed -n 's/^ *name *= *"\(.*\)"/\1/p' | head -1); \
	for img in market-data:mcp-servers/market-data stock-analyst:agents/stock-analyst filings:mcp-servers/filings; do \
		name=$${img%%:*}; path=$${img#*:}; \
		az acr build -r $$ACR -t $$name:$(TAG) -f $$path/Dockerfile . || exit 1; \
	done
	$(TF) apply -var image_tag=$(TAG)

run-job:        ## start the analysis job now (the only way to run it when schedule_cron = "")
	az containerapp job start -n stock-analyst -g $$($(TF) output -raw resource_group)
