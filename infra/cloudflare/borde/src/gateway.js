// Piezas puras del API Gateway de LlegueYa (probadas en tests/jest/unidad/borde-gateway.test.mjs).
// logica.js las une en el Worker. Todo lo de aquí se puede cambiar sin tocar el reenvío ni el failover.

// ---------- 1. Tabla de rutas: /api/v1/<servicio>/... → servicio del backend ----------
const TODOS = ['GET', 'HEAD', 'POST', 'PUT', 'DELETE'];
const LECTURA = ['GET', 'HEAD'];
export const SERVICIOS = [
  { id: 'identidad',       prefijos: ['/api/v1/auth', '/api/v1/perfil'], metodos: TODOS },
  { id: 'catalogo',        prefijos: ['/api/v1/catalogo'],               metodos: TODOS },
  { id: 'comunidad',       prefijos: ['/api/v1/comunidad'],              metodos: TODOS },
  { id: 'eventos',         prefijos: ['/api/v1/eventos'],                metodos: TODOS },
  { id: 'publicidad',      prefijos: ['/api/v1/publicidad'],             metodos: TODOS },
  { id: 'recomendaciones', prefijos: ['/api/v1/recomendaciones'],        metodos: TODOS },
  { id: 'asistente',       prefijos: ['/api/v1/asistente'],              metodos: TODOS },
  { id: 'pagos',           prefijos: ['/api/v1/pagos'],                  metodos: ['GET', 'HEAD', 'POST'] },   // IPN de Izipay, retorno y simulador
  { id: 'notificaciones',  prefijos: ['/api/v1/notificaciones'],         metodos: TODOS },
  { id: 'administracion',  prefijos: ['/api/v1/admin'],                  metodos: TODOS },
  { id: 'tareas',          prefijos: ['/api/v1/tareas'],                 metodos: ['POST'] },
  { id: 'sistema',         prefijos: ['/api/v1/health', '/api/docs', '/api/openapi.json'], metodos: LECTURA },
];

const coincide = (ruta, prefijo) => ruta === prefijo || ruta.startsWith(prefijo + '/');

/** Devuelve el servicio dueño de la ruta, o null si la ruta /api no existe en la tabla. */
export function resolverServicio(ruta) {
  return SERVICIOS.find(s => s.prefijos.some(p => coincide(ruta, p))) || null;
}

// ---------- 2. Limitación de peticiones por IP en rutas sensibles ----------
// `binding` es el nombre del binding Rate Limiting de wrangler.jsonc; `limite`/`ventanaS` valen para el respaldo en memoria.
export const GRUPOS_LIMITE = {
  acceso:    { binding: 'LIMITE_ACCESO',    limite: 10, ventanaS: 60 },
  asistente: { binding: 'LIMITE_ASISTENTE', limite: 20, ventanaS: 60 },
  subidas:   { binding: 'LIMITE_SUBIDAS',   limite: 10, ventanaS: 60 },
  // Retorno del navegador y simulador. La IPN de Izipay (/api/v1/pagos/izipay/ipn) NO se limita: es servidor a servidor, se reintenta
  // y su firma ya la protege; bloquearla podría dejar un cobro sin aplicar.
  pagos:     { binding: 'LIMITE_PAGOS',     limite: 30, ventanaS: 60 },
};
const RUTAS_ACCESO = new Set(['entrar', 'registro', 'recuperar', 'recuperar/confirmar', 'verificar', 'reenviar', 'google']);

export const RUTAS_SUBIDA = [
  { metodos: ['POST'], ruta: '/api/v1/catalogo/admin/fotos' },
  { metodos: ['POST'], ruta: '/api/v1/publicidad/fotos' },
  { metodos: ['POST'], ruta: '/api/v1/publicidad/cartas', limite: 9 * 1024 * 1024 },   // carta en PDF o imagen: 8 MB + margen del multipart
  { metodos: ['PUT'],  ruta: '/api/v1/perfil/foto' },
  { metodos: ['POST'], ruta: '/api/v1/comunidad/publicaciones' },   // multipart con foto opcional
  { metodos: ['POST'], ruta: '/api/v1/catalogo/admin/musica', limite: 21 * 1024 * 1024 },   // música de bienvenida: audio o video de hasta 20 MB
  { metodos: ['POST'], ruta: '/api/v1/catalogo/admin/sonido-aviso' },   // sonido de notificaciones: hasta 5 MB (cabe en el límite de subida)
];
export const esSubida = (metodo, ruta) => RUTAS_SUBIDA.some(r => r.ruta === ruta && r.metodos.includes(metodo));

/** Nombre del grupo de límite que aplica a la petición, o null si no está limitada. */
export function grupoDeLimite(metodo, ruta) {
  if (metodo === 'POST' && ruta.startsWith('/api/v1/auth/') && RUTAS_ACCESO.has(ruta.slice('/api/v1/auth/'.length))) return 'acceso';
  if (metodo === 'POST' && ruta === '/api/v1/asistente/mensajes') return 'asistente';
  if (esSubida(metodo, ruta)) return 'subidas';
  if (ruta === '/api/v1/pagos/retorno' || ruta === '/api/v1/pagos/simulador' || ruta.startsWith('/api/v1/pagos/simulador/')) return 'pagos';
  return null;
}

