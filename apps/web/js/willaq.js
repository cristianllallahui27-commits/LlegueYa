// Willaq Uma: sabio guía flotante. Se presenta formalmente, recomienda con lo
// publicado en LlegueYa (lugares, fiestas y experiencias) y nunca desaparece:
// al cerrar la conversación queda como burbuja que se puede arrastrar.
import { api } from './api.js';
import { avisar, el, icono, vaciar } from './dom.js';
import { alCambiarSesion, estado, pedirAcceso } from './estado.js';
import { colocarPanel, hrefSeguro, limitarPosicion, saludoPorHora, tipoDeSaludo } from './util.js';
import { t } from './i18n.js';
import { guiaVista } from './guia.js';
import { IGUAL, OPCIONES_DIAS, OPCIONES_INTERESES, alternarInteres, datosPlan, etiquetaDias, etiquetaInteres, textoPlan } from './willaq-plan.js';
import { DURACION_GLOBO_MS, debeSaludarAlVolver, elegirClavePregunta, franjaDeHora, primerNombre, saludoReciente } from './willaq-saludo.js';

const CLAVE_POSICION = 'ly_willaq_posicion';
const CLAVE_REGISTRO = 'ly_willaq_registro';
const panel = () => document.getElementById('willaq-panel');
const burbujaBoton = () => document.getElementById('willaq-boton');
let presentado = false, saludando = null;

// ---------------------------------------------------------------- Globito de bienvenida
// Se detecta al cargar el módulo, antes de que app.js consuma «ly_saludo» y limpie «?estado=».
const AL_ENTRAR = (() => {
  try { return Boolean(sessionStorage.getItem('ly_saludo')) || new URLSearchParams(location.search).get('estado') === 'bienvenido'; } catch { return false; }
})();
let globo = null, globoTimer = null, saludoPendiente = AL_ENTRAR;
// Saludo de regreso (cuenta que ya había entrado): {franja, nombre, claveQ}; null = globito de presentación.
let globoRegreso = null, momentoGlobo = NaN, ultimaActividad = Date.now();

function ocultarGlobo() {
  clearTimeout(globoTimer);
  if (globo) { globo.hidden = true; globo.textContent = ''; }
  burbujaBoton()?.classList.remove('saludando');
}

// Cierre con la X o con Escape: el foco vuelve a la burbuja.
function cerrarGloboConFoco() {
  ocultarGlobo();
  burbujaBoton()?.focus({ preventScroll: true });
}

// Contenido del globito: la presentación de siempre, o el saludo por hora con pregunta y accesos rápidos.
function pintarGlobo() {
  vaciar(globo);
  globo.classList.toggle('con-chips', Boolean(globoRegreso));
  if (!globoRegreso) { globo.textContent = t('willaq.globo'); return; }
  const { franja, nombre, claveQ } = globoRegreso;
  const saludo = t('willaq.hola.formato', { saludo: t(`saludo.${franja}`), nombre: nombre ? t('willaq.hola.con_nombre', { nombre }) : '' });
  const abrirCon = clave => () => { ocultarGlobo(); preguntar(t(clave)); };
  globo.append(
    el('button', { class: 'globo-cerrar', type: 'button', 'aria-label': t('willaq.hola.cerrar'), onclick: cerrarGloboConFoco }, icono('cerrar', 'ico ico-mini')),
    el('p', { class: 'globo-saludo' }, saludo),
    el('p', { class: 'globo-pregunta' }, t(claveQ)),
    el('div', { class: 'globo-chips' },
      el('button', { class: 'chip', type: 'button', onclick: () => { ocultarGlobo(); planear(); } }, t('willaq.hola.chip_viaje')),
      el('button', { class: 'chip', type: 'button', onclick: abrirCon('willaq.sug4') }, t('willaq.hola.chip_fiesta')),
      el('button', { class: 'chip', type: 'button', onclick: abrirCon('willaq.hola.q_comer') }, t('willaq.hola.chip_comer'))));
}

