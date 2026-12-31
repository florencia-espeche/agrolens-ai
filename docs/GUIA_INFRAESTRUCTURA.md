# Guía: infraestructura de AgroLens en Azure con Bicep

[English](INFRASTRUCTURE_GUIDE.md) | **Español**

Esta guía crea una copia de práctica de la API, separada de Render y de la base de datos real, con `infra/main.bicep`. Todo se hace desde **Cloud Shell**, sin instalar nada.

Las claves se cargan siempre en Key Vault desde Cloud Shell. Nunca en GitHub, en el archivo Bicep ni en un chat.

## Qué crea

| Recurso | Para qué sirve |
|---|---|
| App Service (Linux, Python 3.13) | La API, con solo HTTPS, TLS 1.2, sin FTP ni contraseñas de publicación y con `/health` como chequeo de salud |
| Identidad administrada de la API | Lee las claves de Key Vault sin guardarlas en la configuración |
| Key Vault | Guarda `DATABASE_URL`, `JWT_SECRET`, la contraseña del primer Asesor y la clave de Gemini |
| Application Insights y Log Analytics | Solicitudes, errores y eventos de seguridad, con un tope de 0,2 GB por día |
| Alertas | Más de 3 solicitudes fallidas en 5 minutos, API caída y posible fuerza bruta |
| Prueba de disponibilidad | Azure consulta `/health` desde tres regiones cada 5 minutos |
| Presupuesto | Aviso por correo al llegar al 80% del gasto mensual y si el pronóstico supera el 100% |
| Identidad para GitHub | GitHub Actions publica la API con OIDC, sin contraseñas, y solo puede tocar esta API |

**Mínimo privilegio (RBAC):** la API solo puede leer claves (*Key Vault Secrets User*), tu usuario puede cargarlas (*Key Vault Secrets Officer*) y GitHub solo puede publicar en esta API (*Website Contributor*).

---

## 1. Crear una base de datos propia

La copia de Azure no debe usar la base de Render: una prueba de incidente o de ataque afectaría la demo real.

1. En supabase.com, creá un proyecto nuevo llamado `agrolens-lab`.
2. En **SQL Editor**, ejecutá el contenido de `database/schema.sql` y después el de `database/seed_lotes.sql`.
3. En **Connect**, copiá la cadena de conexión de **Session pooler**. La conexión directa de Supabase puede no funcionar desde App Service.

---

## 2. Desplegar la infraestructura

En `portal.azure.com`, abrí **Cloud Shell** (`>_`, arriba a la derecha) y elegí **Bash**:

```bash
git clone https://github.com/florencia-espeche/agrolens-ai.git
cd agrolens-ai

GRUPO=rg-agrolens-lab
az group create -n $GRUPO -l brazilsouth

az deployment group create -g $GRUPO -f infra/main.bicep \
  -p correoAlertas=TU_CORREO \
     emailAdministradorApp=TU_CORREO \
     idAdministrador=$(az ad signed-in-user show --query id -o tsv)
```

Reemplazá `TU_CORREO` por tu correo. Tarda unos minutos.

Si el despliegue falla en el **presupuesto** (algunos tipos de suscripción no lo permiten), repetí el comando agregando `crearPresupuesto=false`.

Guardá los datos que vas a usar después:

```bash
salida() { az deployment group show -g $GRUPO -n main --query "properties.outputs.$1.value" -o tsv; }
API=$(salida nombreApi)
KV=$(salida nombreBoveda)
echo "API: $API"; echo "Key Vault: $KV"
```

---

## 3. Cargar las claves en Key Vault

Con `read -s` lo que escribís no se ve en pantalla ni queda en el historial.

```bash
# Clave para firmar las sesiones: se genera sola
az keyvault secret set --vault-name $KV -n jwt-secret --value "$(openssl rand -hex 32)" -o none

# Cadena de conexión de Supabase (Session pooler)
read -s -p "DATABASE_URL: " VALOR; echo
az keyvault secret set --vault-name $KV -n database-url --value "$VALOR" -o none; unset VALOR

# Contraseña del primer usuario Asesor: una nueva y segura
read -s -p "Contraseña del Asesor: " VALOR; echo
az keyvault secret set --vault-name $KV -n admin-default-password --value "$VALOR" -o none; unset VALOR

# Opcional: clave de Gemini para el asistente
read -s -p "GEMINI_API_KEY: " VALOR; echo
az keyvault secret set --vault-name $KV -n gemini-api-key --value "$VALOR" -o none; unset VALOR

az webapp restart -g $GRUPO -n $API
```

