"""Conexión a PostgreSQL compartida por la API y la autenticación."""

import logging
import os
import re
from typing import Any

import psycopg2
from fastapi import HTTPException
from psycopg2.extras import RealDictCursor

try:
    from backend import agro_services
except ImportError:
    import agro_services

logger = logging.getLogger("agrolens.db")

MENSAJE_NO_DISPONIBLE = "Base de datos no disponible. Intenta de nuevo en unos minutos."


def _ocultar_credenciales(mensaje: str) -> str:
    """Evita registrar fragmentos de la URL de conexión si está mal escrita."""
    return re.sub(r'"[^"]*@[^"]*"', '"(oculto)"', mensaje).strip()


def get_db_connection() -> Any:
    """Abre una conexión o responde 503 dejando registrada la causa."""
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        logger.error("DATABASE_URL no está configurada.")
        raise HTTPException(status_code=503, detail=MENSAJE_NO_DISPONIBLE)

    try:
        conn = psycopg2.connect(dsn, cursor_factory=RealDictCursor, connect_timeout=10)
    except psycopg2.OperationalError as exc:
        logger.error(
            "No se pudo conectar a la base de datos: %s", _ocultar_credenciales(str(exc))
        )
        raise HTTPException(status_code=503, detail=MENSAJE_NO_DISPONIBLE) from None
    except psycopg2.ProgrammingError:
        logger.error("DATABASE_URL no tiene un formato válido.")
        raise HTTPException(status_code=503, detail=MENSAJE_NO_DISPONIBLE) from None

    try:
        agro_services.ensure_schema(conn)
    except Exception:
        conn.close()
        raise
    return conn
