// Acceso con correo (entrar, crear cuenta, recuperar clave con código) y reportes de publicaciones.
// Google se resuelve con un formulario normal: el navegador sigue las redirecciones de Supabase.
import { api } from './api.js';
import { confirmar } from './confirmar.js';
import { avisar, conOjito, el, vaciar } from './dom.js';
import { cargarSesion, estado, pedirAcceso, repintarAvisoAcceso } from './estado.js';
import { identidad } from './guardia.js';
import { puertaActiva } from './puerta.js';
import { detenerMusicaPuerta } from './musicapuerta.js';
import { esCorreoInstitucional, problemaClave } from './util.js';
import { t } from './i18n.js';

const $ = id => document.getElementById(id);

function volver() {
  let destino = '#/inicio';
  try { destino = sessionStorage.getItem('ly_volver') || destino; sessionStorage.removeItem('ly_volver'); } catch { /* */ }
  return destino.startsWith('#/') ? destino : '#/inicio';
}

const TITULOS = ['bienvenida', 'entrar', 'registro', 'recuperar', 'recuperar-codigo', 'verificar'];
const BAJADAS = ['entrar', 'registro', 'recuperar-codigo'];

let pestanaActual = 'bienvenida';
export const pestanaDelAcceso = () => pestanaActual;

// Vuelve a escribir título y bajada del acceso (p. ej. tras cambiar de idioma con el diálogo abierto).
export function repintarAcceso() {
  if (!$('dialogo-acceso').open) return;
  const motivo = $('acceso-motivo');
  delete motivo.dataset.original;
  motivo.textContent = pestanaActual === 'bienvenida' ? t('puerta.motivo_largo') : '';
  mostrar(pestanaActual);
  repintarAvisoAcceso();
}

// Primero la bienvenida (Google, crear cuenta o iniciar sesión); luego cada formulario por separado.
function mostrar(pestana) {
  if (!TITULOS.includes(pestana)) pestana = 'entrar';
  pestanaActual = pestana;
  const formularios = { entrar: $('form-entrar'), registro: $('form-registro'), recuperar: $('form-recuperar'),
    'recuperar-codigo': $('form-recuperar-codigo'), verificar: $('form-verificar') };
  const bienvenida = pestana === 'bienvenida';
  $('acceso-bienvenida').hidden = !bienvenida;
  $('acceso-correo').hidden = bienvenida;
  Object.entries(formularios).forEach(([id, f]) => { f.hidden = id !== pestana; });
  [$('acceso-bienvenida'), formularios[pestana]].forEach(n => { if (n) { n.classList.remove('entra'); void n.offsetWidth; n.classList.add('entra'); } });
  document.querySelectorAll('.pestanas-acceso [role="tab"]').forEach(t => t.setAttribute('aria-selected', String(t.dataset.pestana === pestana)));
  document.querySelector('.pestanas-acceso').hidden = true;
  document.querySelector('.acceso-volver').hidden = bienvenida;
  $('dialogo-acceso').classList.toggle('en-bienvenida', bienvenida);
  const motivo = $('acceso-motivo');
  if (!bienvenida) { motivo.dataset.original = motivo.dataset.original || motivo.textContent; motivo.textContent = BAJADAS.includes(pestana) ? t(`acc.b.${pestana.replace('-', '_')}`) : ''; }
  else if (motivo.dataset.original) { motivo.textContent = motivo.dataset.original; delete motivo.dataset.original; }
  motivo.hidden = !motivo.textContent;
  $('acceso-titulo').textContent = t(`acc.t.${pestana.replace('-', '_')}`);
  if (pestana === 'entrar' || pestana === 'registro') setTimeout(() => formularios[pestana].querySelector('input:not([type=hidden])')?.focus(), 60);
  if (pestana === 'verificar') setTimeout(() => $('verificar-codigo').focus(), 50);
  if (pestana === 'recuperar-codigo') setTimeout(() => $('recuperar-codigo').focus(), 50);
}

async function enviar(form, accion) {
  const boton = form.querySelector('button[type="submit"]');
  const nota = $('acceso-estado');
  boton.disabled = true; nota.textContent = t('acc.un_momento');
  try { await accion(Object.fromEntries(new FormData(form)), nota); }
  catch (e) { nota.textContent = e.message; }
  finally { boton.disabled = false; }
}

