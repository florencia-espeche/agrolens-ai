# Security Policy & Architecture

## Scope

AgroLens AI is a multi-tenant geospatial platform monitored and hardened on **Microsoft Azure**. This document summarizes the threat model, defensive controls, detection engineering rules, and vulnerability reporting process.

## Threat Model & Controls (STRIDE)

| Threat | Category | Code & Cloud Mitigation | Detection / Verification |
|---|---|---|---|
| **Credential stuffing, brute force & password spraying** | Spoofing | Constant-time PBKDF2-SHA256 verification with 600,000 iterations (including non-existent users), 12-character minimum for new passwords, per-account (10/5m) and per-IP (30/5m) lockout behind proxy-aware `X-Forwarded-For` parsing | Structured `login_fallido` / `login_bloqueado` events, Azure Monitor alert (`T1110.001`), Sentinel analytics rules (`T1110.001`, fast and slow `T1110.003`, `T1078`), [`simular_fuerza_bruta.py`](scripts/simular_fuerza_bruta.py) |
| **Cross-tenant data access (IDOR)** | Information Disclosure / Elevation of Privilege | Server-side tenant scoping on every query (`CLIENTE` bound to `cliente_id`, `ASESOR` role checks, read-only enforcement for demo accounts) | `acceso_denegado` & `escritura_bloqueada` telemetry, Sentinel IDOR rule (`T1213`), unit tests in [`test_seguridad.py`](backend/tests/test_seguridad.py) |
| **Rogue accounts or privilege changes** | Elevation of Privilege / Repudiation | User management restricted to the `ASESOR` role | `usuario_creado`, `usuario_rol_cambiado` and `usuario_password_cambiada` events with actor and target IDs, unit tests in [`test_seguridad.py`](backend/tests/test_seguridad.py) |
| **Leaked secrets in app settings or CI/CD** | Information Disclosure | System-Assigned **Managed Identity** reading secrets from **Azure Key Vault** via RBAC (`Key Vault Secrets User`); startup abort if a `@Microsoft.KeyVault(...)` reference goes unresolved; **OIDC federation** in GitHub Actions scoped to `refs/heads/main` and a single Web App | [`infra/main.bicep`](infra/main.bicep), `test_no_arranca_si_jwt_secret_es_una_referencia_sin_resolver` |
| **Session theft via XSS** | Spoofing / Information Disclosure | `Content-Security-Policy` on Next.js (`connect-src` restricted to own API origin; inline scripts still allowed for Next.js) and API responses (`default-src 'none'`), short-lived HS256 tokens (8h), 60-second user revocation cache | [`frontend/next.config.ts`](frontend/next.config.ts), API header tests |
| **Malicious KML / KMZ upload (XXE & zip bombs)** | Tampering / Denial of Service | XML parsing via `defusedxml` (rejects DTDs/entities) and 5 MB compressed/uncompressed size caps on KMZ archives | `test_kml_con_entidades_es_rechazado`, Bandit SAST in CI |
| **Prompt injection & LLM cost abuse** | Tampering / Denial of Wallet | Server-fetched field data only, XML tag escaping (`<`/`>`), strict data-delimiter instructions, 500-char cap, hourly per-user rate limit (lower for demo), Log Analytics 0.2 GB/day cap & Azure Budget alerts | `limite_chat` telemetry, `test_chat_*` suite, [`infra/main.bicep`](infra/main.bicep) |
| **Insecure transport or publishing endpoints** | Tampering / Elevation of Privilege | App Service hardened: `httpsOnly`, TLS 1.2 minimum (app & SCM), `ftpsState: Disabled`, basic publishing credentials (`ftp`/`scm`) blocked by policy, `/docs` & `/openapi.json` disabled in production | Microsoft Defender for Cloud recommendations & CI Bicep validation |

## Detection Engineering & SIEM

- **Telemetry:** [`backend/auth.py`](backend/auth.py) emits structured security events and [`backend/telemetria.py`](backend/telemetria.py) exports them to **Azure Application Insights** and **Log Analytics** (`AppTraces`). User emails are hashed with HMAC-SHA256 (`email_hash`) so analysts can correlate attacks without storing PII in logs.
- **Infrastructure & Detections as Code:**
  - [`infra/main.bicep`](infra/main.bicep): Hardened App Service, Key Vault (RBAC), Managed Identity, OIDC identity, multi-region `/health` availability test, budget, and Azure Monitor brute-force alert.
  - [`infra/sentinel.bicep`](infra/sentinel.bicep): **Microsoft Sentinel** onboarding and scheduled analytics rules mapped to MITRE ATT&CK (`T1110.001`, `T1110.003`, `T1078`, `T1213`) with IP and Account entity mappings.
- **Guides & Post-Mortem:**
  - [Security Detections (KQL & Sentinel)](docs/SECURITY_DETECTIONS.md) · [Español](docs/DETECCIONES_SEGURIDAD.md)
  - [Azure Infrastructure Guide](docs/INFRASTRUCTURE_GUIDE.md) · [Español](docs/GUIA_INFRAESTRUCTURA.md)
  - [Password Spraying Incident Report](docs/INCIDENT_2026-12-31_password_spraying.md) · [Español](docs/INCIDENTE_2026-12-31_password_spraying.md)
  - [Database Outage Incident Report](docs/INCIDENT_2026-12-16_database.md) · [Español](docs/INCIDENTE_2026-12-16_base_de_datos.md)

## Automated Security Checks (CI)

Every push and pull request runs [`.github/workflows/ci.yml`](.github/workflows/ci.yml):

1. **Security control unit tests** (`pytest` over [`backend/tests/test_seguridad.py`](backend/tests/test_seguridad.py)).
2. **Python SAST & dependency auditing** (`bandit` and `pip-audit`).
3. **Azure IaC validation** (`az bicep build` on `infra/main.bicep` and `infra/sentinel.bicep`).
4. **Frontend static analysis & dependency auditing** (`eslint`, `tsc --noEmit`, `npm audit`).

## Reporting a Vulnerability

Please do **not** open a public issue for security vulnerabilities. Report findings privately through GitHub's **Report a vulnerability** advisories tab on this repository, including steps to reproduce and affected endpoints. Never run attack simulations against shared third-party hosting (Render/Vercel); use an isolated lab deployment only.
