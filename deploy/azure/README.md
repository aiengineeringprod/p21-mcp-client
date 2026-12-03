# Azure deployment (not verified in this project)

`main.bicep` describes the target shape: Container Apps for the API, the fixture MCP server and the UI;
PostgreSQL Flexible Server for state; Azure OpenAI with a chat deployment; and a user-assigned managed
identity holding the `Cognitive Services OpenAI User` role.

## What this template does not do
- It was **not** built with `az bicep build` or deployed. No Azure access was available for this verification.
- The API key is not used in Azure: the planner uses `DefaultAzureCredential` with the managed identity
  when `AZURE_OPENAI_API_KEY` is empty. The UI's proxy target and the internal fixture URL must be checked.
- The PostgreSQL password is passed as a secure parameter. Move it to Key Vault for production.
- The fixture MCP server is included for demonstration only. A real deployment should point `MCP_SERVERS`
  at the actual tool servers, with an allowlist for each.
- There is no network isolation beyond internal ingress for the API and fixture. Private endpoints,
  WAF and diagnostic settings are deferred.

## Outline
```bash
az group create -n rg-p21-mcp -l westeurope
az deployment group create -g rg-p21-mcp -f main.bicep \
  --parameters apiImage=<acr>/p21-api:1.0.0 uiImage=<acr>/p21-ui:1.0.0 fixtureImage=<acr>/p21-api:1.0.0 \
  postgresPassword="$(openssl rand -hex 24)"
```
