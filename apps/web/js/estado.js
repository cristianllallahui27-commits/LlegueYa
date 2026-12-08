// Estado compartido de la sesión y acciones que exigen cuenta.
import { api } from './api.js';
import { mensajeServidorNoDisponible, mensajeEstadoAcceso, sesionConfirmada } from './util.js';
import { t } from './i18n.js';

// `avisoServidor`: texto cuando la sesión no se pudo confirmar por un problema del servidor (no por un 401).
export const estado = { usuario: null, metodos: { google: false, correo: false }, lugares: [], cargado: false, avisoServidor: null };
const oyentes = new Set();

export function alCambiarSesion(fn) { oyentes.add(fn); return () => oyentes.delete(fn); }
export const cuentasActivas = () => estado.metodos.google || estado.metodos.correo;

// Solo hay sesión con una respuesta 200 válida de /me; cualquier otra cosa (401, 404, 5xx, red, timeout, no JSON) = sin sesión.
export async function cargarSesion() {
  const [salud, yo] = await Promise.allSettled([api.salud(), api.yo()]);
  estado.avisoServidor = null;
  if (salud.status === 'fulfilled' && salud.value) {
    const m = salud.value.metodos || { google: salud.value.google_configurado, correo: false };
    estado.metodos = { google: Boolean(m.google), correo: Boolean(m.correo) };
  } else {
    estado.metodos = { google: false, correo: false };
    if (salud.status === 'rejected' && salud.reason && salud.reason.noDisponible) estado.avisoServidor = salud.reason.message;
  }
  estado.usuario = yo.status === 'fulfilled' && sesionConfirmada(yo.value) ? yo.value : null;
  if (estado.usuario) estado.avisoServidor = null;
  else if (yo.status === 'rejected') { if (yo.reason && yo.reason.estado !== 401) estado.avisoServidor = yo.reason.message || estado.avisoServidor; }
  else estado.avisoServidor = estado.avisoServidor || mensajeServidorNoDisponible();   // 200 que no es un usuario válido
  estado.cargado = true;
  oyentes.forEach(fn => fn(estado.usuario));
  return estado.usuario;
}

// Vuelve a pedir mis datos (por ejemplo, tras cambiar la foto) y avisa a quien muestre el avatar.
// Se actualiza el mismo objeto para que las vistas que ya lo tienen vean el cambio.
export async function actualizarUsuario() {
  try {
    const yo = await api.yo();
    if (estado.usuario && sesionConfirmada(yo)) Object.assign(estado.usuario, yo);
  } catch { /* se conserva lo que había */ }
  document.dispatchEvent(new CustomEvent('ly:avatar'));
}

// Muestra u oculta el aviso «servidor no disponible» (con «Reintentar») dentro del diálogo de acceso.
export function pintarAvisoServidor() {
  const caja = document.getElementById('acceso-servidor');
  if (!caja) return;
  document.getElementById('acceso-servidor-texto').textContent = estado.avisoServidor || '';
  document.getElementById('acceso-servidor-reintentar').hidden = !estado.avisoServidor;
  caja.classList.toggle('con-aviso', Boolean(estado.avisoServidor));
}

// Google y correo aparecen solo si están activos (se actualiza sin tocar lo que la persona esté escribiendo).
export function aplicarMetodos() {
  document.querySelectorAll('.acceso-google-form, .acceso-con-google').forEach(n => { n.hidden = !estado.metodos.google; });
  document.querySelectorAll('.solo-correo').forEach(n => { n.hidden = !estado.metodos.correo; });
}

// Vuelve a confirmar la sesión sin recargar. Si ahora hay sesión, recarga para montar la app completa.
let reintentando = false;
export async function reintentarSesion() {
  if (reintentando) return false;
  reintentando = true;
  const boton = document.getElementById('acceso-servidor-reintentar');
  if (boton) { boton.disabled = true; boton.textContent = t('reintentando'); }
  try {
    await cargarSesion();
    if (estado.usuario) {
      // Desde la puerta se recarga para montar la app; con la app ya montada (sesión vencida) solo se cierra el acceso.
      if (document.body.classList.contains('con-puerta')) location.reload();
      else document.getElementById('dialogo-acceso').close();
      return true;
    }
    aplicarMetodos();
    pintarAvisoServidor();
    return !estado.avisoServidor;
  } finally {
    reintentando = false;
    if (boton) { boton.disabled = false; boton.textContent = t('reintentar'); }
  }
}

// Último aviso del acceso: se guarda como función para volver a escribirlo al cambiar de idioma.
let avisoAcceso = null, textoAvisoAcceso = null;
function textoDelAviso() {
  const dado = typeof avisoAcceso === 'function' ? avisoAcceso() : avisoAcceso;
  return dado || (estado.avisoServidor ? '' : mensajeEstadoAcceso(null, cuentasActivas())) || '';
}
// Tras cambiar de idioma: traduce el aviso solo si sigue siendo el que puso pedirAcceso (no un mensaje del servidor).
export function repintarAvisoAcceso() {
  const nodo = document.getElementById('acceso-estado');
  if (nodo.textContent !== (textoAvisoAcceso ?? nodo.textContent)) return;
  nodo.textContent = textoAvisoAcceso = textoDelAviso();
}

// Abre el diálogo de acceso en la pestaña pedida: 'entrar', 'registro' o 'recuperar'.
// `aviso` puede ser un texto o una función que lo devuelve (así se traduce al cambiar de idioma).
export function pedirAcceso(motivo, pestana = 'entrar', aviso = null) {
  const dialogo = document.getElementById('dialogo-acceso');
  const nodoMotivo = document.getElementById('acceso-motivo');
  delete nodoMotivo.dataset.original;
  nodoMotivo.textContent = motivo
    || t('acceso.motivo_defecto');
  // Google solo aparece si está configurado; el correo, si las cuentas con correo están activas.
  aplicarMetodos();
  pintarAvisoServidor();
  // Con el servidor caído no se afirma que «las cuentas no están configuradas»: el aviso de arriba lo explica.
  avisoAcceso = aviso;
  document.getElementById('acceso-estado').textContent = textoAvisoAcceso = textoDelAviso();
  document.dispatchEvent(new CustomEvent('ly:acceso-pestana', { detail: pestana }));
  // Recordamos a dónde volver tras el acceso (solo rutas internas).
  try { sessionStorage.setItem('ly_volver', location.hash.startsWith('#/') ? location.hash : '#/inicio'); } catch { /* sin almacenamiento */ }
  if (!dialogo.open) dialogo.showModal();
}

export function conSesion(motivo, accion) {
  return (...args) => (estado.usuario ? accion(...args) : pedirAcceso(motivo));
}