// Si hay un diálogo abierto (guía de bienvenida), espera a que se cierre para que el globito se vea.
function mostrarGlobo(intentos = 0) {
  if (document.querySelector('dialog[open]') && intentos < 40) { setTimeout(() => mostrarGlobo(intentos + 1), 750); return; }
  const b = burbujaBoton();
  if (!globo || !b || document.body.classList.contains('con-puerta') || !panel().hidden) return;
  const r = b.getBoundingClientRect();
  pintarGlobo();
  globo.hidden = false;
  const aLaIzquierda = r.left + r.width / 2 < innerWidth / 2;
  globo.classList.toggle('a-la-izquierda', aLaIzquierda);
  Object.assign(globo.style, { bottom: `${Math.max(8, innerHeight - r.top + 12)}px`, top: 'auto',
    left: aLaIzquierda ? `${Math.max(8, r.left)}px` : 'auto', right: aLaIzquierda ? 'auto' : `${Math.max(8, innerWidth - r.right)}px` });
  b.classList.add('saludando');
  clearTimeout(globoTimer);
  globoTimer = setTimeout(ocultarGlobo, globoRegreso ? DURACION_GLOBO_MS : 5000);
  momentoGlobo = Date.now();
}

// Con la guía de bienvenida por abrirse, el globito espera a que se cierre (tope de 15 s si no llega a abrirse).
function programarGlobo(u) {
  if (guiaVista(u)) { setTimeout(() => mostrarGlobo(), 700); return; }
  let hecho = false;
  const ir = () => { if (hecho) return; hecho = true; clearTimeout(tope); document.removeEventListener('ly:guia-cerrada', alCerrar); setTimeout(() => mostrarGlobo(), 400); };
  const alCerrar = () => ir();
  const tope = setTimeout(ir, 15000);
  document.addEventListener('ly:guia-cerrada', alCerrar);
}

// Al entrar (registro, inicio de sesión o Google) o la primera vez que esta cuenta ve la app.
function evaluarGlobo() {
  const u = estado.usuario;
  if (!u || !globo) return;
  const llave = `ly:willaq-presentado:${u.id ?? u.correo ?? u.nombre}`;
  let nuevo = false;
  try { nuevo = !localStorage.getItem(llave); localStorage.setItem(llave, '1'); } catch { /* sin almacenamiento */ }
  if (nuevo) { saludoPendiente = false; globoRegreso = null; programarGlobo(u); }
  else if (saludoPendiente) { saludoPendiente = false; prepararSaludoRegreso(u); programarGlobo(u); }
}

// Cuenta recurrente: saludo por franja con el primer nombre y una pregunta al azar de esa franja.
function prepararSaludoRegreso(u) {
  const franja = franjaDeHora(new Date());
  globoRegreso = { franja, nombre: primerNombre(u), claveQ: elegirClavePregunta(franja) };
}

// Al volver a la pestaña tras más de 6 h sin actividad, un saludo breve (sin molestar si ya hay algo abierto).
function alVolverALaPestana() {
  if (document.visibilityState !== 'visible') return;
  const ahora = Date.now();
  const toca = debeSaludarAlVolver(ultimaActividad, ahora);
  ultimaActividad = ahora;
  if (!toca || !estado.usuario || !panel().hidden || !globo.hidden) return;
  prepararSaludoRegreso(estado.usuario);
  programarGlobo(estado.usuario);
}

// ---------------------------------------------------------------- Conversación
function lista() { return panel().querySelector('[data-willaq-mensajes]'); }

function mensaje(clase, ...hijos) {
  const b = el('div', { class: `burbuja ${clase}` }, ...hijos);
  lista().append(b);
  lista().scrollTop = lista().scrollHeight;
  return b;
}

function sugerencias(items, acciones) {
  // «Arma mi viaje de 2 días» (willaq.sug1) abre las preguntas guiadas en vez de mandar un plan fijo.
  const alPulsar = (s, n) => (acciones?.[n] === 'plan' || s === t('willaq.sug1') ? planear() : preguntar(s));
  vaciar(panel().querySelector('[data-willaq-sugerencias]'),
    (items || []).slice(0, 4).map((s, n) => el('button', { class: 'chip', type: 'button', onclick: () => alPulsar(s, n) }, s)));
}

function citas(experiencias) {
  if (!experiencias || !experiencias.length) return null;
  return el('div', { class: 'citas' }, experiencias.map(e => el('figure', { class: 'cita' },
    el('blockquote', {}, `«${e.texto}»`),
    el('figcaption', {}, t('willaq.viajero_comunidad', { autor: e.autor }), e.lugar_slug ? [' · ', el('a', { href: `#/lugar/${e.lugar_slug}` }, t('willaq.ver_lugar'))] : null))));
}

