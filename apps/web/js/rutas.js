// Enlaces de navegación para viajar hasta un punto, también desde otro país.
// Formato oficial de «Maps URLs» de Google: sin `origin`, Google parte de la ubicación del dispositivo
// (la pide la propia app de Maps; LlegueYa no la conoce) y funciona en Android, iOS y web de cualquier país.
const coord = v => Number(v).toFixed(6);

export function enlaceGoogleMaps(lat, lon, modo = 'driving') {
  const permitido = ['driving', 'walking', 'bicycling', 'transit', 'two-wheeler'].includes(modo) ? modo : 'driving';
  return `https://www.google.com/maps/dir/?api=1&destination=${coord(lat)},${coord(lon)}&travelmode=${permitido}`;
}

// Decide qué hacer antes de dar indicaciones para llegar a un sitio, según el permiso del dispositivo.
//  - 'seguir'   : ya hay ubicación vigente (o la persona marcó su punto en el mapa).
//  - 'leer'     : permiso concedido pero sin posición reciente: se lee sin molestar.
//  - 'explicar' : el navegador aún no preguntó: se explica el motivo y luego se pide.
//  - 'bloqueada': permiso denegado o sin GPS/soporte: se explica cómo activarla y se ofrecen alternativas.
export function decidirUbicacion({ soporte = true, permiso = 'prompt', vigente = false, marcada = false } = {}) {
  if (marcada) return 'seguir';
  if (!soporte || permiso === 'denied') return 'bloqueada';
  if (permiso === 'granted') return vigente ? 'seguir' : 'leer';
  return 'explicar';
}
