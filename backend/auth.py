"""Autenticación JWT (HS256), hashing PBKDF2, control de acceso multi-tenant y eventos de seguridad."""

import base64
import contextvars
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

# Mínimo que recomienda OWASP para PBKDF2 con SHA-256. Las contraseñas guardadas con menos
# iteraciones siguen funcionando y se actualizan en el siguiente inicio de sesión.
PBKDF2_ITERATIONS = 600_000

# Largo mínimo de las contraseñas nuevas. No afecta a las que ya existen.
PASSWORD_MINIMO = 12


def _entero_env(nombre: str, por_defecto: int, minimo: int, maximo: int) -> int:
    try:
        valor = int(os.getenv(nombre, str(por_defecto)))
    except ValueError:
        return por_defecto
    return max(minimo, min(maximo, valor))


# Duración de la sesión. Corta a propósito: el token vive en el navegador.
TOKEN_TTL_SECONDS = _entero_env("SESION_HORAS", 8, 1, 72) * 3600
ROLES_VALIDOS = ("ASESOR", "CLIENTE")

# Contraseña que traía el código en versiones anteriores. Es pública: nunca debe aceptarse.
PASSWORD_PUBLICA_ANTERIOR = "AgroLens2026!"  # nosec B105: se guarda solo para rechazarla
EMAIL_ADMIN_POR_DEFECTO = "admin@agrolens.local"

# Límite de intentos fallidos por email y por IP
MAX_INTENTOS_FALLIDOS = 10
MAX_INTENTOS_POR_IP = 30
VENTANA_INTENTOS_SEGUNDOS = 5 * 60

# Tiempo máximo que tarda en aplicarse una baja o un cambio de rol
CACHE_USUARIO_SEGUNDOS = 60

logger = logging.getLogger("agrolens.auth")
# Hijo de "agrolens": llega a Application Insights junto con el resto de los registros.
logger_seguridad = logging.getLogger("agrolens.seguridad")
_candado = threading.Lock()
_intentos_fallidos: Dict[str, list] = {}
_cache_usuarios: Dict[int, tuple] = {}
_secreto_temporal = secrets.token_bytes(32)

_bearer_scheme = HTTPBearer(auto_error=False)

# IP y ruta de la solicitud en curso. Las completa un middleware de main.py.
ip_actual: contextvars.ContextVar[str] = contextvars.ContextVar("ip_actual", default="")
ruta_actual: contextvars.ContextVar[str] = contextvars.ContextVar("ruta_actual", default="")


def es_produccion() -> bool:
    """Render define RENDER, Azure App Service define WEBSITE_SITE_NAME."""
    entorno = os.getenv("ENTORNO", "").strip().lower()
    return bool(os.getenv("RENDER") or os.getenv("WEBSITE_SITE_NAME") or entorno in ("produccion", "production"))


def referencia_sin_resolver(valor: Optional[str]) -> bool:
    """True si App Service no pudo leer la clave de Key Vault y dejó la referencia como texto.

    Ese texto es público (está en infra/main.bicep), así que nunca puede usarse como clave.
    """
    return bool(valor) and valor.strip().startswith("@Microsoft.KeyVault(")


def validar_configuracion() -> None:
    """Impide arrancar en producción sin una clave propia para firmar las sesiones."""
    secreto = os.getenv("JWT_SECRET") or os.getenv("SECRET_KEY") or ""
    if referencia_sin_resolver(secreto):
        raise RuntimeError(
            "JWT_SECRET apunta a Key Vault pero la clave no se pudo leer. "
            "Revisá que exista el secreto y que la API tenga permiso para leerlo."
        )
    if es_produccion() and len(secreto) < 32:
        raise RuntimeError(
            "Falta JWT_SECRET (mínimo 32 caracteres). Generala con: openssl rand -hex 32"
        )
    if not secreto:
        logger.warning("JWT_SECRET no está configurada: se usa una clave temporal y las sesiones se pierden al reiniciar.")


def _get_jwt_secret() -> bytes:
    """Obtiene la clave secreta para firmar tokens JWT."""
    secret = os.getenv("JWT_SECRET") or os.getenv("SECRET_KEY")
    if secret:
        return secret.encode("utf-8")
    if es_produccion():
        raise RuntimeError("Falta JWT_SECRET.")
    # Solo en desarrollo: una clave al azar que cambia en cada reinicio.
    return _secreto_temporal