function tarjetaPlan(plan) {
  if (!plan) return null;
  const aceptar = el('button', { class: 'boton boton-principal', type: 'button' }, t('willaq.aceptar_plan'));
  aceptar.addEventListener('click', async () => {
    if (!estado.usuario) { pedirAcceso(t('willaq.pedir_guardar_plan')); return; }
    aceptar.disabled = true;
    try {
      await api.aceptarViaje(plan);
      aceptar.textContent = t('willaq.plan_aceptado');
      avisar(t('willaq.viaje_guardado'));
      mensaje('bot', el('p', {}, t('willaq.listo_plan')),
        el('div', { class: 'enlaces' }, el('a', { href: '#/mi-espacio?pestana=viaje' }, t('willaq.ver_viaje'))));
    } catch (e) { aceptar.disabled = false; avisar(e.message); }
  });
  return el('div', { class: 'plan-viaje' },
    el('h4', {}, plan.titulo),
    el('ol', {}, plan.dias.map(d => el('li', {},
      el('strong', {}, `${t('dia.n', { n: d.numero })} · ${d.titulo}`),
      d.lugares.length
        ? el('ul', {}, d.lugares.map(l => el('li', {}, el('a', { href: `#/lugar/${l.slug}` }, l.nombre))))
        : el('p', {}, d.nota || t('willaq.dia_libre'))))),
    el('div', { class: 'plan-acciones' }, aceptar,
      el('button', { class: 'boton boton-borde', type: 'button', onclick: () => planear() }, t('willaq.pedir_otro'))));
}

// Las fuentes vienen de datos: solo se enlazan si el esquema es seguro; si no, se muestra el nombre sin enlace.
function fuentes(lista) {
  if (!lista || !lista.length) return null;
  return el('p', { class: 'fuente' }, `${t('evento.fuente')} `, lista.map(f => {
    const href = hrefSeguro(f.url);
    if (!href) return el('span', {}, f.nombre);
    return el('a', { href, ...(href.startsWith('http') ? { target: '_blank', rel: 'noopener noreferrer' } : {}) }, f.nombre);
  }));
}

function respuesta(r) {
  mensaje('bot',
    r.parrafos.map(p => el('p', {}, p)),
    tarjetaPlan(r.plan),
    citas(r.experiencias),
    r.lugares.length ? el('div', { class: 'enlaces' }, r.lugares.map(l => el('a', { href: `#/lugar/${l.slug}` }, l.nombre))) : null,
    r.eventos.length ? el('div', { class: 'enlaces' }, el('a', { href: '#/calendario' }, t('notif.ver_calendario'))) : null,
    r.requiere_sesion ? el('p', {}, el('button', { class: 'boton boton-texto', type: 'button', onclick: () => pedirAcceso(t('willaq.pedir_ficha')) }, t('btn.iniciar_sesion'))) : null,
    r.dato_general ? el('p', { class: 'dato-general' }, t('willaq.dato_general')) : null,
    fuentes(r.fuentes),
    r.redactado_con_ia ? el('p', { class: 'marca-ia' }, t('willaq.ia')) : null);
  sugerencias(r.sugerencias, r.acciones);
}

function leerRegistro() {
  try { return JSON.parse(localStorage.getItem(CLAVE_REGISTRO)); } catch { return null; }
}

function anotarConversacion() {
  try {
    const r = leerRegistro() || { primera: Date.now() };
    localStorage.setItem(CLAVE_REGISTRO, JSON.stringify({ ...r, ultima: Date.now() }));
  } catch { /* sin almacenamiento: se presentará de nuevo, sin romper nada */ }
}

// Primera vez: presentación completa. Regreso: saludo según la hora. Charla seguida: nada.
async function saludar() {
  presentado = true;
  const ahora = new Date();
  const tipo = tipoDeSaludo(leerRegistro(), ahora);
  anotarConversacion();
  if (tipo === 'presentacion') return presentarse();
  if (tipo === 'regreso') {
    const n = primerNombre(estado.usuario);
    const nombre = n ? `, ${n}` : '';
    // Si el globito acaba de saludar, el chat no repite el saludo.
    if (!saludoReciente(momentoGlobo, ahora.getTime())) {
      mensaje('bot saludo', el('p', {}, t('willaq.regreso', { saludo: saludoPorHora(ahora), nombre })),
        el('p', {}, t('willaq.seguimos')));
    }
  }
  sugerencias([t('willaq.sug1'), t('willaq.sug2'), t('willaq.sug4')]);
}

