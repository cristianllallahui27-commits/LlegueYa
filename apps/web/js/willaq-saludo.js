// Saludo de Willaq Uma al volver: lógica pura (sin DOM ni traducciones) para poder probarla.
// Franjas por la hora local del dispositivo, las mismas que usa saludoPorHora() en util.js:
// 5:00-11:59 días, 12:00-18:59 tardes, 19:00-4:59 noches.

export const PREGUNTAS_POR_FRANJA = 5;
export const PAUSA_PARA_VOLVER_A_SALUDAR_MS = 6 * 60 * 60 * 1000;
export const DURACION_GLOBO_MS = 10000;

export function franjaDeHora(fecha) {
  const h = fecha.getHours();
  if (h >= 5 && h < 12) return 'dias';
  if (h >= 12 && h < 19) return 'tardes';
  return 'noches';
}

// Solo el primer nombre: nunca apellidos ni correo.
export function primerNombre(usuario) {
  const nombre = usuario && typeof usuario.nombre === 'string' ? usuario.nombre.trim() : '';
  if (!nombre || nombre.includes('@')) return '';
  return nombre.split(/\s+/)[0];
}

// Claves i18n de las preguntas de una franja: willaq.hola.q.<franja>.<1..5>
export function clavesDePreguntas(franja) {
  return Array.from({ length: PREGUNTAS_POR_FRANJA }, (_, i) => `willaq.hola.q.${franja}.${i + 1}`);
}

// `azar` es un número en [0, 1) (Math.random por defecto); se inyecta para probar.
export function elegirClavePregunta(franja, azar = Math.random()) {
  const claves = clavesDePreguntas(franja);
  const i = Math.min(claves.length - 1, Math.max(0, Math.floor(azar * claves.length)));
  return claves[i];
}

// ¿Pasó tiempo suficiente sin actividad como para volver a saludar al regresar a la pestaña?
export function debeSaludarAlVolver(ultimaActividad, ahora, pausa = PAUSA_PARA_VOLVER_A_SALUDAR_MS) {
  return Number.isFinite(ultimaActividad) && ahora - ultimaActividad >= pausa;
}

// El chat no repite el saludo si el globito ya saludó hace menos de un minuto.
export function saludoReciente(momentoDelGlobo, ahora, ventana = 60000) {
  return Number.isFinite(momentoDelGlobo) && ahora - momentoDelGlobo < ventana;
}
