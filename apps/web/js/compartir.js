// Compartir un lugar, una fiesta o una publicación fuera de LlegueYa (WhatsApp, Facebook o enlace).
// Quien reciba el enlace entra a la aplicación y ve de qué se trata, sin necesidad de cuenta.
import { avisar, el, icono } from './dom.js';
import { t } from './i18n.js';

const NOMBRES = { lugar: 'compartir.lugar', evento: 'compartir.evento', publicacion: 'compartir.publicacion' };

export function enlaceDe({ tipo, ref }) {
  const base = location.origin + '/';
  if (tipo === 'lugar') return `${base}#/lugar/${encodeURIComponent(ref)}`;
  if (tipo === 'evento') return `${base}#/calendario`;
  return `${base}#/inicio`;
}

async function copiar(url) {
  try { await navigator.clipboard.writeText(url); avisar(t('compartir.copiado')); }
  catch { avisar(t('compartir.no_copiado')); }
}

function abrirFuera(destino) {
  window.open(destino, '_blank', 'noopener,noreferrer');
  if (/^(127\.|localhost)/.test(location.hostname)) avisar(t('compartir.enlace_local'));
}

// a: { tipo: 'lugar' | 'evento' | 'publicacion', ref, etiqueta }
export function compartir(a) {
  const url = enlaceDe(a);
  const titulo = a.etiqueta || t(NOMBRES[a.tipo]);
  const texto = t('compartir.texto', { titulo, url });
  const d = el('dialog', { class: 'dialogo compartir', 'aria-label': t('compartir.titulo') });
  const cerrar = () => d.close();
  d.append(
    el('div', { class: 'dialogo-cabecera' }, el('h2', {}, t('compartir.titulo')),
      el('button', { class: 'boton-icono dialogo-cerrar', type: 'button', 'aria-label': t('btn.cerrar'), onclick: cerrar }, icono('cerrar'))),
    el('div', { class: 'compartir-cuerpo' },
      el('p', { class: 'compartir-titulo' }, titulo),
      el('p', { class: 'nota' }, t('compartir.nota')),
      el('button', { class: 'boton boton-whatsapp', type: 'button', onclick: () => { abrirFuera(`https://wa.me/?text=${encodeURIComponent(texto)}`); cerrar(); } }, icono('compartir'), t('compartir.whatsapp')),
      el('button', { class: 'boton boton-borde', type: 'button', onclick: () => { abrirFuera(`https://www.facebook.com/sharer/sharer.php?u=${encodeURIComponent(url)}`); cerrar(); } }, icono('compartir'), 'Facebook'),
      el('button', { class: 'boton boton-borde', type: 'button', onclick: async () => { await copiar(url); cerrar(); } }, icono('guardar'), t('compartir.copiar'))));
  d.addEventListener('close', () => d.remove());
  d.addEventListener('click', ev => { if (ev.target === d) cerrar(); }); // tocar fuera cierra
  document.body.append(d);
  d.showModal();
}
