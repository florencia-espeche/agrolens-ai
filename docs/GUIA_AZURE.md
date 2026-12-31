# Guía: AgroLens en Azure

Datos de tu aplicación: grupo `rg-agrolens_group`, aplicación `rg-agrolens`.

Las claves se cargan siempre en el portal de Azure. Nunca en GitHub ni en un chat.

---

## 1. Guardar tu trabajo y aplicar las correcciones

En la Terminal de tu Mac:

```bash
cd ~/Documents/agrolens-ai
git checkout -b azure
git add -A
git commit -m "feat: login con roles de asesor y cliente"
unzip -o ~/Downloads/agrolens-ai-azure-v1.zip -d ~/Documents/agrolens-ai
git add -A
git commit -m "fix: seguridad del login, manejo de errores y monitoreo en Azure"
git push -u origin azure
```

El primer commit guarda tu versión original. Usá el comando `unzip` y no arrastres las carpetas: Finder reemplazaría la carpeta completa y borraría tu `.env.local`.

La rama `azure` no modifica la versión que está funcionando en Render.

---

## 2. Cargar las claves en Azure

1. En `portal.azure.com`, abrí la aplicación **rg-agrolens**.
2. En el menú, entrá a **Configuración > Variables de entorno** (Settings > Environment variables).
3. Agregá estas variables y tocá **Aplicar**:

| Nombre | Valor |
|---|---|
| `DATABASE_URL` | El mismo que usás en Render |
| `JWT_SECRET` | Una clave nueva. Se genera en el paso 3 |
| `ADMIN_DEFAULT_EMAIL` | Tu correo, para entrar como Asesor |
| `ADMIN_DEFAULT_PASSWORD` | Una contraseña nueva y segura |
| `GEMINI_API_KEY` | Opcional, solo para el chat |
| `SCM_DO_BUILD_DURING_DEPLOYMENT` | `true` |

Usá el `DATABASE_URL` de Render y no otro: App Service y la conexión directa de Supabase pueden no ser compatibles.

**Importante:** Azure y Render van a usar la misma base de datos. Lo que crees o borres en una se ve en la otra.

---

## 3. Publicar la API

1. En el portal, tocá el ícono de **Cloud Shell** (`>_`, arriba a la derecha) y elegí **Bash**.
2. Generá la clave para `JWT_SECRET`, copiala y cargala en el paso 2:

```bash
openssl rand -hex 32
```

3. En Cloud Shell, tocá **Administrar archivos > Cargar** y subí `agrolens-api-azure-v1.zip`.
4. Ejecutá:

```bash
GRUPO=rg-agrolens_group
APP=rg-agrolens

az webapp config set -g $GRUPO -n $APP --startup-file "python -m uvicorn main:app --host 0.0.0.0 --port 8000"

az webapp deploy -g $GRUPO -n $APP --src-path agrolens-api-azure-v1.zip --type zip
```

Puede tardar varios minutos, porque Azure instala las dependencias.

5. Obtené la dirección de tu API:

```bash
az webapp show -g $GRUPO -n $APP --query defaultHostName -o tsv
```

6. Abrí `https://ESA-DIRECCION/health`. Tiene que responder:

```json
{"status":"ok","database":"ok"}
```

### Si no funciona

```bash
az webapp log tail -g $GRUPO -n $APP
```

| Lo que ves | Qué revisar |
|---|---|
| Página azul de Azure por defecto | El comando de inicio del punto 4 |
| `No module named uvicorn` | Que `SCM_DO_BUILD_DURING_DEPLOYMENT` sea `true`, y volver a publicar |
| `Base de datos no disponible` | El valor de `DATABASE_URL` |
| Error de cuota | El plan gratuito tiene un límite diario de uso. Se renueva al día siguiente |

La primera visita después de un rato sin uso es lenta. Es normal en el plan gratuito.

---

## 4. Conectar Application Insights

1. En el buscador del portal, escribí **Application Insights** y tocá **Crear**.
2. Completá: grupo `rg-agrolens_group`, nombre `appi-agrolens`, región Brazil South. Azure crea también el espacio de Log Analytics.
3. Cuando termine, abrilo y copiá la **Cadena de conexión** (Connection String).
4. En **rg-agrolens > Variables de entorno**, agregá `APPLICATIONINSIGHTS_CONNECTION_STRING` con ese valor y tocá **Aplicar**.

No actives Application Insights desde el menú de la aplicación: ya está incluido en el código y los dos juntos pueden chocar.

5. Abrí varias veces `/health` y esperá unos minutos.
6. En **appi-agrolens > Registros** (Logs), ejecutá:

```kusto
requests
| where timestamp > ago(1h)
| project timestamp, name, resultCode, success, duration
| order by timestamp desc
```

---

## 5. Simular un incidente e investigarlo

**Provocar la falla.** En Variables de entorno, cambiá `DATABASE_URL` por este valor de prueba y aplicá:

```text
postgresql://prueba:prueba@servidor-inexistente.invalid:5432/postgres
```

Abrí `/health` unas diez veces. Va a responder error 503. Render sigue funcionando, porque el cambio es solo en Azure.

**Detectar qué falla:**

```kusto
requests
| where timestamp > ago(1h)
| where success == false
| summarize errores = count() by name, resultCode
| order by errores desc
```

**Encontrar la causa:**

```kusto
traces
| where timestamp > ago(1h)
| where severityLevel >= 3
| summarize veces = count(), primera = min(timestamp), ultima = max(timestamp) by message
```

Vas a ver el mensaje `No se pudo conectar a la base de datos`, con el nombre del servidor que no existe.

**Ver cuándo empezó:**

```kusto
requests
| where timestamp > ago(3h)
| summarize total = count(), fallidas = countif(success == false) by bin(timestamp, 5m)
| render timechart
```

**Resolver.** Volvé a poner el `DATABASE_URL` de Render, aplicá y verificá que `/health` responda `ok`.

---

## 6. Crear la alerta

1. En **appi-agrolens > Alertas**, tocá **Crear > Regla de alertas**.
2. Señal: **Failed requests**.
3. Condición: cantidad mayor que 3, en un período de 5 minutos.
4. Acción: crear un grupo de acciones con tu correo.
5. Nombre: `AgroLens - solicitudes fallidas`.

Antes de confirmar, mirá el costo estimado que muestra Azure. Para comprobar que funciona, repetí el paso 5.

---

## 7. Documentar el incidente

```text
Título: API de AgroLens sin conexión a la base de datos
Severidad: alta
Inicio y fin:
Detección: alerta de Azure Monitor por solicitudes fallidas
Impacto: los usuarios no podían ingresar ni ver sus lotes
Causa: DATABASE_URL apuntaba a un servidor inexistente
Solución: se restauró el valor correcto
Verificación: /health respondió 200
Prevención: alerta activa y control de /health después de cada cambio
```

Guardá capturas de las consultas y de la alerta. Antes de publicarlas, revisá que no muestren claves.

---

## 8. Antes de pasar los cambios a `main`

`main` publica en Render. Primero cargá en Render `JWT_SECRET`, `ADMIN_DEFAULT_EMAIL` y `ADMIN_DEFAULT_PASSWORD`. Sin ellas, no se crea el primer usuario y nadie puede ingresar.

Publicá la API y la web juntas: la versión anterior de la web no tiene login y dejaría de mostrar datos.

---

## Siguientes pasos

Los tres pasos que estaban pendientes (despliegue automático desde GitHub Actions, claves en Key Vault y permisos por roles) ya están en la [guía de infraestructura con Bicep](GUIA_INFRAESTRUCTURA.md), que reemplaza esta configuración manual.
