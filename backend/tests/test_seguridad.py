"""Pruebas de los controles de seguridad de la API.

No necesitan base de datos ni claves: la conexión y el usuario se reemplazan por dobles de prueba.
"""

import hashlib
import importlib
import logging
import time

import pytest
from fastapi.testclient import TestClient

from backend import auth, main

ORIGEN_WEB = "https://agrolens-ai-ochre.vercel.app"


class CursorFalso:
    """Devuelve siempre la misma fila y anota las consultas."""

    def __init__(self, fila=None, filas=None):
        self.fila = fila
        self.filas = filas or []
        self.consultas = []

    def execute(self, consulta, parametros=None):
        self.consultas.append((consulta, parametros))

    def fetchone(self):
        return self.fila

    def fetchall(self):
        return self.filas

    def close(self):
        pass


class ConexionFalsa:
    def __init__(self, cursor):
        self._cursor = cursor

    def cursor(self):
        return self._cursor

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


@pytest.fixture(autouse=True)
def estado_limpio(monkeypatch):
    for variable in ("RENDER", "WEBSITE_SITE_NAME", "ENTORNO", "USUARIOS_SOLO_LECTURA", "CORS_ORIGINS"):
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setenv("JWT_SECRET", "x" * 64)
    auth._intentos_fallidos.clear()
    auth._consultas_chat.clear()
    auth._cache_usuarios.clear()
    yield
    main.app.dependency_overrides.clear()


@pytest.fixture
def cliente():
    return TestClient(main.app)


def usuario(**cambios):
    base = {"id": 7, "email": "cliente@ejemplo.com", "nombre": "Cliente", "rol": "CLIENTE",
            "cliente_id": 3, "solo_lectura": False}
    base.update(cambios)
    return base


# ------------------------------------------------------------------ sesiones

def test_token_valido_y_firma_alterada():
    token = auth.create_access_token(usuario())
    assert auth.decode_access_token(token)["sub"] == "7"
    cabecera, carga, firma = token.split(".")
    alterado = f"{cabecera}.{carga}.{'A' if firma[0] != 'A' else 'B'}{firma[1:]}"
    with pytest.raises(Exception) as error:
        auth.decode_access_token(alterado)
    assert error.value.status_code == 401
    # El motivo no se revela en la respuesta.
    assert error.value.detail == "Sesión inválida o expirada."


def test_token_expirado():
    token = auth.create_access_token(usuario(), ttl_seconds=-10)
    with pytest.raises(Exception) as error:
        auth.decode_access_token(token)
    assert error.value.status_code == 401


def test_sesion_dura_8_horas_por_defecto():
    assert auth.TOKEN_TTL_SECONDS == 8 * 3600


