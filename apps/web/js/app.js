// Arranque de la web de LlegueYa: rutas, cuenta, publicar y comentarios.
import { api } from './api.js';
import { avatar, error, postViajero, vacio } from './componentes.js';
import { avisar, el, icono, vaciar } from './dom.js';
import { alCambiarSesion, cargarSesion, cuentasActivas, estado, pedirAcceso } from './estado.js';
import * as acceso from './acceso.js';
import { leerRuta, mensajeEstadoAcceso, partesFecha, tiempoRelativo } from './util.js';
import { prepararParaSubir } from './imagen.js';
import { elegirIdioma, iniciarSelectorIdioma } from './idioma-ui.js';
import { iniciarIdioma, t } from './i18n.js';
import { abrir as abrirWillaq, iniciarWillaq } from './willaq.js';
import * as inicio from './vistas/inicio.js';
import * as explorar from './vistas/explorar.js';
import * as mapa from './vistas/mapa.js';
import * as calendario from './vistas/calendario.js';
import * as lugar from './vistas/lugar.js';
import * as perfil from './vistas/perfil.js';
import * as admin from './vistas/admin.js';
import { confirmar } from './confirmar.js';
import { montarPerfil, pintarPerfil } from './perfilmenu.js';
import { montarGuardia, revalidarSesion } from './guardia.js';
import * as servicios from './vistas/servicios.js';
import * as legal from './vistas/legal.js';
import * as terminales from './vistas/terminales.js';
import { montarCampanita } from './notificaciones.js';
import { montarNavAnimada } from './navanimada.js';
import { esInicioDeSesion, sonarEntrada } from './sonido.js';
import { mostrarGuiaSiEsNueva } from './guia.js';
import { abrirPuerta, cerrarPuerta, debeMostrarse, prepararPuerta, puertaActiva, volverDeLegal } from './puerta.js';

const VISTAS = { inicio, explorar, mapa, terminales, calendario, servicios, lugar, 'mi-espacio': perfil, admin, legal };
const ctx = { favoritos: new Set(), lugares: new Map(), abrirComentarios, abrirReporte: acceso.abrirReporte };
const $ = id => document.getElementById(id);

// ---------------------------------------------------------------- Rutas
async function navegar() {
  const ruta = leerRuta(location.hash);
  document.querySelectorAll('[data-ruta]').forEach(a => {
    if (a.dataset.ruta === ruta.vista) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
  });
  const vista = $('vista');
  // Sin sesión solo se ve la puerta de acceso (y, si se pide, la página de privacidad y términos).
  if (puertaActiva()) {
    if (ruta.vista === 'legal' && document.body.classList.contains('puerta-legal')) {
      await legal.render(vista, ruta, ctx);
      vista.prepend(el('button', { class: 'boton boton-principal', type: 'button', onclick: () => { volverDeLegal(); abrirPuerta(); } }, t('app.volver_entrar')));
      return;
    }
    document.body.classList.remove('puerta-legal');
    if (!$('dialogo-acceso').open) abrirPuerta();
    return;
  }
  if (ruta.vista === 'willaq-uma') {
    vaciar(vista, el('section', {}, el('h1', { class: 'titulo-vista' }, 'Willaq Uma'),
      el('p', { class: 'bajada' }, t('willaq.vista_bajada')),
      el('p', { class: 'nota' }, t('willaq.vista_nota')),
      el('img', { src: 'img/asistente-inca.png', alt: t('willaq.vista_alt'), width: 180, height: 180 }),
      el('p', {}, el('button', { class: 'boton boton-secundario', type: 'button', onclick: abrirWillaq }, icono('chat'), t('willaq.conversar')))));
    abrirWillaq();
    return;
  }
  window.scrollTo({ top: 0 });
  try {
    if (ruta.vista === 'admin') await revalidarSesion();
    await VISTAS[ruta.vista].render(vista, ruta, ctx);
  } catch (e) {
    vaciar(vista, error(t('app.error_seccion')));
    console.error(e);
  }
}

