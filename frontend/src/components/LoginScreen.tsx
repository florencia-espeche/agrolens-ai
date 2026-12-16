"use client";

import { useState } from "react";
import { Lock, Mail, Sprout, Loader2, AlertCircle } from "lucide-react";
import { guardarSesion, type SesionGuardada } from "@/lib/auth";

interface LoginScreenProps {
  apiUrl: string;
  onLoginSuccess: (sesion: SesionGuardada) => void;
}

export default function LoginScreen({ apiUrl, onLoginSuccess }: LoginScreenProps) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [cargando, setCargando] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!email.trim() || !password) {
      setError("Ingresa tu email y contraseña.");
      return;
    }

    setCargando(true);
    setError(null);
    try {
      const res = await fetch(`${apiUrl}/api/auth/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          email: email.trim().toLowerCase(),
          password,
        }),
      });
      const data = (await res.json().catch(() => ({}))) as {
        access_token?: string;
        user?: SesionGuardada["user"];
        detail?: string;
      };
      if (!res.ok || !data.access_token || !data.user) {
        throw new Error(data.detail || "No se pudo iniciar sesión.");
      }

      const sesion: SesionGuardada = {
        token: data.access_token,
        user: data.user,
      };
      guardarSesion(sesion);
      onLoginSuccess(sesion);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Error conectando con el servidor de autenticación."
      );
    } finally {
      setCargando(false);
    }
  };

  return (
    <div className="min-h-screen w-full bg-slate-950 text-slate-100 flex items-center justify-center p-4">
      <div className="w-full max-w-md rounded-2xl border border-slate-800 bg-slate-900/90 shadow-2xl p-6 sm:p-8 space-y-6">
        <div className="flex items-center gap-3">
          <div className="h-11 w-11 rounded-xl bg-emerald-500/15 border border-emerald-500/30 flex items-center justify-center text-emerald-400">
            <Sprout className="h-6 w-6" />
          </div>
          <div>
            <h1 className="text-xl font-bold tracking-tight text-white">
              AgroLens <span className="text-emerald-400">AI</span>
            </h1>
            <p className="text-xs text-slate-400">
              Acceso seguro por establecimiento y rol
            </p>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="space-y-1.5">
            <label className="block text-xs font-medium text-slate-300">
              Email
            </label>
            <div className="relative">
              <Mail className="h-4 w-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="email"
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="nombre@establecimiento.com"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 pl-9 pr-3 py-2.5 text-sm text-slate-100 placeholder:text-slate-600 focus:border-emerald-500 focus:outline-none"
              />
            </div>
          </div>

          <div className="space-y-1.5">
            <label className="block text-xs font-medium text-slate-300">
              Contraseña
            </label>
            <div className="relative">
              <Lock className="h-4 w-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 pl-9 pr-3 py-2.5 text-sm text-slate-100 placeholder:text-slate-600 focus:border-emerald-500 focus:outline-none"
              />
            </div>
          </div>

          {error && (
            <div className="flex items-start gap-2 rounded-lg border border-rose-500/40 bg-rose-950/40 px-3 py-2 text-xs text-rose-200">
              <AlertCircle className="h-4 w-4 text-rose-400 shrink-0 mt-0.5" />
              <span>{error}</span>
            </div>
          )}

          <button
            type="submit"
            disabled={cargando}
            className="w-full rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-60 text-white font-semibold py-2.5 text-sm transition flex items-center justify-center gap-2 cursor-pointer"
          >
            {cargando ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                Ingresando...
              </>
            ) : (
              "Ingresar a la cartera"
            )}
          </button>
        </form>

        <p className="text-[11px] text-slate-500 leading-relaxed border-t border-slate-800 pt-4">
          Los productores visualizan únicamente los lotes, alertas y costos de su
          establecimiento. El perfil Asesor accede a la cartera completa y
          gestión de usuarios.
        </p>
      </div>
    </div>
  );
}