async function entrarConSesion(nombre) {
  // Desde la puerta de entrada: se recarga para montar la aplicación completa con la sesión nueva.
  if (puertaActiva()) {
    try { sessionStorage.setItem('ly_saludo', nombre || 'hola_de_nuevo'); } catch { /* */ }
    // Fundido corto antes de recargar con la sesión nueva (nunca más de 0,8 s de espera).
    await Promise.race([detenerMusicaPuerta(), new Promise(r => setTimeout(r, 800))]);
    location.hash = volver();
    location.reload();
    return;
  }
  $('dialogo-acceso').close();
  await cargarSesion();
  avisar(nombre || (estado.usuario ? t('acc.hola', { nombre: estado.usuario.nombre.split(' ')[0] }) : t('acc.sesion_iniciada')));
  // Si la sesión se perdió a medias, la misma persona sigue exactamente donde estaba (sin recargar la vista).
  let reanudar = null;
  try { reanudar = JSON.parse(sessionStorage.getItem('ly_reanudar')); sessionStorage.removeItem('ly_reanudar'); } catch { /* */ }
  if (reanudar && estado.usuario) {
    if (identidad(estado.usuario) === reanudar.id) { avisar(t('acc.seguimos')); return; }
    avisar(t('acc.otra_cuenta'));
    location.hash = '#/inicio'; return;
  }
  const destino = volver();
  if (location.hash === destino) window.dispatchEvent(new HashChangeEvent('hashchange')); else location.hash = destino;
}

// Paso del código: el correo de confirmación trae un código de 6 dígitos.
function pedirCodigo(correo, mensaje) {
  $('verificar-correo').value = correo;
  $('verificar-correo-texto').textContent = correo;
  $('form-verificar').reset();
  $('verificar-correo').value = correo;
  mostrar('verificar');
  $('acceso-estado').textContent = mensaje || '';
}

// Paso de la clave nueva: el correo de recuperación trae un código de 6 dígitos.
// Lo usan «¿Olvidaste tu clave?» y «Cambiar clave» de Mi espacio (que envía el código al correo de la sesión).
function pedirCodigoRecuperacion(correo, mensaje) {
  $('form-recuperar-codigo').reset();
  $('recuperar-correo-oculto').value = correo;
  $('recuperar-correo-texto').textContent = correo;
  mostrar('recuperar-codigo');
  $('acceso-estado').textContent = mensaje || '';
  cuentaRegresiva($('recuperar-reenviar'), 65);
}

export async function iniciarCambioDeClave(correo) {
  const r = await api.recuperar(correo);
  pedirAcceso('', 'recuperar-codigo');
  pedirCodigoRecuperacion(correo, r.detail);
}

let esperaReenvio = 0;
let temporizador = null;
let botonEspera = null;
function cuentaRegresiva(boton, segundos = 60) {
  if (temporizador) { clearInterval(temporizador); botonEspera.disabled = false; botonEspera.textContent = t('acc.reenviar'); }
  esperaReenvio = segundos;
  botonEspera = boton;
  boton.disabled = true;
  boton.textContent = t('acc.reenviar_seg', { s: esperaReenvio });
  temporizador = setInterval(() => {
    esperaReenvio -= 1;
    boton.textContent = esperaReenvio > 0 ? t('acc.reenviar_seg', { s: esperaReenvio }) : t('acc.reenviar');
    if (esperaReenvio <= 0) { clearInterval(temporizador); temporizador = null; boton.disabled = false; }
  }, 1000);
}