/** Respaldo cuando el binding no existe (local, pruebas, plan sin Rate Limiting): ventana fija en memoria del aislamiento. */
export function crearLimitadorMemoria(ahora) {
  const ventanas = new Map();
  return {
    // Devuelve { ok, esperaS }.
    revisar(clave, limite, ventanaS) {
      const t = ahora();
      if (ventanas.size > 5000) for (const [k, v] of ventanas) if (v.fin <= t) ventanas.delete(k);
      let v = ventanas.get(clave);
      if (!v || v.fin <= t) { v = { n: 0, fin: t + ventanaS * 1000 }; ventanas.set(clave, v); }
      v.n += 1;
      return v.n > limite ? { ok: false, esperaS: Math.max(1, Math.ceil((v.fin - t) / 1000)) } : { ok: true, esperaS: 0 };
    },
  };
}

// ---------- 0. Ruta normalizada para decidir (el reenvío usa la ruta original) ----------
// Uvicorn decodifica %-códigos antes de enrutar: sin esto «/auth/%65ntrar» esquivaría los límites. null = mal codificada.
export function rutaParaDecidir(pathname) {
  try { return decodeURIComponent(pathname).replace(/\/{2,}/g, '/').replace(/(.)\/+$/, '$1'); } catch { return null; }
}

// ---------- 3. Tamaño máximo del cuerpo ----------
// Cuenta los bytes de un cuerpo sin Content-Length (chunked) y corta con error al pasar el tope; marca medidas.excedido.
export function limitarCuerpo(cuerpo, tope, medidas) {
  let total = 0;
  return cuerpo.pipeThrough(new TransformStream({
    transform(trozo, control) {
      total += trozo.byteLength;
      if (total > tope) { medidas.excedido = true; control.error(new Error('cuerpo demasiado grande')); return; }
      control.enqueue(trozo);
    },
  }));
}
export const LIMITE_JSON_BYTES = 64 * 1024;
export const LIMITE_SUBIDA_BYTES = 6 * 1024 * 1024;   // el backend acepta 5 MB de foto; el resto es margen del multipart
export function limiteDeCuerpo(metodo, ruta) {
  const r = RUTAS_SUBIDA.find(x => x.ruta === ruta && x.metodos.includes(metodo));
  return r ? (r.limite || LIMITE_SUBIDA_BYTES) : LIMITE_JSON_BYTES;
}

// ---------- 4. Identificador de petición ----------
const ID_VALIDO = /^[A-Za-z0-9._-]{8,64}$/;
export function idDePeticion(cabecera, generar = () => crypto.randomUUID()) {
  return cabecera && ID_VALIDO.test(cabecera) ? cabecera : generar();
}

// ---------- 5. Caché de fotos públicas del catálogo ----------
export const PREFIJO_FOTOS_CATALOGO = '/api/v1/catalogo/fotos/';
export const PREFIJO_MUSICA_CATALOGO = '/api/v1/catalogo/musica/';   // archivo único (uuid): inmutable, se guarda entero y el borde responde los Range
export const esMusicaCatalogo = (metodo, ruta) => metodo === 'GET' && ruta.startsWith(PREFIJO_MUSICA_CATALOGO) && ruta.length > PREFIJO_MUSICA_CATALOGO.length;
export const esFotoCatalogo = (metodo, ruta) => metodo === 'GET' && ruta.startsWith(PREFIJO_FOTOS_CATALOGO) && ruta.length > PREFIJO_FOTOS_CATALOGO.length;

// ---------- 6. Cabeceras de seguridad uniformes ----------
// Se añaden solo si faltan: se respetan las del backend (más estrictas) y nunca salen duplicadas.
export const CABECERAS_SEGURIDAD = {
  'X-Content-Type-Options': 'nosniff',
  'Referrer-Policy': 'strict-origin-when-cross-origin',
  'Strict-Transport-Security': 'max-age=31536000',
  'Permissions-Policy': 'geolocation=(self)',
  'X-Frame-Options': 'DENY',
  'Cross-Origin-Opener-Policy': 'same-origin',
};
// La CSP de la web vive en apps/web/_headers y la del backend en services/compartido/seguridad.py: aquí solo se
// añade una CSP mínima a respuestas del propio borde (404, 429, 503...) que no traen ninguna.
export const CSP_RESPUESTAS_BORDE = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'";
// Solo se rellena lo que falta: si el backend ya trae un valor (p. ej. Referrer-Policy: no-referrer en el callback
// OAuth o HSTS con includeSubDomains) se conserva, porque es igual o más estricto y así nunca se duplica.
export function aplicarSeguridad(headers, { csp = false } = {}) {
  for (const [k, v] of Object.entries(CABECERAS_SEGURIDAD)) if (!headers.has(k)) headers.set(k, v);
  if (csp && !headers.has('Content-Security-Policy')) headers.set('Content-Security-Policy', CSP_RESPUESTAS_BORDE);
}
