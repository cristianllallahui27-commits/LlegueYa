// Lógica pura de la portada y de los avisos nuevos (sin DOM, para probarla con Jest).
import { idioma, locale, nombreMes, t, tp } from './i18n.js';
// Las fechas de los eventos llegan como AAAA-MM-DD (sin hora) y «hoy» se cuenta en hora de Lima (UTC-5, sin horario de verano).
const DESFASE_LIMA_MS = 5 * 3600 * 1000;
const DIA_MS = 86400000;
// La portada usa la foto de la fiesta desde un mes antes y mientras dure; la campana avisa en el mismo plazo.
export const DIAS_ANUNCIO = 30;
// La portada anticipa más que la campana: una fiesta aparece con su cuenta regresiva desde 60 días antes.
export const DIAS_PORTADA = 60;

// Fecha de hoy en Lima como AAAA-MM-DD.
export function hoyLima(ahora = new Date()) {
  return new Date(ahora.getTime() - DESFASE_LIMA_MS).toISOString().slice(0, 10);
}

const aMs = iso => { const [a, m, d] = String(iso).split('-').map(Number); return Date.UTC(a, m - 1, d); };

// Días enteros desde «hoy» (Lima) hasta una fecha AAAA-MM-DD; negativo si ya pasó.
export function diasHasta(iso, ahora = new Date()) {
  return Math.round((aMs(iso) - aMs(hoyLima(ahora))) / DIA_MS);
}

// Todas las fiestas que la portada puede mostrar: en curso o que empiezan dentro de `max` días, sin cancelados, por fecha de inicio.
// Devuelve [{ evento, dias, enCurso }]. Las que ya terminaron salen solas de la lista.
export function eventosDestacados(items, ahora = new Date(), max = DIAS_ANUNCIO) {
  const lista = [];
  for (const e of Array.isArray(items) ? items : []) {
    if (!e || !e.inicio || e.estado === 'cancelado') continue;
    const dias = diasHasta(e.inicio, ahora);
    const enCurso = dias < 0 && diasHasta(e.fin || e.inicio, ahora) >= 0;
    if (!enCurso && (dias < 0 || dias > max)) continue;
    lista.push({ evento: e, dias: enCurso ? 0 : dias, enCurso });
  }
  return lista.sort((a, b) => (a.evento.inicio < b.evento.inicio ? -1 : a.evento.inicio > b.evento.inicio ? 1 : 0));
}

// Cuenta regresiva fina hasta las 00:00 (hora de Lima) del día de inicio: { dias, horas, minutos } o null si ya empezó.
export function cuentaDetalle(evento, ahora = new Date()) {
  const falta = aMs(evento.inicio) + DESFASE_LIMA_MS - ahora.getTime();
  if (!(falta > 0)) return null;
  const min = Math.floor(falta / 60000);
  return { dias: Math.floor(min / 1440), horas: Math.floor((min % 1440) / 60), minutos: min % 60 };
}
// «55 d 03 h 12 min» (abreviaturas iguales en los idiomas de la web).
export const textoCuentaDetalle = ({ dias, horas, minutos }) =>
  `${dias ? `${dias} d ` : ''}${String(horas).padStart(2, '0')} h ${String(minutos).padStart(2, '0')} min`;

// ¿La fiesta sigue vigente (no ha pasado su último día)?
export const fiestaVigente = ({ evento }, ahora = new Date()) => diasHasta(evento.fin || evento.inicio, ahora) >= 0;

// Cuenta regresiva en días de calendario de Lima (igual que la campana y el calendario):
// «Faltan 25 días», «¡Mañana!», «¡Hoy!» (día de inicio) y «En curso» (días siguientes hasta el fin). Vacío si ya terminó.
export function cuentaRegresiva({ evento }, ahora = new Date()) {
  const dias = diasHasta(evento.inicio, ahora);
  if (dias < 0) return diasHasta(evento.fin || evento.inicio, ahora) >= 0 ? t('inicio.cuenta_curso') : '';
  if (dias === 0) return t('inicio.cuenta_hoy');
  if (dias === 1) return t('inicio.cuenta_manana');
  return tp('inicio.cuenta_dias', dias);
}

// Avisos que aparecieron desde la última vez y siguen sin leer. En la primera carga (vistos === null) solo se anota lo existente.
// `leida(aviso)` dice si ya se leyó. Devuelve { nuevos, vistos } con el conjunto actualizado.
export function avisosNuevos(avisos, vistos, leida = () => false) {
  const ids = avisos.map(a => a.id);
  if (vistos === null || vistos === undefined) return { nuevos: [], vistos: new Set(ids) };
  const nuevos = avisos.filter(a => !vistos.has(a.id) && !leida(a));
  return { nuevos, vistos: new Set([...vistos, ...ids]) };
}

