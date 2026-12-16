"""Autenticación JWT (HS256), hashing PBKDF2 y control de acceso multi-tenant."""

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from typing import Any, Dict, Optional

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

PBKDF2_ITERATIONS = 200_000
TOKEN_TTL_SECONDS = 7 * 24 * 3600  # 7 días
ROLES_VALIDOS = ("ASESOR", "CLIENTE")

_bearer_scheme = HTTPBearer(auto_error=False)


def _get_jwt_secret() -> bytes:
    """Obtiene la clave secreta para firmar tokens JWT."""
    secret = os.getenv("JWT_SECRET") or os.getenv("SECRET_KEY")
    if secret:
        return secret.encode("utf-8")
    # Fallback determinístico por instancia si JWT_SECRET aún no fue configurado en Render
    db_url = os.getenv("DATABASE_URL", "agrolens-dev-fallback-key")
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


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
) -> Dict[str, Any]:
    """Dependencia FastAPI que exige Bearer JWT válido."""
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Autenticación requerida.")
    payload = decode_access_token(credentials.credentials)
    rol = str(payload.get("rol") or "").upper()
    if rol not in ROLES_VALIDOS:
        raise HTTPException(status_code=401, detail="Rol de usuario inválido.")
    return {
        "id": int(payload["sub"]),
        "email": payload.get("email"),
        "nombre": payload.get("nombre"),
        "rol": rol,
        "cliente_id": payload.get("cliente_id"),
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
    """Crea un usuario ASESOR inicial si la tabla usuarios está vacía."""
    cur.execute("SELECT COUNT(*) AS total FROM usuarios;")
    row = cur.fetchone()
    total = int(row["total"]) if isinstance(row, dict) else int(row[0])
    if total > 0:
        return

    email = os.getenv("ADMIN_DEFAULT_EMAIL", "admin@agrolens.local").strip().lower()
    password = os.getenv("ADMIN_DEFAULT_PASSWORD", "AgroLens2026!")
    nombre = os.getenv("ADMIN_DEFAULT_NAME", "Asesor Principal")
    pwd_hash = hash_password(password)
    cur.execute(
        """
        INSERT INTO usuarios (email, nombre, password_hash, rol, cliente_id, activo)
        VALUES (%s, %s, %s, 'ASESOR', NULL, TRUE)
        ON CONFLICT (email) DO NOTHING;
        """,
        (email, nombre, pwd_hash),
    )
