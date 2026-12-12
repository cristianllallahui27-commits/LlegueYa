// Campanita de notificaciones: avisos del servidor (p. ej. vencimiento del plan de un negocio), de los eventos
// que la persona pidió seguir con «Avísame» y de las fiestas que la portada de Inicio anuncia (≤ 30 días o en curso, ids «fi:»).
// Panel que se abre y se cierra como en las apps modernas: ventana junto a la campana en escritorio,
// hoja desde abajo en móvil; se cierra con Esc, tocando fuera o con la «x».
import { api } from './api.js';
import { avisar, el, icono, vaciar } from './dom.js';
import { estado, pedirAcceso } from './estado.js';
import { partesFecha, rangoFechas } from './util.js';
import { t, tp } from './i18n.js';
import { avisoFiesta, avisosNuevos, eventosDestacados, planChaski } from './portada.js';
import { EVENTO_PREFERENCIAS, cambiarSonidoAviso, precargarSonidoAviso, sonarChaski, sonidoAvisoActivo, vibrarAviso } from './sonido.js';

const LLAVE = 'ly:notif-leidas';
const leidas = () => { try { return new Set(JSON.parse(localStorage.getItem(LLAVE) || '[]')); } catch { return new Set(); } };
const SONADAS = 'ly:notif-sonadas';   // avisos «fi:» ya anunciados con Chaski: suenan una sola vez por persona
const leerSonadas = () => { try { return new Set(JSON.parse(localStorage.getItem(SONADAS) || '[]')); } catch { return new Set(); } };
const guardarSonadas = s => { try { localStorage.setItem(SONADAS, JSON.stringify([...s].slice(-200))); } catch { /* sin almacenamiento */ } };
const guardarLeidas = s => { try { localStorage.setItem(LLAVE, JSON.stringify([...s].slice(-200))); } catch { /* sin almacenamiento */ } };

function diasHasta(iso) {
  const p = partesFecha(iso);
  const hoy = new Date(); hoy.setHours(0, 0, 0, 0);
  return Math.round((new Date(p.anio, p.mes, p.dia) - hoy) / 86400000);
}

function aviso(e) {
  const d = diasHasta(e.inicio);
  const cuando = d < 0 ? t('notif.en_curso') : d === 0 ? t('notif.hoy') : d === 1 ? t('notif.manana') : d <= 7 ? tp('notif.faltan', d) : tp('notif.en_dias', d);
  return { id: `ev:${e.id}:${e.inicio}`, titulo: e.titulo, detalle: `${cuando} · ${rangoFechas(e.inicio, e.fin)}`, urgente: d >= 0 && d <= 7, d, href: '#/calendario' };
}

// Aviso creado por el servidor: se marca leído allí (no en este navegador).
function avisoServidor(n) {
  return { id: `sv:${n.id}`, servidor: n.id, leida: n.leida, titulo: n.titulo, detalle: n.texto, urgente: !n.leida, d: -1000, href: n.enlace || '#/inicio' };
}

export async function cargarAvisos() {
  if (!estado.usuario) return [];
  const lista = r => (r && Array.isArray(r.items) ? r.items : []);
  const [propios, items] = await Promise.all([
    api.notificaciones().then(r => lista(r).map(avisoServidor)).catch(() => []),
    api.eventos().then(lista).catch(() => []),
  ]);
  try {
    const eventos = items.filter(e => e && e.suscrito && e.estado !== 'cancelado').map(aviso).filter(a => a.d >= -1).sort((a, b) => a.d - b.d);
    // Las fiestas de la portada avisan a todos; si la persona ya sigue una con «Avísame», basta el aviso suyo.
    const fi = eventosDestacados(items).map(f => avisoFiesta(f)).filter(a => a && !eventos.some(x => x.id === `ev:${a.id.slice(3)}`));
    return [...propios, ...fi, ...eventos];
  } catch { return propios; }   // un dato raro de eventos no debe apagar la campana
}

const esLeida = (a, l) => (a.servidor ? a.leida : l.has(a.id));

