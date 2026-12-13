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

// El plan Básico no tiene fecha límite: su duración es 0 (o no viene). Los planes de pago duran de 1 a 365 días.
export const sinFechaLimite = plan => !!plan && (plan.nivel === 'basico' || !plan.duracion_dias);

// Guía de turismo acreditado: solo propone lugares de estos dos tipos (los demás los gestionan los prestadores con sus planes).
export const TIPOS_PROPUESTA = ['arqueologico', 'natural'];

// Revisa lo que escribió el guía antes de enviarlo. null si está completo; si no, la clave del primer problema:
// 'nombre' | 'tipo' | 'destino' | 'descripcion' | 'ubicacion' | 'foto' | 'fuente'. El servidor vuelve a validar todo.
export function problemaPropuesta(d) {
  const texto = x => String((d && d[x]) || '').trim();
  if (texto('nombre').length < 3) return 'nombre';
  if (!TIPOS_PROPUESTA.includes(texto('tipo'))) return 'tipo';
  if (texto('destino').length < 2) return 'destino';
  if (texto('descripcion').length < 20) return 'descripcion';
  if (!Number.isFinite(d.lat) || !Number.isFinite(d.lon)) return 'ubicacion';
  if (!Array.isArray(d.fotos) || !d.fotos.length) return 'foto';
  if (texto('fuente_url') && !/^https:\/\/[^\s]+$/.test(texto('fuente_url'))) return 'fuente';
  return null;
}

// ---------------------------------------------------------------- Ficha del guía de turismo
// Tipos de servicio (lista corta, en el mismo orden que el servidor). Cada uno se traduce con la clave `guia.srv.<id>`.
export const SERVICIOS_GUIA = ['caminatas', 'arqueologia', 'naturaleza_aves', 'ciudad_historia', 'fiestas', 'aventura', 'vivencial', 'otro'];
export const LIMITES_FICHA = { apodo: 40, servicios: 6, experiencia: 400, plus: 200, libro: 120, lugares: 10, fotos: 6, local: 80, comentario: 200 };
export const NIVELES_GUIA = ['guia_prueba', 'guia'];
export const esNivelGuia = id => NIVELES_GUIA.includes(id);

// Celular peruano: 9 dígitos que empiezan con 9 (con o sin +51/51). Devuelve '+519XXXXXXXX' o null.
export function normalizarNumero(texto) {
  const d = String(texto || '').replace(/[\s\-()+.]/g, '');
  const base = /^51\d{9}$/.test(d) ? d.slice(2) : d;
  return /^9\d{8}$/.test(base) ? `+51${base}` : null;
}

// Un solo número sirve para WhatsApp y para llamar. null si no es válido.
export function enlacesNumero(numero) {
  const n = normalizarNumero(numero);
  return n ? { whatsapp: `https://wa.me/${n.slice(1)}`, llamar: `tel:${n}` } : null;
}

// Revisa la ficha antes de enviarla. null si está bien; si no, la clave del primer problema: 'apodo' | 'servicios' | 'anios' | 'experiencia'
// | 'plus' | 'lugares' | 'numero' | 'libro' | 'local' | 'enlace'. TODO lo básico es obligatorio, en la Prueba Guía y en el Plan Guía; `prueba` solo bloquea libro y local.
// El servidor vuelve a validar todo.
export function problemaFicha(f, prueba = false) {
  const texto = x => String((f && f[x]) || '').trim();
  const L = LIMITES_FICHA;
  if (!texto('apodo') || texto('apodo').length > L.apodo) return 'apodo';
  const s = (f && f.servicios) || [];
  if (!Array.isArray(s) || !s.length || s.length > L.servicios || s.some(x => !SERVICIOS_GUIA.includes(x)) || new Set(s).size !== s.length) return 'servicios';
  const anios = f && f.anios;
  if (!(Number.isInteger(Number(anios)) && Number(anios) >= 0 && Number(anios) <= 70 && String(anios) !== '')) return 'anios';
  if (texto('experiencia').length > L.experiencia || !texto('experiencia')) return 'experiencia';
  if (texto('plus').length > L.plus || !texto('plus')) return 'plus';
  const lugares = (f && f.lugares) || [];
  if (lugares.length > L.lugares || !lugares.length) return 'lugares';
  if (!normalizarNumero(f && f.numero)) return 'numero';
  if (prueba) {
    if (f.libro && (f.libro.titulo || f.libro.url)) return 'libro';
    if (f.local) return 'local';
  } else {
    if (f.libro && f.libro.titulo && f.libro.titulo.length > L.libro) return 'libro';
    if (f.libro && f.libro.url && !/^https:\/\/[^\s<>"]+$/.test(f.libro.url)) return 'libro';
    if (f.local && (!Number.isFinite(f.local.lat) || !Number.isFinite(f.local.lon) || String(f.local.direccion || '').trim().length < 3 || f.local.direccion.length > L.local)) return 'local';
  }
  return null;
}

// Días que le quedan a la Prueba Guía (null si no está en prueba o no vence).
export function diasDePrueba(s, ahora = new Date()) {
  if (!s || !s.en_prueba || !s.suscripcion || !s.suscripcion.fin) return null;
  return Math.max(0, Math.ceil((new Date(s.suscripcion.fin) - ahora) / 86400000));
}

// Comentario de una reseña: hasta 200 caracteres y sin enlaces (el servidor también lo comprueba).
export const comentarioConEnlace = c => /(https?:|www\.|\b[\w-]+\.(com|pe|net|org|lat|io|me|info|co|ly)\b|@[\w.-]+\.\w+)/i.test(String(c || ''));

// RUC de un guía: 11 dígitos, empieza con 10 (persona natural) o 20 (empresa) y con el dígito verificador de SUNAT (módulo 11).
export function rucGuiaValido(ruc) {
  const r = String(ruc ?? '');
  if (!/^\d{11}$/.test(r) || !['10', '20'].includes(r.slice(0, 2))) return false;
  const suma = [5, 4, 3, 2, 7, 6, 5, 4, 3, 2].reduce((a, p, i) => a + p * Number(r[i]), 0);
  return Number(r[10]) === (11 - (suma % 11)) % 10;
}

// Carné de guía de turismo: 4 a 20 caracteres (mayúsculas, dígitos y guion). Devuelve el valor normalizado o null.
export function carneGuia(valor) {
  const v = String(valor ?? '').replace(/\s+/g, '').toUpperCase();
  return /^[A-Z0-9-]{4,20}$/.test(v) ? v : null;
}
