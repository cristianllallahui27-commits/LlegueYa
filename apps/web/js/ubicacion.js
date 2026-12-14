// Ubicación del dispositivo, compartida por Mapa y Terminales. Siempre con permiso de la persona,
// solo en su navegador; solo al pedir una ruta (Mapa) se envía un punto de partida aproximado (~110 m) al backend, que no lo guarda.
import { avisar, el, icono } from './dom.js';
import { t } from './i18n.js';
import { decidirUbicacion } from './rutas.js';

export const ubicacion = { posicion: null, precision: null, hora: 0 };
const VIGENCIA = 5 * 60 * 1000;   // una posición de hace más de 5 minutos ya no sirve como punto actual

export const ubicacionVigente = () => Boolean(ubicacion.posicion) && Date.now() - ubicacion.hora < VIGENCIA;

export async function permisoUbicacion() {
  try { return (await navigator.permissions.query({ name: 'geolocation' })).state; } catch { return 'prompt'; }
}

// Pide la posición actual. Primero una lectura rápida (Wi-Fi/red) y, si tarda, una con más tiempo.
export function pedirUbicacion() {
  return new Promise((resolver, rechazar) => {
    if (!navigator.geolocation) { rechazar(new Error(t('ubic.sin_soporte'))); return; }
    const ok = p => {
      ubicacion.posicion = [p.coords.latitude, p.coords.longitude];
      ubicacion.precision = p.coords.accuracy;
      ubicacion.hora = Date.now();
      resolver(ubicacion);
    };
    const mensaje = e => new Error(e.code === 1
      ? t('ubic.sin_permiso')
      : t('ubic.no_disponible'));
    navigator.geolocation.getCurrentPosition(ok, e => {
      if (e.code === 1) { rechazar(mensaje(e)); return; }
      navigator.geolocation.getCurrentPosition(ok, e2 => rechazar(mensaje(e2)), { enableHighAccuracy: true, timeout: 30000, maximumAge: 60000 });
    }, { enableHighAccuracy: false, timeout: 15000, maximumAge: 120000 });
  });
}

// Franja que muestra si la ubicación está activa y, si no, pide activarla.
export function franjaUbicacion(alActivar) {
  const texto = el('span', {});
  const boton = el('button', { class: 'boton boton-secundario', type: 'button' }, icono('pin'), t('ubic.activar'));
  const caja = el('div', { class: 'franja-ubicacion', role: 'status', 'aria-live': 'polite' }, icono('pin', 'ico franja-ico'), texto, boton);
  const pintar = (estadoTexto, activa) => {
    texto.textContent = estadoTexto;
    caja.classList.toggle('activa', activa);
    boton.hidden = activa;
  };
  const activar = async () => {
    pintar(t('ubic.buscando'), false);
    boton.disabled = true;
    try {
      await pedirUbicacion();
      pintar(t('ubic.activa', { m: Math.round(ubicacion.precision) }), true);
      alActivar && alActivar(ubicacion);
    } catch (e) { pintar(e.message, false); }
    finally { boton.disabled = false; }
  };
  boton.addEventListener('click', activar);
  if (ubicacionVigente()) pintar(t('ubic.activa', { m: Math.round(ubicacion.precision) }), true);
  else {
    pintar(t('ubic.inactiva'), false);
    permisoUbicacion().then(p => { if (p === 'granted') activar(); });
  }
  return { nodo: caja, activar };
}

// ---- Verificación antes de dar indicaciones para llegar a un sitio ----
function ventanaUbicacion({ titulo, mensaje, botones }) {
  return new Promise(resolver => {
    const d = el('dialog', { class: 'dialogo confirmar', 'aria-labelledby': 'ubic-titulo', 'aria-describedby': 'ubic-mensaje' });
    const cierre = valor => { d.close(); d.remove(); resolver(valor); };
    const nodos = botones.map(b => {
      const clase = `boton ${b.principal ? 'boton-principal' : 'boton-borde'}`;
      // Con href es un enlace real: la persona lo pulsa y eso es un gesto nuevo, así el navegador no bloquea la pestaña.
      const n = b.href ? el('a', { class: clase, href: b.href, target: '_blank', rel: 'noopener noreferrer', 'data-ubic-accion': b.valor }, b.texto)
        : el('button', { class: clase, type: 'button', 'data-ubic-accion': b.valor }, b.texto);
      n.addEventListener('click', () => cierre(b.valor));
      return n;
    });
    d.addEventListener('cancel', ev => { ev.preventDefault(); cierre('cancelado'); });
    d.addEventListener('click', ev => { if (ev.target === d) cierre('cancelado'); });
    d.append(el('div', { class: 'confirmar-cuerpo', 'data-ubic-ventana': '1' },
      el('span', { class: 'confirmar-icono', 'aria-hidden': 'true' }, icono('pin')),
      el('h2', { id: 'ubic-titulo' }, titulo), el('p', { id: 'ubic-mensaje' }, mensaje),
      el('div', { class: 'confirmar-acciones' }, nodos)));
    document.body.append(d);
    d.showModal();
    (nodos.find((_, i) => botones[i].principal) || nodos[0]).focus();
  });
}