def test_produccion_exige_jwt_secret(monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.delenv("JWT_SECRET")
    monkeypatch.delenv("SECRET_KEY", raising=False)
    with pytest.raises(RuntimeError):
        auth.validar_configuracion()
    with pytest.raises(RuntimeError):
        auth._get_jwt_secret()


def test_produccion_rechaza_jwt_secret_corto(monkeypatch):
    monkeypatch.setenv("WEBSITE_SITE_NAME", "rg-agrolens")
    monkeypatch.setenv("JWT_SECRET", "corta")
    with pytest.raises(RuntimeError):
        auth.validar_configuracion()


def test_email_oculto_es_estable_y_no_legible():
    oculto = auth.ocultar_email("Ana@Ejemplo.com")
    assert oculto == auth.ocultar_email("ana@ejemplo.com")
    assert "ana" not in oculto and len(oculto) == 16


# ------------------------------------------------------------------ cabeceras, CORS y documentación

def test_cabeceras_de_seguridad_en_la_api(cliente):
    respuesta = cliente.get("/api/auth/me")
    assert respuesta.status_code == 401
    assert respuesta.headers["X-Content-Type-Options"] == "nosniff"
    assert respuesta.headers["X-Frame-Options"] == "DENY"
    assert respuesta.headers["Cache-Control"] == "no-store"
    assert "default-src 'none'" in respuesta.headers["Content-Security-Policy"]


def test_cors_acepta_solo_la_web_propia(cliente):
    def preflight(origen):
        return cliente.options("/api/lotes", headers={
            "Origin": origen, "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization",
        })

    propia = preflight(ORIGEN_WEB)
    assert propia.headers.get("access-control-allow-origin") == ORIGEN_WEB
    ajena = preflight("https://sitio-ajeno.vercel.app")
    assert "access-control-allow-origin" not in ajena.headers


def test_documentacion_oculta_en_produccion(monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    produccion = importlib.reload(main)
    try:
        assert produccion.app.docs_url is None
        assert TestClient(produccion.app).get("/openapi.json").status_code == 404
    finally:
        monkeypatch.delenv("RENDER")
        importlib.reload(main)


# ------------------------------------------------------------------ IP del cliente

class SolicitudFalsa:
    def __init__(self, reenviada="", directa="10.0.0.1"):
        self.headers = {"x-forwarded-for": reenviada} if reenviada else {}
        self.client = type("C", (), {"host": directa})()


def test_ip_toma_la_que_agrego_el_proxy():
    # La primera entrada la puede escribir el atacante: se usa la última.
    assert main.ip_del_cliente(SolicitudFalsa("1.1.1.1, 203.0.113.5")) == "203.0.113.5"


def test_ip_sin_puerto_de_azure():
    assert main.ip_del_cliente(SolicitudFalsa("203.0.113.5:51234")) == "203.0.113.5"


def test_ip_directa_sin_proxy():
    assert main.ip_del_cliente(SolicitudFalsa()) == "10.0.0.1"


# ------------------------------------------------------------------ login

def test_login_fallido_registra_evento_sin_datos_sensibles(cliente, monkeypatch, caplog):
    monkeypatch.setattr(main, "get_db_connection", lambda: ConexionFalsa(CursorFalso(fila=None)))
    with caplog.at_level(logging.WARNING, logger="agrolens.seguridad"):
        respuesta = cliente.post("/api/auth/login", json={"email": "nadie@ejemplo.com", "password": "Secreta123"},
                                 headers={"X-Forwarded-For": "198.51.100.9"})
    assert respuesta.status_code == 401
    evento = next(r for r in caplog.records if getattr(r, "evento", "") == "login_fallido")
    assert evento.ip_origen == "198.51.100.9"
    assert evento.email_hash == auth.ocultar_email("nadie@ejemplo.com")
    texto = " ".join(str(v) for v in vars(evento).values())
    assert "Secreta123" not in texto and "nadie@ejemplo.com" not in texto


def test_login_bloquea_por_ip_aunque_cambie_el_email(cliente, monkeypatch, caplog):
    monkeypatch.setattr(main, "get_db_connection", lambda: ConexionFalsa(CursorFalso(fila=None)))
    cabeceras = {"X-Forwarded-For": "198.51.100.20"}
    for i in range(auth.MAX_INTENTOS_POR_IP):
        r = cliente.post("/api/auth/login", json={"email": f"u{i}@ejemplo.com", "password": "x"}, headers=cabeceras)
        assert r.status_code == 401
    with caplog.at_level(logging.WARNING, logger="agrolens.seguridad"):
        bloqueado = cliente.post("/api/auth/login", json={"email": "otro@ejemplo.com", "password": "x"}, headers=cabeceras)
    assert bloqueado.status_code == 429
    assert any(getattr(r, "evento", "") == "login_bloqueado" and r.motivo == "ip" for r in caplog.records)
    # Otra IP sigue pudiendo intentar.
    otra = cliente.post("/api/auth/login", json={"email": "otro@ejemplo.com", "password": "x"},
                        headers={"X-Forwarded-For": "198.51.100.21"})
    assert otra.status_code == 401


# ------------------------------------------------------------------ cuenta de solo lectura

def test_usuario_solo_lectura_segun_variable(monkeypatch):
    monkeypatch.setenv("USUARIOS_SOLO_LECTURA", "demo@agrolens.local, otra@ejemplo.com")
    assert auth.es_solo_lectura("DEMO@agrolens.local")
    assert not auth.es_solo_lectura("cliente@ejemplo.com")


@pytest.mark.parametrize("metodo, ruta", [
    ("delete", "/api/lotes/1"),
    ("patch", "/api/alertas/1"),
    ("put", "/api/economia/lotes/1"),
])
def test_demo_no_puede_modificar(cliente, metodo, ruta):
    main.app.dependency_overrides[auth.get_current_user] = lambda: usuario(solo_lectura=True)
    respuesta = getattr(cliente, metodo)(ruta, **({} if metodo == "delete" else {"json": {"estado": "RESUELTA"}}))
    assert respuesta.status_code == 403
    assert "solo lectura" in respuesta.json()["detail"]


# ------------------------------------------------------------------ chat de IA

def test_chat_rechaza_pregunta_demasiado_larga(cliente):
    main.app.dependency_overrides[auth.get_current_user] = lambda: usuario()
    respuesta = cliente.post("/api/chat-lote", json={"lote_id": 1, "pregunta": "a" * 501})
    assert respuesta.status_code == 422


def test_chat_no_deja_consultar_lote_ajeno(cliente, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "clave-de-prueba")
    main.app.dependency_overrides[auth.get_current_user] = lambda: usuario(cliente_id=3)
    lote_ajeno = {"id": 1, "cliente_id": 99, "nombre_lote": "Ajeno"}
    monkeypatch.setattr(main, "get_db_connection", lambda: ConexionFalsa(CursorFalso(fila=lote_ajeno)))
    respuesta = cliente.post("/api/chat-lote", json={"lote_id": 1, "pregunta": "¿Cómo está el lote?"})
    assert respuesta.status_code == 403


def test_limite_de_consultas_al_chat(monkeypatch):
    monkeypatch.setenv("CHAT_MAX_POR_HORA", "3")
    u = usuario()
    for _ in range(3):
        auth.verificar_limite_chat(u)
    with pytest.raises(Exception) as error:
        auth.verificar_limite_chat(u)
    assert error.value.status_code == 429


def test_limite_menor_para_la_demo(monkeypatch):
    monkeypatch.setenv("CHAT_MAX_POR_HORA_DEMO", "2")
    demo = usuario(id=8, solo_lectura=True)
    auth.verificar_limite_chat(demo)
    auth.verificar_limite_chat(demo)
    with pytest.raises(Exception):
        auth.verificar_limite_chat(demo)


def test_limite_del_chat_se_libera_despues_de_una_hora(monkeypatch):
    monkeypatch.setenv("CHAT_MAX_POR_HORA", "1")
    u = usuario(id=9)
    auth._consultas_chat["9"] = [time.time() - 3601]
    auth.verificar_limite_chat(u)


# ------------------------------------------------------------------ aislamiento y archivos subidos

@pytest.mark.parametrize("rol, cliente_id, esperado", [("CLIENTE", 3, [True, 3]), ("ASESOR", None, [False, None])])
def test_lotes_filtra_por_cliente_con_parametros(cliente, monkeypatch, rol, cliente_id, esperado):
    cursor = CursorFalso(filas=[])
    monkeypatch.setattr(main, "get_db_connection", lambda: ConexionFalsa(cursor))
    main.app.dependency_overrides[auth.get_current_user] = lambda: usuario(rol=rol, cliente_id=cliente_id)
    assert cliente.get("/api/lotes").status_code == 200
    consulta, parametros = cursor.consultas[-1]
    assert "WHERE (NOT %s OR l.cliente_id = %s)" in consulta
    assert parametros == esperado


def test_kml_con_entidades_es_rechazado():
    from backend import agro_services
    bomba = ('<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "a"><!ENTITY b "&a;&a;&a;&a;">]>'
             '<kml>&b;</kml>')
    with pytest.raises(ValueError):
        agro_services._parsear_kml_texto(bomba)


def test_alerta_ajena_registra_evento_acceso_denegado(cliente, monkeypatch, caplog):
    main.app.dependency_overrides[auth.get_current_user] = lambda: usuario(cliente_id=3)
    alerta_ajena = {"id": 42, "lote_id": 10, "cliente_id": 99}
    monkeypatch.setattr(main, "get_db_connection", lambda: ConexionFalsa(CursorFalso(fila=alerta_ajena)))
    with caplog.at_level(logging.WARNING, logger="agrolens.seguridad"):
        respuesta = cliente.patch("/api/alertas/42", json={"estado": "RESUELTA"})
    assert respuesta.status_code == 403
    assert any(
        getattr(r, "evento", "") == "acceso_denegado" and "alerta 42" in getattr(r, "motivo", "")
        for r in caplog.records
    )


# ------------------------------------------------------------------ referencias a Key Vault

REFERENCIA = "@Microsoft.KeyVault(VaultName=kv-agrolens-abc123;SecretName=jwt-secret)"


def test_no_arranca_si_jwt_secret_es_una_referencia_sin_resolver(monkeypatch):
    # Si Key Vault falla, App Service deja la referencia como texto: tiene más de 32
    # caracteres, pero es pública y no puede usarse para firmar sesiones.
    monkeypatch.setenv("JWT_SECRET", REFERENCIA)
    with pytest.raises(RuntimeError):
        auth.validar_configuracion()


def test_no_crea_admin_con_una_referencia_sin_resolver(monkeypatch):
    monkeypatch.setenv("ADMIN_DEFAULT_PASSWORD", REFERENCIA.replace("jwt-secret", "admin-default-password"))
    cursor = CursorFalso(fila={"total": 0})
    auth.seed_default_admin_if_empty(cursor)
    assert not any("INSERT INTO usuarios" in consulta for consulta, _ in cursor.consultas)


# ------------------------------------------------------------------ contraseñas

def _hash_viejo(password, iteraciones=200_000):
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), b"salt", iteraciones)
    return f"pbkdf2_sha256${iteraciones}$salt${dk.hex()}"


