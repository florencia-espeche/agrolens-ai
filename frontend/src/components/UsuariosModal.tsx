"use client";

import { useEffect, useState } from "react";
import { X, UserPlus, ShieldCheck, Loader2, AlertCircle } from "lucide-react";
import { authFetch, type RolUsuario } from "@/lib/auth";

interface ClienteItem {
  id: number;
  nombre_razon_social: string;
}

interface UsuarioItem {
  id: number;
  email: string;
  nombre: string;
  rol: RolUsuario;
  cliente_id: number | null;
  cliente_nombre?: string | null;
  activo: boolean;
}

interface UsuariosModalProps {
  apiUrl: string;
  clientes: ClienteItem[];
  usuarioActualId: number;
  onCerrar: () => void;
}

export default function UsuariosModal({
  apiUrl,
  clientes,
  usuarioActualId,
  onCerrar,
}: UsuariosModalProps) {
  const [usuarios, setUsuarios] = useState<UsuarioItem[]>([]);
  const [cargando, setCargando] = useState(true);
  const [guardando, setGuardando] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [email, setEmail] = useState("");
  const [nombre, setNombre] = useState("");
  const [password, setPassword] = useState("");
  const [rol, setRol] = useState<RolUsuario>("CLIENTE");
  const [clienteId, setClienteId] = useState<string>(
    clientes[0]?.id ? String(clientes[0].id) : ""
  );

  const cargarUsuarios = async () => {
    setCargando(true);
    setError(null);
    try {
      const res = await authFetch(`${apiUrl}/api/auth/usuarios`);
      if (!res.ok) {
        const body = (await res.json().catch(() => ({}))) as { detail?: string };
        throw new Error(body.detail || "No se pudieron cargar los usuarios.");
      }
      setUsuarios((await res.json()) as UsuarioItem[]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Error cargando usuarios.");
    } finally {
      setCargando(false);
    }
  };

  useEffect(() => {
    let cancelado = false;
    const inicializar = async () => {
      try {
        const res = await authFetch(`${apiUrl}/api/auth/usuarios`);
        if (!res.ok) {
          const body = (await res.json().catch(() => ({}))) as { detail?: string };
          throw new Error(body.detail || "No se pudieron cargar los usuarios.");
        }
        const data = (await res.json()) as UsuarioItem[];
        if (!cancelado) {
          setUsuarios(data);
          setError(null);
        }
      } catch (err) {
        if (!cancelado) {
          setError(err instanceof Error ? err.message : "Error cargando usuarios.");
        }
      } finally {
        if (!cancelado) {
          setCargando(false);
        }
      }
    };
    void inicializar();
    return () => {
      cancelado = true;
    };
  }, [apiUrl]);

  const handleCrear = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!email.trim() || !nombre.trim() || password.trim().length < 12) {
      setError("Completa email, nombre y contraseña (mínimo 12 caracteres).");
      return;
    }
    if (rol === "CLIENTE" && !clienteId) {
      setError("Selecciona el establecimiento para el usuario Cliente.");
      return;
    }

    setGuardando(true);
    setError(null);
    try {
      const res = await authFetch(`${apiUrl}/api/auth/usuarios`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          email: email.trim().toLowerCase(),
          nombre: nombre.trim(),
          password,
          rol,
          cliente_id: rol === "CLIENTE" ? Number(clienteId) : null,
        }),
      });
      const data = (await res.json().catch(() => ({}))) as { detail?: string };
      if (!res.ok) {
        throw new Error(data.detail || "No se pudo crear el usuario.");
      }
      setEmail("");
      setNombre("");
      setPassword("");
      await cargarUsuarios();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Error creando usuario.");
    } finally {
      setGuardando(false);
    }
  };

  const handleToggleActivo = async (u: UsuarioItem) => {
    setError(null);
    try {
      const res = await authFetch(`${apiUrl}/api/auth/usuarios/${u.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ activo: !u.activo }),
      });
      const data = (await res.json().catch(() => ({}))) as { detail?: string };
      if (!res.ok) {
        throw new Error(data.detail || "No se pudo actualizar el usuario.");
      }
      await cargarUsuarios();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Error actualizando usuario.");
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Gestión de usuarios y accesos"
      className="fixed inset-0 z-[1050] flex items-center justify-center bg-slate-950/80 p-3 sm:p-5 backdrop-blur-sm overflow-y-auto"
    >
      <div className="w-full max-w-2xl rounded-2xl border border-slate-700 bg-slate-900 text-slate-100 shadow-2xl overflow-hidden my-auto">
        <div className="flex items-center justify-between border-b border-slate-800 px-5 py-4">
          <div className="flex items-center gap-2.5">
            <ShieldCheck className="h-5 w-5 text-emerald-400" />
            <div>
              <h2 className="text-base font-semibold text-white">
                Usuarios y Accesos Multi-Tenant
              </h2>
              <p className="text-xs text-slate-400">
                Asigna cuentas por establecimiento o para otros asesores
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onCerrar}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white cursor-pointer"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="p-5 space-y-5 max-h-[80vh] overflow-y-auto">
          <form
            onSubmit={handleCrear}
            className="rounded-xl border border-slate-800 bg-slate-950/70 p-4 space-y-3"
          >
            <div className="flex items-center gap-2 text-xs font-semibold text-emerald-300 uppercase tracking-wider">
              <UserPlus className="h-3.5 w-3.5" />
              Nuevo usuario
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <input
                type="text"
                value={nombre}
                onChange={(e) => setNombre(e.target.value)}
                placeholder="Nombre completo"
                className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-100 focus:border-emerald-500 focus:outline-none"
              />
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="email@establecimiento.com"
                className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-100 focus:border-emerald-500 focus:outline-none"
              />
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Contraseña (mín. 12 caracteres)"
                className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-100 focus:border-emerald-500 focus:outline-none"
              />
              <select
                value={rol}
                onChange={(e) => setRol(e.target.value as RolUsuario)}
                className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-100 focus:border-emerald-500 focus:outline-none"
              >
                <option value="CLIENTE">Cliente (solo su establecimiento)</option>
                <option value="ASESOR">Asesor (toda la cartera)</option>
              </select>
            </div>

            {rol === "CLIENTE" && (
              <div>
                <select
                  value={clienteId}
                  onChange={(e) => setClienteId(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-100 focus:border-emerald-500 focus:outline-none"
                >
                  <option value="">Seleccionar establecimiento...</option>
                  {clientes.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.nombre_razon_social}
                    </option>
                  ))}
                </select>
              </div>
            )}

            <div className="flex justify-end">
              <button
                type="submit"
                disabled={guardando}
                className="rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-60 px-4 py-2 text-xs font-semibold text-white cursor-pointer flex items-center gap-1.5"
              >
                {guardando && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                Crear usuario
              </button>
            </div>
          </form>

          {error && (
            <div className="flex items-start gap-2 rounded-lg border border-rose-500/40 bg-rose-950/40 px-3 py-2 text-xs text-rose-200">
              <AlertCircle className="h-4 w-4 text-rose-400 shrink-0 mt-0.5" />
              <span>{error}</span>
            </div>
          )}

          <div className="space-y-2">
            <h3 className="text-xs font-semibold text-slate-400 uppercase tracking-wider">
              Usuarios registrados
            </h3>
            {cargando ? (
              <div className="py-6 text-center text-xs text-slate-400">
                Cargando usuarios...
              </div>
            ) : (
              <div className="divide-y divide-slate-800 rounded-xl border border-slate-800 bg-slate-950/40">
                {usuarios.map((u) => (
                  <div
                    key={u.id}
                    className="flex items-center justify-between gap-3 px-3.5 py-2.5 text-xs"
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="font-medium text-slate-100 truncate">
                          {u.nombre}
                        </span>
                        <span
                          className={`px-1.5 py-0.5 rounded text-[10px] font-semibold ${
                            u.rol === "ASESOR"
                              ? "bg-emerald-500/15 text-emerald-300 border border-emerald-500/30"
                              : "bg-sky-500/15 text-sky-300 border border-sky-500/30"
                          }`}
                        >
                          {u.rol}
                        </span>
                        {!u.activo && (
                          <span className="px-1.5 py-0.5 rounded text-[10px] bg-slate-800 text-slate-400">
                            Inactivo
                          </span>
                        )}
                      </div>
                      <p className="text-[11px] text-slate-400 truncate">
                        {u.email}
                        {u.cliente_nombre ? ` · ${u.cliente_nombre}` : ""}
                      </p>
                    </div>
                    {u.id !== usuarioActualId && (
                      <button
                        type="button"
                        onClick={() => handleToggleActivo(u)}
                        className={`shrink-0 rounded-lg border px-2.5 py-1 text-[11px] font-medium cursor-pointer ${
                          u.activo
                            ? "border-slate-700 text-slate-300 hover:bg-slate-800"
                            : "border-emerald-500/40 text-emerald-300 hover:bg-emerald-500/10"
                        }`}
                      >
                        {u.activo ? "Desactivar" : "Reactivar"}
                      </button>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
