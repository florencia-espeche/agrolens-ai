// Infraestructura de práctica de AgroLens en Azure.
//
// Crea, en un grupo de recursos propio:
// - Una API en App Service endurecida: solo HTTPS, TLS 1.2, sin FTP ni contraseñas de publicación.
// - Identidad administrada y Key Vault: la API lee sus claves sin guardarlas en la configuración.
// - Application Insights con un espacio de Log Analytics y un tope diario de datos.
// - Alertas: solicitudes fallidas, API caída (prueba de disponibilidad) y posible fuerza bruta.
// - Un presupuesto mensual con avisos por correo.
// - Una identidad para que GitHub Actions publique la API sin contraseñas (OIDC).
//
// Las claves no van en este archivo: se cargan en Key Vault después de desplegar.
// Ver docs/GUIA_INFRAESTRUCTURA.md.

targetScope = 'resourceGroup'

@description('Prefijo de los nombres de los recursos.')
@maxLength(12)
param nombre string = 'agrolens'

@description('Región de los recursos.')
param ubicacion string = resourceGroup().location

@description('Correo que recibe las alertas y los avisos de presupuesto.')
param correoAlertas string

@description('Object ID de tu usuario en Entra ID, para que puedas cargar las claves en Key Vault. Se obtiene con: az ad signed-in-user show --query id -o tsv')
param idAdministrador string

@description('Repositorio de GitHub que puede publicar la API, con el formato usuario/repositorio.')
param repositorioGithub string = 'florencia-espeche/agrolens-ai'

@description('Subject claim OIDC exacto emitido por GitHub Actions (con IDs numéricos inmutables de cuenta y repositorio contra ataques de renombrado). Vacío usa repo:usuario/repositorio:ref:refs/heads/main.')
param sujetoOidcGithub string = 'repo:florencia-espeche@19168613/agrolens-ai@1465808283:ref:refs/heads/main'

@description('Plan de App Service. F1 es gratuito; B1 permite que la API no se duerma.')
@allowed([
  'F1'
  'B1'
])
param planSku string = 'F1'

@description('Nombre de un App Service Plan existente en el grupo, si se quiere reutilizar (por ejemplo para no superar el límite de 1 plan F1 gratuito por región). Vacío crea uno nuevo.')
param planExistente string = ''

@description('Nombre de una Web App existente en el grupo, si se quiere endurecer y migrar a Key Vault en el lugar. Vacío crea una nueva.')
param apiExistente string = ''

@description('Email del primer usuario Asesor.')
param emailAdministradorApp string

@description('Cuentas de solo lectura de la API, separadas por comas.')
param usuariosSoloLectura string = 'demo@agrolens.local'

@description('Crear el presupuesto mensual. Algunos tipos de suscripción no permiten presupuestos: en ese caso, false.')
param crearPresupuesto bool = true

@description('Tope del presupuesto mensual del grupo de recursos, en dólares.')
param presupuestoMensual int = 10

@description('Primer día del mes en que empieza el presupuesto. No cambiar.')
param inicioPresupuesto string = utcNow('yyyy-MM-01')

var sufijo = take(uniqueString(resourceGroup().id), 6)
var apiNombre = empty(apiExistente) ? '${nombre}-api-${sufijo}' : apiExistente
var bovedaNombre = 'kv-${nombre}-${sufijo}'
var planNombre = 'asp-${nombre}-${sufijo}'
var etiquetas = {
  proyecto: 'agrolens'
  entorno: 'laboratorio'
}

// Roles integrados de Azure
var rolLectorSecretos = '4633458b-17de-408a-b874-0445c86b69e6' // Key Vault Secrets User
var rolOficialSecretos = 'b86a8fe4-44ce-4948-aee5-eccb2c155cd7' // Key Vault Secrets Officer
var rolColaboradorSitio = 'de139f84-1756-47ae-9be6-808fbbe84772' // Website Contributor

// ----------------------------------------------------------------- monitoreo

resource registros 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: 'log-${nombre}-${sufijo}'
  location: ubicacion
  tags: etiquetas
  properties: {
    sku: {
      name: 'PerGB2018'
    }
    retentionInDays: 30
    // Tope diario de datos, para que un error o un ataque no genere costos inesperados.
    workspaceCapping: {
      dailyQuotaGb: json('0.2')
    }
  }
}

resource insights 'Microsoft.Insights/components@2020-02-02' = {
  name: 'appi-${nombre}-${sufijo}'
  location: ubicacion
  tags: etiquetas
  kind: 'web'
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: registros.id
  }
}

// ----------------------------------------------------------------- claves

resource boveda 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: bovedaNombre
  location: ubicacion
  tags: etiquetas
  properties: {
    tenantId: subscription().tenantId
    sku: {
      family: 'A'
      name: 'standard'
    }
    // Permisos con roles de Azure (RBAC), no con políticas de acceso heredadas.
    enableRbacAuthorization: true
    enableSoftDelete: true
    softDeleteRetentionInDays: 7
    // En producción real activar enablePurgeProtection: true. En laboratorio se omite para poder purgar y recrear sin costo.
  }
}