def ocultar_email(email: Optional[str]) -> str:
    """Identificador estable del email que no lo deja leer en los registros."""
    if not email:
        return ""
    try:
        clave = _get_jwt_secret()
    except RuntimeError:
        clave = _secreto_temporal
    return hmac.new(clave, email.strip().lower().encode("utf-8"), hashlib.sha256).hexdigest()[:16]


def evento_seguridad(evento: str, nivel: int = logging.WARNING, email: Optional[str] = None,
                     usuario: Optional[Dict[str, Any]] = None, motivo: str = "",
                     objetivo_id: Optional[int] = None) -> None:
    """Registra un evento de seguridad con campos fijos, que en Azure llegan como customDimensions.

    usuario es quien hace la acción y objetivo_id, el usuario que la recibe.
    Nunca incluye contraseñas, tokens ni el email en claro.
    """
    datos = {
        "evento": evento,
        "ip_origen": ip_actual.get(),
        "ruta": ruta_actual.get(),
        "motivo": motivo,
        "email_hash": ocultar_email(email or (usuario or {}).get("email")),
        "usuario_id": str((usuario or {}).get("id") or ""),
        "rol": str((usuario or {}).get("rol") or ""),
        "objetivo_id": str(objetivo_id or ""),
    }
    logger_seguridad.log(nivel, "evento_seguridad %s", evento, extra=datos)


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode(encoded + padding)


def validar_password_nueva(password: str) -> None:
    """Reglas para las contraseñas nuevas. Las existentes no se vuelven a evaluar."""
    if not password or len(password.strip()) < PASSWORD_MINIMO:
        raise ValueError(f"La contraseña debe tener al menos {PASSWORD_MINIMO} caracteres.")
    if password == PASSWORD_PUBLICA_ANTERIOR:
        raise ValueError("Esa contraseña es pública. Elegí otra.")


def hash_password(password: str) -> str:
    """Genera un hash PBKDF2-SHA256 con salt aleatorio."""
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


def _iteraciones(stored_hash: str) -> int:
    try:
        algo, iteraciones, _ = stored_hash.split("$", 2)
        return int(iteraciones) if algo == "pbkdf2_sha256" else 0
    except (AttributeError, ValueError):
        return 0


def necesita_actualizar_hash(stored_hash: str) -> bool:
    """True si la contraseña se guardó con menos iteraciones que las actuales."""
    return 0 < _iteraciones(stored_hash) < PBKDF2_ITERATIONS


def _intentos_recientes(email: str, ahora: float) -> list:
    return [t for t in _intentos_fallidos.get(email, []) if ahora - t < VENTANA_INTENTOS_SEGUNDOS]


def _clave_ip(ip: str) -> str:
    return f"ip::{ip}"


def verificar_limite_intentos(email: str) -> None:
    """Responde 429 si el email o la IP acumularon demasiados intentos fallidos recientes."""
    ip = ip_actual.get()
    ahora = time.time()
    with _candado:
        por_email = len(_intentos_recientes(email, ahora)) >= MAX_INTENTOS_FALLIDOS
        por_ip = bool(ip) and len(_intentos_recientes(_clave_ip(ip), ahora)) >= MAX_INTENTOS_POR_IP
    if por_email or por_ip:
        evento_seguridad("login_bloqueado", email=email, motivo="ip" if por_ip else "email")
        raise HTTPException(
            status_code=429,
            detail="Demasiados intentos fallidos. Espera unos minutos y vuelve a probar.",
        )


def registrar_intento_fallido(email: str) -> None:
    ip = ip_actual.get()
    ahora = time.time()
    with _candado:
        _intentos_fallidos[email] = _intentos_recientes(email, ahora) + [ahora]
        if ip:
            _intentos_fallidos[_clave_ip(ip)] = _intentos_recientes(_clave_ip(ip), ahora) + [ahora]
        if len(_intentos_fallidos) > 1000:
            for clave in list(_intentos_fallidos):
                if not _intentos_recientes(clave, ahora):
                    del _intentos_fallidos[clave]


def limpiar_intentos(email: str) -> None:
    # Solo se limpia el email: la IP conserva sus fallos para detectar password spraying.
    with _candado:
        _intentos_fallidos.pop(email, None)