// ---------------------------------------------------------------- Cuenta (columna lateral)
function pintarCuenta() {
  const u = estado.usuario;
  document.querySelectorAll('.solo-admin').forEach(n => { n.hidden = !(u && u.admin); });
  pintarPerfil();
}


async function cargarFavoritos() {
  ctx.favoritos.clear();
  if (!estado.usuario) return;
  try { (await api.favoritos()).items.forEach(l => ctx.favoritos.add(l.slug)); } catch { /* sin favoritos */ }
}

// ---------------------------------------------------------------- Publicar
function prepararCrear() {
  const dialogo = $('dialogo-crear'), form = $('form-crear'), archivo = $('crear-foto');
  const vistaPrevia = $('crear-vista-previa'), textoFoto = $('crear-foto-texto'), estadoForm = $('crear-estado');
  const selector = $('crear-lugar');
  let url = null;

  const abrir = (detalle = {}) => {
    if (!estado.usuario) { pedirAcceso(t('app.pedir_compartir')); return; }
    vaciar(selector, el('option', { value: '' }, t('crear.sin_lugar')), [...ctx.lugares.values()].map(l => el('option', { value: l.slug }, l.nombre)));
    selector.value = detalle.lugar || '';
    estadoForm.textContent = '';
    dialogo.showModal();
  };
  document.querySelectorAll('[data-accion="crear"]').forEach(b => b.addEventListener('click', () => abrir()));
  document.addEventListener('ly:crear', ev => abrir(ev.detail || {}));

  let fotoLista = null, turno = 0;   // fotoLista: la foto ya reducida que se enviará
  const quitarFoto = () => { fotoLista = null; archivo.value = ''; vistaPrevia.hidden = true; textoFoto.hidden = false; };
  archivo.addEventListener('change', async () => {
    const f = archivo.files[0];
    const mio = ++turno;
    if (url) { URL.revokeObjectURL(url); url = null; }
    fotoLista = null;
    if (!f) { quitarFoto(); estadoForm.textContent = ''; return; }
    estadoForm.textContent = t('foto.preparando');
    try {
      const lista = await prepararParaSubir(f);
      if (mio !== turno) return;
      fotoLista = lista; estadoForm.textContent = '';
      url = URL.createObjectURL(lista); vistaPrevia.src = url; vistaPrevia.hidden = false; textoFoto.hidden = true;
    } catch (e) {
      if (mio !== turno) return;
      estadoForm.textContent = e.message; quitarFoto();
    }
  });

  form.addEventListener('submit', async ev => {
    ev.preventDefault();
    const datos = new FormData(form);
    if (archivo.files[0] && !fotoLista) { estadoForm.textContent = estadoForm.textContent || t('foto.preparando'); return; }
    if (fotoLista) datos.set('foto', fotoLista, fotoLista.name); else datos.delete('foto');
    if (!String(datos.get('texto') || '').trim() && !fotoLista) { estadoForm.textContent = t('crear.escribe_algo'); return; }
    if (!(await confirmar({ titulo: t('crear.conf_titulo'), mensaje: t('crear.conf_msg'), aceptar: t('btn.publicar') }))) return;
    const enviar = form.querySelector('button[type="submit"]');
    enviar.disabled = true; estadoForm.textContent = t('crear.publicando');
    try {
      const p = await api.publicar(datos);
      form.reset(); fotoLista = null; vistaPrevia.hidden = true; textoFoto.hidden = false;
      dialogo.close();
      avisar(p.estado === 'en_revision' ? t('crear.publicado_revision') : t('crear.publicado'));
      // Aparece al instante: si ya estás en Inicio se inserta arriba del muro (sin esperar otra carga).
      const muro = (location.hash === '#/inicio' || !location.hash) ? document.querySelector('#vista .muro') : null;
      if (muro && muro.querySelector('.post') && p && p.id && p.autor) muro.prepend(postViajero(p, { alComentar: abrirComentarios, alReportar: acceso.abrirReporte, lugares: ctx.lugares }));
      else if (location.hash === '#/inicio' || !location.hash) navegar();
      else location.hash = '#/inicio';
    } catch (e) {
      estadoForm.textContent = e.message;
      if (e.requiereSesion) { dialogo.close(); pedirAcceso(); }
    } finally { enviar.disabled = false; }
  });
}