export function montarCampanita() {
  const botones = [...document.querySelectorAll('[data-campana]')];
  if (!botones.length) return;
  const lista = el('ul', { class: 'notif-lista' });
  const marcar = el('button', { class: 'boton boton-texto', type: 'button' }, t('notif.marcar_todo'));
  const cerrar = el('button', { class: 'boton-icono', type: 'button', 'aria-label': t('notif.cerrar') }, icono('cerrar'));
  const titulo = el('h2', {}, t('notif.titulo'));
  // Acceso rápido: silenciar o activar el sonido de los avisos (la vibración se cambia en Mi cuenta).
  const silenciar = el('button', { class: 'boton-icono', type: 'button', 'aria-pressed': 'true' }, icono('volumen'));
  const pintarSilencio = () => {
    const activo = sonidoAvisoActivo();
    silenciar.setAttribute('aria-pressed', String(activo));
    silenciar.setAttribute('aria-label', t('notif.sonido_etiqueta'));
    silenciar.title = t(activo ? 'notif.silenciar' : 'notif.activar_sonido');
    silenciar.replaceChildren(icono(activo ? 'volumen' : 'volumen-off'));
  };
  pintarSilencio();
  document.addEventListener(EVENTO_PREFERENCIAS, pintarSilencio);   // cambió desde «Mi cuenta»
  silenciar.addEventListener('click', () => { cambiarSonidoAviso(!sonidoAvisoActivo()); pintarSilencio(); avisar(t(sonidoAvisoActivo() ? 'notif.sonido_activado' : 'notif.sonido_silenciado')); });
  const panel = el('section', { class: 'notif-panel', id: 'notif-panel', role: 'dialog', 'aria-label': t('notif.titulo'), 'aria-modal': 'false', hidden: true },
    el('header', { class: 'notif-cab' }, titulo, el('span', { class: 'notif-cab-acciones' }, silenciar, cerrar)), lista, el('footer', { class: 'notif-pie' }, marcar));
  const velo = el('div', { class: 'notif-velo', hidden: true });
  document.body.append(velo, panel);
  let avisos = [], abierto = false, origen = null, vistos = null, dueno = null;
  const vibradas = new Set();   // ids que ya hicieron vibrar en esta sesión (no se repite en cada sondeo)
  precargarSonidoAviso();   // pide ya el sonido vigente para que al sonar no haya espera

  const pendientes = () => { const l = leidas(); return avisos.filter(a => !esLeida(a, l)).length; };
  const pintarInsignia = () => {
    const n = pendientes();
    botones.forEach(b => {
      let i = b.querySelector('.insignia');
      if (!n) { i?.remove(); } else {
        if (!i) { i = el('span', { class: 'insignia', 'aria-hidden': 'true' }); b.append(i); }
        i.textContent = n > 9 ? '9+' : String(n);
      }
      b.setAttribute('aria-label', n ? t('notif.sin_leer', { n }) : t('notif.titulo'));
    });
  };
  const pintarLista = () => {
    const l = leidas();
    marcar.hidden = !pendientes();
    if (!estado.usuario) {
      vaciar(lista, el('li', { class: 'notif-vacio' }, el('p', {}, t('notif.inicia')),
        el('button', { class: 'boton boton-principal', type: 'button', onclick: () => { cerrarPanel(); pedirAcceso(t('notif.pedir_acceso')); } }, t('btn.iniciar_sesion'))));
      return;
    }
    if (!avisos.length) {
      vaciar(lista, el('li', { class: 'notif-vacio' }, icono('campana', 'ico ico-grande'), el('p', {}, t('notif.vacio')),
        el('p', { class: 'nota' }, t('notif.vacio_nota')),
        el('a', { class: 'boton boton-borde', href: '#/calendario', onclick: cerrarPanel }, t('notif.ver_calendario'))));
      return;
    }
    vaciar(lista, avisos.map(a => el('li', {},
      el('a', { class: `notif-item${esLeida(a, l) ? '' : ' nueva'}${a.urgente ? ' urgente' : ''}`, href: a.href, onclick: () => { leer(a); cerrarPanel(); } },
        el('span', { class: 'notif-punto', 'aria-hidden': 'true' }),
        el('span', { class: 'notif-texto' }, el('strong', {}, a.titulo), el('span', {}, a.detalle))))));
  };
  // Marca un aviso como leído: los del servidor, en el servidor; los de eventos, en este navegador.
  const leer = a => {
    if (a.servidor) { a.leida = true; api.marcarAvisoLeido(a.servidor).catch(() => { a.leida = false; pintarInsignia(); }); }
    else { const l = leidas(); l.add(a.id); guardarLeidas(l); }
    pintarInsignia();
  };
  // Chaski: un aviso nuevo sin leer hace sonar la campana (no en la primera carga de cada cuenta).
  const sacudir = () => botones.forEach(b => { b.classList.remove('campana-suena'); void b.offsetWidth; b.classList.add('campana-suena'); });
  const refrescar = async (ev, silencioso = typeof Event !== 'undefined' && ev instanceof Event && ev.type === 'ly:avisos') => {
    const id = estado.usuario ? String(estado.usuario.id ?? estado.usuario.correo ?? '') : null;
    if (id !== dueno) { dueno = id; vistos = null; }
    avisos = await cargarAvisos();
    const r = avisosNuevos(avisos, vistos, a => esLeida(a, leidas()));
    vistos = r.vistos;
    pintarInsignia(); if (abierto) pintarLista();
    if (silencioso) return;
    // Las fiestas «fi:» suenan una vez por persona (aunque sea la primera carga); el resto, como siempre.
    const sonadas = leerSonadas();
    const fiNuevos = avisos.filter(a => a.id.startsWith('fi:') && !sonadas.has(a.id));
    const activo = !(typeof navigator !== 'undefined' && navigator.userActivation) || navigator.userActivation.hasBeenActive;
    const plan = planChaski({ otros: r.nuevos.filter(a => !a.id.startsWith('fi:')), fiNuevos, leida: a => esLeida(a, leidas()), activo });
    const anotar = ids => { if (ids.length) guardarSonadas(new Set([...leerSonadas(), ...ids])); };
    anotar(plan.guardar);
    // Suena el sonido de Chaski y vibra el dispositivo. Si el navegador bloquea el sonido (sin gesto previo), sonido.js lo deja pendiente
    // hasta el primer clic o tecla; los «fi:» se dan por anunciados cuando suena o cuando la persona lo silenció (así no se repiten cada minuto).
    if (plan.sonar || plan.esperar) {
      sacudir();
      const pendientes = fiNuevos.map(a => a.id);
      const ids = [...r.nuevos.filter(a => !a.id.startsWith('fi:')), ...fiNuevos].map(a => a.id);
      if (ids.some(id => !vibradas.has(id)) && vibrarAviso()) ids.forEach(id => vibradas.add(id));   // vibra aunque el sonido esté bloqueado o silenciado
      sonarChaski(t('notif.voz')).then(sono => { if (sono || !sonidoAvisoActivo()) anotar(pendientes); });
    }
  };
  // Polling suave: cada minuto, con la pestaña visible y sesión iniciada.
  setInterval(() => { if (!document.hidden && estado.usuario) refrescar(); }, 60000);
  botones.forEach(b => b.addEventListener('animationend', () => b.classList.remove('campana-suena')));

  const abrirPanel = async ev => {
    origen = ev?.currentTarget || botones[0];
    abierto = true;
    pintarSilencio();
    panel.hidden = velo.hidden = false;
    requestAnimationFrame(() => { panel.classList.add('abierto'); velo.classList.add('abierto'); });
    botones.forEach(b => b.setAttribute('aria-expanded', 'true'));
    pintarLista();
    cerrar.focus({ preventScroll: true });
    await refrescar();
  };
  function cerrarPanel() {
    if (!abierto) return;
    abierto = false;
    panel.classList.remove('abierto'); velo.classList.remove('abierto');
    botones.forEach(b => b.setAttribute('aria-expanded', 'false'));
    setTimeout(() => { if (!abierto) panel.hidden = velo.hidden = true; }, 220);
    origen?.focus({ preventScroll: true });
  }
  botones.forEach(b => { b.setAttribute('aria-expanded', 'false'); b.setAttribute('aria-controls', 'notif-panel'); b.addEventListener('click', ev => (abierto ? cerrarPanel() : abrirPanel(ev))); });
  cerrar.addEventListener('click', cerrarPanel);
  velo.addEventListener('click', cerrarPanel);
  document.addEventListener('keydown', ev => { if (ev.key === 'Escape' && abierto) cerrarPanel(); });
  marcar.addEventListener('click', async () => {
    const l = leidas();
    avisos.filter(a => !a.servidor).forEach(a => l.add(a.id));
    guardarLeidas(l);
    if (avisos.some(a => a.servidor && !a.leida)) {
      try { await api.marcarAvisosLeidos(); avisos.filter(a => a.servidor).forEach(a => { a.leida = true; }); } catch (e) { avisar(e.message); }
    }
    pintarInsignia(); pintarLista(); avisar(t('notif.marcado'));
  });
  window.addEventListener('hashchange', cerrarPanel);
  document.addEventListener('ly:avisos', refrescar);
  // Al cambiar de idioma se vuelven a escribir los textos fijos del panel y se recalculan los avisos.
  document.addEventListener('ly:idioma', () => {
    marcar.textContent = t('notif.marcar_todo');
    cerrar.setAttribute('aria-label', t('notif.cerrar'));
    pintarSilencio();
    panel.setAttribute('aria-label', t('notif.titulo'));
    titulo.textContent = t('notif.titulo');
    refrescar();
  });
  return refrescar;
}