async function presentarse() {
  // El servidor devuelve la presentación en el idioma pedido; sin respuesta, un texto breve de la interfaz.
  let p = null;
  try { p = await api.presentacionWillaq(); } catch { p = null; }
  const parrafos = p ? p.parrafos : [t('willaq.pres.p0')];
  const n = primerNombre(estado.usuario);
  const saludo = globoRegreso && saludoReciente(momentoGlobo, Date.now()) ? ''
    : t('willaq.pres.saludo', { saludo: saludoPorHora(new Date()), nombre: n ? `, ${n}` : '' });
  lista().append(el('article', { class: 'presentacion' },
    el('img', { src: 'img/asistente-inca.png', alt: t('willaq.retrato'), width: 96, height: 96 }),
    saludo ? el('p', { class: 'presentacion-saludo' }, saludo) : null,
    el('h3', {}, t('willaq.soy')),
    el('p', { class: 'presentacion-rol' }, t('willaq.rol')),
    parrafos.slice(1).map(texto => el('p', {}, texto)),
    el('ul', { class: 'presentacion-bases', 'aria-label': t('willaq.se_basa') },
      el('li', {}, icono('pin', 'ico ico-mini'), t('willaq.base1')),
      el('li', {}, icono('calendario', 'ico ico-mini'), t('willaq.base2')),
      el('li', {}, icono('comentario', 'ico ico-mini'), t('willaq.base3')))));
  sugerencias(p ? p.sugerencias : [t('willaq.sug2')], p?.acciones);
}

// Conversar con Willaq Uma requiere cuenta, igual que comentar o publicar.
function actualizarAcceso() {
  const form = panel().querySelector('[data-willaq-form]');
  const input = form.elements.texto;
  const conCuenta = Boolean(estado.usuario);
  input.disabled = !conCuenta;
  form.querySelector('button[type="submit"]').disabled = !conCuenta;
  input.placeholder = conCuenta ? t('willaq.placeholder') : t('willaq.placeholder_sin');
  let aviso = panel().querySelector('[data-willaq-acceso]');
  if (conCuenta) { if (aviso) aviso.remove(); return; }
  if (!aviso) {
    aviso = el('div', { class: 'willaq-acceso', 'data-willaq-acceso': '' },
      el('p', {}, t('willaq.acceso_texto')),
      el('button', { class: 'boton boton-principal', type: 'button', onclick: () => pedirAcceso(t('willaq.pedir_conversar')) }, t('btn.iniciar_sesion')));
    form.before(aviso);
  }
}

// Conversación guiada: Willaq pregunta los días y los gustos antes de armar el plan (todo con claves, en cualquier idioma).
export async function planear() {
  abrir();
  if (!estado.usuario) { pedirAcceso(t('willaq.pedir_conversar')); return; }
  if (saludando) { await saludando; saludando = null; }
  anotarConversacion();
  vaciar(panel().querySelector('[data-willaq-sugerencias]'));
  cerrarGruposAnteriores();
  const grupo = el('div', { class: 'willaq-opciones', role: 'group', 'aria-label': t('willaq.plan.grupo_dias') },
    OPCIONES_DIAS.map(n => el('button', { class: 'chip', type: 'button', onclick: () => elegirDias(n, grupo) }, etiquetaDias(n))));
  mensaje('bot', el('p', {}, t('willaq.plan.preg_dias')), grupo);
  grupo.querySelector('button').focus({ preventScroll: true });
}

// Un plan nuevo deja inactivas las preguntas de planes anteriores.
function cerrarGruposAnteriores() {
  for (const g of lista().querySelectorAll('.willaq-opciones')) {
    g.setAttribute('data-usado', '');
    for (const b of g.querySelectorAll('button')) b.disabled = true;
  }
}

