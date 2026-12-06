# subscription_id comes from TF_VAR_subscription_id in CI
location                 = "swedencentral"
environment              = "dev"
claude_organization_name = "JBW Consulting AB" # legal entity; sent to Anthropic as modelProviderData
claude_country_code      = "SE"
claude_industry          = "finance"
sec_user_agent           = "JBW Consulting AB jonas@bostrom.io"

# Your own Entra object ID (az ad signed-in-user show --query id -o tsv), so you can
# run the agent locally against Foundry and read reports.
developer_principal_ids = ["5bd55042-4ef1-47e1-b63c-7ab551696641"]

# image_tag is normally passed by `make deploy-azure` / CI (git SHA).
image_tag = "latest"

market_data_provider = "alphavantage" # API key from Key Vault secret market-data-api-key
watchlist            = "SNDK,SPCX,MRVL,ASML,NVDA,ANT"
benchmark            = "SPY"
schedule_cron        = "" # manual runs only: make run-job
