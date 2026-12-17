# 🌱 AgroLens AI

[English](README.md) | **Español**

Plataforma full-stack de monitoreo agrícola que combina imágenes satelitales (**Sentinel-2** vía Google Earth Engine), datos agroclimáticos (**NASA POWER**) y **machine learning** para detectar anomalías de forma temprana y generar diagnósticos agronómicos.

[![Next.js](https://img.shields.io/badge/Frontend-Next.js%2016-black?logo=next.js)](https://nextjs.org/)
[![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![PostgreSQL](https://img.shields.io/badge/Database-Supabase%20%2F%20PostGIS-336791?logo=postgresql&logoColor=white)](https://supabase.com/)
[![Google Earth Engine](https://img.shields.io/badge/Satellite-Sentinel--2%20%2F%20GEE-4285F4?logo=google&logoColor=white)](https://earthengine.google.com/)
[![Gemini](https://img.shields.io/badge/AI-Google%20Gemini%20API-8E75C2?logo=google-gemini&logoColor=white)](https://ai.google.dev/)
[![Azure](https://img.shields.io/badge/Monitoring-Azure%20Application%20Insights-0078D4)](https://learn.microsoft.com/azure/azure-monitor/app/app-insights-overview)
[![Render](https://img.shields.io/badge/Deploy-Render-46E3B7?logo=render&logoColor=white)](https://render.com/)
[![Vercel](https://img.shields.io/badge/Deploy-Vercel-black?logo=vercel&logoColor=white)](https://vercel.com/)

---

## 🔗 Enlaces del Proyecto

- **Demo en vivo (frontend):** [https://agrolens-ai-ochre.vercel.app/](https://agrolens-ai-ochre.vercel.app/)
  - **Email:** `demo@agrolens.local`
  - **Contraseña:** `DemoAgrolens`
  - El usuario demo tiene perfil Cliente y solo ve un establecimiento de ejemplo.
- **API (backend):** [https://agrolens-ai-bs39.onrender.com](https://agrolens-ai-bs39.onrender.com)
- **Documentación interactiva de la API:** [https://agrolens-ai-bs39.onrender.com/docs](https://agrolens-ai-bs39.onrender.com/docs)

---

## 📐 Arquitectura

```mermaid
flowchart LR
    A["🛰️ Sentinel-2 (GEE) & NASA POWER"] -->|"ETL diario, GitHub Actions"| B[("🗄️ Supabase (PostgreSQL + PostGIS)")]
    B -->|"Isolation Forest + Gemini"| B
    B --> C["⚡ FastAPI (Render)"]
    C -->|"REST + GeoJSON"| D["💻 Dashboard (Next.js, Vercel)"]
    B -.-> E["☁️ FastAPI (Azure App Service)"]
    E -.->|"Solicitudes y registros"| F["📈 Application Insights"]
    F -.->|"Alertas por fallas"| G["✉️ Correo"]
```

1. **Ingesta automatizada:** un workflow de GitHub Actions se ejecuta todos los días a las 09:00 UTC. Extrae índices de vegetación y agua (**NDVI**, **NDWI**) desde Google Earth Engine, y temperatura, lluvia y radiación solar desde NASA POWER.
2. **Detección de anomalías y diagnóstico:** un modelo no supervisado (**Isolation Forest**) busca cambios inusuales en cada lote. Cuando encuentra uno, la **API de Gemini** redacta un diagnóstico agronómico y se avisa a los suscriptores por **Telegram**.
3. **API REST geoespacial:** sirve los polígonos de los lotes en **GeoJSON**, provee series temporales y gestiona alertas, recorridas y usuarios.
4. **Dashboard interactivo:** mapas, gráficos de evolución y una consola para que los ingenieros agrónomos gestionen las alertas.

---

## 📈 Despliegue y Monitoreo en Azure

Una copia de práctica de la API funciona en **Azure App Service**, conectada a **Application Insights**. Se usa para practicar soporte de producción de punta a punta:

- **Monitoreo:** las solicitudes, los errores y los registros se consultan con **KQL**.
- **Alertas:** una regla de Azure Monitor envía un correo cuando hay más de 3 solicitudes fallidas en 5 minutos.
- **Control de estado:** `GET /health` comprueba la API y la base de datos, y responde `503` si la base no está disponible.
- **Práctica de incidentes:** se simuló una caída de la base de datos, se diagnosticó con KQL, se resolvió y se documentó.

```kusto
requests
| where timestamp > ago(1h)
| where success == false
| summarize errores = count() by name, resultCode
| order by errores desc
```

📄 [Informe del incidente simulado](docs/INCIDENTE_2026-12-16_base_de_datos.md) · [Guía de despliegue en Azure](docs/GUIA_AZURE.md)

---

## 🔐 Acceso y Seguridad

Requiere inicio de sesión. Hay dos perfiles: **Asesor**, con acceso a toda la cartera, y **Cliente**, limitado a su establecimiento.

- Las contraseñas se guardan con hash y las sesiones usan tokens firmados con vencimiento.
- Un usuario desactivado pierde el acceso en un minuto como máximo.
- Los intentos fallidos repetidos se bloquean de forma temporal.
- Las claves se leen de variables de entorno y se excluyen del monitoreo.

---

## 🛠️ Stack Tecnológico

| Capa | Tecnologías |
|---|---|
| **Frontend** | [Next.js 16](https://nextjs.org/) (App Router), [React 19](https://react.dev/), [TypeScript](https://www.typescriptlang.org/), [Tailwind CSS v4](https://tailwindcss.com/), [React-Leaflet](https://react-leaflet.js.org/), [Recharts](https://recharts.org/), [Lucide React](https://lucide.dev/) |
| **Backend** | [Python 3.13](https://www.python.org/), [FastAPI](https://fastapi.tiangolo.com/), [Uvicorn](https://www.uvicorn.org/), [Psycopg2](https://www.psycopg.org/), [Pydantic](https://docs.pydantic.dev/) |
| **Base de datos** | [PostgreSQL](https://www.postgresql.org/) con [PostGIS](https://postgis.net/) en [Supabase](https://supabase.com/) |
| **Datos y ML** | [Google Earth Engine](https://earthengine.google.com/), [NASA POWER API](https://power.larc.nasa.gov/), [Pandas](https://pandas.pydata.org/), [Scikit-Learn](https://scikit-learn.org/), [Google Gemini API](https://ai.google.dev/) |
| **Nube y monitoreo** | Azure App Service, Application Insights, Azure Monitor, KQL, [Render](https://render.com/), [Vercel](https://vercel.com/) |
| **Automatización** | [GitHub Actions](https://github.com/features/actions) |

---

## 🚀 Ejecución Local

Requiere Python 3.13, Node.js y una base PostgreSQL con PostGIS. Se crea con `database/schema.sql`.

Copiá `.env.example` como `.env` y completá al menos `DATABASE_URL`, `JWT_SECRET`, `ADMIN_DEFAULT_EMAIL` y `ADMIN_DEFAULT_PASSWORD`.

```bash
# API: http://localhost:8000
cd backend
pip install -r requirements.txt
python -m uvicorn main:app --reload

# Dashboard: http://localhost:3000 (en otra terminal)
cd frontend
npm install
NEXT_PUBLIC_API_URL=http://localhost:8000 npm run dev
```

---

## 📁 Estructura del Proyecto

```text
agrolens-ai/
├── .github/workflows/
│   └── daily_etl.yml          # ETL diario y detección de alertas
├── backend/
│   ├── main.py                # Endpoints de la API
│   ├── auth.py                # Inicio de sesión, perfiles y sesiones
│   ├── db.py                  # Conexión a la base de datos
│   ├── agro_services.py       # Importación KML/GeoJSON y NASA POWER
│   ├── telemetria.py          # Registros y Application Insights
│   └── requirements.txt       # Dependencias de la API
├── database/
│   ├── schema.sql             # Tablas, PostGIS e índices
│   └── seed_lotes.sql         # Lotes de ejemplo
├── docs/                      # Guía de Azure e informe del incidente
├── frontend/src/
│   ├── app/                   # Páginas, layout y estilos
│   ├── components/            # Mapa, gráficos, alertas y usuarios
│   └── lib/                   # Sesión, economía y utilidades geográficas
├── pipelines/
│   ├── etl_ingesta_agro.py    # Ingesta satelital y climática
│   └── ia_detector_alertas.py # Isolation Forest, Gemini y Telegram
├── .env.example               # Variables de entorno necesarias
└── requirements.txt           # Dependencias de los pipelines
```

---

## 🔌 Principales Endpoints de la API

| Método | Endpoint | Descripción |
|---|---|---|
| `GET` | `/health` | Estado de la API y la base de datos |
| `POST` | `/api/auth/login` | Inicio de sesión |
| `GET` | `/api/lotes` | Lotes en GeoJSON, con último NDVI/NDWI y severidad activa |
| `POST` | `/api/lotes` | Alta de un lote |
| `PATCH · DELETE` | `/api/lotes/{lote_id}` | Edición o baja de un lote |
| `POST` | `/api/lotes/parsear-archivo` | Lectura de un lote desde un archivo KML, KMZ o GeoJSON |
| `GET` | `/api/lotes/{lote_id}/series?dias=60` | Series temporales climáticas y satelitales |
| `GET` | `/api/lotes/{lote_id}/pronostico` | Pronóstico del tiempo para el lote |
| `GET` | `/api/alertas?estado={estado}` | Alertas generadas por IA (`PENDIENTE`, `EN_REVISION`, `RESUELTA`) |
| `PATCH` | `/api/alertas/{alerta_id}` | Actualización del estado de una alerta |
| `GET · POST` | `/api/recorridas` | Bitácora de recorridas |
| `POST` | `/api/chat-lote` | Consultas a la IA sobre un lote |
| `POST` | `/api/suscribir-telegram` | Suscripción a alertas por Telegram |

Salvo `/`, `/health` y el inicio de sesión, todos los endpoints requieren un token. La lista completa está en la documentación interactiva.