@pytest.mark.parametrize("password", ["", "corta123", "once-letras", " " * 20, auth.PASSWORD_PUBLICA_ANTERIOR])
def test_password_nueva_debil_es_rechazada(password):
    with pytest.raises(ValueError):
        auth.validar_password_nueva(password)


def test_password_nueva_usa_las_iteraciones_actuales():
    guardado = auth.hash_password("una-clave-bien-larga")
    assert guardado.startswith("pbkdf2_sha256$600000$")
    assert auth.verify_password("una-clave-bien-larga", guardado)
    assert not auth.necesita_actualizar_hash(guardado)


def test_ingreso_con_hash_viejo_funciona_y_lo_actualiza(cliente, monkeypatch):
    # La contraseña existente es más corta que el mínimo nuevo: igual tiene que poder ingresar.
    fila = usuario(password_hash=_hash_viejo("clave7"), activo=True, cliente_nombre="Campo")
    cursor = CursorFalso(fila=fila)
    monkeypatch.setattr(main, "get_db_connection", lambda: ConexionFalsa(cursor))
    respuesta = cliente.post("/api/auth/login", json={"email": fila["email"], "password": "clave7"})
    assert respuesta.status_code == 200
    parametros = next(p for consulta, p in cursor.consultas if "UPDATE usuarios SET password_hash" in consulta)
    assert parametros[0].startswith("pbkdf2_sha256$600000$") and auth.verify_password("clave7", parametros[0])
    assert parametros[1:] == (fila["id"], fila["password_hash"])


