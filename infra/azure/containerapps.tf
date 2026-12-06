# Container Apps: two internal MCP servers + one scheduled agent job.
# Nothing here is Container Apps-specific inside the images: the same images run under
# docker compose, Cloud Run, ECS or Kubernetes with the same env vars.

locals {
  registry = azurerm_container_registry.main.login_server
  images = {
    market_data   = "${local.registry}/market-data:${var.image_tag}"
    filings       = "${local.registry}/filings:${var.image_tag}"
    stock_analyst = "${local.registry}/stock-analyst:${var.image_tag}"
  }
  use_vendor_key = var.market_data_provider != "local"

  # Deployment names double as model IDs (see foundry.tf); fall back to sonnet when a
  # family is not deployed so aliases still resolve to something that exists.
  model_env = {
    ANTHROPIC_DEFAULT_OPUS_MODEL   = coalesce(var.claude_models.opus, var.claude_models.sonnet)
    ANTHROPIC_DEFAULT_SONNET_MODEL = var.claude_models.sonnet
    ANTHROPIC_DEFAULT_HAIKU_MODEL  = coalesce(var.claude_models.haiku, var.claude_models.sonnet)
  }
}

resource "azurerm_container_app_environment" "main" {
  name                       = "cae-${local.name}"
  location                   = azurerm_resource_group.main.location
  resource_group_name        = azurerm_resource_group.main.name
  log_analytics_workspace_id = azurerm_log_analytics_workspace.main.id
  tags                       = local.tags

  # Azure adds this serverless profile to every new environment; declaring it stops
  # Terraform from trying to remove it on each apply.
  workload_profile {
    name                  = "Consumption"
    workload_profile_type = "Consumption"
  }
}

# ---------------------------------------------------------------- MCP: market data
resource "azurerm_container_app" "market_data" {
  count                        = var.deploy_apps ? 1 : 0
  name                         = "market-data"
  container_app_environment_id = azurerm_container_app_environment.main.id
  resource_group_name          = azurerm_resource_group.main.name
  revision_mode                = "Single"
  workload_profile_name        = "Consumption"
  tags                         = local.tags

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.agents.id]
  }

  registry {
    server   = local.registry
    identity = azurerm_user_assigned_identity.agents.id
  }

  dynamic "secret" {
    for_each = local.use_vendor_key ? [1] : []
    content {
      name                = "market-data-api-key"
      key_vault_secret_id = "${azurerm_key_vault.main.vault_uri}secrets/market-data-api-key"
      identity            = azurerm_user_assigned_identity.agents.id
    }
  }

  ingress {
    external_enabled = false # reachable only inside the Container Apps environment
    target_port      = 8000
    transport        = "http"
    traffic_weight {
      percentage      = 100
      latest_revision = true
    }
  }

  template {
    min_replicas = var.mcp_min_replicas
    max_replicas = 3

    container {
      name   = "market-data"
      image  = local.images.market_data
      cpu    = 0.5
      memory = "1Gi"

      env {
        name  = "MCP_ALLOWED_HOSTS"
        value = "market-data,market-data:*,market-data.internal.${azurerm_container_app_environment.main.default_domain},localhost:*"
      }
      env {
        name  = "MARKET_DATA_PROVIDER"
        value = var.market_data_provider
      }
      dynamic "env" {
        for_each = var.market_data_provider == "alphavantage" ? [1] : []
        content {
          name  = "ALPHAVANTAGE_PREMIUM"
          value = tostring(var.alphavantage_premium)
        }
      }
      dynamic "env" {
        for_each = var.market_data_base_url != "" ? [var.market_data_base_url] : []
        content {
          name  = "MARKET_DATA_BASE_URL"
          value = env.value
        }
      }
      dynamic "env" {
        for_each = local.use_vendor_key ? [1] : []
        content {
          name        = "MARKET_DATA_API_KEY"
          secret_name = "market-data-api-key"
        }
      }

      liveness_probe {
        transport = "HTTP"
        port      = 8000
        path      = "/healthz"
      }
    }
  }

  depends_on = [azurerm_role_assignment.acr_pull, azurerm_role_assignment.kv_reader]
}

