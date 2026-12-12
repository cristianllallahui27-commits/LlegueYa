// Puerta de entrada: como en las redes sociales, sin sesión no se ve la aplicación.
// Al fondo se mueven, desenfocadas, las fotos de los lugares del catálogo; encima va el acceso.
// Solo animación CSS (transform), sin librerías ni estilos en línea; respeta «reducir movimiento».
import { api } from './api.js';
import { el, vaciar } from './dom.js';
import { estado, pedirAcceso, reintentarSesion } from './estado.js';
import { t } from './i18n.js';
import { detenerMusicaPuerta, iniciarMusicaPuerta, pausarMusicaPuerta, reanudarMusicaPuerta } from './musicapuerta.js';

const $ = id => document.getElementById(id);
let fondoListo = false, cargandoFondo = false;

// Imágenes propias del proyecto (sin CDN) para el fondo cuando la API no responde.
const FOTOS_LOCALES = ['img/icono-templos.png', 'img/icono-artesania.png', 'img/icono-aventura.png', 'img/icono-comunidad.png'];

export const puertaActiva = () => document.body.classList.contains('con-puerta');
// Sin una sesión confirmada por /me, siempre se muestra la puerta (nunca la app interna).
export const debeMostrarse = () => !estado.usuario;

async function pintarFondo() {
  if (fondoListo || cargandoFondo) return;
  cargandoFondo = true;
  let urls = [];
  // Con el servidor caído no se pide el catálogo: el fondo usa imágenes locales y se renueva al recuperarse.
  if (!estado.avisoServidor) {
    try {
      const { items } = await api.lugares({ limite: 48 });
      urls = items.filter(l => l.portada && l.portada.url).map(l => l.portada.url.replace(/width=\d+/, 'width=480'));
    } catch { /* sin fotos del catálogo: se usan las locales */ }
  }
  cargandoFondo = false;
  if (urls.length) fondoListo = true;
  else { if ($('puerta-fondo').childElementCount) return; urls = FOTOS_LOCALES; }
  while (urls.length < 12) urls = urls.concat(urls);
  const columnas = 4;
  const fondo = $('puerta-fondo');
  vaciar(fondo, Array.from({ length: columnas }, (_, c) => {
    const propias = urls.filter((_, i) => i % columnas === c);
    // Cada columna repite su tira dos veces para que el desplazamiento sea infinito y sin saltos.
    const tira = [...propias, ...propias].map(src => el('img', { src, alt: '', loading: 'eager', decoding: 'async', draggable: 'false' }));
    return el('div', { class: `puerta-columna col-${c + 1}` }, el('div', { class: 'puerta-tira' }, tira));
  }));
}

const REINTENTO_MS = 15_000, REINTENTO_MAX_MS = 120_000;
let reloj = null;

// Si la puerta se abrió por un servidor caído, reintenta sola cada ~15 s durante 2 min.
function programarReintentos() {
  if (reloj || !estado.avisoServidor) return;
  const inicio = Date.now();
  reloj = setInterval(async () => {
    if (!puertaActiva() || !estado.avisoServidor || Date.now() - inicio >= REINTENTO_MAX_MS) { clearInterval(reloj); reloj = null; return; }
    if (document.hidden) return;
    if (await reintentarSesion()) pintarFondo();
  }, REINTENTO_MS);
}

export async function abrirPuerta(aviso = null, pestana = 'bienvenida') {
  document.body.classList.add('con-puerta');
  $('puerta').hidden = false;
  const cargando = $('puerta-cargando');
  if (cargando) cargando.remove();
  pedirAcceso(t('puerta.motivo_largo'), pestana, aviso);
  pintarFondo();
  programarReintentos();
  iniciarMusicaPuerta();   // música de fondo hasta que inicie sesión
}

export function cerrarPuerta() {
  detenerMusicaPuerta();   // con un fundido corto
  if (!puertaActiva()) return;
  document.body.classList.remove('con-puerta', 'puerta-legal');
  $('puerta').hidden = true;
}

// Mientras la puerta está activa, el acceso no se puede cerrar (Esc o clic afuera).
export function prepararPuerta() {
  const dialogo = $('dialogo-acceso');
  const reintentar = $('acceso-servidor-reintentar');
  if (reintentar) reintentar.addEventListener('click', async () => { if (await reintentarSesion()) pintarFondo(); });
  dialogo.addEventListener('cancel', ev => { if (puertaActiva()) ev.preventDefault(); });
  // Chrome sí lanza «cancel», pero la 2.ª vez seguida no es cancelable y el diálogo se cierra: la puerta se reabre sola.
  dialogo.addEventListener('close', () => {
    if (puertaActiva() && !estado.usuario && !document.body.classList.contains('puerta-legal') && !dialogo.open) dialogo.showModal();
  });
  // Privacidad y términos sí se pueden leer sin cuenta.
  dialogo.addEventListener('click', ev => {
    const a = ev.target.closest('a[href="#/legal"]');
    if (a && puertaActiva()) { document.body.classList.add('puerta-legal'); pausarMusicaPuerta(); dialogo.close(); }
  });
}

export function volverDeLegal() {
  document.body.classList.remove('puerta-legal');
  reanudarMusicaPuerta();
  location.hash = '#/inicio';
}
