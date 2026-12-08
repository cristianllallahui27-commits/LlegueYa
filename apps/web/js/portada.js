// Lógica pura de la portada y de los avisos nuevos (sin DOM, para probarla con Jest).
// Las fechas de los eventos llegan como AAAA-MM-DD (sin hora) y «hoy» se cuenta en hora de Lima (UTC-5, sin horario de verano).
const DESFASE_LIMA_MS = 5 * 3600 * 1000;
const DIA_MS = 86400000;
export const DIAS_ANUNCIO = 45;

// Fecha de hoy en Lima como AAAA-MM-DD.
export function hoyLima(ahora = new Date()) {
  return new Date(ahora.getTime() - DESFASE_LIMA_MS).toISOString().slice(0, 10);
}

const aMs = iso => { const [a, m, d] = String(iso).split('-').map(Number); return Date.UTC(a, m - 1, d); };

// Días enteros desde «hoy» (Lima) hasta una fecha AAAA-MM-DD; negativo si ya pasó.
export function diasHasta(iso, ahora = new Date()) {
  return Math.round((aMs(iso) - aMs(hoyLima(ahora))) / DIA_MS);
}

// Evento que anuncia la portada: el que está en curso o el más próximo dentro de `max` días. Los cancelados no cuentan.
// Devuelve { evento, dias, enCurso } o null.
export function eventoDestacado(items, ahora = new Date(), max = DIAS_ANUNCIO) {
  let mejor = null;
  for (const e of Array.isArray(items) ? items : []) {
    if (!e || !e.inicio || e.estado === 'cancelado') continue;
    const dias = diasHasta(e.inicio, ahora);
    const enCurso = dias < 0 && diasHasta(e.fin || e.inicio, ahora) >= 0;
    if (!enCurso && (dias < 0 || dias > max)) continue;
    const d = enCurso ? 0 : dias;
    if (!mejor || (enCurso && !mejor.enCurso) || (enCurso === mejor.enCurso && d < mejor.dias)) mejor = { evento: e, dias: d, enCurso };
  }
  return mejor;
}

// Avisos que aparecieron desde la última vez y siguen sin leer. En la primera carga (vistos === null) solo se anota lo existente.
// `leida(aviso)` dice si ya se leyó. Devuelve { nuevos, vistos } con el conjunto actualizado.
export function avisosNuevos(avisos, vistos, leida = () => false) {
  const ids = avisos.map(a => a.id);
  if (vistos === null || vistos === undefined) return { nuevos: [], vistos: new Set(ids) };
  const nuevos = avisos.filter(a => !vistos.has(a.id) && !leida(a));
  return { nuevos, vistos: new Set([...vistos, ...ids]) };
}
