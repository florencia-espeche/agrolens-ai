# Detecciones de seguridad de AgroLens

[English](SECURITY_DETECTIONS.md) | **Español**

La API registra cada evento de seguridad con campos fijos. En Azure llegan a Application Insights, donde se consultan con KQL, se convierten en alertas y se pueden llevar a Microsoft Sentinel.

Los eventos nunca incluyen contraseñas, tokens ni emails en claro: el email se guarda como un identificador (`email_hash`) que permite agrupar intentos contra una misma cuenta sin poder leerla.

---

## 1. Eventos que registra la API

| Evento | Cuándo ocurre | Nivel |
|---|---|---|
| `login_fallido` | Contraseña incorrecta, usuario inexistente o deshabilitado | Advertencia |
| `login_bloqueado` | Demasiados intentos fallidos por email (10) o por IP (30) en 5 minutos | Advertencia |
| `login_exitoso` | Inicio de sesión correcto | Información |
| `sesion_invalida` | Token alterado, vencido o de un usuario dado de baja | Advertencia |
| `acceso_denegado` | Un Cliente pide un lote de otro cliente, o alguien sin rol Asesor usa una función de Asesor | Advertencia |
| `escritura_bloqueada` | La cuenta de demostración intenta modificar datos | Advertencia |
| `limite_chat` | Un usuario supera las consultas por hora al asistente de IA | Advertencia |
| `usuario_creado` | Un Asesor crea un usuario | Advertencia |
| `usuario_rol_cambiado` | Cambia el rol de un usuario | Advertencia |
| `usuario_cliente_cambiado` | Un usuario pasa a otro establecimiento | Advertencia |
| `usuario_password_cambiada` | Un Asesor cambia la contraseña de un usuario | Advertencia |
| `usuario_habilitado`, `usuario_deshabilitado` | Cambia el estado de un usuario | Advertencia |

Campos de cada evento (en `customDimensions`): `evento`, `ip_origen`, `ruta`, `motivo`, `email_hash`, `usuario_id`, `rol` y `objetivo_id`. En los cambios de usuarios, `usuario_id` es quien hizo el cambio y `objetivo_id`, a quién se lo hizo.

---

## 2. Consultas KQL

Se ejecutan en **appi-agrolens > Registros** (Logs).

### Resumen de eventos

```kusto
traces
| where timestamp > ago(24h)
| where message startswith "evento_seguridad"
| extend evento = tostring(customDimensions.evento)
| summarize total = count() by evento, bin(timestamp, 1h)
| render timechart
```

### Fuerza bruta: muchas contraseñas contra una cuenta

MITRE ATT&CK: **T1110.001** (Password Guessing).

```kusto
traces
| where timestamp > ago(1h)
| where message == "evento_seguridad login_fallido"
| extend ip = tostring(customDimensions.ip_origen), cuenta = tostring(customDimensions.email_hash)
| summarize intentos = count(), primera = min(timestamp), ultima = max(timestamp) by ip, cuenta, bin(timestamp, 5m)
| where intentos >= 5
| order by intentos desc
```

### Password spraying: una contraseña contra muchas cuentas

MITRE ATT&CK: **T1110.003** (Password Spraying).

```kusto
traces
| where timestamp > ago(1h)
| where message == "evento_seguridad login_fallido"
| extend ip = tostring(customDimensions.ip_origen), cuenta = tostring(customDimensions.email_hash)
| summarize cuentas = dcount(cuenta), intentos = count() by ip, bin(timestamp, 15m)
| where cuentas >= 5
| order by cuentas desc
```

### Inicio de sesión correcto después de muchos fallos

Puede indicar que el atacante adivinó la contraseña. MITRE ATT&CK: **T1078** (Valid Accounts).

```kusto
let fallos = traces
    | where timestamp > ago(2h)
    | where message == "evento_seguridad login_fallido"
    | extend cuenta = tostring(customDimensions.email_hash)
    | summarize fallos = count(), ultimo_fallo = max(timestamp) by cuenta;
traces
| where timestamp > ago(2h)
| where message == "evento_seguridad login_exitoso"
| extend cuenta = tostring(customDimensions.email_hash), ip = tostring(customDimensions.ip_origen)
| join kind=inner fallos on cuenta
| where fallos >= 5 and timestamp between (ultimo_fallo .. (ultimo_fallo + 30m))
| project timestamp, cuenta, ip, fallos, ultimo_fallo
```

### Intentos de ver lotes de otros clientes

Un usuario que pide muchos lotes ajenos puede estar probando identificadores (IDOR). MITRE ATT&CK: **T1213** (Data from Information Repositories).