function elegirDias(n, grupo) {
  if (grupo.hasAttribute('data-usado')) return;
  grupo.setAttribute('data-usado', '');
  for (const b of grupo.querySelectorAll('button')) b.disabled = true;
  mensaje('yo', el('p', {}, etiquetaDias(n)));
  let seleccion = [];
  const botones = [IGUAL, ...OPCIONES_INTERESES].map(id => {
    const b = el('button', { class: 'chip', type: 'button', 'aria-pressed': 'false', 'data-interes': id,
      onclick: () => { seleccion = alternarInteres(seleccion, id); pintar(); } }, etiquetaInteres(id));
    return b;
  });
  const pintar = () => { for (const b of botones) b.setAttribute('aria-pressed', String(seleccion.includes(b.dataset.interes))); };
  const armar = el('button', { class: 'boton boton-principal', type: 'button', onclick: () => {
    if (opciones.hasAttribute('data-usado')) return;
    opciones.setAttribute('data-usado', '');
    for (const b of [...botones, armar]) b.disabled = true;
    preguntar(textoPlan(n, seleccion), datosPlan(n, seleccion));
  } }, t('willaq.plan.armar'));
  const opciones = el('div', { class: 'willaq-opciones', role: 'group', 'aria-label': t('willaq.plan.grupo_gustos') }, botones, armar);
  mensaje('bot', el('p', {}, t('willaq.plan.preg_gustos')), opciones);
  botones[1].focus({ preventScroll: true });
}

export async function preguntar(texto, extra) {
  abrir();
  texto = String(texto || '').trim().slice(0, 500);
  if (!texto) return;
  if (!estado.usuario) { pedirAcceso(t('willaq.pedir_conversar')); return; }
  // Si el chat se acaba de abrir, la presentación o el saludo van antes que la pregunta.
  if (saludando) { await saludando; saludando = null; }
  mensaje('yo', el('p', {}, texto));
  anotarConversacion();
  const pensando = mensaje('bot pensando', el('p', {}, t('willaq.pensando')));
  try {
    const r = await api.preguntar(texto, extra);
    pensando.remove();
    respuesta(r);
  } catch (e) {
    pensando.remove();
    mensaje('bot', el('p', {}, e.message));
  }
}

// ---------------------------------------------------------------- Burbuja arrastrable
function guardarPosicion(x, y) {
  try { localStorage.setItem(CLAVE_POSICION, JSON.stringify({ x, y })); } catch { /* sin almacenamiento */ }
}

function leerPosicion() {
  try {
    const p = JSON.parse(localStorage.getItem(CLAVE_POSICION));
    if (p && Number.isFinite(p.x) && Number.isFinite(p.y)) return p;
  } catch { /* posición inválida */ }
  return null;
}

function ponerBurbuja(x, y) {
  const b = burbujaBoton();
  b.classList.remove('esquina');
  const r = b.getBoundingClientRect();
  const p = limitarPosicion(x, y, r.width || 64, r.height || 64, innerWidth, innerHeight, innerWidth < 720 ? 76 : 12);
  b.style.left = `${p.x}px`;
  b.style.top = `${p.y}px`;
  b.classList.toggle('a-la-izquierda', p.x + (r.width || 64) / 2 < innerWidth / 2);
  if (!panel().hidden) ubicarPanel();
  return p;
}

function ubicarPanel() {
  const r = burbujaBoton().getBoundingClientRect();
  const p = colocarPanel(r, innerWidth, innerHeight);
  Object.assign(panel().style, { left: `${p.left}px`, top: `${p.top}px`, width: `${p.ancho}px`, height: `${p.alto}px` });
}

function hacerArrastrable() {
  const b = burbujaBoton();
  let inicio = null, movido = false;
  b.addEventListener('pointerdown', ev => {
    const r = b.getBoundingClientRect();
    inicio = { x: ev.clientX, y: ev.clientY, dx: ev.clientX - r.left, dy: ev.clientY - r.top };
    movido = false;
    b.setPointerCapture(ev.pointerId);
  });
  b.addEventListener('pointermove', ev => {
    if (!inicio) return;
    if (!movido && Math.hypot(ev.clientX - inicio.x, ev.clientY - inicio.y) < 6) return;
    movido = true;
    b.classList.add('arrastrando');
    ponerBurbuja(ev.clientX - inicio.dx, ev.clientY - inicio.dy);
  });
  const soltar = () => {
    if (!inicio) return;
    inicio = null;
    b.classList.remove('arrastrando');
    if (movido) {
      const r = b.getBoundingClientRect();
      guardarPosicion(r.left, r.top);
    }
  };
  b.addEventListener('pointerup', soltar);
  b.addEventListener('pointercancel', soltar);
  // Un arrastre no debe abrir la conversación; un toque o Enter sí.
  b.addEventListener('click', ev => {
    if (movido) { movido = false; ev.preventDefault(); return; }
    panel().hidden ? abrir() : cerrar();
  });
  // Teclado: flechas mueven la burbuja (accesible sin ratón).
  b.addEventListener('keydown', ev => {
    const pasos = { ArrowLeft: [-24, 0], ArrowRight: [24, 0], ArrowUp: [0, -24], ArrowDown: [0, 24] }[ev.key];
    if (!pasos) return;
    ev.preventDefault();
    const r = b.getBoundingClientRect();
    const p = ponerBurbuja(r.left + pasos[0], r.top + pasos[1]);
    guardarPosicion(p.x, p.y);
  });
  window.addEventListener('resize', () => {
    if (b.classList.contains('esquina')) { if (!panel().hidden) ubicarPanel(); return; }
    const r = b.getBoundingClientRect();
    ponerBurbuja(r.left, r.top);
  });
}

