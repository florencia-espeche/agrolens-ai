# 🌱 AgroLens AI

**English** | [Español](README.es.md)

Full-stack crop monitoring platform that combines satellite imagery (**Sentinel-2** through Google Earth Engine), agroclimatic data (**NASA POWER**) and **machine learning** to detect anomalies early and deliver agronomic diagnoses.

[![Next.js](https://img.shields.io/badge/Frontend-Next.js%2016-black?logo=next.js)](https://nextjs.org/)
[![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![PostgreSQL](https://img.shields.io/badge/Database-Supabase%20%2F%20PostGIS-336791?logo=postgresql&logoColor=white)](https://supabase.com/)
[![Google Earth Engine](https://img.shields.io/badge/Satellite-Sentinel--2%20%2F%20GEE-4285F4?logo=google&logoColor=white)](https://earthengine.google.com/)
[![Gemini](https://img.shields.io/badge/AI-Google%20Gemini%20API-8E75C2?logo=google-gemini&logoColor=white)](https://ai.google.dev/)
[![Azure](https://img.shields.io/badge/Monitoring-Azure%20Application%20Insights-0078D4)](https://learn.microsoft.com/azure/azure-monitor/app/app-insights-overview)
[![Render](https://img.shields.io/badge/Deploy-Render-46E3B7?logo=render&logoColor=white)](https://render.com/)
[![Vercel](https://img.shields.io/badge/Deploy-Vercel-black?logo=vercel&logoColor=white)](https://vercel.com/)

---

## 🔗 Project Links

- **Live demo (frontend):** [https://agrolens-ai-ochre.vercel.app/](https://agrolens-ai-ochre.vercel.app/)
  - **Email:** `demo@agrolens.local`
  - **Password:** `DemoAgrolens`
  - The demo user has the Cliente (client) role, is **read-only** and only sees a sample farm.
- **API (backend):** [https://agrolens-ai-bs39.onrender.com](https://agrolens-ai-bs39.onrender.com)
- **Interactive API docs:** `http://localhost:8000/docs` when running locally. Hidden in production for security.

---

## 📐 Architecture

```mermaid
flowchart LR
    A["🛰️ Sentinel-2 (GEE) & NASA POWER"] -->|"Daily ETL, GitHub Actions"| B[("🗄️ Supabase (PostgreSQL + PostGIS)")]
    B -->|"Isolation Forest + Gemini"| B
    B --> C["⚡ FastAPI (Render)"]
    C -->|"REST + GeoJSON"| D["💻 Dashboard (Next.js, Vercel)"]
    B -.-> E["☁️ FastAPI (Azure App Service)"]
    E -.->|"Requests and logs"| F["📈 Application Insights"]
    F -.->|"Failure alerts"| G["✉️ Email"]
```

1. **Automated ingestion:** a GitHub Actions workflow runs every day at 09:00 UTC. It extracts vegetation and water indices (**NDVI**, **NDWI**) from Google Earth Engine, and temperature, rainfall and solar radiation from NASA POWER.
2. **Anomaly detection and diagnosis:** an unsupervised **Isolation Forest** model looks for unusual changes in each field. When it finds one, the **Gemini API** writes an agronomic diagnosis and subscribers are notified on **Telegram**.
3. **Geospatial REST API:** serves field polygons as **GeoJSON**, provides time series and manages alerts, field visits and users.
4. **Interactive dashboard:** maps, time series charts and an alert triage console for agronomists.

---

## 📈 Azure Deployment and Monitoring

A practice copy of the API runs on **Azure App Service**, instrumented with **Application Insights**. It is used to rehearse production support end to end:

- **Monitoring:** requests, errors and logs are queried with **KQL**.
- **Alerting:** an Azure Monitor rule sends an email after more than 3 failed requests in 5 minutes.
- **Health check:** `GET /health` verifies both the API and the database, and returns `503` when the database is unavailable.
- **Incident practice:** a database outage was simulated, diagnosed with KQL, resolved and documented.
- **Infrastructure as code:** the whole environment is defined in [Bicep](infra/main.bicep) and deployed with one command, in its own resource group and with its own database.
- **Secrets in Key Vault:** the API reads them with a managed identity, so no secret is stored in the app configuration.
- **Passwordless deployment:** GitHub Actions deploys with OIDC and an identity that can only publish to this API.
- **Hardening:** HTTPS only, TLS 1.2, FTP and basic publishing credentials disabled, and a health check.
- **Availability and cost:** a `/health` test from three regions, an alert when the API is down, and a monthly budget with email warnings.

```kusto
requests
| where timestamp > ago(1h)
| where success == false
| summarize errores = count() by name, resultCode
| order by errores desc
```

📄 [Simulated incident report](docs/INCIDENT_2026-12-16_database.md) · [Infrastructure guide](docs/INFRASTRUCTURE_GUIDE.md) · [Security detections](docs/SECURITY_DETECTIONS.md) · [Security policy & threat model](SECURITY.md)

---

## 🔐 Access and Security

Sign-in is required. There are two roles: **Asesor** (advisor), with access to the whole portfolio, and **Cliente** (client), limited to their own farm.

- New passwords have 12 characters or more and are hashed with PBKDF2 (600,000 iterations), and sessions use signed tokens that expire after 8 hours.
- In production, the API refuses to start without its own session signing key (`JWT_SECRET`).
- Disabled users lose access within one minute.
- Repeated failed sign-ins are blocked per account and per IP, which stops brute force and password spraying.
- The demo account is read-only and has a lower AI query limit.
- The AI assistant reads the field data from the database, after checking that the user has access, and has an hourly query limit.
- KML files are parsed with `defusedxml`, which blocks XML entity attacks.
- The API only accepts requests from its own web app (CORS) and adds security headers. The interactive docs are hidden in production.
- The web app sends a Content Security Policy: it can only connect to its own API, so a malicious script could not send the session anywhere else.
- Secrets are read from environment variables and excluded from telemetry.

### Security monitoring

Every security event (failed sign-ins, lockouts, denied access, user changes and AI assistant abuse) is logged with fixed fields in Application Insights, without passwords or plain-text emails. KQL queries detect **brute force (T1110.001)**, **password spraying (T1110.003)** and attempts to read other clients' fields. They trigger Azure Monitor alerts and run as **Microsoft Sentinel** analytics rules.

```kusto
traces
| where timestamp > ago(1h)
| where message == "evento_seguridad login_fallido"
| extend ip = tostring(customDimensions.ip_origen), account = tostring(customDimensions.email_hash)
| summarize accounts = dcount(account), attempts = count() by ip, bin(timestamp, 15m)
| where accounts >= 5
```

A [simulation script](scripts/simular_fuerza_bruta.py) attacks your own API to test the detections. Details in [Security detections](docs/SECURITY_DETECTIONS.md).

#### Detection tested on Azure

On December 31, 2026 I simulated a controlled attack against my own API, using non-existent accounts: password spraying and brute force. The query found **18 failed attempts across 9 accounts** from a single IP, and Microsoft Sentinel opened an incident **about 8 minutes later**. The API locked the targeted account from attempt 11.

![Password spraying incident in Microsoft Sentinel, medium severity, with three grouped alerts](docs/img/sentinel-incidente.png)

The analysis is in the [incident report](docs/INCIDENT_2026-12-31_password_spraying.md). More screenshots in [Test results](docs/SECURITY_DETECTIONS.md#test-results).

---

## 🛠️ Tech Stack

| Layer | Technologies |
|---|---|
| **Frontend** | [Next.js 16](https://nextjs.org/) (App Router), [React 19](https://react.dev/), [TypeScript](https://www.typescriptlang.org/), [Tailwind CSS v4](https://tailwindcss.com/), [React-Leaflet](https://react-leaflet.js.org/), [Recharts](https://recharts.org/), [Lucide React](https://lucide.dev/) |
| **Backend** | [Python 3.13](https://www.python.org/), [FastAPI](https://fastapi.tiangolo.com/), [Uvicorn](https://www.uvicorn.org/), [Psycopg2](https://www.psycopg.org/), [Pydantic](https://docs.pydantic.dev/) |
| **Database** | [PostgreSQL](https://www.postgresql.org/) with [PostGIS](https://postgis.net/) on [Supabase](https://supabase.com/) |
| **Data & ML** | [Google Earth Engine](https://earthengine.google.com/), [NASA POWER API](https://power.larc.nasa.gov/), [Pandas](https://pandas.pydata.org/), [Scikit-Learn](https://scikit-learn.org/), [Google Gemini API](https://ai.google.dev/) |
| **Cloud & Monitoring** | Azure App Service, Application Insights, Azure Monitor, KQL, [Render](https://render.com/), [Vercel](https://vercel.com/) |
| **Automation** | [GitHub Actions](https://github.com/features/actions) |

---

## 🚀 Running Locally

Requires Python 3.13, Node.js and a PostgreSQL database with PostGIS. Create it with `database/schema.sql`.

Copy `.env.example` to `.env` and fill in at least `DATABASE_URL`, `JWT_SECRET`, `ADMIN_DEFAULT_EMAIL` and `ADMIN_DEFAULT_PASSWORD`.

```bash
# API: http://localhost:8000
cd backend
pip install -r requirements.txt
python -m uvicorn main:app --reload

# Dashboard: http://localhost:3000 (in another terminal)
cd frontend
npm install
NEXT_PUBLIC_API_URL=http://localhost:8000 npm run dev
```

### Tests

From the project root:

```bash
pip install -r backend/requirements-dev.txt
python -m pytest
```

They cover the security controls: session signing and expiry, CORS, headers, sign-in limits, the read-only account, client isolation, the AI chat and malicious KML files.

---

## 📁 Project Structure

```text
agrolens-ai/
├── .github/workflows/
│   └── daily_etl.yml          # Daily ETL and alert detection
├── backend/
│   ├── main.py                # API endpoints
│   ├── auth.py                # Sign-in, roles and sessions
│   ├── db.py                  # Database connection
│   ├── agro_services.py       # KML/GeoJSON import and NASA POWER
│   ├── telemetria.py          # Logging and Application Insights
│   ├── tests/                 # Security tests
│   └── requirements.txt       # API dependencies
├── database/
│   ├── schema.sql             # Tables, PostGIS and indexes
│   └── seed_lotes.sql         # Sample fields
├── docs/                      # Azure guides, incident report and detections
├── infra/
│   ├── main.bicep             # Azure infrastructure as code
│   └── sentinel.bicep         # Microsoft Sentinel analytics rules as code
├── frontend/src/
│   ├── app/                   # Pages, layout and styles
│   ├── components/            # Map, charts, alerts and users
│   └── lib/                   # Session, economics and geo utilities
├── pipelines/
│   ├── etl_ingesta_agro.py    # Satellite and climate ingestion
│   └── ia_detector_alertas.py # Isolation Forest, Gemini and Telegram
├── scripts/
│   └── simular_fuerza_bruta.py # Attack simulation against your own API
├── .env.example               # Required environment variables
└── requirements.txt           # Pipeline dependencies
```

---

## 🔌 Main API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/health` | API and database health check |
| `POST` | `/api/auth/login` | Sign in |
| `GET` | `/api/lotes` | Fields as GeoJSON, with latest NDVI/NDWI and active severity |
| `POST` | `/api/lotes` | Create a field |
| `PATCH · DELETE` | `/api/lotes/{lote_id}` | Edit or delete a field |
| `POST` | `/api/lotes/parsear-archivo` | Read a field from a KML, KMZ or GeoJSON file |
| `GET` | `/api/lotes/{lote_id}/series?dias=60` | Climate and satellite time series |
| `GET` | `/api/lotes/{lote_id}/pronostico` | Weather forecast for the field |
| `GET` | `/api/alertas?estado={estado}` | AI-generated alerts (`PENDIENTE`, `EN_REVISION`, `RESUELTA`) |
| `PATCH` | `/api/alertas/{alerta_id}` | Update the status of an alert |
| `GET · POST` | `/api/recorridas` | Field visit log |
| `POST` | `/api/chat-lote` | Ask the AI about a field |
| `POST` | `/api/suscribir-telegram` | Subscribe to Telegram alerts |

Except for `/`, `/health` and sign-in, every endpoint requires a token. The full list is in the interactive docs, available locally.
