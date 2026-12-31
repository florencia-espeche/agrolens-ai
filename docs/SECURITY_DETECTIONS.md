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
| `usuario_creado` (user created) | An advisor creates a user | Warning |
| `usuario_rol_cambiado` (role changed) | A user's role changes | Warning |
| `usuario_cliente_cambiado` (client changed) | A user moves to another client | Warning |
| `usuario_password_cambiada` (password changed) | An advisor changes a user's password | Warning |
| `usuario_habilitado`, `usuario_deshabilitado` (enabled, disabled) | A user's status changes | Warning |

Fields of each event (in `customDimensions`): `evento`, `ip_origen`, `ruta`, `motivo`, `email_hash`, `usuario_id`, `rol` and `objetivo_id`. For user changes, `usuario_id` is who made the change and `objetivo_id` is the user affected.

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

### New users and permission changes (T1136, T1098)

An attacker who takes over an advisor account can create another one to keep access.

```kusto
traces
| where timestamp > ago(24h)
| where message startswith "evento_seguridad usuario_"
| project timestamp, event = tostring(customDimensions.evento), actor = tostring(customDimensions.usuario_id),
          target = tostring(customDimensions.objetivo_id), detail = tostring(customDimensions.motivo),
          ip = tostring(customDimensions.ip_origen)
| order by timestamp desc
```

---

## 3. Simulate an attack and detect it

Only against **your own** API, such as the Azure practice copy. It uses non-existent accounts (`.invalid` domain), so no real user is affected.

```bash
# Brute force: 15 passwords against one account. From attempt 11, the API answers 429.
python scripts/simular_fuerza_bruta.py --url https://YOUR-API.azurewebsites.net --confirmo es-mi-api

# Password spraying: one password against 15 accounts
python scripts/simular_fuerza_bruta.py --url https://YOUR-API.azurewebsites.net --confirmo es-mi-api --modo spraying

# Slow password spraying: 6 accounts in about 23 minutes
python scripts/simular_fuerza_bruta.py --url https://YOUR-API.azurewebsites.net --confirmo es-mi-api --modo spraying --intentos 6 --pausa 270

# Compromised account: successful sign-in after failures and access to other clients' fields. Asks for your own CLIENTE account
python scripts/simular_cuenta_comprometida.py --url https://YOUR-API.azurewebsites.net --confirmo es-mi-api
```

---

## 4. Alerting and Microsoft Sentinel

- **Azure Monitor:** a custom log search alert runs the brute force query every 5 minutes and emails the action group when it returns any rows.
- **Microsoft Sentinel:** the same data lives in the `AppTraces` table of the Log Analytics workspace. [`infra/sentinel.bicep`](../infra/sentinel.bicep) deploys five scheduled analytics rules as code (`T1110.001`, `T1110.003`, `T1078` and `T1213`), mapping source IPs and accounts as entities to open incidents automatically:

```kusto
AppTraces
| where TimeGenerated > ago(15m)
| where Message == "evento_seguridad login_fallido"
| extend ip = tostring(Properties.ip_origen), account = tostring(Properties.email_hash)
| summarize accounts = dcount(account), attempts = count() by ip
| where accounts >= 5
```

### Rules as code

| Rule | What it looks for | Runs every | Looks back |
|---|---|---|---|
| Password spraying | One IP fails on 5 or more accounts | 5 minutes | 15 minutes |
| Slow password spraying | One IP fails on 5 or more accounts, with 4 or fewer every 15 minutes | 1 hour | 24 hours |
| Brute force against one account | One IP fails 8 or more times on the same account | 5 minutes | 15 minutes |
| Successful sign-in after failures | An account signs in after 5 or more failures | 5 minutes | 1 hour |
| Access to other clients' data (IDOR) | A user gets 3 or more denied requests | 5 minutes | 15 minutes |

**False positives:** people in the same office share an IP. If five of them mistype their password on the same day, the slow spraying rule fires. Before blocking the IP, check whether they signed in correctly afterwards.

### Test results

The full analysis is in the [incident report](INCIDENT_2026-12-31_password_spraying.md).

Test run on December 31, 2026 (Argentina time), against my own API on Azure and using non-existent accounts. The source IP is masked in the screenshots.

| Simulated attack | Attempts | API response |
|---|---|---|
| Password spraying (`T1110.003`): one password against 8 accounts | 8 | `401` for all |
| Brute force (`T1110.001`): 12 passwords against one account | 12 | `401` for the first 10, then `429` (locked) from attempt 11 |

**1. The logs.** They held 18 `login_fallido` (failed sign-in) events across 9 accounts and 2 `login_bloqueado` (lockout) events. The password spraying query found them:

![KQL query and its result: 9 accounts and 18 attempts from one IP](img/consulta-kql.png)

**2. The incident.** The attack ran at 02:42 and Sentinel created the incident at 02:50, with medium severity:

![Incident overview in Microsoft Sentinel](img/sentinel-incidente.png)

**3. The alerts.** The three alerts from the rule were grouped into a single incident, under Credential Access:

![Three alerts grouped in the incident](img/sentinel-alertas.png)

**4. The evidence.** The source IP was linked as an entity:

![Incident evidence with the source IP masked](img/sentinel-evidencia-ip.png)

This closes the loop: **AgroLens** generates the events, **Azure** detects them and **[SOC AI](https://github.com/florencia-espeche/soc-ai)** can triage them.