```kusto
traces
| where timestamp > ago(24h)
| where message == "evento_seguridad acceso_denegado"
| extend usuario = tostring(customDimensions.usuario_id), ip = tostring(customDimensions.ip_origen),
         motivo = tostring(customDimensions.motivo)
| summarize intentos = count(), motivos = make_set(motivo, 10) by usuario, ip, bin(timestamp, 10m)
| where intentos >= 3
```

### Altas y cambios de permisos

Un atacante que toma una cuenta de Asesor puede crear otra para mantener el acceso. MITRE ATT&CK: **T1136** (Create Account) y **T1098** (Account Manipulation).

```kusto
traces
| where timestamp > ago(24h)
| where message startswith "evento_seguridad usuario_"
| project timestamp, evento = tostring(customDimensions.evento), quien = tostring(customDimensions.usuario_id),
          a_quien = tostring(customDimensions.objetivo_id), detalle = tostring(customDimensions.motivo),
          ip = tostring(customDimensions.ip_origen)
| order by timestamp desc
```

### Bloqueos y abuso del asistente de IA

```kusto
traces
| where timestamp > ago(24h)
| where message in ("evento_seguridad login_bloqueado", "evento_seguridad limite_chat", "evento_seguridad escritura_bloqueada")
| extend evento = tostring(customDimensions.evento), ip = tostring(customDimensions.ip_origen),
         motivo = tostring(customDimensions.motivo)
| summarize veces = count() by evento, ip, motivo
| order by veces desc
```

---

## 3. Simular un ataque y detectarlo

Solo contra **tu propia** API, por ejemplo la copia de práctica en Azure. Usa cuentas inexistentes (dominio `.invalid`), así no afecta a ningún usuario real.

```bash
# Fuerza bruta: 15 contraseñas a una cuenta. A partir del intento 11 la API responde 429.
python scripts/simular_fuerza_bruta.py --url https://TU-API.azurewebsites.net --confirmo es-mi-api

# Password spraying: una contraseña a 15 cuentas distintas
python scripts/simular_fuerza_bruta.py --url https://TU-API.azurewebsites.net --confirmo es-mi-api --modo spraying

# Password spraying lento: 6 cuentas en unos 23 minutos
python scripts/simular_fuerza_bruta.py --url https://TU-API.azurewebsites.net --confirmo es-mi-api --modo spraying --intentos 6 --pausa 270

# Cuenta comprometida: ingreso correcto tras varios fallos y acceso a lotes ajenos. Pide una cuenta CLIENTE propia
python scripts/simular_cuenta_comprometida.py --url https://TU-API.azurewebsites.net --confirmo es-mi-api
```

Esperá unos minutos y corré las consultas de fuerza bruta y de password spraying. Tienen que aparecer tu IP, los intentos y, en la primera prueba, el evento `login_bloqueado`.

---

## 4. Crear la alerta en Azure Monitor

1. En **appi-agrolens > Alertas**, tocá **Crear > Regla de alertas**.
2. Señal: **Custom log search** (búsqueda de registros personalizada).
3. Pegá la consulta de **fuerza bruta**, sin la línea `order by`.
4. Medición: **Table rows** (cantidad de filas). Condición: mayor que 0.
5. Frecuencia: cada 5 minutos. Período: 15 minutos.
6. Acción: el grupo de acciones con tu correo que creaste para las solicitudes fallidas.
7. Nombre: `AgroLens - posible fuerza bruta`. Severidad: 2 (advertencia).

Antes de confirmar, mirá el costo estimado: las reglas de búsqueda de registros tienen un costo mensual. Para comprobarla, repetí la simulación.

Podés repetir los pasos con la consulta de **password spraying** (`AgroLens - posible password spraying`).

---

## 5. Llevar las detecciones a Microsoft Sentinel

Sentinel trabaja sobre el espacio de Log Analytics que Azure creó junto con Application Insights. Ahí los mismos datos están en la tabla `AppTraces`, con los campos en `Properties`.

Las reglas también están definidas como código en [`infra/sentinel.bicep`](../infra/sentinel.bicep) (`T1110.001`, `T1110.003`, `T1078` y `T1213`) para desplegarlas con un comando, o se pueden cargar desde el portal:

1. En el portal, buscá **Microsoft Sentinel**, tocá **Crear** y elegí el espacio de Log Analytics de `appi-agrolens`. Antes, revisá en el portal las condiciones de la prueba gratuita y el costo.
2. En **Analytics > Create > Scheduled query rule**:
   - Nombre: `AgroLens - Password spraying`
   - Táctica: **Credential Access**. Técnica: **T1110.003**.
   - Consulta:

   ```kusto
   AppTraces
   | where TimeGenerated > ago(15m)
   | where Message == "evento_seguridad login_fallido"
   | extend ip = tostring(Properties.ip_origen), cuenta = tostring(Properties.email_hash)
   | summarize cuentas = dcount(cuenta), intentos = count() by ip
   | where cuentas >= 5
   ```

   - **Entity mapping:** entidad **IP**, campo `Address` = `ip`.
   - Ejecutar cada 5 minutos, con datos de los últimos 15 minutos. Generar alerta si hay más de 0 resultados.
