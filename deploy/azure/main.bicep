// P21 MCP client: Azure Container Apps, PostgreSQL Flexible Server, Azure OpenAI and a managed identity.
// Not deployed or validated against Azure in this project's verification. Review before use.
@description('Short name used in resource names. Lowercase letters and digits only.')
@minLength(3)
@maxLength(12)
param prefix string = 'p21mcp'

param location string = resourceGroup().location

@description('Container image for the API. Build from backend/Dockerfile (runtime target) and push to ACR.')
param apiImage string

@description('Container image for the UI. Build from frontend/Dockerfile.')
param uiImage string

@description('Container image for the in-repo fixture MCP server (streamable HTTP). Used for demos only.')
param fixtureImage string

@description('Azure OpenAI chat deployment name. The API uses managed identity, not an API key.')
param chatDeployment string = 'chat'

@secure()
@description('PostgreSQL administrator password. Store in Key Vault and pass in at deploy time.')
param postgresPassword string

var unique = uniqueString(resourceGroup().id)

resource identity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${prefix}-id'
  location: location
}

resource openai 'Microsoft.CognitiveServices/accounts@2024-10-01' = {
  name: '${prefix}-oai-${unique}'
  location: location
  kind: 'OpenAI'
  sku: { name: 'S0' }
  properties: {
    customSubDomainName: '${prefix}-oai-${unique}'
    publicNetworkAccess: 'Enabled'
    disableLocalAuth: true
  }
}

resource openaiUser 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(openai.id, identity.id, 'cognitive-openai-user')
  scope: openai
  properties: {
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
    // Cognitive Services OpenAI User
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '5e0bd9bd-7b93-4541-a98e-c7d4b1ed4d2f')
  }
}

resource postgres 'Microsoft.DBforPostgreSQL/flexibleServers@2024-08-01' = {
  name: '${prefix}-pg-${unique}'
  location: location
  sku: { name: 'Standard_B1ms', tier: 'Burstable' }
  properties: {
    version: '16'
    administratorLogin: 'p21admin'
    administratorLoginPassword: postgresPassword
    storage: { storageSizeGB: 32 }
    backup: { backupRetentionDays: 7, geoRedundantBackup: 'Disabled' }
    highAvailability: { mode: 'Disabled' }
  }
}

resource database 'Microsoft.DBforPostgreSQL/flexibleServers/databases@2024-08-01' = {
  parent: postgres
  name: 'p21'
}

resource environment 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: '${prefix}-env'
  location: location
  properties: {}
}

resource api 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${prefix}-api'
  location: location
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${identity.id}': {} }
  }
  properties: {
    managedEnvironmentId: environment.id
    configuration: {
      ingress: { external: false, targetPort: 8000 }
      secrets: [
        { name: 'database-url', value: 'postgresql+asyncpg://p21admin:${postgresPassword}@${postgres.properties.fullyQualifiedDomainName}:5432/p21?ssl=require' }
      ]
    }
    template: {
      containers: [
        {
          name: 'api'
          image: apiImage
          env: [
            { name: 'DATABASE_URL', secretRef: 'database-url' }
            { name: 'MODEL_PROVIDER', value: 'azure' }
            { name: 'AZURE_OPENAI_ENDPOINT', value: openai.properties.endpoint }
            { name: 'AZURE_OPENAI_CHAT_DEPLOYMENT', value: chatDeployment }
            { name: 'AZURE_CLIENT_ID', value: identity.properties.clientId }
            { name: 'MCP_SERVERS', value: '[{"name":"fixture-http","transport":"streamable_http","url":"http://${prefix}-fixture/mcp","allow":["lookup_policy","word_count","search_notes"]}]' }
          ]
        }
      ]
      scale: { minReplicas: 1, maxReplicas: 2 }
    }
  }
}

resource fixture 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${prefix}-fixture'
  location: location
  properties: {
    managedEnvironmentId: environment.id
    configuration: {
      ingress: { external: false, targetPort: 8000, transport: 'http' }
    }
    template: {
      containers: [
        {
          name: 'fixture'
          image: fixtureImage
          command: ['python', '-m', 'app.mcp.fixture_server', '--transport', 'streamable-http', '--host', '0.0.0.0', '--port', '8000']
        }
      ]
      scale: { minReplicas: 1, maxReplicas: 1 }
    }
  }
}

resource ui 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${prefix}-ui'
  location: location
  properties: {
    managedEnvironmentId: environment.id
    configuration: {
      ingress: { external: true, targetPort: 8080 }
    }
    template: {
      containers: [
        {
          name: 'ui'
          image: uiImage
          env: [
            { name: 'BACKEND_UPSTREAM', value: 'http://${api.properties.configuration.ingress.fqdn}' }
          ]
        }
      ]
      scale: { minReplicas: 0, maxReplicas: 1 }
    }
  }
}

output uiUrl string = 'https://${ui.properties.configuration.ingress.fqdn}'
output apiInternalFqdn string = api.properties.configuration.ingress.fqdn