// Antes de calcular o abrir una ruta: comprueba que la ubicación esté marcada o activada y, si no, la pide.
// Devuelve { estado }: 'activa' | 'marcada' (se puede seguir), 'sin-origen' (seguir sin origen: Google usará la
// ubicación del teléfono), 'marcar' (la persona eligió marcar su punto en el mapa) o 'cancelado'.
// opciones.alMarcar: función que activa «marcar mi punto tocando el mapa» (solo si hay un mapa a la vista).
export async function asegurarUbicacion({ alMarcar = null, marcada = false } = {}) {
  const soporte = Boolean(navigator.geolocation);
  const decidir = async () => decidirUbicacion({ soporte, permiso: soporte ? await permisoUbicacion() : 'denied',
    vigente: ubicacionVigente(), marcada: Boolean(marcada) });
  let decision = await decidir();
  if (decision === 'seguir') return { estado: marcada ? 'marcada' : 'activa', directo: true };
  let motivo = '';
  if (decision === 'explicar') {
    const r = await ventanaUbicacion({ titulo: t('ubic.puerta_titulo'), mensaje: t('ubic.puerta_texto'),
      botones: [{ texto: t('ubic.ahora_no'), valor: 'cancelado' }, { texto: t('ubic.permitir'), valor: 'permitir', principal: true }] });
    if (r !== 'permitir') return { estado: 'cancelado' };
    decision = 'leer';
  }
  if (decision === 'leer') {
    avisar(t('ubic.buscando_ruta'));
    try { await pedirUbicacion(); return { estado: 'activa' }; } catch (e) { motivo = e.message; }
  }
  const botones = [{ texto: t('ubic.abrir_google'), valor: 'sin-origen', principal: true }];
  if (alMarcar) botones.push({ texto: t('ubic.marcar_mapa'), valor: 'marcar' });
  botones.push({ texto: t('ubic.cerrar'), valor: 'cancelado' });
  const r = await ventanaUbicacion({ titulo: motivo ? t('ubic.falla_titulo') : t('ubic.bloq_titulo'),
    mensaje: (motivo ? `${motivo} ` : '') + t(alMarcar ? 'ubic.bloq_texto' : 'ubic.bloq_texto_sin_mapa'), botones });
  if (r === 'marcar') { alMarcar(); return { estado: 'marcar' }; }
  return { estado: r };
}

// Abre la ruta (otra pestaña) solo después de verificar la ubicación. Si hubo diálogo o espera del GPS ya no hay
// gesto de la persona y el navegador bloquearía la pestaña: se muestra un último paso con un enlace real que ella pulsa.
let enCurso = false;
export async function abrirRuta(url, opciones = {}) {
  if (enCurso) return { estado: 'cancelado' };
  enCurso = true;
  try {
    const r = await asegurarUbicacion(opciones);
    if (r.estado === 'activa' || r.estado === 'marcada') {
      if (r.directo) window.open(url, '_blank', 'noopener,noreferrer');
      else await ventanaUbicacion({ titulo: t('ubic.lista_titulo'), mensaje: t('ubic.lista_texto'),
        botones: [{ texto: t('ubic.cerrar'), valor: 'cancelado' }, { texto: t('ubic.abrir_ruta'), valor: 'abierto', principal: true, href: url }] });
    } else if (r.estado === 'sin-origen') window.open(url, '_blank', 'noopener,noreferrer');   // vino de pulsar un botón: es un gesto reciente
    return r;
  } finally { enCurso = false; }
}

// Enlace de «Cómo llegar» en indicaciones sin origen: conserva el href, pero al pulsarlo verifica la ubicación primero.
// `opciones` puede ser una función que devuelva las opciones (p. ej. si hay un mapa a la vista).
export function enlaceRuta(url, atributos = {}, hijos = [], opciones = {}) {
  const a = el('a', { ...atributos, href: url, target: '_blank', rel: 'noopener noreferrer' }, hijos);
  a.addEventListener('click', async ev => {
    ev.preventDefault();
    if (a.getAttribute('aria-busy') === 'true') return;
    a.setAttribute('aria-busy', 'true');
    try { await abrirRuta(url, typeof opciones === 'function' ? opciones() : opciones); } finally { a.removeAttribute('aria-busy'); }
  });
  return a;
}
