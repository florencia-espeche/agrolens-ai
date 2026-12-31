# Informe de incidente simulado: password spraying contra la API

[English](INCIDENT_2026-12-31_password_spraying.md) | **Español**

> Simulación controlada contra la propia API, con cuentas inexistentes (`@agrolens.invalid`). La IP de origen no se publica.

| Dato | Detalle |
|---|---|
| Fecha | 31 de diciembre de 2026 |
| Incidente | #1, `AgroLens - Password spraying contra la API` |
| Detectado por | Regla programada de Microsoft Sentinel |
| Severidad | Media |
| Técnicas MITRE ATT&CK | `T1110.003` (Password Spraying) y `T1110.001` (Password Guessing) |
| Duración del ataque | 43 segundos |
| Tiempo hasta el incidente | 7 minutos y 39 segundos |
| Impacto | Ninguno: no hubo ingresos correctos |
| Clasificación | Positivo benigno, prueba de seguridad (*Benign Positive - Security Testing*) |
| Estado | Cerrado |

Los horarios corresponden a Córdoba, Argentina (UTC-3).

## Resumen

Una misma IP probó una contraseña contra 8 cuentas y, después, 12 contraseñas contra otra cuenta. Todos los intentos fallaron. La API bloqueó la cuenta atacada y Sentinel abrió un incidente. La investigación confirmó que era una prueba propia.

## Cronología

| Hora | Evento | Fuente |
|---|---|---|
| 02:42:50 | Primer `login_fallido` | Log Analytics |
| 02:43:31 | Último `login_fallido`: 18 en total, en 9 cuentas | Log Analytics |
| 02:43:32 | Primer `login_bloqueado`: la API responde `429` desde el intento 11 contra la misma cuenta | Log Analytics |
| 02:43:33 | Último evento del ataque | Log Analytics |
| 02:50:29 | Sentinel crea el incidente #1 | Microsoft Defender |

## Investigación

**1. ¿Qué hizo la IP y tuvo éxito?**

```kusto
let sospechosa = toscalar(AppTraces
    | where Message == "evento_seguridad login_fallido"
    | summarize n = count() by ip = tostring(Properties.ip_origen) | top 1 by n | project ip);
AppTraces
| where Message startswith "evento_seguridad"
| extend ev = tostring(Properties.evento), motivo = tostring(Properties.motivo),
         misma_ip = tostring(Properties.ip_origen) == sospechosa
| summarize n = count(), cuentas = dcount(tostring(Properties.email_hash)),
    primera = min(TimeGenerated), ultima = max(TimeGenerated) by ev, motivo, misma_ip
| order by primera asc
```

Resultado de las últimas 24 horas:

| Evento | Motivo | Cantidad | Cuentas |
|---|---|---|---|
| `login_fallido` | usuario inexistente | 18 | 9 |
| `login_bloqueado` | email | 2 | 1 |

**2. Qué muestran los datos**

- No hay ningún `login_exitoso`: ninguna cuenta quedó comprometida.
- Todos los eventos vienen de la misma IP. No hay otros orígenes.
- Las 9 cuentas son inexistentes: no se atacó a ningún usuario real.
- El ritmo, 20 intentos en 43 segundos, es de una herramienta y no de una persona que olvidó su contraseña.

**3. Conclusión**

La detección fue correcta. La actividad coincide con la ejecución de [`simular_fuerza_bruta.py`](../scripts/simular_fuerza_bruta.py), por lo que corresponde clasificarla como prueba de seguridad y no como un ataque real ni como un falso positivo.

![Resumen del incidente en Microsoft Sentinel](img/sentinel-incidente.png)

