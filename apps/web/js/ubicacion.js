// Ubicación del dispositivo, compartida por Mapa y Terminales. Siempre con permiso de la persona,
// solo en su navegador; solo al pedir una ruta (Mapa) se envía un punto de partida aproximado (~110 m) al backend, que no lo guarda.
import { el, icono } from './dom.js';
import { t } from './i18n.js';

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
