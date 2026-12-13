// Lógica pura del fondo rotativo de la portada (sin DOM, para probarla con Jest).
// Todos los visitantes ven la misma foto durante una franja horaria; cambia sola al empezar la siguiente.
export const FRANJA_MS = 2.5 * 3600 * 1000;

// Número de franja de 2,5 h desde el origen de los tiempos (igual para todos, sin depender de la zona horaria).
export const franjaActual = (ahora = new Date()) => Math.floor(ahora.getTime() / FRANJA_MS);

// Milisegundos hasta que empiece la siguiente franja (nunca menos de 1 s, para no encadenar temporizadores a 0).
export const msHastaProximaFranja = (ahora = new Date()) =>
  Math.max(1000, (franjaActual(ahora) + 1) * FRANJA_MS - ahora.getTime());

// Lugares publicados con foto de portada utilizable, en orden estable por slug (así todos eligen igual aunque la API cambie de orden).
export function lugaresConFoto(items) {
  return (Array.isArray(items) ? items : [])
    .filter(l => l && l.slug && l.demostracion !== true && l.portada && typeof l.portada.url === 'string' && l.portada.url.trim())
    .sort((a, b) => (a.slug < b.slug ? -1 : a.slug > b.slug ? 1 : 0));
}

// Lugar que toca en la franja actual; null si no hay ninguno con foto.
export function elegirLugarFondo(items, ahora = new Date()) {
  const lista = lugaresConFoto(items);
  return lista.length ? lista[franjaActual(ahora) % lista.length] : null;
}

// Partes del crédito «Foto: <lugar> · <autor>» y el enlace a la ficha del lugar.
export function partesCreditoLugar(lugar) {
  const autor = lugar && lugar.portada && typeof lugar.portada.autor === 'string' ? lugar.portada.autor.trim() : '';
  return { nombre: String((lugar && lugar.nombre) || ''), autor, href: `#/lugar/${encodeURIComponent((lugar && lugar.slug) || '')}` };
}