def test_ingreso_fallido_no_actualiza_el_hash(cliente, monkeypatch):
    cursor = CursorFalso(fila=usuario(password_hash=_hash_viejo("clave7"), activo=True, cliente_nombre=None))
    monkeypatch.setattr(main, "get_db_connection", lambda: ConexionFalsa(cursor))
    assert cliente.post("/api/auth/login", json={"email": "a@b.com", "password": "otra"}).status_code == 401
    assert not any("UPDATE" in consulta for consulta, _ in cursor.consultas)


def test_admin_inicial_con_password_corta_no_se_crea_ni_rompe_el_arranque(monkeypatch):
    monkeypatch.setenv("ADMIN_DEFAULT_PASSWORD", "corta123")
    cursor = CursorFalso(fila={"total": 0})
    auth.seed_default_admin_if_empty(cursor)
    assert not any("INSERT INTO usuarios" in consulta for consulta, _ in cursor.consultas)


# ------------------------------------------------------------------ cambios de usuarios

def _asesor():
    return usuario(id=1, email="asesor@ejemplo.com", rol="ASESOR", cliente_id=None)


def _eventos(caplog):
    return {r.evento: r for r in caplog.records if hasattr(r, "evento")}


def test_crear_usuario_registra_quien_y_a_quien(cliente, monkeypatch, caplog):
    main.app.dependency_overrides[auth.get_current_user] = _asesor
    monkeypatch.setattr(main, "get_db_connection", lambda: ConexionFalsa(CursorFalso(fila={"id": 55})))
    with caplog.at_level(logging.WARNING, logger="agrolens.seguridad"):
        respuesta = cliente.post("/api/auth/usuarios", json={
            "email": "nueva@ejemplo.com", "nombre": "Nueva", "password": "una-clave-bien-larga", "rol": "ASESOR"})
    assert respuesta.status_code == 201
    evento = _eventos(caplog)["usuario_creado"]
    assert (evento.usuario_id, evento.objetivo_id, evento.motivo) == ("1", "55", "rol ASESOR")
    texto = " ".join(str(v) for v in vars(evento).values())
    assert "una-clave-bien-larga" not in texto and "@ejemplo.com" not in texto