// ---------------------------------------------------------------- Comentarios
let comentarioActual = null;
async function abrirComentarios(publicacion, alActualizar) {
  comentarioActual = { publicacion, alActualizar, padre: null };
  const dialogo = $('dialogo-comentarios');
  $('comentario-respondiendo').hidden = true;
  // Leer comentarios es libre; escribir exige cuenta.
  const form = $('form-comentario');
  form.hidden = !estado.usuario;
  let invitacion = $('comentario-invitacion');
  if (!estado.usuario && !invitacion) {
    invitacion = el('div', { id: 'comentario-invitacion', class: 'form-comentario' },
      el('p', { class: 'nota' }, t('com.inicia')),
      el('button', { class: 'boton boton-secundario', type: 'button', onclick: () => { dialogo.close(); pedirAcceso(t('com.pedir')); } }, t('btn.iniciar_sesion')));
    form.after(invitacion);
  }
  if (invitacion) invitacion.hidden = Boolean(estado.usuario);
  if (!dialogo.open) dialogo.showModal();
  await pintarComentarios();
}

async function pintarComentarios() {
  const lista = $('comentarios-lista');
  vaciar(lista, el('p', { class: 'cargando' }, t('com.cargando')));
  try {
    const { items } = await api.comentarios(comentarioActual.publicacion.id);
    comentarioActual.alActualizar && comentarioActual.alActualizar(items.length);
    if (!items.length) { vaciar(lista, vacio(t('com.sin'), t('com.sin_texto'))); return; }
    vaciar(lista, items.map(c => {
      let total = c.likes;
      const meGusta = el('button', { type: 'button', 'aria-pressed': String(c.me_gusta) }, total ? t('com.me_gusta_n', { n: total }) : t('com.me_gusta'));
      meGusta.addEventListener('click', async () => {
        if (!estado.usuario) { pedirAcceso(t('com.pedir_like')); return; }
        const activo = meGusta.getAttribute('aria-pressed') !== 'true';
        try {
          const r = await api.like('comentario', c.id, activo);
          total = r.likes; meGusta.setAttribute('aria-pressed', String(activo));
          meGusta.textContent = total ? t('com.me_gusta_n', { n: total }) : t('com.me_gusta');
        } catch (e) { avisar(e.message); }
      });
      const responder = c.profundidad < 3 ? el('button', { type: 'button', onclick: () => {
        comentarioActual.padre = c.id;
        const aviso = $('comentario-respondiendo');
        aviso.textContent = t('com.respondiendo', { nombre: c.autor.nombre }); aviso.hidden = false;
        $('comentario-texto').focus();
      } }, t('com.responder')) : null;
      const eliminar = c.puede_borrar ? el('button', { class: 'comentario-eliminar', type: 'button', onclick: async ev => {
        if (!(await confirmar({ titulo: t('com.eliminar'), mensaje: t('com.eliminar_msg'), aceptar: t('com.eliminar'), peligro: true }))) return;
        ev.target.disabled = true;
        try { await api.eliminarComentario(c.id); avisar(t('com.eliminado')); await pintarComentarios(); }
        catch (e) { ev.target.disabled = false; avisar(e.message); }
      } }, t('com.eliminar')) : null;
      const reportar = !c.es_mio ? el('button', { type: 'button', onclick: () => reportarComentario(c) }, t('com.reportar')) : null;
      return el('div', { class: `comentario${c.profundidad ? ' respuesta' : ''}` }, avatar(c.autor),
        el('div', {}, el('p', {}, el('strong', {}, c.autor.nombre), ' ', c.texto),
          el('div', { class: 'comentario-meta' }, el('time', { datetime: c.creado_en }, tiempoRelativo(c.creado_en)),
            c.estado === 'en_revision' ? el('span', {}, t('com.en_revision')) : null, meGusta, responder, reportar, eliminar)));
    }));
  } catch (e) { vaciar(lista, error(e.message, pintarComentarios)); }
}

