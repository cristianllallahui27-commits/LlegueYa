// Sonido suave al navegar: una nota corta tipo quena, generada en el navegador con Web Audio
// (sin archivos ni servicios externos). Cada sección suena con una nota de la escala pentatónica
// andina. Muy bajo volumen, solo tras un toque de la persona, y se puede apagar en Mi cuenta.
const CLAVE = 'ly:sonido';
// Escala pentatónica menor en La (La, Do, Re, Mi, Sol), la de muchos huaynos.
const NOTAS = [440.0, 523.25, 587.33, 659.25, 783.99, 880.0, 1046.5];
let ctx = null;

export function sonidoActivo() {
  try { return localStorage.getItem(CLAVE) !== '0'; } catch { return true; }
}

export function cambiarSonido(activo) {
  // El sonido de avisos hereda el valor antiguo una sola vez: antes de cambiar el de navegación se fija el actual.
  try { if (localStorage.getItem(CLAVE_AVISO) === null) guardarBool(CLAVE_AVISO, sonidoActivo()); } catch { /* sin almacenamiento */ }
  try { localStorage.setItem(CLAVE, activo ? '1' : '0'); } catch { /* sin almacenamiento */ }
}

export function sonar(indice = 0) {
  if (!sonidoActivo() || document.hidden) return;
  const Contexto = window.AudioContext || window.webkitAudioContext;
  if (!Contexto) return;
  try {
    ctx = ctx || new Contexto();
    if (ctx.state === 'suspended') ctx.resume();
    const t = ctx.currentTime;
    const f = NOTAS[Math.abs(indice) % NOTAS.length];
    const volumen = ctx.createGain();
    volumen.gain.setValueAtTime(0.0001, t);
    volumen.gain.exponentialRampToValueAtTime(0.05, t + 0.02);   // ataque suave, como un soplo
    volumen.gain.exponentialRampToValueAtTime(0.0001, t + 0.32);
    const filtro = ctx.createBiquadFilter();
    filtro.type = 'lowpass';
    filtro.frequency.value = 2400;
    // Cuerpo de la nota (triangular, cálida) con un leve vibrato.
    const nota = ctx.createOscillator();
    nota.type = 'triangle';
    nota.frequency.setValueAtTime(f * 0.97, t);
    nota.frequency.exponentialRampToValueAtTime(f, t + 0.05);
    const vibrato = ctx.createOscillator(), hondo = ctx.createGain();
    vibrato.frequency.value = 6;
    hondo.gain.value = f * 0.008;
    vibrato.connect(hondo).connect(nota.frequency);
    // Aire de la quena: un armónico muy bajo.
    const aire = ctx.createOscillator(), aireVol = ctx.createGain();
    aire.type = 'sine';
    aire.frequency.value = f * 2;
    aireVol.gain.value = 0.18;
    aire.connect(aireVol).connect(filtro);
    nota.connect(filtro).connect(volumen).connect(ctx.destination);
    [nota, vibrato, aire].forEach(o => { o.start(t); o.stop(t + 0.34); });
  } catch { /* el audio es un adorno: si falla, no pasa nada */ }
}

// ---------------------------------------------------------------- Chaski: sonido y vibración de las notificaciones
// El sonido lo define administración (Administración → Sonidos; si no hay, suena chaski-aviso.mp3 de la web). Cada persona solo puede
// silenciarlo o apagar la vibración: son preferencias propias de este dispositivo, separadas de las notas de navegación («ly:sonido»).
// Cómo suena y vibra de verdad lo resuelve avisos-dispositivo.js (mañana, Capacitor).
import { api } from './api.js';
import { PATRON_VIBRACION, debeVibrar, detener, sonar as sonarArchivo, soportaVibracion, vibrar } from './avisos-dispositivo.js';

export const URL_AVISO_ORIGINAL = '/sonidos/chaski-aviso.mp3';
const CLAVE_AVISO = 'ly:sonido-aviso';
const CLAVE_VIBRACION = 'ly:vibracion';
const leerBool = (clave, defecto) => { try { const v = localStorage.getItem(clave); return v === null ? defecto : v !== '0'; } catch { return defecto; } };
const guardarBool = (clave, v) => { try { localStorage.setItem(clave, v ? '1' : '0'); } catch { /* sin almacenamiento */ } };

// ¿Suena el aviso? Mientras la persona no lo haya elegido, hereda el valor del interruptor general anterior («ly:sonido»).
export const sonidoAvisoActivo = () => leerBool(CLAVE_AVISO, sonidoActivo());
export function cambiarSonidoAviso(activo) { guardarBool(CLAVE_AVISO, activo); if (!activo) detenerChaski(); avisarCambio(); }
export const vibracionActiva = () => leerBool(CLAVE_VIBRACION, true);
export const cambiarVibracion = activo => { guardarBool(CLAVE_VIBRACION, activo); avisarCambio(); };
// La campana y «Mi cuenta» se mantienen sincronizadas escuchando este evento.
export const EVENTO_PREFERENCIAS = 'ly:sonido-aviso';
function avisarCambio() { if (typeof document !== 'undefined') document.dispatchEvent(new Event(EVENTO_PREFERENCIAS)); }