def test_crear_usuario_con_password_corta_es_rechazado(cliente):
    main.app.dependency_overrides[auth.get_current_user] = _asesor
    respuesta = cliente.post("/api/auth/usuarios", json={
        "email": "nueva@ejemplo.com", "nombre": "Nueva", "password": "corta123", "rol": "ASESOR"})
    assert respuesta.status_code == 400
    assert "12 caracteres" in respuesta.json()["detail"]


class CursorCambioUsuario(CursorFalso):
    """Primero devuelve el usuario como estaba y, después del UPDATE, como quedó."""

    def __init__(self, antes, despues):
        super().__init__(fila=antes)
        self.despues = despues

    def execute(self, consulta, parametros=None):
        super().execute(consulta, parametros)
        if "UPDATE usuarios" in consulta:
            self.fila = self.despues


def test_cambios_de_rol_estado_y_password_quedan_registrados(cliente, monkeypatch, caplog):
    main.app.dependency_overrides[auth.get_current_user] = _asesor
    antes = usuario(id=9, rol="CLIENTE", cliente_id=3, activo=True, password_hash="viejo")
    despues = {**antes, "rol": "ASESOR", "cliente_id": None, "activo": False}
    monkeypatch.setattr(main, "get_db_connection", lambda: ConexionFalsa(CursorCambioUsuario(antes, despues)))
    with caplog.at_level(logging.WARNING, logger="agrolens.seguridad"):
        respuesta = cliente.patch("/api/auth/usuarios/9", json={
            "rol": "ASESOR", "activo": False, "password": "una-clave-bien-larga"})
    assert respuesta.status_code == 200
    eventos = _eventos(caplog)
    assert set(eventos) == {"usuario_rol_cambiado", "usuario_cliente_cambiado", "usuario_deshabilitado",
                            "usuario_password_cambiada"}
    assert eventos["usuario_rol_cambiado"].motivo == "CLIENTE a ASESOR"
    assert all(e.usuario_id == "1" and e.objetivo_id == "9" for e in eventos.values())


def test_cambiar_solo_el_nombre_no_registra_eventos(cliente, monkeypatch, caplog):
    main.app.dependency_overrides[auth.get_current_user] = _asesor
    antes = usuario(id=9, activo=True, password_hash="viejo")
    monkeypatch.setattr(main, "get_db_connection",
                        lambda: ConexionFalsa(CursorCambioUsuario(antes, {**antes, "nombre": "Otro"})))
    with caplog.at_level(logging.WARNING, logger="agrolens.seguridad"):
        assert cliente.patch("/api/auth/usuarios/9", json={"nombre": "Otro"}).status_code == 200
    assert not _eventos(caplog)
