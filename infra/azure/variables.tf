variable "subscription_id" {
  type = string
}

variable "location" {
  description = "Region. swedencentral and eastus2 host all three Claude families; westus2 has Sonnet + Opus only."
  type        = string
  default     = "swedencentral"
}

variable "environment" {
  description = "Short environment name, used in resource names (dev, prod, ...)."
  type        = string
  default     = "dev"
}

variable "name_prefix" {
  type    = string
  default = "marketanalysis"
}

# ---------------------------------------------------------------------------
# Claude deployments. Deployment names = model IDs, so Claude Code can detect the
# model (context window etc.) from the name. Check what your region offers:
#   az cognitiveservices model list -l swedencentral --query "[?model.format=='Anthropic']"
# Set a family's model to "" to skip it.
# ---------------------------------------------------------------------------
variable "claude_models" {
  type = object({
    opus   = string
    sonnet = string
    haiku  = string
  })
  default = {
    opus   = "claude-opus-5-5"
    sonnet = "claude-sonnet-5-5"
    haiku  = "claude-haiku-5-5"
  }
}

variable "claude_model_version" {
  type    = string
  default = "1"
}

variable "claude_capacity" {
  description = "Capacity per deployment, in thousands of tokens per minute."
  type = object({
    opus   = number
    sonnet = number
    haiku  = number
  })
  default = { opus = 25, sonnet = 50, haiku = 50 }
}

# Required by Foundry for Claude deployments (modelProviderData). Applying this
# accepts Anthropic's Marketplace offer terms for your organization. Review
# https://www.anthropic.com/legal/commercial-terms first and use your real details.
variable "claude_organization_name" {
  type = string
}

variable "claude_country_code" {
  type    = string
  default = "SE"
  validation {
    condition     = length(var.claude_country_code) == 2
    error_message = "Two-letter country code."
  }
}

variable "claude_industry" {
  type    = string
  default = "finance"
  validation {
    condition     = contains(["technology", "finance", "healthcare", "education", "retail", "manufacturing", "government", "media", "other"], var.claude_industry)
    error_message = "Must be one of the lowercase Foundry industry values."
  }
}

variable "allow_foundry_api_keys" {
  description = "false = Entra ID only (recommended). true lets developers use ANTHROPIC_FOUNDRY_API_KEY, e.g. from Docker."
  type        = bool
  default     = false
}

variable "developer_principal_ids" {
  description = "Entra object IDs of people/groups who may call Claude and read reports from their machines."
  type        = list(string)
  default     = []
}

# ---------------------------------------------------------------------------
# Apps. First deploy needs images in ACR before the apps can start, so bootstrap is:
#   terraform apply -target=azurerm_container_registry.main
#   az acr build ... (see Makefile / deploy workflow)
#   terraform apply -var image_tag=<tag>
# Set deploy_apps = false to provision only the platform (Foundry, storage, ...).
# ---------------------------------------------------------------------------
variable "deploy_apps" {
  type    = bool
  default = true
}

variable "image_tag" {
  type    = string
  default = "latest"
}

variable "schedule_cron" {
  description = "When the analysis job runs (cron, evaluated in UTC). Empty string = no schedule; start runs manually with `make run-job`."
  type        = string
  default     = "0 6 * * 1-5" # 07:00 Stockholm (winter), weekdays
}

variable "watchlist" {
  type    = string
  default = "DEMO-A,DEMO-B"
}

variable "benchmark" {
  type    = string
  default = "DEMO-IDX"
}

variable "max_budget_usd" {
  description = "Hard spend cap per analysis run."
  type        = number
  default     = 3
}

variable "min_grounding_ratio" {
  type    = number
  default = 0.9
}

variable "market_data_provider" {
  description = "local (bundled synthetic data), alphavantage or http (your vendor). Non-local providers read the API key from Key Vault secret 'market-data-api-key'."
  type        = string
  default     = "local"

  validation {
    condition     = contains(["local", "alphavantage", "http"], var.market_data_provider)
    error_message = "market_data_provider must be local, alphavantage or http."
  }
}

variable "alphavantage_premium" {
  description = "true if the Alpha Vantage key is premium: adjusted daily prices with full history instead of 100 unadjusted bars."
  type        = bool
  default     = false
}

variable "market_data_base_url" {
  type    = string
  default = ""
}

variable "sec_user_agent" {
  description = "Contact string SEC requires for EDGAR access, e.g. 'Acme Research research@acme.example'."
  type        = string
}

variable "mcp_min_replicas" {
  description = "0 = scale to zero between runs (cheapest; first call has a cold start)."
  type        = number
  default     = 0
}

variable "tags" {
  type    = map(string)
  default = {}
}