// Reportar un comentario ajeno: mismo selector de motivos que las publicaciones, con confirmación antes de enviar.
let motivosComentario = null;
async function reportarComentario(c) {
  if (!estado.usuario) { pedirAcceso(t('acc.reportar_pedir')); return; }
  try { motivosComentario = motivosComentario || (await api.motivosReporte()).motivos; } catch (e) { avisar(e.message); return; }
  const detalle = el('textarea', { id: 'rc-detalle', name: 'detalle', rows: 3, maxlength: 600 });
  const nota = el('p', { class: 'nota', role: 'status' });
  const form = el('form', { method: 'dialog' },
    el('header', { class: 'dialogo-cabecera' }, el('h2', { id: 'rc-titulo' }, t('com.reportar_titulo')),
      el('button', { type: 'button', class: 'boton-icono', 'aria-label': t('btn.cerrar'), 'data-cerrar': '' }, icono('cerrar'))),
    el('div', { class: 'dialogo-cuerpo' },
      el('p', { class: 'nota' }, t('rep.nota')),
      el('fieldset', { class: 'motivos' }, el('legend', { class: 'etiqueta' }, t('com.reportar_pregunta')),
        el('div', {}, motivosComentario.map((m, i) => el('label', { class: 'casilla' },
          el('input', { type: 'radio', name: 'motivo', value: m, required: true, checked: i === 0 || null }), m)))),
      el('label', { class: 'etiqueta', for: 'rc-detalle' }, t('rep.detalle')), detalle, nota,
      el('button', { class: 'boton boton-principal', type: 'submit' }, t('rep.enviar'))));
  const d = el('dialog', { class: 'dialogo dialogo-reporte', 'aria-labelledby': 'rc-titulo' }, form);
  const cerrar = () => { d.close(); d.remove(); };
  form.querySelector('[data-cerrar]').addEventListener('click', cerrar);
  d.addEventListener('cancel', ev => { ev.preventDefault(); cerrar(); });
  form.addEventListener('submit', async ev => {
    ev.preventDefault();
    const motivo = new FormData(form).get('motivo');
    if (!(await confirmar({ titulo: t('com.reportar_titulo'), mensaje: t('com.reportar_msg', { motivo }), aceptar: t('rep.enviar') }))) return;
    try { await api.reportarComentario(c.id, motivo, detalle.value.trim()); cerrar(); avisar(t('com.reportado')); }
    catch (e) { nota.textContent = e.message; }
  });
  document.body.append(d);
  d.showModal();
}

function prepararComentarios() {
  $('form-comentario').addEventListener('submit', async ev => {
    ev.preventDefault();
    if (!estado.usuario) { pedirAcceso(t('com.pedir')); return; }
    const input = $('comentario-texto');
    try {
      await api.comentar(comentarioActual.publicacion.id, input.value, comentarioActual.padre);
      input.value = ''; comentarioActual.padre = null; $('comentario-respondiendo').hidden = true;
      await pintarComentarios();
    } catch (e) { avisar(e.message); }
  });
}

// ---------------------------------------------------------------- Inicio
function prepararDialogos() {
  document.querySelectorAll('dialog').forEach(d => {
    d.querySelectorAll('[data-cerrar]').forEach(b => b.addEventListener('click', () => d.close()));
    d.addEventListener('click', ev => { if (ev.target === d && !(d.id === 'dialogo-acceso' && puertaActiva())) d.close(); });
  });
}

// Cambiar de idioma: se repinta lo que ya está en pantalla sin recargar ni tocar la sesión.
function alCambiarIdioma() {
  pintarCuenta();
  if (puertaActiva()) {
    // La puerta no tiene vista: se vuelven a escribir los textos del acceso.
    acceso.repintarAcceso();
    return;
  }
  document.querySelector('#crear-lugar option[value=""]')?.replaceChildren(t('crear.sin_lugar'));
  navegar();
  if ($('dialogo-comentarios').open && comentarioActual) pintarComentarios();
}

