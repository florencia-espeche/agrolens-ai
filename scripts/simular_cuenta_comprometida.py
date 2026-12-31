"""Simula una cuenta comprometida en TU PROPIA API de AgroLens, para probar dos detecciones.

Usá solo una API tuya y una cuenta tuya con rol CLIENTE, por ejemplo la de demostración.

1. Ingreso correcto después de varios fallos (T1078): 6 contraseñas incorrectas y después la correcta.
2. Acceso a recursos ajenos (T1213): con esa sesión, pide lotes de otros clientes y funciones de Asesor.

Solo lee: no crea, cambia ni borra datos. La contraseña se escribe sin mostrarse y no se guarda.
Los 6 fallos no llegan al bloqueo, que se activa con 10 en 5 minutos.

Uso:
    python scripts/simular_cuenta_comprometida.py --url https://TU-API.azurewebsites.net --confirmo es-mi-api
"""

import argparse
import getpass
import secrets
import sys
import time

import requests

FALLOS = 6
LOTES_A_PROBAR = 20


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", required=True, help="Dirección de tu API, sin barra final")
    parser.add_argument("--confirmo", required=True, help='Escribí "es-mi-api" para confirmar que la API es tuya')
    args = parser.parse_args()

    if args.confirmo != "es-mi-api":
        print("Para continuar, pasá --confirmo es-mi-api (solo si la API es tuya).")
        return 1
    if not args.url.startswith("https://") and not args.url.startswith("http://localhost"):
        print("La dirección tiene que empezar con https:// (o ser http://localhost).")
        return 1

    base = args.url.rstrip("/")
    email = input("Email de tu cuenta CLIENTE: ").strip()
    password = getpass.getpass("Contraseña (no se muestra): ")

    print(f"\n1. {FALLOS} ingresos incorrectos y uno correcto")
    for i in range(FALLOS):
        r = requests.post(f"{base}/api/auth/login", timeout=60,
                          json={"email": email, "password": f"Prueba-{secrets.token_hex(4)}"})
        print(f"   intento {i + 1}: {r.status_code}")
        if r.status_code == 429:
            print("La cuenta está bloqueada por intentos anteriores. Esperá 5 minutos y probá de nuevo.")
            return 1
        time.sleep(1)
    r = requests.post(f"{base}/api/auth/login", json={"email": email, "password": password}, timeout=60)
    print(f"   ingreso con la contraseña correcta: {r.status_code}")
    if r.status_code != 200:
        print("No se pudo ingresar: revisá el email y la contraseña, y esperá 5 minutos antes de repetir.")
        return 1

    datos = r.json()
    sesion = {"Authorization": f"Bearer {datos['access_token']}"}
    if datos["user"]["rol"] != "CLIENTE":
        print("La segunda parte necesita una cuenta con rol CLIENTE. Un Asesor puede ver todos los lotes.")
        return 1

    print("\n2. Accesos a recursos ajenos")
    rutas = [f"/api/lotes/{n}/series" for n in range(1, LOTES_A_PROBAR + 1)] + ["/api/auth/usuarios"] * 3
    denegados = 0
    for ruta in rutas:
        r = requests.get(f"{base}{ruta}", headers=sesion, timeout=60)
        if r.status_code == 403:
            denegados += 1
            print(f"   {ruta}: 403, acceso denegado")
        time.sleep(0.3)

    print(f"\nAccesos denegados: {denegados}. La regla de Sentinel necesita 3 o más.")
    print("En unos 10 minutos deberían aparecer dos incidentes en Defender.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