// ---------------------------------------------------------------- Abrir / cerrar
export function abrir() {
  ocultarGlobo();
  const p = panel();
  p.hidden = false;
  ubicarPanel();
  burbujaBoton().setAttribute('aria-expanded', 'true');
  burbujaBoton().classList.add('abierta');
  if (!presentado) saludando = saludar();
  actualizarAcceso();
  if (estado.usuario) p.querySelector('input').focus({ preventScroll: true });
}

export function cerrar() {
  panel().hidden = true;
  const b = burbujaBoton();
  b.setAttribute('aria-expanded', 'false');
  b.classList.remove('abierta');
  b.classList.remove('vuelve');
  void b.offsetWidth;          // reinicia la animación de «vuelta a burbuja»
  b.classList.add('vuelve');
  b.focus({ preventScroll: true });
}

export function iniciarWillaq() {
  globo = el('div', { class: 'willaq-globo', role: 'status', 'aria-live': 'polite', hidden: true,
    onclick: () => { if (!globo.classList.contains('con-chips')) ocultarGlobo(); } });
  // Si la persona interactúa con el saludo (ratón, toque o teclado), ya no se cierra solo.
  for (const ev of ['pointerenter', 'focusin', 'pointerdown']) globo.addEventListener(ev, () => { if (globoRegreso) clearTimeout(globoTimer); });
  for (const ev of ['pointerdown', 'keydown']) document.addEventListener(ev, () => { ultimaActividad = Date.now(); }, { passive: true });
  document.addEventListener('visibilitychange', alVolverALaPestana);
  document.body.append(globo);
  alCambiarSesion(evaluarGlobo);
  // Si se abre un diálogo con el globito a la vista, se oculta y vuelve cuando no haya ninguno abierto.
  new MutationObserver(() => {
    if (!globo.hidden && document.querySelector('dialog[open]')) { ocultarGlobo(); setTimeout(() => mostrarGlobo(), 500); }
  }).observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['open'] });
  burbujaBoton().addEventListener('pointerdown', ocultarGlobo);
  // Sin posición guardada, la burbuja vive en la esquina inferior derecha (CSS),
  // así queda bien aunque la página cargue oculta o con tamaño cero.
  const guardada = leerPosicion();
  if (guardada && innerWidth > 0) ponerBurbuja(guardada.x, guardada.y);
  else burbujaBoton().classList.add('esquina');
  hacerArrastrable();
  panel().querySelector('[data-cerrar-willaq]').addEventListener('click', cerrar);
  panel().querySelector('[data-willaq-form]').addEventListener('submit', ev => {
    ev.preventDefault();
    const input = ev.target.elements.texto;
    preguntar(input.value);
    input.value = '';
  });
  document.addEventListener('willaq:preguntar', ev => preguntar(ev.detail));
  document.addEventListener('willaq:plan', () => planear());
  alCambiarSesion(() => { if (!panel().hidden) actualizarAcceso(); });
  // Al cambiar de idioma se renueva lo fijo del panel, se borran los mensajes (replaceChildren) y se vuelve a pedir la presentación en el idioma nuevo.
  document.addEventListener('ly:idioma', () => {
    actualizarAcceso();
    lista().replaceChildren();
    vaciar(panel().querySelector('[data-willaq-sugerencias]'));
    presentado = false;
    if (!panel().hidden) { presentado = true; presentarse(); }
  });
  document.addEventListener('keydown', ev => {
    if (ev.key !== 'Escape') return;
    if (!panel().hidden) cerrar();
    else if (!globo.hidden) cerrarGloboConFoco();
  });
}
