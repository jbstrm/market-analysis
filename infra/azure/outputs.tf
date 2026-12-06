output "resource_group" {
  value = azurerm_resource_group.main.name
}

output "acr_name" {
  value = azurerm_container_registry.main.name
}

output "acr_login_server" {
  value = azurerm_container_registry.main.login_server
}

output "foundry_resource" {
  description = "Use as ANTHROPIC_FOUNDRY_RESOURCE."
  value       = azapi_resource.foundry.name
}

output "claude_deployments" {
  value = local.claude_families
}

output "reports_url" {
  value = "az://${azurerm_storage_container.reports.name} (account ${azurerm_storage_account.reports.name})"
}

output "key_vault_name" {
  value = azurerm_key_vault.main.name
}

output "job_name" {
  value = var.deploy_apps ? azurerm_container_app_job.stock_analyst[0].name : null
}

output "local_dev_env" {
  description = "Paste into config/azure.env to run the agent on your laptop against this Foundry resource (after `az login`)."
  value       = <<-EOT
    CLAUDE_CODE_USE_FOUNDRY=1
    ANTHROPIC_FOUNDRY_RESOURCE=${azapi_resource.foundry.name}
    ANTHROPIC_DEFAULT_OPUS_MODEL=${local.model_env.ANTHROPIC_DEFAULT_OPUS_MODEL}
    ANTHROPIC_DEFAULT_SONNET_MODEL=${local.model_env.ANTHROPIC_DEFAULT_SONNET_MODEL}
    ANTHROPIC_DEFAULT_HAIKU_MODEL=${local.model_env.ANTHROPIC_DEFAULT_HAIKU_MODEL}
  EOT
}
