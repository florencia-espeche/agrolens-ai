# Simulated Incident Report: API Unable to Reach the Database

**English** | [Español](INCIDENTE_2026-12-16_base_de_datos.md)

> Practice simulation run in my own environment. The version hosted on Render was not modified.

| Item | Detail |
|---|---|
| Date | December 16, 2026 |
| Service | AgroLens API on Azure App Service |
| Severity | 1 - Error |
| Start | 19:45:22 |
| Recovery | 21:42:48 |
| Duration | 1 hour 57 minutes |
| Failed requests | 43 responses with status 503 on `/health` |
| Status | Resolved |

Times are in Córdoba, Argentina (UTC-3). The failure was kept active on purpose to set up and test the alerts.

## Impact

The API could not query the database and returned `503`. In a real scenario, users would not have been able to sign in or view their fields.

## Timeline

| Time | Event |
|---|---|
| 19:45 | First 503 error on `/health` |
| 19:47 | Errors detected with a KQL query in Application Insights |
| 20:21 | First automatic alert, after creating the rule in Azure Monitor |
| 21:27 | Second alert: the failure continues |
| 21:36 | Third alert: the failure continues |
| 21:42 | Configuration restored and `/health` responds correctly again |

## Diagnosis

**1. What was failing**

```kusto
requests
| where timestamp > ago(1h)
| where success == false
| summarize errors = count() by name, resultCode
| order by errors desc
```

The results showed 503 responses on `GET /health`. There were also 404 errors on `robots933456.txt`, which were ruled out because they are automatic App Service checks.

**2. Why it was failing**

```kusto
traces
| where timestamp > ago(1h)
| where severityLevel >= 3
| summarize total = count(), first_seen = min(timestamp), last_seen = max(timestamp) by message
```

The logs showed that the API could not connect to the database.

## Root Cause

The `DATABASE_URL` variable pointed to a server that does not exist.

## Resolution

The correct `DATABASE_URL` value was restored in the App Service configuration.

## Verification

`/health` returned `{"status":"ok","database":"ok"}`. The recovery time was confirmed with Application Insights logs.

## Lessons Learned

- An alert can close because traffic stopped, even if the failure continues. Always verify the service before closing an incident.
- The alert was created during the investigation, so the first detection was manual. Monitoring should be in place before going live.
- Not every error is an incident: real failures must be separated from automatic checks.

## Prevention

- Active Azure Monitor alert: more than 3 failed requests in 5 minutes, with email notification.
- Check `/health` after every configuration change.
- Next step: a recurring availability test, to detect failures even when there are no users.
