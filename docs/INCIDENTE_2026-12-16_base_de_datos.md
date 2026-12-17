# Informe de incidente simulado: API sin conexión a la base de datos

[English](INCIDENT_2026-12-16_database.md) | **Español**

> Simulación realizada como práctica en un entorno propio. La versión publicada en Render no se modificó.

| Dato | Detalle |
|---|---|
| Fecha | 16 de diciembre de 2026 |
| Servicio | API de AgroLens en Azure App Service |
| Severidad | 1 - Error |
| Inicio | 19:45:22 |
| Recuperación | 21:42:48 |
| Duración | 1 hora y 57 minutos |
| Solicitudes fallidas | 43 respuestas 503 en `/health` |
| Estado | Resuelto |

Los horarios corresponden a Córdoba, Argentina (UTC-3). La falla se mantuvo activa a propósito para configurar y probar las alertas.

## Impacto

La API no podía consultar la base de datos y respondía `503`. En un caso real, los usuarios no habrían podido ingresar ni ver sus lotes.

## Cronología

| Hora | Evento |
|---|---|
| 19:45 | Primer error 503 en `/health` |
| 19:47 | Se detectan los errores con una consulta KQL en Application Insights |
| 20:21 | Primera alerta automática, después de crear la regla en Azure Monitor |
| 21:27 | Segunda alerta: la falla continúa |
| 21:36 | Tercera alerta: la falla continúa |
| 21:42 | Se restaura la configuración y `/health` vuelve a responder correctamente |

## Diagnóstico

**1. Qué estaba fallando**

```kusto
requests
| where timestamp > ago(1h)
| where success == false
| summarize errores = count() by name, resultCode
| order by errores desc
```

El resultado mostró respuestas 503 en `GET /health`. También aparecieron errores 404 en `robots933456.txt`, que se descartaron porque son pruebas automáticas de App Service.

**2. Por qué fallaba**

```kusto
traces
| where timestamp > ago(1h)
| where severityLevel >= 3
| summarize veces = count(), primera = min(timestamp), ultima = max(timestamp) by message
```

Los registros indicaron que la API no podía conectarse a la base de datos.

## Causa

La variable `DATABASE_URL` apuntaba a un servidor inexistente.

## Solución

Se restauró el valor correcto de `DATABASE_URL` en la configuración de App Service.

## Verificación

`/health` respondió `{"status":"ok","database":"ok"}`. La hora de recuperación se confirmó con los registros de Application Insights.

## Aprendizajes

- Una alerta puede cerrarse porque dejó de haber tráfico, aunque la falla continúe. Hay que verificar el servicio antes de cerrar el incidente.
- La alerta se creó durante la investigación, por lo que la primera detección fue manual. El monitoreo debe estar listo antes de publicar.
- No todos los errores son incidentes: hay que separar las fallas reales de las pruebas automáticas.

## Prevención

- Alerta activa en Azure Monitor: más de 3 solicitudes fallidas en 5 minutos, con aviso por correo.
- Control de `/health` después de cada cambio de configuración.
- Próximo paso: una prueba de disponibilidad periódica, para detectar fallas aunque no haya usuarios.
