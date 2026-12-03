// Enlaces de navegación para viajar hasta un punto, también desde otro país.
// Formato oficial de «Maps URLs» de Google: sin `origin`, Google parte de la ubicación del dispositivo
// (la pide la propia app de Maps; LlegueYa no la conoce) y funciona en Android, iOS y web de cualquier país.
const coord = v => Number(v).toFixed(6);

export function enlaceGoogleMaps(lat, lon, modo = 'driving') {
  const permitido = ['driving', 'walking', 'bicycling', 'transit', 'two-wheeler'].includes(modo) ? modo : 'driving';
  return `https://www.google.com/maps/dir/?api=1&destination=${coord(lat)},${coord(lon)}&travelmode=${permitido}`;
}