// Tu usuario puede crear y cambiar claves.
resource accesoAdministrador 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(boveda.id, idAdministrador, rolOficialSecretos)
  scope: boveda
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', rolOficialSecretos)
    principalId: idAdministrador
    principalType: 'User'
  }
}

// ----------------------------------------------------------------- API

resource planNuevo 'Microsoft.Web/serverfarms@2023-12-01' = if (empty(planExistente)) {
  name: planNombre
  location: ubicacion
  tags: etiquetas
  kind: 'linux'
  sku: {
    name: planSku
  }
  properties: {
    reserved: true
  }
}

resource planActual 'Microsoft.Web/serverfarms@2023-12-01' existing = if (!empty(planExistente)) {
  name: planExistente
}

// Referencia a una clave de Key Vault: App Service la resuelve con su identidad administrada.
func referenciaClave(vault string, clave string) string => '@Microsoft.KeyVault(VaultName=${vault};SecretName=${clave})'

resource api 'Microsoft.Web/sites@2023-12-01' = {
  name: apiNombre
  location: ubicacion
  tags: etiquetas
  kind: 'app,linux'
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    serverFarmId: empty(planExistente) ? planNuevo.id : planActual.id
    httpsOnly: true
    clientAffinityEnabled: false
    keyVaultReferenceIdentity: 'SystemAssigned'
    siteConfig: {
      linuxFxVersion: 'PYTHON|3.13'
      appCommandLine: 'python -m uvicorn main:app --host 0.0.0.0 --port 8000'
      minTlsVersion: '1.2'
      scmMinTlsVersion: '1.2'
      ftpsState: 'Disabled'
      http20Enabled: true
      healthCheckPath: '/health'
      alwaysOn: planSku != 'F1'
      appSettings: [
        { name: 'SCM_DO_BUILD_DURING_DEPLOYMENT', value: 'true' }
        { name: 'ENTORNO', value: 'produccion' }
        { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', value: insights.properties.ConnectionString }
        { name: 'ADMIN_DEFAULT_EMAIL', value: emailAdministradorApp }
        { name: 'USUARIOS_SOLO_LECTURA', value: usuariosSoloLectura }
        { name: 'DATABASE_URL', value: referenciaClave(bovedaNombre, 'database-url') }
        { name: 'JWT_SECRET', value: referenciaClave(bovedaNombre, 'jwt-secret') }
        { name: 'ADMIN_DEFAULT_PASSWORD', value: referenciaClave(bovedaNombre, 'admin-default-password') }
        { name: 'GEMINI_API_KEY', value: referenciaClave(bovedaNombre, 'gemini-api-key') }
      ]
    }
  }
}

// Sin usuario y contraseña de publicación: solo se publica con identidades de Entra ID.
resource sinFtp 'Microsoft.Web/sites/basicPublishingCredentialsPolicies@2023-12-01' = {
  parent: api
  name: 'ftp'
  properties: {
    allow: false
  }
}

resource sinScm 'Microsoft.Web/sites/basicPublishingCredentialsPolicies@2023-12-01' = {
  parent: api
  name: 'scm'
  properties: {
    allow: false
  }
}

// La API solo puede leer las claves, no cambiarlas.
resource accesoApi 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(boveda.id, api.id, rolLectorSecretos)
  scope: boveda
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', rolLectorSecretos)
    principalId: api.identity.principalId
    principalType: 'ServicePrincipal'
  }
}

// ----------------------------------------------------------------- publicación desde GitHub (OIDC)

resource identidadGithub 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-${nombre}-github'
  location: ubicacion
  tags: etiquetas
}

// Solo la rama main de este repositorio (validada por su ID inmutable) puede usar la identidad.
resource credencialGithub 'Microsoft.ManagedIdentity/userAssignedIdentities/federatedIdentityCredentials@2023-01-31' = {
  parent: identidadGithub
  name: 'github-main'
  properties: {
    issuer: 'https://token.actions.githubusercontent.com'
    subject: empty(sujetoOidcGithub) ? 'repo:${repositorioGithub}:ref:refs/heads/main' : sujetoOidcGithub
    audiences: [
      'api://AzureADTokenExchange'
    ]
  }
}

// Mínimo privilegio: GitHub puede publicar en esta API y en nada más.
resource accesoGithub 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(api.id, identidadGithub.id, rolColaboradorSitio)
  scope: api
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', rolColaboradorSitio)
    principalId: identidadGithub.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

// ----------------------------------------------------------------- alertas

resource grupoAcciones 'Microsoft.Insights/actionGroups@2023-01-01' = {
  name: 'ag-${nombre}-correo'
  location: 'global'
  tags: etiquetas
  properties: {
    groupShortName: 'agrolens'
    enabled: true
    emailReceivers: [
      {
        name: 'correo'
        emailAddress: correoAlertas
        useCommonAlertSchema: true
      }
    ]
  }
}

