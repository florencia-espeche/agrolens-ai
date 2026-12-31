"""Simula un ataque de fuerza bruta contra TU PROPIA API de AgroLens, para probar las detecciones.

Usá solo una API tuya, por ejemplo la copia de práctica en Azure. Nunca la apuntes a un sistema
de otra persona: sería un ataque real.

Envía inicios de sesión con contraseñas incorrectas a cuentas que no existen (dominio .invalid),
así no bloquea ni afecta a ningún usuario real.

Uso:
    python scripts/simular_fuerza_bruta.py --url https://TU-API.azurewebsites.net --confirmo es-mi-api
    python scripts/simular_fuerza_bruta.py --url ... --confirmo es-mi-api --modo spraying
    python scripts/simular_fuerza_bruta.py --url ... --confirmo es-mi-api --modo spraying --intentos 6 --pausa 270
"""

import argparse
import secrets
import sys
import time

import requests

MAX_INTENTOS = 40


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", required=True, help="Dirección de tu API, sin barra final")
    parser.add_argument("--confirmo", required=True, help='Escribí "es-mi-api" para confirmar que la API es tuya')
    parser.add_argument("--intentos", type=int, default=15, help=f"Cantidad de intentos (máximo {MAX_INTENTOS})")
    parser.add_argument("--modo", choices=("fuerza-bruta", "spraying"), default="fuerza-bruta",
                        help="fuerza-bruta: muchas claves a una cuenta. spraying: una clave a muchas cuentas")
    parser.add_argument("--pausa", type=float, default=0.5,
                        help="Segundos entre intentos. Con --modo spraying --intentos 6 --pausa 270 simula un ataque lento")
    args = parser.parse_args()

    if args.confirmo != "es-mi-api":
        print('Para continuar, pasá --confirmo es-mi-api (solo si la API es tuya).')
        return 1
    if not args.url.startswith("https://") and not args.url.startswith("http://localhost"):
        print("La dirección tiene que empezar con https:// (o ser http://localhost).")
        return 1

    intentos = max(1, min(args.intentos, MAX_INTENTOS))
    destino = f"{args.url.rstrip('/')}/api/auth/login"
    resumen: dict[int, int] = {}

    for i in range(intentos):
        if args.modo == "fuerza-bruta":
            email = "simulacion@agrolens.invalid"
            clave = f"Prueba-{secrets.token_hex(4)}"
        else:
            email = f"simulacion{i}@agrolens.invalid"
            clave = "Verano2026!"
        try:
            r = requests.post(destino, json={"email": email, "password": clave}, timeout=20)
            resumen[r.status_code] = resumen.get(r.status_code, 0) + 1
            print(f"{i + 1:>2}. {email} -> {r.status_code}")
        except requests.RequestException as exc:
            print(f"{i + 1:>2}. error de conexión: {type(exc).__name__}")
        if i < intentos - 1:
            time.sleep(max(0.5, args.pausa))

    print("\nRespuestas:", ", ".join(f"{codigo}: {n}" for codigo, n in sorted(resumen.items())))
    print("Esperá unos minutos y corré las consultas KQL de docs/DETECCIONES_SEGURIDAD.md.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
