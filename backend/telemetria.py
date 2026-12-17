"""Registro de eventos y conexión opcional con Azure Application Insights.

Si APPLICATIONINSIGHTS_CONNECTION_STRING no está configurada (por ejemplo en local o en
Render), la API funciona igual y solo escribe los registros en la consola.
"""

import logging
import os

from dotenv import load_dotenv

NOMBRE_LOGGER = "agrolens"

# La URL de Telegram contiene el token del bot: se excluye para que no llegue a la telemetría.
URLS_EXCLUIDAS = "api.telegram.org"


def configurar_telemetria() -> bool:
    """Prepara los registros y devuelve True si Application Insights quedó activo.

    Debe ejecutarse antes de importar FastAPI para que se midan las solicitudes.
    """
    load_dotenv()

    logger = logging.getLogger(NOMBRE_LOGGER)
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        consola = logging.StreamHandler()
        consola.setFormatter(logging.Formatter("%(levelname)s [%(name)s] %(message)s"))
        logger.addHandler(consola)

    if not os.getenv("APPLICATIONINSIGHTS_CONNECTION_STRING"):
        return False

    os.environ.setdefault("OTEL_SERVICE_NAME", "agrolens-api")
    os.environ.setdefault("OTEL_PYTHON_EXCLUDED_URLS", URLS_EXCLUIDAS)

    try:
        from azure.monitor.opentelemetry import configure_azure_monitor

        # Con poco tráfico conviene guardar todas las solicitudes y no solo una muestra.
        configure_azure_monitor(logger_name=NOMBRE_LOGGER, sampling_ratio=1.0)
    except Exception:
        # El monitoreo nunca debe impedir que la API arranque.
        logger.exception("No se pudo activar Application Insights.")
        return False

    logger.info("Application Insights activo.")
    return True