Más capturas en [Detecciones de seguridad](DETECCIONES_SEGURIDAD.md#resultado-de-la-prueba).

## Qué haría si fuera real

1. Buscar ingresos correctos desde esa IP y, si los hay, deshabilitar la cuenta y cambiar su contraseña.
2. Bloquear la IP en las restricciones de acceso de App Service.
3. Buscar el mismo ritmo desde otras IP, porque este ataque suele repartirse.
4. Avisar a los usuarios afectados y pedirles que cambien la contraseña si la usan en otro servicio.

## Aprendizajes

- **Tres alertas para un solo ataque.** La regla corre cada 5 minutos y revisa los últimos 15, así que ve el mismo ataque varias veces. La agrupación por IP las dejó en un solo incidente.
- **La fuerza bruta no abrió un incidente propio.** Esa regla está en Azure Monitor y avisa por correo, pero no estaba en Sentinel. Se corrigió el mismo día.
- **Un ataque lento pasaría inadvertido.** La regla necesita 5 cuentas en 15 minutos. Con un intento cada 10 minutos no se activaría.

## Seguimiento: la regla nueva de fuerza bruta

Después de este incidente agregué a Sentinel una regla que busca 8 o más fallos de una IP contra la misma cuenta en 15 minutos. La probé el mismo día con otro ataque simulado:

| Hora | Evento |
|---|---|
| 05:02:59 | Termina el despliegue de las reglas con Bicep |
| 05:03:42 | Empieza el ataque: 15 intentos contra una cuenta inexistente |
| 05:04:09 | La API bloquea la cuenta: 10 intentos fallidos y 5 bloqueados |
| 05:04:13 | Termina el ataque |
| 05:13:15 | Sentinel crea el incidente #2, `AgroLens - Fuerza bruta contra una cuenta` |

Pasaron 9 minutos y 33 segundos entre el primer intento y el incidente. No hubo ingresos correctos y el incidente se cerró con la misma clasificación. Esta regla vincula la IP y también la cuenta atacada, que aparece como `email_hash`.

![Incidente de fuerza bruta en Microsoft Sentinel, con la IP tapada y la cuenta atacada](img/sentinel-fuerza-bruta.png)

## Seguimiento: el ataque lento

La segunda regla nueva busca al atacante que reparte los intentos para no llamar la atención. La probé con 6 cuentas inexistentes y una pausa de 4 minutos y medio entre intentos.

| Hora | Evento |
|---|---|
| 08:45:27 | Primer intento |
| 09:08:08 | Último intento: 6 fallos en 6 cuentas |
| 10:03:15 | Sentinel crea el incidente #6, `AgroLens - Password spraying lento` |

La regla rápida no se activó, porque nunca hubo 5 cuentas en 15 minutos. Sin la regla nueva, este ataque habría pasado inadvertido.

**El costo:** el incidente llegó 55 minutos después del último intento. La regla corre una vez por hora porque revisa 24 horas de registros. Para un ataque lento es una demora razonable, pero conviene tenerla presente.

![Incidente de password spraying lento en Microsoft Sentinel, con la IP tapada](img/sentinel-spraying-lento.png)

## Seguimiento: cuenta comprometida

También probé las dos reglas que faltaban, con [`simular_cuenta_comprometida.py`](../scripts/simular_cuenta_comprometida.py) y la cuenta de demostración. El script falla 6 veces, ingresa con la contraseña correcta y, con esa sesión, pide lotes de otros clientes y funciones de Asesor.

| Hora | Evento |
|---|---|
| 09:15:42 | Primer ingreso fallido, de 6 en total |
| 09:16:01 | Ingreso correcto con la misma cuenta |
| 09:16:05 | Primer acceso denegado: un lote de otro cliente |
| 09:16:52 | Último acceso denegado: 6 en total, 3 a lotes ajenos y 3 a funciones de Asesor |
| 09:23:18 | Sentinel crea el incidente #3, `AgroLens - Intentos repetidos de acceso a recursos ajenos (IDOR)`, con severidad media |
| 09:23:24 | Sentinel crea el incidente #4, `AgroLens - Inicio de sesión exitoso tras múltiples fallos`, con severidad alta |

La API respondió `403` a los 6 pedidos: no se mostró ningún dato de otro cliente. Los incidentes aparecieron unos 7 minutos después de la actividad que detectan.

**Qué aprendí:** los dos incidentes son del mismo ataque, pero Sentinel los muestra separados. La regla de ingreso identifica la cuenta con `email_hash` y la de accesos ajenos usa `usuario_id`, así que parecen dos cuentas distintas. Un analista tendría que relacionarlos por la IP y la hora. Corregí la regla de accesos ajenos para que también use `email_hash`, un dato que la API ya registraba.

Desplegué el cambio y repetí la prueba. Ingresé a las 10:12:07 y Sentinel creó los incidentes #7 (10:18:54) y #8 (10:18:59). Siguen siendo dos, uno por regla, pero ahora los dos muestran la misma cuenta y la misma IP, así que se ve enseguida que son parte del mismo ataque:

![Los incidentes 7 y 8 lado a lado, con la misma cuenta](img/sentinel-misma-cuenta.png)

**Otro aprendizaje:** cerré el incidente #3 diez minutos después de abrirse, cuando la regla todavía revisaba esos eventos, y Sentinel creó un duplicado (#5). Antes de cerrar un incidente conviene esperar a que termine la ventana de la regla.

![Incidente de ingreso exitoso tras múltiples fallos, con severidad alta y la IP tapada](img/sentinel-cuenta-comprometida.png)

![Incidente de acceso a recursos ajenos, con la IP tapada](img/sentinel-acceso-ajeno.png)

## Mejoras

- [x] Contraseñas nuevas de 12 caracteres o más, y hash con 600.000 iteraciones.
- [x] Registro de altas, cambios de rol y cambios de contraseña de los usuarios.
- [x] Regla de fuerza bruta también en Sentinel, desplegada con [`sentinel.bicep`](../infra/sentinel.bicep) y probada.
- [x] Regla para ataques lentos: cuentas distintas por IP en 24 horas, desplegada y probada.
- [x] Probar las reglas de ingreso correcto tras varios fallos (`T1078`) y de acceso a lotes ajenos (`T1213`).
- [x] Usar el mismo identificador de cuenta en las reglas, para relacionar los incidentes de un mismo ataque.
