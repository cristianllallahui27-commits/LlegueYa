// Música de fondo de la puerta de acceso: suena apenas se abre la web y solo hasta que la persona inicia sesión.
// La pista por defecto va con la web; administración puede cambiarla (GET /api/v1/catalogo/musica). El botón de la puerta la silencia
// y la preferencia queda en este dispositivo. Los navegadores bloquean el audio sin un gesto previo: si rechaza play(), empieza con
// el primer toque, clic o tecla (un único oyente). No hay trucos: es una regla del navegador.
import { api } from './api.js';
import { estado } from './estado.js';
import { t } from './i18n.js';

export const CLAVE_SILENCIO = 'ly:musica-puerta';
export const PISTA_ORIGINAL = '/sonidos/fondo-stone-of-the-sun-v1.mp3';
export const VOLUMEN = 0.3;
export const FUNDIDO_MS = 600;

// ¿Debe sonar ahora? Solo en la puerta, sin silencio elegido y sin sesión iniciada.
export const debeSonar = ({ enPuerta, silenciada, hayUsuario }) => Boolean(enPuerta) && !silenciada && !hayUsuario;

// Solo se aceptan URLs del propio sitio (la pista original o un archivo del backend), nunca un enlace externo.
export const urlSegura = url => typeof url === 'string' && /^\/(sonidos|api\/v1\/catalogo\/musica)\/[A-Za-z0-9._-]+$/.test(url);

export function leerSilencio() {
  try { return localStorage.getItem(CLAVE_SILENCIO) === '1'; } catch { return false; }
}
function guardarSilencio(valor) {
  try { localStorage.setItem(CLAVE_SILENCIO, valor ? '1' : '0'); } catch { /* sin almacenamiento */ }
}

let audio = null, ajuste = null, urlPista = PISTA_ORIGINAL, silenciada = false, activa = false, enLegal = false, esperandoGesto = false, fundido = null;
const boton = () => document.getElementById('musica-puerta');
const GESTOS = ['pointerdown', 'keydown', 'touchend'];

// Se llama lo antes posible (antes de comprobar la sesión): pide en paralelo cuál es la pista vigente, con tiempo límite de 1,5 s.
export function precargarMusica() {
  if (ajuste || typeof document === 'undefined') return;
  ajuste = api.musica().then(r => (r && urlSegura(r.url) ? r.url : PISTA_ORIGINAL), () => PISTA_ORIGINAL);
}

function pintarBoton() {
  const b = boton();
  if (!b) return;
  b.hidden = !activa;
  b.setAttribute('aria-pressed', String(!silenciada));
  const texto = t(silenciada ? 'musica.activar' : 'musica.silenciar');
  b.title = texto;
  b.querySelector('use')?.setAttribute('href', silenciada ? '#i-volumen-off' : '#i-volumen');
}

function quitarOyentes() {
  if (!esperandoGesto) return;
  esperandoGesto = false;
  GESTOS.forEach(g => document.removeEventListener(g, alGesto, true));
}
function alGesto() {
  quitarOyentes();
  intentar();
}
function esperarGesto() {
  if (esperandoGesto) return;
  esperandoGesto = true;
  GESTOS.forEach(g => document.addEventListener(g, alGesto, { capture: true, once: true }));
}

function intentar() {
  if (!audio || document.hidden || !debeSonar({ enPuerta: activa && !enLegal, silenciada, hayUsuario: Boolean(estado.usuario) })) return;
  if (!audio.getAttribute('src')) audio.src = urlPista;   // silenciada no descarga nada hasta que se reactive
  audio.volume = VOLUMEN;
  Promise.resolve(audio.play()).catch(() => { if (activa && !silenciada) esperarGesto(); });
}

// Abre la música de la puerta. Seguro de llamar varias veces.
export async function iniciarMusicaPuerta() {
  if (activa || typeof Audio === 'undefined') return;
  activa = true;
  silenciada = leerSilencio();
  terminarFundido();
  enLegal = false;
  precargarMusica();
  pintarBoton();
  urlPista = await ajuste;
  if (!activa) return;                       // mientras tanto inició sesión
  if (!audio) {
    const a = audio = new Audio();
    a.preload = 'auto';
    a.loop = true;
    a.volume = VOLUMEN;
    // Si el archivo subido no se puede reproducir, vuelve a la pista original (una sola vez).
    a.addEventListener('error', () => {
      if (a === audio && a.getAttribute('src') && !a.src.endsWith(PISTA_ORIGINAL)) { a.src = PISTA_ORIGINAL; intentar(); }
    });
  }
  intentar();
}

export function alternarMusicaPuerta() {
  silenciada = !silenciada;
  guardarSilencio(silenciada);
  if (silenciada) { audio?.pause(); quitarOyentes(); } else intentar();
  pintarBoton();
}

// Pausa si la pestaña se oculta y reanuda al volver.
function alCambiarVisibilidad() {
  if (!audio || !activa) return;
  if (document.hidden) audio.pause(); else intentar();
}

// Al iniciar sesión se apaga con un fundido corto; dentro de la app no suena.
// Devuelve una promesa que se cumple al terminar el fundido (para esperarlo antes de recargar la página).
export function detenerMusicaPuerta() {
  if (!activa) return Promise.resolve();
  activa = false;
  enLegal = false;
  quitarOyentes();
  pintarBoton();
  const a = audio;
  audio = null;
  terminarFundido();
  if (!a) return Promise.resolve();
  const apagar = () => { a.pause(); a.removeAttribute('src'); a.load(); };
  if (a.paused || silenciada) { apagar(); return Promise.resolve(); }   // nada que atenuar
  const pasos = 12;
  let n = 0;
  return new Promise(listo => {
    const termina = () => { clearInterval(reloj); apagar(); listo(); if (fundido && fundido.reloj === reloj) fundido = null; };
    const reloj = setInterval(() => {
      n += 1;
      a.volume = Math.max(0, VOLUMEN * (1 - n / pasos));
      if (n >= pasos) termina();
    }, FUNDIDO_MS / pasos);
    fundido = { reloj, termina };
  });
}

// Si había un fundido en curso, lo termina ya (pausa su audio y cumple su promesa) antes de empezar otro.
function terminarFundido() {
  const f = fundido;
  fundido = null;
  if (f) f.termina();
}

// Al leer Privacidad o Términos desde la puerta la música se pausa; vuelve con volverDeLegal().
export function pausarMusicaPuerta() { enLegal = true; audio?.pause(); quitarOyentes(); }
export function reanudarMusicaPuerta() { enLegal = false; intentar(); }

export function prepararMusicaPuerta() {
  boton()?.addEventListener('click', alternarMusicaPuerta);
  document.addEventListener('visibilitychange', alCambiarVisibilidad);
  document.addEventListener('ly:idioma', pintarBoton);
}