# ---------------------------------------------------------------- MCP: filings
resource "azurerm_container_app" "filings" {
  count                        = var.deploy_apps ? 1 : 0
  name                         = "filings"
  container_app_environment_id = azurerm_container_app_environment.main.id
  resource_group_name          = azurerm_resource_group.main.name
  revision_mode                = "Single"
  workload_profile_name        = "Consumption"
  tags                         = local.tags

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.agents.id]
  }

  registry {
    server   = local.registry
    identity = azurerm_user_assigned_identity.agents.id
  }

  ingress {
    external_enabled = false
    target_port      = 8000
    transport        = "http"
    traffic_weight {
      percentage      = 100
      latest_revision = true
    }
  }

  template {
    min_replicas = var.mcp_min_replicas
    max_replicas = 2

    container {
      name   = "filings"
      image  = local.images.filings
      cpu    = 0.25
      memory = "0.5Gi"

      env {
        name  = "MCP_ALLOWED_HOSTS"
        value = "filings,filings:*,filings.internal.${azurerm_container_app_environment.main.default_domain},localhost:*"
      }
      env {
        name  = "SEC_USER_AGENT"
        value = var.sec_user_agent
      }

      liveness_probe {
        transport = "HTTP"
        port      = 8000
        path      = "/healthz"
      }
    }
  }

  depends_on = [azurerm_role_assignment.acr_pull]
}

# ---------------------------------------------------------------- Agent: scheduled job
resource "azurerm_container_app_job" "stock_analyst" {
  count                        = var.deploy_apps ? 1 : 0
  name                         = "stock-analyst"
  location                     = azurerm_resource_group.main.location
  resource_group_name          = azurerm_resource_group.main.name
  container_app_environment_id = azurerm_container_app_environment.main.id
  replica_timeout_in_seconds   = 3600
  workload_profile_name        = "Consumption"
  replica_retry_limit          = 0 # a failed run should alert, not silently re-spend
  tags                         = local.tags

  dynamic "schedule_trigger_config" {
    for_each = var.schedule_cron != "" ? [var.schedule_cron] : []
    content {
      cron_expression          = schedule_trigger_config.value
      parallelism              = 1
      replica_completion_count = 1
    }
  }

  # No schedule: the job only runs when started (`make run-job`).
  dynamic "manual_trigger_config" {
    for_each = var.schedule_cron == "" ? [1] : []
    content {
      parallelism              = 1
      replica_completion_count = 1
    }
  }

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.agents.id]
  }

  registry {
    server   = local.registry
    identity = azurerm_user_assigned_identity.agents.id
  }

  template {
    container {
      name   = "stock-analyst"
      image  = local.images.stock_analyst
      cpu    = 1
      memory = "2Gi"
      args   = ["--watchlist"]

      # --- Claude on Microsoft Foundry, keyless via the managed identity
      env {
        name  = "CLAUDE_CODE_USE_FOUNDRY"
        value = "1"
      }
      env {
        name  = "ANTHROPIC_FOUNDRY_RESOURCE"
        value = azapi_resource.foundry.name
      }
      env {
        name  = "AZURE_CLIENT_ID" # selects the user-assigned identity in the default credential chain
        value = azurerm_user_assigned_identity.agents.client_id
      }
      dynamic "env" {
        for_each = local.model_env
        content {
          name  = env.key
          value = env.value
        }
      }

      # --- Tools
      env {
        name  = "MARKET_MCP_URL"
        value = "http://market-data/mcp"
      }
      env {
        name  = "FILINGS_MCP_URL"
        value = "http://filings/mcp"
      }
      env {
        name  = "MCP_TIMEOUT"
        value = "60000"
      }

      # --- Output
      env {
        name  = "REPORT_STORE_URL"
        value = "az://${azurerm_storage_container.reports.name}"
      }
      env {
        name  = "AZURE_STORAGE_ACCOUNT_NAME"
        value = azurerm_storage_account.reports.name
      }

      # --- Behaviour
      env {
        name  = "WATCHLIST"
        value = var.watchlist
      }
      env {
        name  = "BENCHMARK"
        value = var.benchmark
      }
      env {
        name  = "MAX_BUDGET_USD"
        value = tostring(var.max_budget_usd)
      }
      env {
        name  = "MIN_GROUNDING_RATIO"
        value = tostring(var.min_grounding_ratio)
      }
      env {
        name  = "APPLICATIONINSIGHTS_CONNECTION_STRING"
        value = azurerm_application_insights.main.connection_string
      }
    }
  }

  depends_on = [
    azurerm_role_assignment.acr_pull,
    azurerm_role_assignment.foundry_user_agents,
    azurerm_role_assignment.reports_writer,
    azapi_resource.claude_opus,
  ]
}