def credenciales_validas(password: str, stored_hash: Optional[str]) -> bool:
    """Compara la contraseña tardando lo mismo exista o no el usuario."""
    guardado = stored_hash or _HASH_SIN_USUARIO
    valido = verify_password(password, guardado)
    faltantes = PBKDF2_ITERATIONS - _iteraciones(guardado)
    if 0 < faltantes < PBKDF2_ITERATIONS:
        # Un hash viejo se calcula más rápido: se completa el trabajo para que el tiempo de
        # respuesta no revele qué cuentas existen.
        hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), b"relleno", faltantes)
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
        # El motivo queda en el registro de seguridad, no en la respuesta.
        motivo = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        evento_seguridad("sesion_invalida", motivo=motivo[:80])
        raise HTTPException(status_code=401, detail="Sesión inválida o expirada.") from exc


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
        evento_seguridad("sesion_invalida", motivo="usuario inexistente o deshabilitado",
                         usuario={"id": payload.get("sub")})
        raise HTTPException(status_code=401, detail="Sesión inválida o usuario deshabilitado.")
    return {
        "id": usuario["id"],
        "email": usuario["email"],
        "nombre": usuario["nombre"],
        "rol": usuario["rol"],
        "cliente_id": usuario["cliente_id"],
        "solo_lectura": es_solo_lectura(usuario["email"]),
    }


def es_solo_lectura(email: Optional[str]) -> bool:
    """Las cuentas de USUARIOS_SOLO_LECTURA (por ejemplo, la demo pública) no pueden modificar datos."""
    lista = {e.strip().lower() for e in os.getenv("USUARIOS_SOLO_LECTURA", "").split(",") if e.strip()}
    return bool(email) and email.strip().lower() in lista


def require_escritura(user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    """Exige un usuario que pueda modificar datos."""
    if user.get("solo_lectura"):
        evento_seguridad("escritura_bloqueada", usuario=user, motivo="cuenta de solo lectura")
        raise HTTPException(status_code=403, detail="La cuenta de demostración es de solo lectura.")
    return user


def require_asesor(user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    """Restringe un endpoint exclusivamente al rol ASESOR."""
    if user["rol"] != "ASESOR":
        evento_seguridad("acceso_denegado", usuario=user, motivo="requiere rol ASESOR")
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
        evento_seguridad("acceso_denegado", usuario=user, motivo=f"lote {lote_id} de otro cliente")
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
    if referencia_sin_resolver(password):
        logger.error("ADMIN_DEFAULT_PASSWORD apunta a Key Vault pero no se pudo leer. No se usa.")
        password = ""  # nosec B105: se descarta una referencia sin resolver
    if password == PASSWORD_PUBLICA_ANTERIOR:
        logger.error("ADMIN_DEFAULT_PASSWORD usa una contraseña pública. Configura otra.")
        password = ""  # nosec B105: se descarta la contraseña pública
    if password:
        try:
            validar_password_nueva(password)
        except ValueError as exc:
            logger.error("ADMIN_DEFAULT_PASSWORD no se usa. %s", exc)
            password = ""  # nosec B105: se descarta una contraseña débil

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


# ---------------------------------------------------------------- límite del chat de IA

_consultas_chat: Dict[str, list] = {}


def verificar_limite_chat(user: Dict[str, Any]) -> None:
    """Limita las consultas al asistente de IA por usuario y por hora, para controlar el gasto."""
    maximo = _entero_env("CHAT_MAX_POR_HORA", 20, 1, 500)
    if user.get("solo_lectura"):
        maximo = min(maximo, _entero_env("CHAT_MAX_POR_HORA_DEMO", 5, 1, 100))
    clave = str(user["id"])
    ahora = time.time()
    with _candado:
        recientes = [t for t in _consultas_chat.get(clave, []) if ahora - t < 3600]
        if len(recientes) >= maximo:
            _consultas_chat[clave] = recientes
            bloqueado = True
        else:
            _consultas_chat[clave] = recientes + [ahora]
            bloqueado = False
    if bloqueado:
        evento_seguridad("limite_chat", usuario=user, motivo=f"más de {maximo} consultas por hora")
        raise HTTPException(
            status_code=429,
            detail="Alcanzaste el límite de consultas al asistente. Probá de nuevo más tarde.",
        )
