// Idiomas de la interfaz: español (por defecto), inglés, chino simplificado, portugués y quechua ayacuchano (Chanka).
// t(clave, variables) busca la clave en el idioma elegido y, si falta, cae a español. Sin DOM obligatorio: se prueba con Jest.
import es from './i18n/es.js';
import en from './i18n/en.js';
import zh from './i18n/zh.js';
import pt from './i18n/pt.js';
import qu from './i18n/qu.js';

// Cada idioma lleva su nombre en su propia lengua, la etiqueta de <html lang> y la configuración regional de Intl.
export const IDIOMAS = [
  { codigo: 'es', nombre: 'Español', html: 'es-PE', locale: 'es-PE' },
  { codigo: 'en', nombre: 'English', html: 'en', locale: 'en-US' },
  { codigo: 'zh', nombre: '中文', html: 'zh-Hans', locale: 'zh-CN' },
  { codigo: 'pt', nombre: 'Português', html: 'pt', locale: 'pt-BR' },
  { codigo: 'qu', nombre: 'Runasimi', html: 'qu', locale: 'es-PE' },   // Intl no trae quechua: números y zona en formato peruano
];
export const DICCIONARIOS = { es, en, zh, pt, qu };
export const CLAVE_IDIOMA = 'ly:idioma';
export const ZONA = 'America/Lima';

let actual = 'es';
export const idioma = () => actual;
export const infoIdioma = () => IDIOMAS.find(i => i.codigo === actual) || IDIOMAS[0];
export const locale = () => infoIdioma().locale;
const valido = c => IDIOMAS.some(i => i.codigo === c);

// «es-PE», «zh-CN», «quz-PE»… → código de la app. Recorre la lista en orden de preferencia; sin coincidencia, español.
export function detectarIdioma(lista) {
  const preferidos = (Array.isArray(lista) ? lista : [lista]).filter(Boolean);
  for (const bruto of preferidos) {
    const base = String(bruto).toLowerCase().split(/[-_]/)[0];
    if (base === 'qu' || base === 'quz' || base === 'qug' || base === 'qvc') return 'qu';   // quechua (Ayacucho: quz)
    if (valido(base)) return base;
  }
  return 'es';
}

export function idiomaGuardado() {
  try {
    const c = localStorage.getItem(CLAVE_IDIOMA);
    return valido(c) ? c : null;
  } catch { return null; }
}
export const hayIdiomaGuardado = () => idiomaGuardado() !== null;

export function idiomaDelNavegador() {
  if (typeof navigator === 'undefined') return 'es';
  return detectarIdioma(navigator.languages && navigator.languages.length ? [...navigator.languages] : [navigator.language]);
}

// Texto traducido con {variables}. Cae a español y, si tampoco existe, devuelve la clave.
export function t(clave, variables) {
  let texto = DICCIONARIOS[actual][clave];
  if (texto === undefined) texto = es[clave];
  if (texto === undefined) return clave;
  if (!variables) return texto;
  return texto.replace(/\{(\w+)\}/g, (m, k) => (variables[k] === undefined || variables[k] === null ? m : String(variables[k])));
}

// Plurales: busca «base.uno» u «base.otro» según las reglas del idioma (chino y quechua no distinguen plural: siempre «otro»).
export function tp(base, n, variables = {}) {
  let categoria = 'other';
  try { categoria = new Intl.PluralRules(locale()).select(n); } catch { /* sin Intl: otro */ }
  const sufijo = categoria === 'one' ? 'uno' : 'otro';
  const clave = DICCIONARIOS[actual][`${base}.${sufijo}`] !== undefined || es[`${base}.${sufijo}`] !== undefined ? `${base}.${sufijo}` : `${base}.otro`;
  return t(clave, { n: formatoNumero(n), ...variables });
}

export function formatoNumero(n, opciones) {
  try { return new Intl.NumberFormat(locale(), opciones).format(n); } catch { return String(n); }
}

