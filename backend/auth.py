"""Autenticación JWT (HS256), hashing PBKDF2 y control de acceso multi-tenant."""

import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import threading
import time
from typing import Any, Dict, Optional

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

PBKDF2_ITERATIONS = 200_000
TOKEN_TTL_SECONDS = 7 * 24 * 3600  # 7 días
ROLES_VALIDOS = ("ASESOR", "CLIENTE")

# Contraseña que traía el código en versiones anteriores. Es pública: nunca debe aceptarse.
PASSWORD_PUBLICA_ANTERIOR = "AgroLens2026!"
EMAIL_ADMIN_POR_DEFECTO = "admin@agrolens.local"

# Límite de intentos fallidos por email
MAX_INTENTOS_FALLIDOS = 10
VENTANA_INTENTOS_SEGUNDOS = 5 * 60

# Tiempo máximo que tarda en aplicarse una baja o un cambio de rol
CACHE_USUARIO_SEGUNDOS = 60

logger = logging.getLogger("agrolens.auth")
_candado = threading.Lock()
_intentos_fallidos: Dict[str, list] = {}
_cache_usuarios: Dict[int, tuple] = {}
_secreto_temporal = secrets.token_bytes(32)

_bearer_scheme = HTTPBearer(auto_error=False)


def _get_jwt_secret() -> bytes:
    """Obtiene la clave secreta para firmar tokens JWT."""
    secret = os.getenv("JWT_SECRET") or os.getenv("SECRET_KEY")
    if secret:
        return secret.encode("utf-8")
    # Fallback si JWT_SECRET aún no fue configurado: deriva de un dato secreto del servidor
    db_url = os.getenv("DATABASE_URL")
    if not db_url:
        return _secreto_temporal
    return hashlib.sha256(f"agrolens-jwt::{db_url}".encode("utf-8")).digest()


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode(encoded + padding)


