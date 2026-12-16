export type RolUsuario = "ASESOR" | "CLIENTE";

export interface UsuarioSesion {
  id: number;
  email: string;
  nombre: string;
  rol: RolUsuario;
  cliente_id: number | null;
  cliente_nombre?: string | null;
}

export interface SesionGuardada {
  token: string;
  user: UsuarioSesion;
}

const AUTH_STORAGE_KEY = "agrolens_auth_v1";
const AUTH_EXPIRED_EVENT = "agrolens:auth-expired";

export function leerSesionGuardada(): SesionGuardada | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.localStorage.getItem(AUTH_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<SesionGuardada>;
    if (!parsed?.token || !parsed?.user?.email || !parsed?.user?.rol) {
      return null;
    }
    return parsed as SesionGuardada;
  } catch {
    return null;
  }
}

export function guardarSesion(sesion: SesionGuardada): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(AUTH_STORAGE_KEY, JSON.stringify(sesion));
  } catch {
    // Ignorar errores de almacenamiento privado
  }
}

export function limpiarSesion(): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.removeItem(AUTH_STORAGE_KEY);
  } catch {
    // Ignorar
  }
}

export function onSesionExpirada(callback: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  const handler = () => callback();
  window.addEventListener(AUTH_EXPIRED_EVENT, handler);
  return () => window.removeEventListener(AUTH_EXPIRED_EVENT, handler);
}

/**
 * Wrapper sobre fetch que adjunta el token Bearer JWT de la sesión activa
 * y dispara evento de cierre de sesión si el backend responde 401.
 */
export async function authFetch(
  input: RequestInfo | URL,
  init: RequestInit = {}
): Promise<Response> {
  const sesion = leerSesionGuardada();
  const headers = new Headers(init.headers || {});
  if (sesion?.token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${sesion.token}`);
  }

  const res = await fetch(input, { ...init, headers });
  if (res.status === 401 && typeof window !== "undefined") {
    limpiarSesion();
    window.dispatchEvent(new Event(AUTH_EXPIRED_EVENT));
  }
  return res;
}
