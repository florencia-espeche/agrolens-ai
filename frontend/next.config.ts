import type { NextConfig } from "next";

// La web solo puede conectarse con su propia API. Si un script malicioso lograra correr,
// no podría enviar la sesión a otro servidor.
const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";
const ORIGEN_API = new URL(API_URL).origin;
const esDesarrollo = process.env.NODE_ENV !== "production";

const politicaContenido = [
  "default-src 'self'",
  // Next.js inserta scripts propios en la página; en desarrollo además necesita eval.
  `script-src 'self' 'unsafe-inline'${esDesarrollo ? " 'unsafe-eval'" : ""}`,
  // Leaflet y los gráficos aplican estilos en línea.
  "style-src 'self' 'unsafe-inline'",
  // Mosaicos del mapa: OpenStreetMap y la imagen satelital de Esri.
  "img-src 'self' data: blob: https://*.tile.openstreetmap.org https://server.arcgisonline.com",
  "font-src 'self' data:",
  `connect-src 'self' ${ORIGEN_API}${esDesarrollo ? " ws:" : ""}`,
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");

// Cabeceras de endurecimiento para todas las páginas de la web.
const cabecerasSeguridad = [
  { key: "Content-Security-Policy", value: politicaContenido },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
];

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  poweredByHeader: false,
  async headers() {
    return [{ source: "/:path*", headers: cabecerasSeguridad }];
  },
};

export default nextConfig;