export function prepararAcceso() {
  conOjito($('entrar-clave'));
  conOjito($('registro-clave'));
  conOjito($('recuperar-clave'));
  conOjito($('recuperar-clave2'));
  document.addEventListener('ly:acceso-pestana', ev => mostrar(ev.detail));
  $('dialogo-acceso').addEventListener('click', ev => {
    const b = ev.target.closest('[data-pestana]');
    if (b) { mostrar(b.dataset.pestana); $('acceso-estado').textContent = ''; }
  });

  const correoRegistro = $('registro-correo');
  correoRegistro.addEventListener('input', () => {
    $('registro-correo-nota').textContent = esCorreoInstitucional(correoRegistro.value)
      ? t('acc.correo_institucional') : '';
  });

  $('form-entrar').addEventListener('submit', ev => {
    ev.preventDefault();
    enviar(ev.target, async d => {
      if (!d.correo || !d.clave) throw new Error(t('acc.escribe_correo_clave'));
      try { await api.entrar(d.correo.trim(), d.clave); }
      catch (e) {
        if (e.message.startsWith('Primero confirma tu correo')) { pedirCodigo(d.correo.trim(), t('acc.pend_nuevo')); return; }
        throw e;
      }
      ev.target.reset();
      await entrarConSesion();
    });
  });

  $('form-registro').addEventListener('submit', ev => {
    ev.preventDefault();
    enviar(ev.target, async (d, nota) => {
      if (!d.nombre.trim() || !d.correo.trim()) throw new Error(t('acc.completa_nombre'));
      const problema = problemaClave(d.clave);
      if (problema) throw new Error(problema);
      const correo = d.correo.trim();
      const r = await api.registrar({ nombre: d.nombre.trim(), correo, clave: d.clave });
      ev.target.reset();
      if (r.estado === 'sesion') { await entrarConSesion(t('acc.bienvenido_aviso')); return; }
      pedirCodigo(correo, r.detail);
      cuentaRegresiva($('verificar-reenviar'));
      nota.textContent = r.detail;
    });
  });

  const codigo = $('verificar-codigo');
  codigo.addEventListener('input', () => { codigo.value = codigo.value.replace(/[^\d]/g, '').slice(0, 6); });
  $('form-verificar').addEventListener('submit', ev => {
    ev.preventDefault();
    enviar(ev.target, async d => {
      if (!/^\d{6}$/.test(d.codigo || '')) throw new Error(t('acc.escribe_codigo'));
      await api.verificarCodigo(d.correo, d.codigo);
      await entrarConSesion(t('acc.verificada'));
    });
  });
  $('verificar-reenviar').addEventListener('click', async ev => {
    const boton = ev.currentTarget;
    if (esperaReenvio > 0) return;
    try { const r = await api.reenviarCodigo($('verificar-correo').value); $('acceso-estado').textContent = r.detail; cuentaRegresiva(boton); }
    catch (e) { $('acceso-estado').textContent = e.message; }
  });

  $('form-recuperar').addEventListener('submit', ev => {
    ev.preventDefault();
    enviar(ev.target, async (d, nota) => {
      if (!d.correo.trim()) throw new Error(t('acc.escribe_correo'));
      const correo = d.correo.trim();
      const r = await api.recuperar(correo);
      pedirCodigoRecuperacion(correo, r.detail);
    });
  });

  const codigoRecuperacion = $('recuperar-codigo');
  codigoRecuperacion.addEventListener('input', () => { codigoRecuperacion.value = codigoRecuperacion.value.replace(/[^\d]/g, '').slice(0, 6); });
  $('form-recuperar-codigo').addEventListener('submit', ev => {
    ev.preventDefault();
    enviar(ev.target, async (d, nota) => {
      if (!/^\d{6}$/.test(d.codigo || '')) throw new Error(t('acc.escribe_codigo'));
      const problema = problemaClave(d.clave) || (d.clave !== d.repetida ? t('acc.no_coinciden') : null);
      if (problema) throw new Error(problema);
      nota.textContent = '';
      if (!(await confirmar({ titulo: t('acc.cambiar_titulo'), mensaje: t('acc.cambiar_msg'), aceptar: t('acc.cambiar_clave') }))) return;
      nota.textContent = t('acc.un_momento');
      try { await api.confirmarRecuperacion(d.correo, d.codigo, d.clave); }
      catch (e) {
        // Con el código ya gastado (p. ej. clave igual a la anterior) hay que pedir otro, pero el servidor y Supabase
        // siguen en enfriamiento: la cuenta atrás de «Reenviar código» sigue su curso y solo se avisa si aún corre.
        codigoRecuperacion.value = '';
        codigoRecuperacion.focus();
        throw (/ya se usó/.test(e.message) && esperaReenvio > 0) ? new Error(`${e.message} ${t('acc.pide_nuevo')}`) : e;
      }
      ev.target.reset();
      await entrarConSesion(t('acc.clave_cambiada'));
    });
  });
  $('recuperar-reenviar').addEventListener('click', async ev => {
    const boton = ev.currentTarget;
    if (esperaReenvio > 0) return;
    try { const r = await api.recuperar($('recuperar-correo-oculto').value); $('acceso-estado').textContent = r.detail; cuentaRegresiva(boton, 65); }
    catch (e) { $('acceso-estado').textContent = e.message; }
  });
}

// ---------------------------------------------------------------- Reportar publicación
let motivos = null;
let reportando = null;

export async function abrirReporte(publicacion) {
  if (!estado.usuario) { pedirAcceso(t('acc.reportar_pedir')); return; }
  reportando = publicacion;
  const caja = $('reporte-motivos');
  $('reporte-estado').textContent = '';
  $('reporte-detalle').value = '';
  try { motivos = motivos || (await api.motivosReporte()).motivos; } catch (e) { avisar(e.message); return; }
  vaciar(caja, motivos.map((m, i) => el('label', { class: 'casilla' },
    el('input', { type: 'radio', name: 'motivo', value: m, required: true, checked: i === 0 || null }), m)));
  $('dialogo-reporte').showModal();
}

export function prepararReporte() {
  $('form-reporte').addEventListener('submit', async ev => {
    ev.preventDefault();
    const d = Object.fromEntries(new FormData(ev.target));
    try {
      await api.reportar(reportando.id, d.motivo, d.detalle || '');
      $('dialogo-reporte').close();
      avisar(t('acc.reporte_gracias'));
    } catch (e) { $('reporte-estado').textContent = e.message; }
  });
}
