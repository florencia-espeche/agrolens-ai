# Guide: AgroLens Azure Infrastructure with Bicep

**English** | [Español](GUIA_INFRAESTRUCTURA.md)

This guide deploys an isolated practice copy of the API—separate from Render and the live demo database—using [`infra/main.bicep`](../infra/main.bicep). Everything runs from **Azure Cloud Shell** with nothing to install locally.

Secrets are always loaded directly into Key Vault from Cloud Shell—never stored in GitHub, Bicep files or chat messages.

## Resources Deployed

| Resource | Purpose |
|---|---|
| App Service (Linux, Python 3.13) | Hardened API: HTTPS only, TLS 1.2, FTP and basic publishing credentials disabled, ARR affinity off, `/health` probe |
| System-Assigned Managed Identity | Reads secrets from Key Vault without storing them in app settings |
| Key Vault (RBAC) | Stores `DATABASE_URL`, `JWT_SECRET`, initial Advisor password and Gemini API key |
| Application Insights & Log Analytics | Requests, errors and security telemetry, capped at 0.2 GB/day |
| Azure Monitor Alerts | More than 3 failed requests in 5 minutes, API down and brute-force attempts (`T1110.001`) |
| Availability Test | Queries `/health` from three regions every 5 minutes |
| Monthly Budget | Email alerts at 80% actual spend and 100% forecasted spend |
| GitHub OIDC Managed Identity | Passwordless GitHub Actions deployment scoped only to `main` and this Web App |
| Microsoft Sentinel *(optional)* | [`infra/sentinel.bicep`](../infra/sentinel.bicep) enables Sentinel and deploys scheduled analytics rules (`T1110.001`, `T1110.003`, `T1078`, `T1213`) |

**Least privilege (RBAC):** the API can only read secrets (*Key Vault Secrets User*), your admin account manages secrets (*Key Vault Secrets Officer*), and GitHub Actions can only deploy to this Web App (*Website Contributor*).

---

## 1. Create an Isolated Database

The Azure lab copy should not share Render's database so outage or attack simulations never affect the public demo.

1. On `supabase.com`, create a new project named `agrolens-lab`.
2. In **SQL Editor**, run `database/schema.sql` and then `database/seed_lotes.sql`.
3. Under **Connect**, copy the **Session pooler** connection string (direct IPv6 connections may not work from App Service).

---

## 2. Deploy the Infrastructure

In `portal.azure.com`, open **Cloud Shell** (`>_`) and choose **Bash**:

```bash
git clone https://github.com/florencia-espeche/agrolens-ai.git
cd agrolens-ai

GROUP=rg-agrolens-lab
az group create -n $GROUP -l brazilsouth

az deployment group create -g $GROUP -f infra/main.bicep \
  -p correoAlertas=YOUR_EMAIL \
     emailAdministradorApp=YOUR_EMAIL \
     idAdministrador=$(az ad signed-in-user show --query id -o tsv)
```

If your subscription type does not support consumption budgets, re-run adding `crearPresupuesto=false`.

Save the outputs for the next steps:

```bash
out() { az deployment group show -g $GROUP -n main --query "properties.outputs.$1.value" -o tsv; }
API=$(out nombreApi)
KV=$(out nombreBoveda)
echo "API: $API"; echo "Key Vault: $KV"
```

---

## 3. Load Secrets into Key Vault

`read -s` keeps values off the screen and out of shell history:

```bash
# Session signing key (generated automatically)
az keyvault secret set --vault-name $KV -n jwt-secret --value "$(openssl rand -hex 32)" -o none

# Supabase connection string (Session pooler)
read -s -p "DATABASE_URL: " VAL; echo
az keyvault secret set --vault-name $KV -n database-url --value "$VAL" -o none; unset VAL

# Initial Advisor password
read -s -p "Advisor password: " VAL; echo
az keyvault secret set --vault-name $KV -n admin-default-password --value "$VAL" -o none; unset VAL

# Optional: Gemini API key for the field assistant
read -s -p "GEMINI_API_KEY: " VAL; echo
az keyvault secret set --vault-name $KV -n gemini-api-key --value "$VAL" -o none; unset VAL

az webapp restart -g $GROUP -n $API
```

Check **Settings > Environment variables** on the Web App in the Azure Portal: Key Vault references should show a green check mark. If any reference fails to resolve, the API refuses to start on purpose rather than running with an unresolved string.

---

## 4. Configure Passwordless Deployment from GitHub (OIDC)

1. Print the non-secret identifiers for GitHub:

   ```bash
   for v in githubClientId githubTenantId githubSubscriptionId nombreApi; do echo "$v: $(out $v)"; done
   ```

2. In your GitHub repository, open **Settings > Secrets and variables > Actions > Variables** and create:

   | Variable | Value |
   |---|---|
   | `AZURE_CLIENT_ID` | `githubClientId` |
   | `AZURE_TENANT_ID` | `githubTenantId` |
   | `AZURE_SUBSCRIPTION_ID` | `githubSubscriptionId` |
   | `AZURE_WEBAPP_NAME` | `nombreApi` |

3. Under **Actions > Deploy API to Azure**, click **Run workflow**. It runs the test suite, deploys the API via OIDC and checks `/health`.

---

## 5. Enable Microsoft Sentinel Rules (Optional)

To onboard Sentinel and deploy the scheduled analytics rules as code:

```bash
WORKSPACE=$(az monitor log-analytics workspace list -g $GROUP --query "[0].name" -o tsv)
az deployment group create -g $GROUP -f infra/sentinel.bicep -p nombreWorkspace=$WORKSPACE
```

Review Microsoft Sentinel trial/pricing terms in the portal before enabling it.

---

## 6. Verify & Test Detections

```bash
curl https://$API.azurewebsites.net/health
```

Expected response: `{"status":"ok","database":"ok"}`.

- **Microsoft Defender for Cloud > Recommendations:** App Service checks for HTTPS, TLS and FTP appear healthy.
- **Simulate brute force / password spraying:**

  ```bash
  python scripts/simular_fuerza_bruta.py --url https://$API.azurewebsites.net --confirmo es-mi-api
  python scripts/simular_fuerza_bruta.py --url https://$API.azurewebsites.net --confirmo es-mi-api --modo spraying
  ```

  Within 5–15 minutes, Azure Monitor sends the brute-force email alert and Microsoft Sentinel opens a password-spraying incident with the source IP mapped as an entity.

---

## 7. Cleanup

To delete all lab resources when finished:

```bash
az group delete -n rg-agrolens-lab --yes
```
