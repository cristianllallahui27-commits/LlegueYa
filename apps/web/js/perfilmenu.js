// Perfil: solo la foto de la persona (con «Perfil» pequeño debajo). Al pulsarla se abre un menú con su
// cuenta; sin sesión, la misma foto genérica lleva a «Entrar».
import { confirmar } from './confirmar.js';
import { avatar } from './componentes.js';
import { el, icono, vaciar } from './dom.js';
import { alCambiarSesion, estado, pedirAcceso } from './estado.js';
import { t } from './i18n.js';

const botones = () => [...document.querySelectorAll('[data-perfil]')];
let menu = null;

export function pintarPerfil() {
  const u = estado.usuario;
  botones().forEach(b => {
    vaciar(b.querySelector('.perfil-avatar'), u ? avatar(u, 'avatar perfil-foto')
      : el('span', { class: 'avatar perfil-foto avatar-letra' }, icono('perfil', 'ico')));
    b.querySelector('.perfil-rotulo').textContent = u ? t('perfil.rotulo') : t('perfil.entrar');
    b.setAttribute('aria-label', u ? t('perfil.mi_perfil') : t('perfil.entrar'));
  });
  document.querySelectorAll('[data-salir]').forEach(f => { f.hidden = !u; });
  if (menu && !menu.hidden) { if (u) llenar(); else cerrar(); }
}

function cerrar() {
  if (!menu) return;
  menu.hidden = true;
  botones().forEach(b => b.setAttribute('aria-expanded', 'false'));
}

function llenar() {
  const u = estado.usuario;
  vaciar(menu,
    el('div', { class: 'perfil-menu-cab' }, avatar(u, 'avatar avatar-grande'),
      el('div', {}, el('strong', {}, u.nombre), el('span', {}, u.admin ? t('nav.admin') : t('perfil.viajero')))),
    el('a', { class: 'perfil-menu-item', href: '#/mi-espacio' }, icono('perfil'), t('perfil.mi_espacio')),
    el('a', { class: 'perfil-menu-item', href: '#/mi-espacio?pestana=cuenta' }, icono('foto'), t('perfil.cambiar_foto')),
    el('button', { class: 'perfil-menu-item perfil-menu-idioma', type: 'button', 'data-idioma-abrir': '' }, icono('idioma'), t('idioma.cambiar')),
    el('p', { class: 'pie-enlaces' }, el('a', { href: '#/legal' }, t('legal.privacidad')), ' ', el('a', { href: '#/legal' }, t('legal.cookies')), ' ', el('a', { href: '#/legal' }, t('legal.terminos'))));
}

function abrir(origen) {
  llenar();
  menu.hidden = false;
  const r = origen.getBoundingClientRect(), ancho = menu.offsetWidth || 280;
  const izquierda = Math.max(8, Math.min(r.left + r.width / 2 - ancho / 2, window.innerWidth - ancho - 8));
  const hueco = window.innerHeight - r.bottom;
  menu.style.left = `${izquierda}px`;
  if (hueco > menu.offsetHeight + 16 || r.top < menu.offsetHeight) { menu.style.top = `${r.bottom + 8}px`; menu.style.bottom = 'auto'; }
  else { menu.style.bottom = `${window.innerHeight - r.top + 8}px`; menu.style.top = 'auto'; }
  botones().forEach(b => b.setAttribute('aria-expanded', String(b === origen)));
}

export function montarPerfil() {
  menu = el('section', { class: 'perfil-menu', id: 'perfil-menu', role: 'dialog', 'aria-label': t('perfil.mi_perfil'), hidden: true });
  document.body.append(menu);
  botones().forEach(b => b.addEventListener('click', ev => {
    ev.stopPropagation();
    if (!estado.usuario) { cerrar(); pedirAcceso(); return; }
    if (!menu.hidden && b.getAttribute('aria-expanded') === 'true') cerrar(); else abrir(b);
  }));
  document.addEventListener('click', ev => { if (!menu.hidden && !menu.contains(ev.target)) cerrar(); });
  menu.addEventListener('click', ev => { if (ev.target.closest('a, button')) cerrar(); });
  document.addEventListener('keydown', ev => { if (ev.key === 'Escape' && !menu.hidden) { const b = document.querySelector('[data-perfil][aria-expanded="true"]'); cerrar(); if (b) b.focus(); } });
  window.addEventListener('hashchange', cerrar);
  window.addEventListener('resize', cerrar);
  document.querySelectorAll('[data-salir]').forEach(f => f.addEventListener('submit', async ev => {
    ev.preventDefault();
    if (await confirmar({ titulo: t('perfil.cerrar_sesion'), mensaje: t('perfil.cerrar_msg'), aceptar: t('perfil.cerrar_sesion'), peligro: true })) f.submit();
  }));
  alCambiarSesion(pintarPerfil);
  document.addEventListener('ly:idioma', () => { menu.setAttribute('aria-label', t('perfil.mi_perfil')); });
  pintarPerfil();
}
