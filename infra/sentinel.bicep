// Reglas de detección como código para Microsoft Sentinel.
//
// Activa Microsoft Sentinel sobre el espacio de Log Analytics creado por infra/main.bicep
// y despliega tres reglas programadas mapeadas a MITRE ATT&CK con entidades (IP y cuenta):
// - T1110.003: Password spraying (una contraseña contra 5+ cuentas desde la misma IP).
// - T1078: Inicio de sesión exitoso después de múltiples fallos previos.
// - T1213: Intentos repetidos de acceder a lotes o alertas de otros clientes (IDOR).
//
// Despliegue opcional:
//   az deployment group create -g rg-agrolens-lab -f infra/sentinel.bicep -p nombreWorkspace=log-agrolens-XXXXXX

targetScope = 'resourceGroup'

@description('Nombre del espacio de Log Analytics creado por infra/main.bicep.')
param nombreWorkspace string

resource registros 'Microsoft.OperationalInsights/workspaces@2023-09-01' existing = {
  name: nombreWorkspace
}

resource sentinel 'Microsoft.SecurityInsights/onboardingStates@2024-03-01' = {
  scope: registros
  name: 'default'
  properties: {}
}

resource reglaSpraying 'Microsoft.SecurityInsights/alertRules@2024-03-01' = {
  scope: registros
  name: guid(registros.id, 'agrolens-sentinel-password-spraying')
  kind: 'Scheduled'
  dependsOn: [
    sentinel
  ]
  properties: {
    displayName: 'AgroLens - Password spraying contra la API'
    description: 'Password spraying (MITRE T1110.003): una misma IP falla el inicio de sesión contra 5 o más cuentas distintas en 15 minutos.'
    severity: 'Medium'
    enabled: true
    query: '''
AppTraces
| where TimeGenerated > ago(15m)
| where Message == "evento_seguridad login_fallido"
| extend ip = tostring(Properties.ip_origen), cuenta = tostring(Properties.email_hash)
| where isnotempty(ip) and isnotempty(cuenta)
| summarize cuentas = dcount(cuenta), intentos = count() by ip
| where cuentas >= 5
'''
    queryFrequency: 'PT5M'
    queryPeriod: 'PT15M'
    triggerOperator: 'GreaterThan'
    triggerThreshold: 0
    suppressionDuration: 'PT1H'
    suppressionEnabled: false
    tactics: [
      'CredentialAccess'
    ]
    // La versión 2024-03-01 de la API no acepta subtécnicas: T1110.003 queda en la descripción.
    techniques: [
      'T1110'
    ]
    entityMappings: [
      {
        entityType: 'IP'
        fieldMappings: [
          {
            identifier: 'Address'
            columnName: 'ip'
          }
        ]
      }
    ]
    incidentConfiguration: {
      createIncident: true
      groupingConfiguration: {
        enabled: true
        reopenClosedIncident: false
        lookbackDuration: 'PT1H'
        matchingMethod: 'AllEntities'
      }
    }
  }
}

resource reglaCuentaComprometida 'Microsoft.SecurityInsights/alertRules@2024-03-01' = {
  scope: registros
  name: guid(registros.id, 'agrolens-sentinel-login-tras-fallos')
  kind: 'Scheduled'
  dependsOn: [
    sentinel
  ]
  properties: {
    displayName: 'AgroLens - Inicio de sesión exitoso tras múltiples fallos'
    description: 'Una cuenta inicia sesión correctamente dentro de los 30 minutos posteriores a 5 o más intentos fallidos.'
    severity: 'High'
    enabled: true
    query: '''
let fallos = AppTraces
    | where TimeGenerated > ago(1h)
    | where Message == "evento_seguridad login_fallido"
    | extend cuenta = tostring(Properties.email_hash)
    | where isnotempty(cuenta)
    | summarize fallos = count(), ultimo_fallo = max(TimeGenerated) by cuenta;
AppTraces
| where TimeGenerated > ago(30m)
| where Message == "evento_seguridad login_exitoso"
| extend cuenta = tostring(Properties.email_hash), ip = tostring(Properties.ip_origen)
| join kind=inner fallos on cuenta
| where fallos >= 5 and TimeGenerated between (ultimo_fallo .. (ultimo_fallo + 30m))
| project TimeGenerated, cuenta, ip, fallos, ultimo_fallo
'''
    queryFrequency: 'PT5M'
    queryPeriod: 'PT1H'
    triggerOperator: 'GreaterThan'
    triggerThreshold: 0
    suppressionDuration: 'PT1H'
    suppressionEnabled: false
    tactics: [
      'CredentialAccess'
      'InitialAccess'
    ]
    techniques: [
      'T1078'
    ]
    entityMappings: [
      {
        entityType: 'IP'
        fieldMappings: [
          {
            identifier: 'Address'
            columnName: 'ip'
          }
        ]
      }
      {
        entityType: 'Account'
        fieldMappings: [
          {
            identifier: 'Name'
            columnName: 'cuenta'
          }
        ]
      }
    ]
    incidentConfiguration: {
      createIncident: true
      groupingConfiguration: {
        enabled: true
        reopenClosedIncident: false
        lookbackDuration: 'PT1H'
        matchingMethod: 'AllEntities'
      }
    }
  }
}

resource reglaIdor 'Microsoft.SecurityInsights/alertRules@2024-03-01' = {
  scope: registros
  name: guid(registros.id, 'agrolens-sentinel-idor-acceso-denegado')
  kind: 'Scheduled'
  dependsOn: [
    sentinel
  ]
  properties: {
    displayName: 'AgroLens - Intentos repetidos de acceso a recursos ajenos (IDOR)'
    description: 'Un usuario acumula 3 o más eventos acceso_denegado en 15 minutos sobre lotes, alertas o funciones restringidas.'
    severity: 'Medium'
    enabled: true
    query: '''
AppTraces
| where TimeGenerated > ago(15m)
| where Message == "evento_seguridad acceso_denegado"
| extend usuario = tostring(Properties.usuario_id), ip = tostring(Properties.ip_origen), motivo = tostring(Properties.motivo)
| summarize intentos = count(), motivos = make_set(motivo, 10) by usuario, ip
| where intentos >= 3
'''
    queryFrequency: 'PT5M'
    queryPeriod: 'PT15M'
    triggerOperator: 'GreaterThan'
    triggerThreshold: 0
    suppressionDuration: 'PT1H'
    suppressionEnabled: false
    tactics: [
      'Collection'
    ]
    techniques: [
      'T1213'
    ]
    entityMappings: [
      {
        entityType: 'IP'
        fieldMappings: [
          {
            identifier: 'Address'
            columnName: 'ip'
          }
        ]
      }
      {
        entityType: 'Account'
        fieldMappings: [
          {
            identifier: 'Name'
            columnName: 'usuario'
          }
        ]
      }
    ]
    incidentConfiguration: {
      createIncident: true
      groupingConfiguration: {
        enabled: true
        reopenClosedIncident: false
        lookbackDuration: 'PT1H'
        matchingMethod: 'AllEntities'
      }
    }
  }
}
