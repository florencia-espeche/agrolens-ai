# AgroLens Security Detections

**English** | [Español](DETECCIONES_SEGURIDAD.md)

The API logs every security event with fixed fields. On Azure they reach Application Insights, where they are queried with KQL, turned into alerts and forwarded to Microsoft Sentinel.

Events never include passwords, tokens or plain-text emails. The email is stored as an identifier (`email_hash`) that groups attempts against the same account without revealing it.

---

## 1. Events logged by the API

| Event | When it happens | Level |
|---|---|---|
| `login_fallido` (failed sign-in) | Wrong password, unknown user or disabled user | Warning |
| `login_bloqueado` (sign-in blocked) | Too many failed attempts per email (10) or per IP (30) within 5 minutes | Warning |
| `login_exitoso` (successful sign-in) | Correct sign-in | Information |
| `sesion_invalida` (invalid session) | Tampered or expired token, or a removed user | Warning |
| `acceso_denegado` (access denied) | A client requests another client's field, or a non-advisor uses an advisor feature | Warning |
| `escritura_bloqueada` (write blocked) | The demo account tries to change data | Warning |
| `limite_chat` (chat limit) | A user exceeds the hourly limit of AI assistant queries | Warning |

Fields of each event (in `customDimensions`): `evento`, `ip_origen`, `ruta`, `motivo`, `email_hash`, `usuario_id` and `rol`.

---

## 2. KQL detections

Run them in **appi-agrolens > Logs**.

### Brute force: many passwords against one account (T1110.001)

```kusto
traces
| where timestamp > ago(1h)
| where message == "evento_seguridad login_fallido"
| extend ip = tostring(customDimensions.ip_origen), account = tostring(customDimensions.email_hash)
| summarize attempts = count(), first_seen = min(timestamp), last_seen = max(timestamp) by ip, account, bin(timestamp, 5m)
| where attempts >= 5
| order by attempts desc
```

### Password spraying: one password against many accounts (T1110.003)

```kusto
traces
| where timestamp > ago(1h)
| where message == "evento_seguridad login_fallido"
| extend ip = tostring(customDimensions.ip_origen), account = tostring(customDimensions.email_hash)
| summarize accounts = dcount(account), attempts = count() by ip, bin(timestamp, 15m)
| where accounts >= 5
| order by accounts desc
```

### Successful sign-in after many failures (T1078)

```kusto
let failures = traces
    | where timestamp > ago(2h)
    | where message == "evento_seguridad login_fallido"
    | extend account = tostring(customDimensions.email_hash)
    | summarize failures = count(), last_failure = max(timestamp) by account;
traces
| where timestamp > ago(2h)
| where message == "evento_seguridad login_exitoso"
| extend account = tostring(customDimensions.email_hash), ip = tostring(customDimensions.ip_origen)
| join kind=inner failures on account
| where failures >= 5 and timestamp between (last_failure .. (last_failure + 30m))
| project timestamp, account, ip, failures, last_failure
```

### Attempts to read other clients' fields (IDOR, T1213)

```kusto
traces
| where timestamp > ago(24h)
| where message == "evento_seguridad acceso_denegado"
| extend user = tostring(customDimensions.usuario_id), ip = tostring(customDimensions.ip_origen)
| summarize attempts = count() by user, ip, bin(timestamp, 10m)
| where attempts >= 3
```

More queries, in Spanish, are in [DETECCIONES_SEGURIDAD.md](DETECCIONES_SEGURIDAD.md).

---

## 3. Simulate an attack and detect it

Only against **your own** API, such as the Azure practice copy. It uses non-existent accounts (`.invalid` domain), so no real user is affected.

```bash
# Brute force: 15 passwords against one account. From attempt 11, the API answers 429.
python scripts/simular_fuerza_bruta.py --url https://YOUR-API.azurewebsites.net --confirmo es-mi-api

# Password spraying: one password against 15 accounts
python scripts/simular_fuerza_bruta.py --url https://YOUR-API.azurewebsites.net --confirmo es-mi-api --modo spraying
```

---

## 4. Alerting and Microsoft Sentinel

- **Azure Monitor:** a custom log search alert runs the brute force query every 5 minutes and emails the action group when it returns any rows.
- **Microsoft Sentinel:** the same data lives in the `AppTraces` table of the Log Analytics workspace. [`infra/sentinel.bicep`](../infra/sentinel.bicep) deploys three scheduled analytics rules as code (`T1110.003`, `T1078` and `T1213`), mapping source IPs and accounts as entities to open incidents automatically:

```kusto
AppTraces
| where TimeGenerated > ago(15m)
| where Message == "evento_seguridad login_fallido"
| extend ip = tostring(Properties.ip_origen), account = tostring(Properties.email_hash)
| summarize accounts = dcount(account), attempts = count() by ip
| where accounts >= 5
```

This closes the loop: **AgroLens** generates the events, **Azure** detects them and **[SOC AI](https://github.com/florencia-espeche/soc-ai)** can triage them.
