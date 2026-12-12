// Administración · «Sonidos»: la música de la puerta de acceso y el sonido de las notificaciones (Chaski).
// En ambos se puede subir un audio (MP3, M4A, OGG, WebM) o un video MP4 (de él solo suena el audio) o volver al original.
import { api } from '../api.js';
import { confirmar } from '../confirmar.js';
import { avisar, el, icono, vaciar } from '../dom.js';
import { t } from '../i18n.js';
import { olvidarSonidoAviso } from '../sonido.js';

export const MUSICA_MAX_BYTES = 20 * 1024 * 1024;
export const AVISO_MAX_BYTES = 5 * 1024 * 1024;
const EXTENSIONES = /\.(mp3|m4a|ogg|oga|webm|mp4)$/i;

// Revisa el archivo antes de subirlo; devuelve el texto del problema o null si está bien (el servidor lo vuelve a validar por su contenido).
export function problemaMusica(archivo, max = MUSICA_MAX_BYTES) {
  if (!archivo) return t('adm.mus_elige');
  if (archivo.size > max) return t('adm.mus_grande', { mb: Math.round(max / 1048576) });
  const tipoOk = /^(audio\/|video\/mp4)/.test(archivo.type || '');
  if (!tipoOk && !EXTENSIONES.test(archivo.name || '')) return t('adm.mus_formato');
  return null;
}

// Dos bloques iguales; solo cambian el tamaño máximo, los textos y las llamadas a la API.
const BLOQUES = [
  { id: 'puerta', max: MUSICA_MAX_BYTES, titulo: 'adm.mus_puerta_titulo', bajada: 'adm.mus_bajada', ayuda: 'adm.mus_ayuda',
    cambiar: 'adm.mus_cambiar', cambiarMsg: 'adm.mus_cambiar_msg', original: 'adm.mus_original_msg', listo: 'adm.mus_listo', vuelta: 'adm.mus_vuelta',
    reproductor: 'adm.mus_reproductor', leer: () => api.admin.musica(), subir: f => api.admin.subirMusica(f), quitar: () => api.admin.quitarMusica() },
  { id: 'aviso', max: AVISO_MAX_BYTES, titulo: 'adm.mus_aviso_titulo', bajada: 'adm.mus_aviso_bajada', ayuda: 'adm.mus_ayuda_aviso',
    cambiar: 'adm.mus_cambiar_aviso', cambiarMsg: 'adm.mus_cambiar_msg_aviso', original: 'adm.mus_original_msg_aviso', listo: 'adm.mus_listo_aviso', vuelta: 'adm.mus_vuelta_aviso',
    reproductor: 'adm.mus_reproductor_aviso', leer: () => api.admin.sonidoAviso(), subir: f => api.admin.subirSonidoAviso(f), quitar: () => api.admin.quitarSonidoAviso(),
    alCambiar: olvidarSonidoAviso },
];

function bloque(b, actual, recargar) {
  const estadoSubida = el('p', { class: 'nota', role: 'status', 'aria-live': 'polite' });
  const entrada = el('input', { type: 'file', id: `mus-archivo-${b.id}`, accept: 'audio/*,video/mp4', hidden: true });
  const subir = el('button', { class: 'boton boton-principal', type: 'button', onclick: () => entrada.click() }, icono('subir'), t('adm.mus_subir'));
  entrada.addEventListener('change', async () => {
    const archivo = entrada.files && entrada.files[0];
    entrada.value = '';
    if (!archivo) return;
    const problema = problemaMusica(archivo, b.max);
    if (problema) { estadoSubida.textContent = problema; avisar(problema); return; }
    if (!(await confirmar({ titulo: t(b.cambiar), mensaje: t(b.cambiarMsg, { nombre: archivo.name }), aceptar: t('adm.mus_cambiar_ok'), cancelar: t('btn.cancelar') }))) return;
    subir.disabled = true;
    estadoSubida.textContent = t('adm.mus_subiendo');
    try { await b.subir(archivo); if (b.alCambiar) b.alCambiar(); avisar(t(b.listo)); recargar(); }
    catch (e) { subir.disabled = false; estadoSubida.textContent = e.message; avisar(e.message); }
  });
  const volver = el('button', { class: 'boton boton-borde', type: 'button', disabled: actual.predeterminada || null, onclick: async ev => {
    const boton = ev.currentTarget;   // después de un await el evento ya no lo trae
    if (!(await confirmar({ titulo: t('adm.mus_original'), mensaje: t(b.original), aceptar: t('adm.mus_original_ok'), cancelar: t('btn.cancelar') }))) return;
    boton.disabled = true;
    try { await b.quitar(); if (b.alCambiar) b.alCambiar(); avisar(t(b.vuelta)); recargar(); } catch (e) { boton.disabled = false; avisar(e.message); }
  } }, t('adm.mus_original'));
  return el('article', { class: 'admin-fila tarjeta', 'aria-labelledby': `mus-titulo-${b.id}` },
    el('h3', { class: 'titulo-bloque', id: `mus-titulo-${b.id}` }, t(b.titulo)),
    el('p', { class: 'bajada' }, t(b.bajada)),
    el('p', {}, el('strong', {}, actual.nombre), ' · ', actual.predeterminada ? t('adm.mus_es_original') : t('adm.mus_es_subida')),
    el('audio', { controls: true, preload: 'metadata', src: actual.url, 'aria-label': t(b.reproductor) }),
    el('div', { class: 'post-pie' }, subir, volver, entrada),
    estadoSubida,
    el('p', { class: 'nota' }, t(b.ayuda)));
}

export async function musicaAdmin(panel) {
  const actuales = await Promise.all(BLOQUES.map(b => b.leer()));
  const recargar = () => musicaAdmin(panel);
  vaciar(panel, BLOQUES.map((b, i) => bloque(b, actuales[i], recargar)));
}