// Solo se aceptan URLs del propio sitio (la original o un archivo del backend); cualquier otra cosa cae a la original.
export const urlAvisoSegura = r => (r && typeof r.url === 'string' && /^\/(sonidos|api\/v1\/catalogo\/musica)\/[A-Za-z0-9._-]+$/.test(r.url) ? r.url : URL_AVISO_ORIGINAL);

// La URL vigente se pide una sola vez (tiempo límite de 1,5 s en api.js); si falla se usa la original y se reintenta pasado un minuto.
let promesaUrl = null, urlConocida = null;
export function precargarSonidoAviso() {
  if (promesaUrl) return promesaUrl;
  const p = promesaUrl = api.sonidoAviso().then(urlAvisoSegura, () => {
    const reintento = setTimeout(() => { if (promesaUrl === p) { promesaUrl = null; urlConocida = null; } }, 60_000);
    if (reintento && reintento.unref) reintento.unref();
    return URL_AVISO_ORIGINAL;
  });
  p.then(u => { if (promesaUrl === p) urlConocida = u; });
  return p;
}
// Administración cambió el sonido: la próxima vez se vuelve a pedir.
export function olvidarSonidoAviso() { promesaUrl = null; urlConocida = null; detener(); }

let esperando = [];         // peticiones que el navegador rechazó por falta de gesto
let oyenteGesto = false;

// Con la URL ya conocida se reproduce sin esperar (así el sonido queda dentro del gesto de la persona).
// Si el archivo configurado no se puede reproducir (no es un bloqueo por falta de gesto), se olvida y se prueba UNA vez con el original.
export async function reproducirConRespaldo(url, sonarFn, olvidar) {
  const r = await sonarFn(url);
  if (r !== 'error') return r === true;
  if (url === URL_AVISO_ORIGINAL) return false;
  olvidar();
  return (await sonarFn(URL_AVISO_ORIGINAL)) === true;
}
async function reproducir() {
  const url = urlConocida || await precargarSonidoAviso();
  return reproducirConRespaldo(url, sonarArchivo, olvidarSonidoAviso);
}

// El navegador solo permite audio tras un clic o una tecla: lo rechazado queda pendiente con un único oyente.
function pedirGesto() {
  if (oyenteGesto || typeof document === 'undefined') return;
  oyenteGesto = true;
  const ir = () => {
    document.removeEventListener('click', ir); document.removeEventListener('keydown', ir);
    oyenteGesto = false;
    const todas = esperando; esperando = [];
    const lista = todas.filter(x => x.forzar || sonidoAvisoActivo());   // si mientras tanto se silenció, lo pendiente no suena
    todas.filter(x => !lista.includes(x)).forEach(x => x.resolver(false));
    if (!lista.length) return;
    reproducir().then(ok => lista.forEach(x => x.resolver(ok)));
  };
  document.addEventListener('click', ir, { once: true });
  document.addEventListener('keydown', ir, { once: true });
}

function solicitar(forzar) {
  if ((!forzar && !sonidoAvisoActivo()) || typeof document === 'undefined' || document.hidden || typeof Audio === 'undefined') return Promise.resolve(false);
  const previa = esperando[0];   // ya hay una petición igual pendiente: se comparte, no se acumulan
  if (previa) { previa.forzar = previa.forzar || forzar; return previa.promesa; }
  const pendiente = { forzar };
  pendiente.promesa = new Promise(resolver => {
    pendiente.resolver = resolver;
    reproducir().then(ok => { if (ok) resolver(true); else { esperando.push(pendiente); pedirGesto(); } });
  });
  return pendiente.promesa;
}

// Sonido de un aviso nuevo. Devuelve una promesa: true cuando suena (si el navegador lo bloqueó, espera al primer clic o tecla).
// El texto ya no se usa (antes lo decía una voz); se conserva la firma. `forzar` (botón «Probar») ignora el silencio.
export function sonarChaski(texto, { forzar = false } = {}) { return solicitar(forzar); }

// Vibración de un aviso nuevo (iOS Safari no la tiene: no pasa nada). Aunque el sonido esté bloqueado o silenciado, vibra si la preferencia está activa.
export function vibrarAviso({ forzar = false } = {}) {
  const visible = typeof document === 'undefined' || !document.hidden;
  return debeVibrar({ activa: forzar || vibracionActiva(), soporta: soportaVibracion(), visible }) ? vibrar(PATRON_VIBRACION) : false;
}

// Silenciar el sonido detiene lo que esté sonando y descarta lo que esperaba un gesto.
export function detenerChaski() {
  detener();
  const l = esperando; esperando = [];
  l.forEach(x => x.resolver(false));
}
