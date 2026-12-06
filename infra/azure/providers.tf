terraform {
  required_version = ">= 1.6"
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.20"
    }
    azapi = {
      source  = "azure/azapi"
      version = "~> 2.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }

  # Use remote state for anything shared. Create the storage account once, then uncomment
  # (or pass -backend-config=... in CI):
  # backend "azurerm" {
  #   resource_group_name  = "rg-tfstate"
  #   storage_account_name = "sttfstateXXXX"
  #   container_name       = "tfstate"
  #   key                  = "market-analysis/dev.tfstate"
  #   use_azuread_auth     = true
  # }
}

provider "azurerm" {
  features {}
  subscription_id     = var.subscription_id
  storage_use_azuread = true # storage account has shared keys disabled

  # Registered on top of the provider's default set. A new subscription does not have
  # Container Apps enabled, and creating the environment fails without it.
  resource_providers_to_register = ["Microsoft.App"]
}

provider "azapi" {
  subscription_id = var.subscription_id
}
