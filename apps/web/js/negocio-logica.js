// Lógica pura de negocios (sin DOM): carta en archivo, calificación con estrellas y cobro con el link de Izipay.
// Se prueba con Jest; los componentes que la usan viven en negocio-extra.js y pagoui.js.

export const CARTA_MAX_BYTES = 8 * 1024 * 1024;
export const TIPOS_CARTA = ['application/pdf', 'image/jpeg', 'image/png', 'image/webp'];
export const EXTENSIONES_CARTA = /\.(pdf|jpe?g|png|webp)$/i;

// null si el archivo sirve; si no, 'vacio' | 'tipo' | 'grande'. El servidor vuelve a mirar el contenido: esto solo evita subidas inútiles.
export function problemaArchivoCarta(archivo) {
  if (!archivo || !archivo.size) return 'vacio';
  const tipoOk = TIPOS_CARTA.includes(String(archivo.type || '').toLowerCase()) || (!archivo.type && EXTENSIONES_CARTA.test(String(archivo.name || '')));
  if (!tipoOk) return 'tipo';
  return archivo.size > CARTA_MAX_BYTES ? 'grande' : null;
}

export const esImagenCarta = tipo => /^image\/(jpeg|png|webp)$/.test(String(tipo || ''));

export function tamanoLegible(bytes, idioma = 'es') {
  const n = Number(bytes) || 0;
  const coma = ['es', 'pt', 'qu'].includes(idioma);
  const num = x => (coma ? x.toFixed(1).replace('.', ',') : x.toFixed(1)).replace(/[.,]0$/, '');
  return n >= 1024 * 1024 ? `${num(n / 1024 / 1024)} MB` : n >= 1024 ? `${Math.round(n / 1024)} KB` : `${n} B`;
}

// «4,6» en español, portugués y quechua; «4.6» en inglés y chino.
export function promedioTexto(promedio, idioma = 'es') {
  if (promedio === null || promedio === undefined || Number.isNaN(Number(promedio))) return '';
  const s = Number(promedio).toFixed(1);
  return ['es', 'pt', 'qu'].includes(idioma) ? s.replace('.', ',') : s;
}

// «★ 4,6 (12)»; null si todavía no hay calificaciones.
export function lecturaCalificacion(cal, idioma = 'es') {
  if (!cal || !cal.total || cal.promedio === null || cal.promedio === undefined) return null;
  return `★ ${promedioTexto(cal.promedio, idioma)} (${cal.total})`;
}

// Número de operación de Izipay: 4 a 30 letras o números, sin espacios.
export const operacionValida = valor => /^[A-Za-z0-9]{4,30}$/.test(String(valor || '').trim());

// Link de Link de Pago de Izipay: solo checkout.izipay.pe/link/<código>. Vacío = sin link.
export const linkIzipayValido = valor => valor === '' || /^https:\/\/checkout\.izipay\.pe\/link\/[A-Za-z0-9]{1,40}$/.test(String(valor || ''));

// Código que el dueño pega en el link de Izipay: «LY-» y 6 caracteres sin 0, 1, I, L ni O.
export const codigoSolicitudValido = valor => /^LY-[2-9A-HJKMNP-Z]{6}$/.test(String(valor || ''));