3. Repetí la simulación en modo `spraying` y revisá el incidente en **Incidents**: la IP aparece como entidad y podés investigarla.

### Reglas como código

| Regla | Qué busca | Corre cada | Revisa |
|---|---|---|---|
| Password spraying | Una IP falla en 5 o más cuentas | 5 minutos | 15 minutos |
| Password spraying lento | Una IP falla en 5 o más cuentas, con 4 o menos cada 15 minutos | 1 hora | 24 horas |
| Fuerza bruta contra una cuenta | Una IP falla 8 o más veces contra la misma cuenta | 5 minutos | 15 minutos |
| Inicio de sesión exitoso tras múltiples fallos | Una cuenta ingresa bien después de 5 o más fallos | 5 minutos | 1 hora |
| Acceso a recursos ajenos (IDOR) | Un usuario acumula 3 o más accesos denegados | 5 minutos | 15 minutos |

**Falsos positivos:** varias personas de una misma oficina comparten IP. Si cinco de ellas se equivocan de contraseña en el mismo día, la regla de spraying lento se activa. Antes de bloquear la IP, conviene revisar si después ingresaron bien.

### Resultado de la prueba

El análisis completo está en el [informe del incidente](INCIDENTE_2026-12-31_password_spraying.md).

Prueba del 31 de diciembre de 2026 (hora de Argentina), contra la propia API en Azure y con cuentas inexistentes. La IP de origen está tapada en las capturas.

| Ataque simulado | Intentos | Respuesta de la API |
|---|---|---|
| Password spraying (`T1110.003`): una contraseña contra 8 cuentas | 8 | `401` en todos |
| Fuerza bruta (`T1110.001`): 12 contraseñas contra una cuenta | 12 | `401` en los primeros 10 y `429` (bloqueada) desde el 11 |

**1. Los registros.** Quedaron 18 eventos `login_fallido` en 9 cuentas y 2 eventos `login_bloqueado`. La consulta de password spraying los encontró:

![Consulta KQL con el resultado: 9 cuentas y 18 intentos desde una IP](img/consulta-kql.png)

**2. El incidente.** El ataque fue a las 02:42 y Sentinel creó el incidente a las 02:50, con severidad media:

![Resumen del incidente en Microsoft Sentinel](img/sentinel-incidente.png)

**3. Las alertas.** Las tres alertas de la regla quedaron agrupadas en un solo incidente, en la categoría Credential Access:

![Tres alertas agrupadas en el incidente](img/sentinel-alertas.png)

**4. La evidencia.** La IP de origen quedó vinculada como entidad:

![Evidencia del incidente con la IP de origen tapada](img/sentinel-evidencia-ip.png)

Con esto queda el circuito completo: **AgroLens** genera los eventos, **Azure** los detecta y **[SOC AI](https://github.com/florencia-espeche/soc-ai)** puede hacer el triage.

---

## 6. Configuración

| Variable | Valor por defecto | Para qué sirve |
|---|---|---|
| `JWT_SECRET` | Ninguno | **Obligatoria en producción**, de 32 caracteres o más. Sin ella, la API no arranca. Se genera con `openssl rand -hex 32` |
| `USUARIOS_SOLO_LECTURA` | Vacía | Emails que no pueden modificar datos, separados por comas. Para la demo: `demo@agrolens.local` |
| `CORS_ORIGINS` | Vacía | Otras webs autorizadas además de `https://agrolens-ai-ochre.vercel.app`, separadas por comas |
| `SESION_HORAS` | 8 | Duración de la sesión |
| `CHAT_MAX_POR_HORA` | 20 | Consultas por hora al asistente de IA, por usuario |
| `CHAT_MAX_POR_HORA_DEMO` | 5 | Lo mismo, para las cuentas de solo lectura |
| `PROXIES_CONFIABLES` | 1 | Cuántos proxies agregan IP en `X-Forwarded-For` (Render y Azure: 1) |
| `MOSTRAR_DOCS` | `no` | `si` muestra `/docs` en producción |

**Después de publicar, comprobá la IP.** Probá un inicio de sesión con una contraseña incorrecta y buscá el evento `login_fallido`: `ip_origen` tiene que ser tu IP pública. Si aparece una IP interna del proveedor, probá con `PROXIES_CONFIABLES=2`.
