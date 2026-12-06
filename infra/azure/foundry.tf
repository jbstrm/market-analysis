# Microsoft Foundry account + Claude deployments.
#
# azapi is used (as in Microsoft's Azure-Samples/claude starter kit) because
# `modelProviderData`, which Foundry requires for Claude deployments, is not exposed
# by azurerm_cognitive_deployment yet.

locals {
  foundry_name = "${local.name}-foundry-${local.suffix}"

  claude_families = { for k, v in var.claude_models : k => v if v != "" }

  claude_deployment_body = {
    for family, model in local.claude_families : family => {
      sku = {
        name     = "GlobalStandard"
        capacity = var.claude_capacity[family]
      }
      properties = {
        model = {
          format  = "Anthropic"
          name    = model
          version = var.claude_model_version
        }
        modelProviderData = {
          organizationName = var.claude_organization_name
          countryCode      = var.claude_country_code
          industry         = var.claude_industry
        }
        # Pinned: we upgrade deliberately, after evals pass (see evals/).
        versionUpgradeOption = "NoAutoUpgrade"
        raiPolicyName        = "Microsoft.DefaultV2"
      }
    }
  }
}

resource "azapi_resource" "foundry" {
  type      = "Microsoft.CognitiveServices/accounts@2025-10-01-preview"
  name      = local.foundry_name
  parent_id = azurerm_resource_group.main.id
  location  = azurerm_resource_group.main.location
  tags      = local.tags

  identity {
    type = "SystemAssigned"
  }

  body = {
    kind = "AIServices"
    sku  = { name = "S0" }
    properties = {
      customSubDomainName    = local.foundry_name
      allowProjectManagement = true # lets you add Foundry projects / Agent Service later
      publicNetworkAccess    = "Enabled"
      disableLocalAuth       = !var.allow_foundry_api_keys
    }
  }

  response_export_values = ["name"]
}

# Least-privilege role for keyless model calls.
resource "azurerm_role_assignment" "foundry_user_agents" {
  scope                = azapi_resource.foundry.id
  role_definition_name = "Cognitive Services User"
  principal_id         = azurerm_user_assigned_identity.agents.principal_id
}

resource "azurerm_role_assignment" "foundry_user_devs" {
  for_each             = toset(var.developer_principal_ids)
  scope                = azapi_resource.foundry.id
  role_definition_name = "Cognitive Services User"
  principal_id         = each.value
}

# Foundry serialises deployment operations per account, so these are chained
# (haiku -> sonnet -> opus) instead of using for_each, which would run in parallel.
resource "azapi_resource" "claude_haiku" {
  count                     = contains(keys(local.claude_families), "haiku") ? 1 : 0
  type                      = "Microsoft.CognitiveServices/accounts/deployments@2025-10-01-preview"
  name                      = local.claude_families["haiku"]
  parent_id                 = azapi_resource.foundry.id
  schema_validation_enabled = false # required to send modelProviderData
  body                      = local.claude_deployment_body["haiku"]
  depends_on                = [azurerm_role_assignment.foundry_user_agents]
}

resource "azapi_resource" "claude_sonnet" {
  count                     = contains(keys(local.claude_families), "sonnet") ? 1 : 0
  type                      = "Microsoft.CognitiveServices/accounts/deployments@2025-10-01-preview"
  name                      = local.claude_families["sonnet"]
  parent_id                 = azapi_resource.foundry.id
  schema_validation_enabled = false
  body                      = local.claude_deployment_body["sonnet"]
  depends_on                = [azapi_resource.claude_haiku]
}

resource "azapi_resource" "claude_opus" {
  count                     = contains(keys(local.claude_families), "opus") ? 1 : 0
  type                      = "Microsoft.CognitiveServices/accounts/deployments@2025-10-01-preview"
  name                      = local.claude_families["opus"]
  parent_id                 = azapi_resource.foundry.id
  schema_validation_enabled = false
  body                      = local.claude_deployment_body["opus"]
  depends_on                = [azapi_resource.claude_sonnet]
}