resource alertaFallas 'Microsoft.Insights/metricAlerts@2018-03-01' = {
  name: '${nombre} - solicitudes fallidas'
  location: 'global'
  tags: etiquetas
  properties: {
    description: 'Más de 3 solicitudes fallidas en 5 minutos.'
    severity: 2
    enabled: true
    scopes: [
      insights.id
    ]
    evaluationFrequency: 'PT1M'
    windowSize: 'PT5M'
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria'
      allOf: [
        {
          name: 'fallas'
          criterionType: 'StaticThresholdCriterion'
          metricNamespace: 'microsoft.insights/components'
          metricName: 'requests/failed'
          operator: 'GreaterThan'
          threshold: 3
          timeAggregation: 'Count'
        }
      ]
    }
    actions: [
      {
        actionGroupId: grupoAcciones.id
      }
    ]
  }
}

// Prueba de disponibilidad: Azure consulta /health desde tres regiones cada 5 minutos.
resource pruebaDisponibilidad 'Microsoft.Insights/webtests@2022-06-15' = {
  name: '${nombre}-health'
  location: ubicacion
  tags: union(etiquetas, {
    'hidden-link:${insights.id}': 'Resource'
  })
  kind: 'standard'
  properties: {
    SyntheticMonitorId: '${nombre}-health'
    Name: '${nombre} - /health'
    Kind: 'standard'
    Enabled: true
    Frequency: 300
    Timeout: 30
    RetryEnabled: true
    Locations: [
      { Id: 'us-va-ash-azr' }
      { Id: 'latam-br-gru-edge' }
      { Id: 'us-tx-sn1-azr' }
    ]
    Request: {
      RequestUrl: 'https://${api.properties.defaultHostName}/health'
      HttpVerb: 'GET'
    }
    ValidationRules: {
      ExpectedHttpStatusCode: 200
      SSLCheck: true
      SSLCertRemainingLifetimeCheck: 7
    }
  }
}

resource alertaCaida 'Microsoft.Insights/metricAlerts@2018-03-01' = {
  name: '${nombre} - API caída'
  location: 'global'
  tags: etiquetas
  properties: {
    description: '/health falla desde 2 o más regiones.'
    severity: 1
    enabled: true
    scopes: [
      pruebaDisponibilidad.id
      insights.id
    ]
    evaluationFrequency: 'PT1M'
    windowSize: 'PT5M'
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.WebtestLocationAvailabilityCriteria'
      webTestId: pruebaDisponibilidad.id
      componentId: insights.id
      failedLocationCount: 2
    }
    actions: [
      {
        actionGroupId: grupoAcciones.id
      }
    ]
  }
}

// Detección de fuerza bruta con los eventos de seguridad de la API (T1110.001).
resource alertaFuerzaBruta 'Microsoft.Insights/scheduledQueryRules@2023-03-15-preview' = {
  name: '${nombre} - posible fuerza bruta'
  location: ubicacion
  tags: etiquetas
  kind: 'LogAlert'
  properties: {
    description: '5 o más inicios de sesión fallidos desde una IP contra una cuenta en 5 minutos. MITRE T1110.001.'
    severity: 2
    enabled: true
    scopes: [
      insights.id
    ]
    evaluationFrequency: 'PT5M'
    windowSize: 'PT15M'
    criteria: {
      allOf: [
        {
          query: '''
traces
| where message == "evento_seguridad login_fallido"
| extend ip = tostring(customDimensions.ip_origen), cuenta = tostring(customDimensions.email_hash)
| summarize intentos = count() by ip, cuenta, bin(timestamp, 5m)
| where intentos >= 5
'''
          timeAggregation: 'Count'
          operator: 'GreaterThan'
          threshold: 0
          failingPeriods: {
            numberOfEvaluationPeriods: 1
            minFailingPeriodsToAlert: 1
          }
          dimensions: [
            {
              name: 'ip'
              operator: 'Include'
              values: [
                '*'
              ]
            }
          ]
        }
      ]
    }
    actions: {
      actionGroups: [
        grupoAcciones.id
      ]
    }
  }
}

// ----------------------------------------------------------------- costos

resource presupuesto 'Microsoft.Consumption/budgets@2023-05-01' = if (crearPresupuesto) {
  name: 'presupuesto-${nombre}'
  properties: {
    category: 'Cost'
    amount: presupuestoMensual
    timeGrain: 'Monthly'
    timePeriod: {
      startDate: inicioPresupuesto
    }
    notifications: {
      gasto80: {
        enabled: true
        operator: 'GreaterThanOrEqualTo'
        threshold: 80
        thresholdType: 'Actual'
        contactEmails: [
          correoAlertas
        ]
      }
      pronostico100: {
        enabled: true
        operator: 'GreaterThanOrEqualTo'
        threshold: 100
        thresholdType: 'Forecasted'
        contactEmails: [
          correoAlertas
        ]
      }
    }
  }
}

// ----------------------------------------------------------------- datos para los pasos siguientes

output urlApi string = 'https://${api.properties.defaultHostName}'
output nombreApi string = api.name
output nombreBoveda string = boveda.name
output nombreInsights string = insights.name
output nombreWorkspace string = registros.name
output githubClientId string = identidadGithub.properties.clientId
output githubTenantId string = subscription().tenantId
output githubSubscriptionId string = subscription().subscriptionId
