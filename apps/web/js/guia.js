// Guía de bienvenida: 3 pasos cortos que explican qué se puede hacer en LlegueYa.
// Aparece una sola vez por cuenta en este navegador y se puede volver a ver desde Mi cuenta.
import { el, icono } from './dom.js';
import { t } from './i18n.js';

// Los textos se piden con t() al pintar cada paso, así siguen el idioma elegido.
const PASOS = [
  { icono: 'explorar', color: 'verde', titulo: 'guia.1.titulo', texto: 'guia.1.texto',
    puntos: [['explorar', 'guia.1.p1'], ['mapa', 'guia.1.p2'], ['calendario', 'guia.1.p3']] },
  { icono: 'foto', color: 'mandarina', titulo: 'guia.2.titulo', texto: 'guia.2.texto',
    puntos: [['mas', 'guia.2.p1'], ['corazon', 'guia.2.p2'], ['compartir', 'guia.2.p3']] },
  { icono: 'chat', color: 'mostaza', titulo: 'guia.3.titulo', texto: 'guia.3.texto',
    puntos: [['chat', 'guia.3.p1'], ['tienda', 'guia.3.p2'], ['escudo', 'guia.3.p3']] },
];

const clave = u => `ly:guia:${u && u.id}`;

export function guiaVista(u) {
  try { return localStorage.getItem(clave(u)) === '1'; } catch { return true; }
}

export function abrirGuia(u) {
  let paso = 0;
  const cuerpo = el('div', { class: 'guia-cuerpo', 'aria-live': 'polite' });
  const puntos = el('div', { class: 'guia-puntos', 'aria-hidden': 'true' }, PASOS.map(() => el('i')));
  const saltar = el('button', { class: 'boton boton-texto', type: 'button' }, t('guia.saltar'));
  const atras = el('button', { class: 'boton boton-borde', type: 'button' }, t('guia.atras'));
  const sigue = el('button', { class: 'boton boton-principal guia-siguiente', type: 'button' });
  const dialogo = el('dialog', { class: 'dialogo guia', 'aria-label': t('guia.etiqueta') },
    el('p', { class: 'guia-saludo' }, u && u.nombre ? t('guia.saludo', { nombre: u.nombre.split(' ')[0] }) : t('guia.saludo_anonimo')),
    cuerpo, puntos, el('div', { class: 'guia-acciones' }, saltar, el('span', { class: 'crece' }), atras, sigue));

  const pintar = () => {
    const p = PASOS[paso];
    cuerpo.replaceChildren(el('div', { class: `guia-paso guia-${p.color}` },
      el('span', { class: 'guia-icono' }, icono(p.icono)),
      el('p', { class: 'guia-numero' }, t('guia.paso', { n: paso + 1, total: PASOS.length })),
      el('h2', {}, t(p.titulo)),
      el('p', { class: 'guia-texto' }, t(p.texto)),
      el('ul', {}, p.puntos.map(([i, clave]) => el('li', {}, icono(i, 'ico ico-mini'), el('span', {}, t(clave)))))));
    [...puntos.children].forEach((d, i) => d.classList.toggle('activo', i === paso));
    atras.hidden = paso === 0;
    sigue.textContent = paso === PASOS.length - 1 ? t('guia.empezar') : t('btn.siguiente');
    sigue.focus();
  };
  const cerrar = () => dialogo.close();
  sigue.addEventListener('click', () => { if (paso === PASOS.length - 1) cerrar(); else { paso += 1; pintar(); } });
  atras.addEventListener('click', () => { if (paso > 0) { paso -= 1; pintar(); } });
  saltar.addEventListener('click', cerrar);
  dialogo.addEventListener('keydown', ev => {
    if (ev.key === 'ArrowRight' && paso < PASOS.length - 1) { paso += 1; pintar(); }
    if (ev.key === 'ArrowLeft' && paso > 0) { paso -= 1; pintar(); }
  });
  dialogo.addEventListener('close', () => {
    try { localStorage.setItem(clave(u), '1'); } catch { /* sin almacenamiento */ }
    dialogo.remove();
    document.dispatchEvent(new CustomEvent('ly:guia-cerrada'));
  });
  document.body.append(dialogo);
  dialogo.showModal();
  pintar();
}

export function mostrarGuiaSiEsNueva(u) {
  if (u && !guiaVista(u)) setTimeout(() => abrirGuia(u), 600);
}