Si aparece **Forbidden**, el permiso de tu usuario todavía no se aplicó: esperá unos minutos y repetí.

**Comprobá las referencias:** en el portal, abrí la API y entrá a **Configuración > Variables de entorno**. Las variables que apuntan a Key Vault tienen que mostrar una marca verde. Si una muestra un error, la API no arranca a propósito: es más seguro que funcionar con una clave que no se pudo leer.

---

## 4. Publicar la API desde GitHub, sin contraseñas (OIDC)

1. Copiá los datos para GitHub:

   ```bash
   for v in githubClientId githubTenantId githubSubscriptionId nombreApi; do echo "$v: $(salida $v)"; done
   ```

2. En GitHub, en el repositorio, entrá a **Settings > Secrets and variables > Actions > Variables** y creá estas variables. No son secretos: son identificadores.

   | Variable | Valor |
   |---|---|
   | `AZURE_CLIENT_ID` | `githubClientId` |
   | `AZURE_TENANT_ID` | `githubTenantId` |
   | `AZURE_SUBSCRIPTION_ID` | `githubSubscriptionId` |
   | `AZURE_WEBAPP_NAME` | `nombreApi` |

3. Copiá `deploy-azure.yml` en `.github/workflows/` y subilo a `main`.
4. En **Actions > Deploy API to Azure**, tocá **Run workflow**. El flujo corre los tests, publica la API y comprueba `/health`.

Desde ese momento, cada cambio en `backend/` que llegue a `main` se publica solo en Azure.

---

## 5. Verificar

```bash
curl https://$API.azurewebsites.net/health
```

Tiene que responder `{"status":"ok","database":"ok"}`.

En el portal:
- **Microsoft Defender for Cloud > Recomendaciones:** las recomendaciones de App Service sobre HTTPS, TLS y FTP tienen que aparecer como resueltas. La puntuación de seguridad (Secure Score) puede tardar hasta un día en actualizarse.
- **appi-agrolens-... > Disponibilidad:** la prueba de `/health` en verde desde tres regiones.
- **Alertas > Reglas de alertas:** las tres reglas activas.

---

## 6. Probar las alertas

**Fuerza bruta.** Desde tu Mac, en la carpeta del proyecto:

```bash
python scripts/simular_fuerza_bruta.py --url https://TU-API.azurewebsites.net --confirmo es-mi-api
```

En 5 a 15 minutos tiene que llegarte el correo de la alerta `agrolens - posible fuerza bruta`.

**API caída.** En Key Vault, creá una versión nueva de `database-url` con un valor inválido, reiniciá la API y esperá: llegan las alertas de solicitudes fallidas y de API caída. Para resolverlo, volvé a cargar el valor correcto y reiniciá. Documentalo como un incidente, igual que el de diciembre.

---

## 7. Costos

- El plan **F1** de App Service es gratuito. La API se duerme sin uso: la primera visita es lenta.
- Log Analytics tiene un tope de 0,2 GB por día.
- Las reglas de alertas por búsqueda de registros y las pruebas de disponibilidad tienen un costo mensual bajo. Antes de desplegar, revisá los precios en el portal o en la calculadora de precios.
- El presupuesto te avisa por correo antes de pasarte.

Para borrar todo cuando termines:

```bash
az group delete -n rg-agrolens-lab --yes
```

Key Vault queda eliminado de forma temporal durante 7 días y después se borra solo. Si querés volver a crear todo antes, primero ejecutá `az keyvault purge -n NOMBRE_DEL_KEY_VAULT`.

---

## 8. La copia anterior

Cuando la nueva funcione, podés borrar la aplicación anterior `rg-agrolens`: compartía la base de datos con Render y se configuró a mano.