def hash_password(password: str) -> str:
    """Genera un hash PBKDF2-SHA256 con salt aleatorio."""
    if not password or len(password) < 6:
        raise ValueError("La contraseña debe tener al menos 6 caracteres.")
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        PBKDF2_ITERATIONS,
    )
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verifica una contraseña en tiempo constante contra su hash almacenado."""
    try:
        algo, iter_str, salt, hex_hash = stored_hash.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        dk = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt.encode("utf-8"),
            iterations,
        )
        return hmac.compare_digest(dk.hex(), hex_hash)
    except Exception:
        return False


def _intentos_recientes(email: str, ahora: float) -> list:
    return [t for t in _intentos_fallidos.get(email, []) if ahora - t < VENTANA_INTENTOS_SEGUNDOS]


def verificar_limite_intentos(email: str) -> None:
    """Responde 429 si el email acumuló demasiados intentos fallidos recientes."""
    with _candado:
        if len(_intentos_recientes(email, time.time())) >= MAX_INTENTOS_FALLIDOS:
            logger.warning("Inicio de sesión bloqueado por exceso de intentos fallidos.")
            raise HTTPException(
                status_code=429,
                detail="Demasiados intentos fallidos. Espera unos minutos y vuelve a probar.",
            )


def registrar_intento_fallido(email: str) -> None:
    ahora = time.time()
    with _candado:
        _intentos_fallidos[email] = _intentos_recientes(email, ahora) + [ahora]
        if len(_intentos_fallidos) > 1000:
            for clave in list(_intentos_fallidos):
                if not _intentos_recientes(clave, ahora):
                    del _intentos_fallidos[clave]


def limpiar_intentos(email: str) -> None:
    with _candado:
        _intentos_fallidos.pop(email, None)


def credenciales_validas(password: str, stored_hash: Optional[str]) -> bool:
    """Compara la contraseña tardando lo mismo exista o no el usuario."""
    valido = verify_password(password, stored_hash or _HASH_SIN_USUARIO)
    return bool(stored_hash) and valido and password != PASSWORD_PUBLICA_ANTERIOR


_HASH_SIN_USUARIO = hash_password(secrets.token_hex(16))


def create_access_token(user: Dict[str, Any], ttl_seconds: int = TOKEN_TTL_SECONDS) -> str:
    """Crea un JWT firmado con HS256 conteniendo identidad, rol y cliente_id."""
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": str(user["id"]),
        "email": user["email"],
        "nombre": user["nombre"],
        "rol": user["rol"],
        "cliente_id": user.get("cliente_id"),
        "iat": now,
        "exp": now + ttl_seconds,
    }
    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    sig = hmac.new(_get_jwt_secret(), signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64url_encode(sig)}"


def decode_access_token(token: str) -> Dict[str, Any]:
    """Valida firma y expiración de un JWT HS256 y devuelve su payload."""
    try:
        parts = token.split(".")
        if len(parts) != 3:
            raise ValueError("Formato JWT inválido")
        header_b64, payload_b64, sig_b64 = parts
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        expected_sig = hmac.new(_get_jwt_secret(), signing_input, hashlib.sha256).digest()
        provided_sig = _b64url_decode(sig_b64)
        if not hmac.compare_digest(expected_sig, provided_sig):
            raise ValueError("Firma inválida")
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            raise ValueError("Token expirado")
        return payload
    except Exception as exc:
        raise HTTPException(status_code=401, detail=f"Sesión inválida o expirada: {exc}") from exc


def _obtener_usuario_vigente(usuario_id: int) -> Optional[Dict[str, Any]]:
    """Lee el usuario de la base para que las bajas y cambios de rol apliquen enseguida."""
    ahora = time.time()
    with _candado:
        guardado = _cache_usuarios.get(usuario_id)
    if guardado and ahora - guardado[0] < CACHE_USUARIO_SEGUNDOS:
        return guardado[1]

    try:
        from backend import db
    except ImportError:
        import db

    conn = db.get_db_connection()
    cur = conn.cursor()
    try:
        cur.execute(
            "SELECT id, email, nombre, rol, cliente_id, activo FROM usuarios WHERE id = %s;",
            (usuario_id,),
        )
        fila = cur.fetchone()
    finally:
        cur.close()
        conn.close()

    usuario = dict(fila) if fila else None
    with _candado:
        _cache_usuarios[usuario_id] = (ahora, usuario)
    return usuario


def olvidar_usuario(usuario_id: int) -> None:
    """Descarta la copia en memoria después de modificar un usuario."""
    with _candado:
        _cache_usuarios.pop(usuario_id, None)


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
) -> Dict[str, Any]:
    """Dependencia FastAPI que exige Bearer JWT válido de un usuario activo."""
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Autenticación requerida.")
    payload = decode_access_token(credentials.credentials)
    usuario = _obtener_usuario_vigente(int(payload["sub"]))
    if not usuario or not usuario["activo"]:
        raise HTTPException(status_code=401, detail="Sesión inválida o usuario deshabilitado.")
    return {
        "id": usuario["id"],
        "email": usuario["email"],
        "nombre": usuario["nombre"],
        "rol": usuario["rol"],
        "cliente_id": usuario["cliente_id"],
    }


def require_asesor(user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    """Restringe un endpoint exclusivamente al rol ASESOR."""
    if user["rol"] != "ASESOR":
        raise HTTPException(
            status_code=403,
            detail="Esta acción requiere perfil Asesor / Gerente.",
        )
    return user


def verificar_acceso_lote(cur: Any, lote_id: int, user: Dict[str, Any]) -> Dict[str, Any]:
    """Verifica que el lote exista y pertenezca al cliente del usuario si es CLIENTE."""
    cur.execute(
        "SELECT id, cliente_id, nombre_lote FROM lotes WHERE id = %s;",
        (lote_id,),
    )
    lote = cur.fetchone()
    if not lote:
        raise HTTPException(status_code=404, detail="Lote no encontrado.")
    if user["rol"] == "CLIENTE" and lote["cliente_id"] != user.get("cliente_id"):
        raise HTTPException(
            status_code=403,
            detail="No tienes permiso para acceder a este lote.",
        )
    return lote


def seed_default_admin_if_empty(cur: Any) -> None:
    """Crea el primer ASESOR con ADMIN_DEFAULT_PASSWORD si no hay usuarios.

    También reemplaza la contraseña pública que traían las versiones anteriores.
    """
    email = (os.getenv("ADMIN_DEFAULT_EMAIL") or EMAIL_ADMIN_POR_DEFECTO).strip().lower()
    nombre = os.getenv("ADMIN_DEFAULT_NAME") or "Asesor Principal"
    password = os.getenv("ADMIN_DEFAULT_PASSWORD") or ""
    if password == PASSWORD_PUBLICA_ANTERIOR:
        logger.error("ADMIN_DEFAULT_PASSWORD usa una contraseña pública. Configura otra.")
        password = ""

    cur.execute("SELECT COUNT(*) AS total FROM usuarios;")
    if int(cur.fetchone()["total"]) == 0:
        if not password:
            logger.warning("No hay usuarios. Configura ADMIN_DEFAULT_PASSWORD para crear el primero.")
            return
        cur.execute(
            """
            INSERT INTO usuarios (email, nombre, password_hash, rol, cliente_id, activo)
            VALUES (%s, %s, %s, 'ASESOR', NULL, TRUE)
            ON CONFLICT (email) DO NOTHING;
            """,
            (email, nombre, hash_password(password)),
        )
        logger.info("Usuario administrador inicial creado.")
        return

    cur.execute(
        "SELECT id, password_hash FROM usuarios WHERE email IN (%s, %s);",
        (EMAIL_ADMIN_POR_DEFECTO, email),
    )
    for fila in cur.fetchall():
        if not verify_password(PASSWORD_PUBLICA_ANTERIOR, fila["password_hash"]):
            continue
        if not password:
            logger.error(
                "El administrador tiene la contraseña pública anterior y no puede ingresar. "
                "Configura ADMIN_DEFAULT_PASSWORD."
            )
            continue
        cur.execute(
            "UPDATE usuarios SET password_hash = %s WHERE id = %s;",
            (hash_password(password), fila["id"]),
        )
        logger.info("Se reemplazó la contraseña pública del administrador.")