// ---------------------------------------------------------------- Fechas (siempre sin zona para AAAA-MM-DD; con hora de Lima para instantes)
const MESES_ES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'];
const MESES_ES_CORTOS = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'];
const DIAS_ES = ['dom', 'lun', 'mar', 'mié', 'jue', 'vie', 'sáb'];
// Quechua: nombres de los meses y días que se usan hoy (préstamos adaptados del español y días con «-chaw»).
const MESES_QU = ['Hiniru', 'Piwriru', 'Marsu', 'Awril', 'Mayu', 'Huniyu', 'Huliyu', 'Awustu', 'Sitimri', 'Uktuwri', 'Nuwimri', 'Tisimri'];
const MESES_QU_CORTOS = ['Hin', 'Pi', 'Mar', 'Awr', 'May', 'Hun', 'Hul', 'Awu', 'Sit', 'Ukt', 'Nuw', 'Tis'];
const DIAS_QU = ['Intichaw', 'Killachaw', 'Atipachaw', 'Quyllurchaw', 'Chaskachaw', 'Illapachaw', 'Kuychichaw'];

const utc = (a, m, d) => new Date(Date.UTC(a, m, d));
function intl(opciones, fecha) {
  return new Intl.DateTimeFormat(locale(), { timeZone: 'UTC', ...opciones }).format(fecha);
}
const propio = () => actual === 'es' || actual === 'qu';

// i: 0 a 11
export function nombreMes(i, largo = true) {
  if (actual === 'es') return (largo ? MESES_ES : MESES_ES_CORTOS)[i];
  if (actual === 'qu') return (largo ? MESES_QU : MESES_QU_CORTOS)[i];
  return intl({ month: largo ? 'long' : 'short' }, utc(2024, i, 15));
}

// «sáb» / «Sat» / «周六»; d: 0 (domingo) a 6
export function nombreDiaSemana(d) {
  if (actual === 'es') return DIAS_ES[d];
  if (actual === 'qu') return DIAS_QU[d].replace(/chaw$/, '');
  return intl({ weekday: 'short' }, utc(2024, 0, 7 + d));   // 7 de enero de 2024 fue domingo
}

// «15 de abril de 2026» según el idioma; mes: 0 a 11.
export function fechaLarga(anio, mes, dia) {
  if (actual === 'es') return `${dia} de ${MESES_ES[mes]} de ${anio}`;
  if (actual === 'qu') return `${dia} ${MESES_QU[mes]} ${anio}`;
  return intl({ day: 'numeric', month: 'long', year: 'numeric' }, utc(anio, mes, dia));
}

// Rango de fechas largo: «12 al 15 de abril de 2026».
export function rangoLargo(a, b) {
  if (a.anio === b.anio && a.mes === b.mes && a.dia === b.dia) return fechaLarga(a.anio, a.mes, a.dia);
  if (actual === 'es') {
    if (a.mes === b.mes && a.anio === b.anio) return `${a.dia} al ${b.dia} de ${MESES_ES[a.mes]} de ${a.anio}`;
    return `${a.dia} de ${MESES_ES[a.mes]} al ${b.dia} de ${MESES_ES[b.mes]} de ${b.anio}`;
  }
  if (actual === 'qu') {
    if (a.mes === b.mes && a.anio === b.anio) return `${a.dia}–${b.dia} ${MESES_QU[a.mes]} ${a.anio}`;
    return `${a.dia} ${MESES_QU[a.mes]} – ${b.dia} ${MESES_QU[b.mes]} ${b.anio}`;
  }
  try {
    return new Intl.DateTimeFormat(locale(), { timeZone: 'UTC', day: 'numeric', month: 'long', year: 'numeric' })
      .formatRange(utc(a.anio, a.mes, a.dia), utc(b.anio, b.mes, b.dia));
  } catch { return `${fechaLarga(a.anio, a.mes, a.dia)} – ${fechaLarga(b.anio, b.mes, b.dia)}`; }
}

// Rango corto: «12–15 abr» / «Apr 12–15» / «28 abr–5 may».
export function rangoCorto(a, b) {
  if (propio()) {
    const mc = i => nombreMes(i, false);
    return a.mes === b.mes && a.anio === b.anio ? `${a.dia}–${b.dia} ${mc(a.mes)}` : `${a.dia} ${mc(a.mes)}–${b.dia} ${mc(b.mes)}`;
  }
  try {
    return new Intl.DateTimeFormat(locale(), { timeZone: 'UTC', day: 'numeric', month: 'short' })
      .formatRange(utc(a.anio, a.mes, a.dia), utc(b.anio, b.mes, b.dia));
  } catch { return `${a.dia}/${a.mes + 1}–${b.dia}/${b.mes + 1}`; }
}

