// Adaptador de avisos del dispositivo: lo único que el resto de la web sabe de «cómo suena» y «cómo vibra» un aviso.
// Hoy usa HTMLAudio y navigator.vibrate (navegador y PWA). Al empaquetar la app para Play Store / App Store (Capacitor),
// solo hay que cambiar este archivo: vibrar() → Haptics.vibrate / notificationAsync y sonar() → plugin de audio o sonido de
// LocalNotifications. notificaciones.js y sonido.js no se tocan (ver docs/06-desarrollo/README.md, «App móvil»).
export const PATRON_VIBRACION = [120, 80, 120];

// iOS Safari (y algunos navegadores de escritorio) no tienen navigator.vibrate: se protege con esta comprobación.
export const soportaVibracion = () => typeof navigator !== 'undefined' && typeof navigator.vibrate === 'function';

// ¿Hay que vibrar? Con la preferencia activa, soporte del dispositivo y la pestaña visible (en segundo plano no se vibra).
export const debeVibrar = ({ activa, soporta, visible }) => Boolean(activa) && Boolean(soporta) && Boolean(visible);

export function vibrar(patron = PATRON_VIBRACION) {
  if (!soportaVibracion()) return false;
  try { return navigator.vibrate(patron) !== false; } catch { return false; }   // el navegador la ignora sin un toque previo: no es un error
}

let audio = null;

// Reproduce la URL. Devuelve una promesa: true si suena; false si el navegador la rechazó por falta de gesto (NotAllowedError) o no hay audio;
// 'error' si el archivo no se puede reproducir (NotSupportedError, 404, formato roto): el que llama puede probar con otro.
export function sonar(url, { volumen = 0.85 } = {}) {
  if (typeof Audio === 'undefined' || !url) return Promise.resolve(false);
  if (!audio || audio.urlFuente !== url) {
    detener();
    audio = new Audio(url);
    audio.urlFuente = url;
    audio.preload = 'auto';
  }
  if (!audio.paused) return Promise.resolve(true);   // ya suena: no se superpone
  audio.volume = volumen;
  try { audio.currentTime = 0; } catch { /* aún sin metadatos: empieza desde el inicio */ }
  return Promise.resolve(audio.play()).then(() => true, e => (e && e.name === 'NotAllowedError' ? false : 'error'));
}

export function detener() {
  if (audio) { try { audio.pause(); } catch { /* */ } }
}
