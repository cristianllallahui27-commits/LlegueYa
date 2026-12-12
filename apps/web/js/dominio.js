// Dirección oficial de la web. Es el ÚNICO lugar del JS donde vive el dominio (el Worker lo toma de la var
// DOMINIO_OFICIAL de wrangler.jsonc y el backend de APP_ORIGIN). Para pasar al dominio definitivo (.com), cambia solo esta constante.
// Lo importan js/oficial.js (redirección en el navegador) y el Worker de borde (redirección 301).
export const DOMINIO_OFICIAL = 'llegueya.lat';
// Dominios que ya no son oficiales pero siguen apuntando al sitio (p. ej. 'llegueya.lat' cuando se pase al .com): redirigen al oficial.
// Hoy vacía. Tampoco olvides mantener sus custom domains en wrangler.jsonc mientras quieras que redirijan.
export const DOMINIOS_ANTERIORES = [];

const LOCALES = new Set(['localhost', '127.0.0.1', '[::1]', '::1']);

/** ¿Es un host de desarrollo local? Nunca se redirige. */
export const esHostLocal = host => LOCALES.has(host) || host.endsWith('.localhost');

/** Quita el esquema y la barra final; devuelve '' si queda ruta, puerto o espacios. */
export function normalizarDominio(valor) {
  const d = String(valor || '').trim().toLowerCase().replace(/^https?:\/\//, '').replace(/\/+$/, '');
  return /[\/:\s]/.test(d) ? '' : d;   // con ruta, puerto o espacios se ignora: mejor no redirigir que redirigir mal
}

/**
 * Función pura: devuelve la URL oficial a la que hay que ir, o null si no hay que redirigir.
 * Redirige solo desde *.workers.dev, www.<oficial> y los DOMINIOS_ANTERIORES (con su www); conserva ruta, query y hash.
 */
export function destinoOficial(url, oficial = DOMINIO_OFICIAL, anteriores = DOMINIOS_ANTERIORES) {
  let u;
  try { u = url instanceof URL ? url : new URL(String(url)); } catch { return null; }
  const host = u.hostname.toLowerCase();
  const dominio = normalizarDominio(oficial);
  if (!dominio || esHostLocal(host) || host === dominio) return null;
  const viejos = (anteriores || []).map(normalizarDominio).filter(Boolean);
  if (host.endsWith('.workers.dev') || host === `www.${dominio}` || viejos.some(v => host === v || host === `www.${v}`)) return `https://${dominio}${u.pathname}${u.search}${u.hash}`;
  return null;
}