// «9 de diciembre» (o «9 al 12 de diciembre» si dura varios días), sin año, según el idioma actual.
export function fechaFiesta(evento) {
  const [a1, m1, d1] = String(evento.inicio).split('-').map(Number);
  const [a2, m2, d2] = String(evento.fin || evento.inicio).split('-').map(Number);
  const varios = Boolean(evento.fin) && evento.fin > evento.inicio;
  const id = idioma();
  const f = (mes, dia) => (id === 'es' ? `${dia} de ${nombreMes(mes - 1)}` : `${dia} ${nombreMes(mes - 1)}`);
  const intl = () => new Intl.DateTimeFormat(locale(), { timeZone: 'UTC', day: 'numeric', month: 'long' });
  const fecha = (a, m, d) => new Date(Date.UTC(a, m - 1, d));
  const una = (a, m, d) => (id === 'es' || id === 'qu' ? f(m, d) : intl().format(fecha(a, m, d)));
  if (!varios) return una(a1, m1, d1);
  const mismoMes = m1 === m2 && a1 === a2;
  if (id === 'es') return mismoMes ? `${d1} al ${d2} de ${nombreMes(m1 - 1)}` : `${f(m1, d1)} al ${f(m2, d2)}`;
  if (id === 'qu') return mismoMes ? `${d1}–${d2} ${nombreMes(m1 - 1)}` : `${f(m1, d1)} – ${f(m2, d2)}`;
  if (id === 'zh') return mismoMes ? `${m1}月${d1}日至${d2}日` : `${m1}月${d1}日至${m2}月${d2}日`;
  // en y pt: sin año; si cruza de año se unen dos fechas sueltas (formatRange agregaría el año).
  if (a1 !== a2) return `${una(a1, m1, d1)} – ${una(a2, m2, d2)}`;
  try { return intl().formatRange(fecha(a1, m1, d1), fecha(a2, m2, d2)); } catch { return `${una(a1, m1, d1)} – ${una(a2, m2, d2)}`; }
}

// Texto completo del aviso (para el aria-label): «Faltan 3 días · Aniversario de la Batalla de Ayacucho · 9 de diciembre».
export const textoPortada = (fiesta, ahora = new Date()) =>
  [cuentaRegresiva(fiesta, ahora), fiesta.evento.titulo || fiesta.evento.nombre || '', fechaFiesta(fiesta.evento)].join(' · ');

// Aviso de la campana para toda fiesta de la rotación de la portada (≤ 30 días o en curso):
// «Faltan 25 días: Carnaval Ayacuchano» + fecha; «¡Mañana! Aniversario…» + fecha.
export function avisoFiesta(fiesta, ahora = new Date()) {
  if (!fiesta) return null;
  const e = fiesta.evento;
  const cuenta = cuentaRegresiva(fiesta, ahora);
  if (!cuenta) return null;
  const nombre = e.titulo || e.nombre || '';
  const titulo = /[!！]$/.test(cuenta) ? `${cuenta} ${nombre}` : `${cuenta}: ${nombre}`;
  return { id: `fi:${e.id}:${e.inicio}`, titulo, detalle: fechaFiesta(e), urgente: diasHasta(e.inicio, ahora) <= 7, d: 0, href: '#/calendario' };
}

// Decide si Chaski suena ahora o espera un gesto del usuario (el navegador bloquea el audio sin interacción previa).
// otros: avisos nuevos que no son «fi:»; fiNuevos: avisos «fi:» aún no anunciados; leida(a): ¿ya leído?; activo: ¿hubo interacción?
// Devuelve { sonar, esperar, guardar }: sonar ahora / esperar un gesto, e ids «fi:» que ya pueden darse por anunciados.
export function planChaski({ otros = [], fiNuevos = [], leida = () => false, activo = true }) {
  const fiSuenan = fiNuevos.filter(a => !leida(a));
  const suena = otros.length > 0 || fiSuenan.length > 0;
  if (activo) return { sonar: suena, esperar: false, guardar: fiNuevos.map(a => a.id) };
  return { sonar: false, esperar: suena, guardar: fiNuevos.filter(a => leida(a)).map(a => a.id) };
}

// ---- Rotación del aviso de la portada: tiempos, siguiente fiesta y tipografía de cada aparición ----
// Cada aparición dura ~15 s: entrada, quieta y salida (ms). Es un objeto para poder acortarlo al probar.
export const TIEMPOS_FIESTA = { entrada: 1500, visible: 12500, salida: 1000 };
export const TIPOGRAFIAS = 5;   // clases .tipo-1 … .tipo-5 en app.css

// Hash estable de un texto (djb2) para elegir la primera tipografía de una fiesta.
export function hashTexto(texto) {
  let h = 5381;
  for (const c of String(texto)) h = ((h * 33) ^ c.codePointAt(0)) >>> 0;
  return h;
}
// Índice 0…n-1 de la primera tipografía, según el id de la fiesta.
export const primeraTipografia = (id, n = TIPOGRAFIAS) => hashTexto(id) % n;
// En cada aparición se avanza: nunca se repite la misma dos veces seguidas (con n ≥ 2).
export const siguienteTipografia = (i, n = TIPOGRAFIAS) => (i + 1) % n;

// Índice de la siguiente fiesta vigente después de `i` (con una sola fiesta vuelve a ser ella); -1 si ya no queda ninguna.
export function siguienteFiesta(i, fiestas, ahora = new Date()) {
  for (let paso = 1; paso <= fiestas.length; paso++) {
    const k = (i + paso) % fiestas.length;
    if (fiestaVigente(fiestas[k], ahora)) return k;
  }
  return -1;
}