// «14 mar» / «Mar 14» / «3月14日»
export function diaMesCorto(mes, dia) {
  if (propio()) return `${dia} ${nombreMes(mes, false)}`;
  return intl({ day: 'numeric', month: 'short' }, utc(2024, mes, dia));
}

// «sáb 14 mar» / «Sat, Mar 14»
export function etiquetaDiaSemana(anio, mes, dia) {
  if (propio()) return `${nombreDiaSemana(utc(anio, mes, dia).getUTCDay())} ${dia} ${nombreMes(mes, false)}`;
  return intl({ weekday: 'short', day: 'numeric', month: 'short' }, utc(anio, mes, dia));
}

// Instante (ISO con hora) en hora de Lima: «3 de diciembre de 2027».
export function fechaLimaLarga(iso) {
  const f = new Date(iso);
  if (actual === 'qu') {
    const p = Object.fromEntries(new Intl.DateTimeFormat('en-US', { timeZone: ZONA, day: 'numeric', month: 'numeric', year: 'numeric' })
      .formatToParts(f).map(x => [x.type, x.value]));
    return fechaLarga(Number(p.year), Number(p.month) - 1, Number(p.day));
  }
  return f.toLocaleDateString(locale(), { timeZone: ZONA, day: 'numeric', month: 'long', year: 'numeric' });
}

// Fecha y hora cortas en hora de Lima (avisos, solicitudes).
export function fechaHoraLima(iso) {
  const f = new Date(iso);
  try { return f.toLocaleString(locale(), { timeZone: ZONA, dateStyle: 'medium', timeStyle: 'short' }); } catch { return String(iso); }
}

// ---------------------------------------------------------------- Documento
// Textos fijos del HTML: data-i18n (contenido) y data-i18n-{atributo} (aria-label, placeholder, title, alt).
const ATRIBUTOS = ['aria-label', 'placeholder', 'title', 'alt', 'content'];
export function aplicarDocumento(raiz) {
  if (typeof document === 'undefined') return;
  const base = raiz || document;
  base.querySelectorAll('[data-i18n]').forEach(n => { n.textContent = t(n.dataset.i18n); });
  ATRIBUTOS.forEach(a => {
    base.querySelectorAll(`[data-i18n-${a}]`).forEach(n => n.setAttribute(a, t(n.getAttribute(`data-i18n-${a}`))));
  });
}

function fijarDocumento() {
  if (typeof document === 'undefined') return;
  document.documentElement.lang = infoIdioma().html;
  document.title = t('meta.titulo');
  const desc = document.querySelector('meta[name="description"]');
  if (desc) desc.setAttribute('content', t('meta.descripcion'));
}

// Arranque: usa el idioma guardado o el del navegador (sin guardarlo todavía) y lo pone en <html lang>.
export function iniciarIdioma() {
  const guardado = idiomaGuardado();
  actual = guardado || idiomaDelNavegador();
  fijarDocumento();
  aplicarDocumento();
  return { codigo: actual, guardado: guardado !== null };
}

// Cambia el idioma, lo recuerda en este navegador y avisa a la app para que vuelva a pintar la vista actual.
export function cambiarIdioma(codigo, { guardar = true } = {}) {
  if (!valido(codigo)) return false;
  actual = codigo;
  if (guardar) { try { localStorage.setItem(CLAVE_IDIOMA, codigo); } catch { /* sin almacenamiento: vale para esta visita */ } }
  fijarDocumento();
  aplicarDocumento();
  if (typeof document !== 'undefined' && typeof CustomEvent !== 'undefined') document.dispatchEvent(new CustomEvent('ly:idioma', { detail: codigo }));
  return true;
}

// Solo para pruebas: fija el idioma sin tocar almacenamiento ni documento.
export function _fijarIdiomaParaPruebas(codigo) { actual = valido(codigo) ? codigo : 'es'; }