export async function iniciar() {
  // Idioma: el guardado o el del navegador. La primera vez se pide elegir uno antes de mostrar la puerta.
  const idiomaInicial = iniciarIdioma();
  iniciarSelectorIdioma();
  if (!idiomaInicial.guardado) await elegirIdioma({ primera: true });
  document.addEventListener('ly:idioma', alCambiarIdioma);
  const estadoUrl = new URLSearchParams(location.search).get('estado');
  if (estadoUrl) history.replaceState(null, '', '/' + location.hash);
  prepararDialogos();
  prepararPuerta();
  prepararCrear();
  prepararComentarios();
  acceso.prepararAcceso();
  acceso.prepararReporte();
  iniciarWillaq();
  alCambiarSesion(pintarCuenta);
  alCambiarSesion(u => { if (u) cerrarPuerta(); });
  await cargarSesion();
  if (debeMostrarse()) {
    const avisos = ['error', 'configuracion', 'suspendida'].includes(estadoUrl) ? () => mensajeEstadoAcceso(estadoUrl, true) : null;
    await abrirPuerta(avisos, 'bienvenida');
    window.addEventListener('hashchange', navegar);
    return;
  }
  await cargarFavoritos();
  try { (await api.lugares({ limite: 48 })).items.forEach(l => ctx.lugares.set(l.slug, l)); } catch { /* el muro mostrará el error */ }
  const refrescarAvisos = montarCampanita();
  if (refrescarAvisos) refrescarAvisos();
  alCambiarSesion(() => refrescarAvisos && refrescarAvisos());
  document.addEventListener('ly:avatar', pintarCuenta);
  montarGuardia();
  montarPerfil();
  montarNavAnimada();

  let saludo = null;
  try { saludo = sessionStorage.getItem('ly_saludo'); sessionStorage.removeItem('ly_saludo'); } catch { /* */ }
  // Inicio de sesión real (por la puerta o de vuelta de Google): suena la música de entrada una sola vez; la renovación silenciosa no deja marca.
  if (esInicioDeSesion({ saludo, estadoUrl, hayUsuario: Boolean(estado.usuario) })) sonarEntrada();
  if (saludo && estado.usuario) avisar(saludo === 'hola_de_nuevo' ? t('acc.hola', { nombre: estado.usuario.nombre.split(' ')[0] }) : saludo);
  if (estadoUrl === 'bienvenido' && estado.usuario) {
    avisar(t('acc.hola', { nombre: estado.usuario.nombre.split(' ')[0] }));
    let volver = null;
    try { volver = sessionStorage.getItem('ly_volver'); sessionStorage.removeItem('ly_volver'); } catch { /* */ }
    if (volver && volver.startsWith('#/')) location.hash = volver;
  } else if (['error', 'configuracion', 'suspendida'].includes(estadoUrl)) {
    pedirAcceso('', 'entrar', () => mensajeEstadoAcceso(estadoUrl, cuentasActivas()));
  }
  window.addEventListener('hashchange', navegar);
  await navegar();
  mostrarGuiaSiEsNueva(estado.usuario);   // primera vez de esta cuenta: guía de 3 pasos
}

iniciar();

// Aviso informativo de cookies (solo las necesarias): se muestra una vez y se recuerda en este navegador.
(() => {
  const aviso = document.getElementById('aviso-cookies');
  let visto = false;
  try { visto = localStorage.getItem('ly:cookies') === '1'; } catch { /* sin almacenamiento: se muestra siempre */ }
  if (!aviso || visto) return;
  aviso.hidden = false;
  document.getElementById('aviso-cookies-ok').addEventListener('click', () => {
    aviso.hidden = true;
    try { localStorage.setItem('ly:cookies', '1'); } catch { /* nada que guardar */ }
  });
})();
