// Prepara las fotos antes de subirlas: las redimensiona y las vuelve a codificar como JPEG.
// Así una foto de cámara (6-12 MB, a veces HEIC) pasa el límite de 5 MB del servidor, y además
// se eliminan los metadatos EXIF (ubicación GPS, modelo del teléfono, fecha), porque el lienzo
// solo conserva los píxeles. La lógica pura va arriba (se prueba con Jest); lo que usa el DOM, abajo.

import { validarFoto, validarFotoEntrada } from './util.js';

export const LADO_MAXIMO = 1920;
export const CALIDAD_INICIAL = 0.85;
export const CALIDAD_MINIMA = 0.4;
export const BYTES_MAXIMOS = 5 * 1024 * 1024;

export const MENSAJE_HEIC = 'Tu teléfono guardó la foto en un formato que el navegador no puede leer (HEIC). Cambia la cámara a "Más compatible" (JPG) o haz una captura de pantalla de la foto y súbela.';
export const MENSAJE_ILEGIBLE = 'No pudimos leer esa imagen. Prueba con otra foto en JPG, PNG o WebP.';
export const MENSAJE_PESADA = 'No pudimos reducir la foto por debajo de 5 MB. Prueba con otra foto.';
export const MENSAJE_PREPARANDO = 'Preparando foto…';

export class ErrorFoto extends Error {}

// Tamaño final: conserva la proporción y nunca agranda.
export function calcularDimensiones(ancho, alto, maxLado = LADO_MAXIMO) {
  if (!(ancho > 0) || !(alto > 0)) return { ancho: 0, alto: 0, escala: 0 };
  const escala = Math.min(1, maxLado / Math.max(ancho, alto));
  return { ancho: Math.max(1, Math.round(ancho * escala)), alto: Math.max(1, Math.round(alto * escala)), escala };
}

// Si el resultado aún pesa de más, devuelve la calidad siguiente a probar; null cuando ya no se puede bajar más.
export function siguienteCalidad(calidad, bytes, maxBytes = BYTES_MAXIMOS, minima = CALIDAD_MINIMA, paso = 0.1) {
  if (bytes <= maxBytes) return calidad;
  const baja = Math.round((calidad - paso) * 100) / 100;
  return baja >= minima ? baja : null;
}

export function esHeic(archivo) {
  if (!archivo) return false;
  return /^image\/hei[cf]/i.test(archivo.type || '') || /\.hei[cf]$/i.test(archivo.name || '');
}

export function nombreJpeg(nombre) {
  const base = String(nombre || 'foto').replace(/\.[^.]+$/, '').replace(/[^\w-]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 60);
  return `${base || 'foto'}.jpg`;
}

// Algunos Android (galerías de OPPO y otras) entregan el archivo con type vacío: se decide por los primeros bytes.
export function tipoPorFirma(b) {
  if (!b || b.length < 12) return null;
  const txt = (i, n) => String.fromCharCode(...b.slice(i, i + n));
  if (b[0] === 0xFF && b[1] === 0xD8 && b[2] === 0xFF) return 'image/jpeg';
  if (b[0] === 0x89 && txt(1, 3) === 'PNG') return 'image/png';
  if (txt(0, 4) === 'RIFF' && txt(8, 4) === 'WEBP') return 'image/webp';
  if (txt(4, 4) === 'ftyp' && ['heic', 'heix', 'mif1', 'msf1', 'heim', 'heis', 'hevc', 'hevx'].includes(txt(8, 4))) return 'image/heic';
  if (txt(0, 3) === 'GIF') return 'image/gif';
  return null;
}
export const tipoPorExtension = nombre => ({ jpg: 'image/jpeg', jpeg: 'image/jpeg', png: 'image/png', webp: 'image/webp', heic: 'image/heic', heif: 'image/heic', gif: 'image/gif' })[(String(nombre || '').match(/\.([a-z0-9]+)$/i) || [])[1]?.toLowerCase()] || null;
export const tipoAmbiguo = tipo => !tipo || tipo === 'application/octet-stream';

// Tras decodificar con resize, la proporción debe ser la pedida; si no (p. ej. orientación mal aplicada) se usa el respaldo.
export function proporcionCoincide(ancho, alto, esperadoAncho, esperadoAlto, tolerancia = 0.03) {
  if (!(ancho > 0 && alto > 0 && esperadoAncho > 0 && esperadoAlto > 0)) return false;
  return Math.abs(ancho / alto - esperadoAncho / esperadoAlto) / (esperadoAncho / esperadoAlto) <= tolerancia;
}

// ---------------------------------------------------------------- Con DOM
function leerDimensiones(archivo) {
  const url = URL.createObjectURL(archivo);
  const img = new Image();
  return new Promise(ok => { img.onload = () => ok({ ancho: img.naturalWidth, alto: img.naturalHeight }); img.onerror = () => ok(null); img.src = url; })
    .finally(() => URL.revokeObjectURL(url));
}
async function decodificar(archivo, maxLado) {
  if (typeof createImageBitmap === 'function') {
    // Foto enorme (p. ej. 50 MP): se decodifica ya reducida para no ocupar ~200 MB de memoria.
    try {
      const d = await leerDimensiones(archivo);
      if (d && Math.max(d.ancho, d.alto) > maxLado) {
        const o = calcularDimensiones(d.ancho, d.alto, maxLado);
        const mapa = await createImageBitmap(archivo, { imageOrientation: 'from-image', resizeWidth: o.ancho, resizeHeight: o.alto, resizeQuality: 'high' });
        if (proporcionCoincide(mapa.width, mapa.height, o.ancho, o.alto)) return { fuente: mapa, ancho: mapa.width, alto: mapa.height, liberar: () => mapa.close && mapa.close() };
        mapa.close && mapa.close();
      }
    } catch { /* el navegador no soporta resize*: respaldo completo */ }
    try {
      const mapa = await createImageBitmap(archivo, { imageOrientation: 'from-image' });
      return { fuente: mapa, ancho: mapa.width, alto: mapa.height, liberar: () => mapa.close && mapa.close() };
    } catch { /* se prueba con <img> */ }
  }
  const url = URL.createObjectURL(archivo);
  try {
    const img = new Image();
    img.decoding = 'async';
    await new Promise((ok, fallo) => { img.onload = ok; img.onerror = () => fallo(new Error('no se pudo decodificar')); img.src = url; });
    return { fuente: img, ancho: img.naturalWidth, alto: img.naturalHeight, liberar: () => {} };
  } finally { URL.revokeObjectURL(url); }
}

const aBlob = (lienzo, calidad) => new Promise(ok => lienzo.toBlob(ok, 'image/jpeg', calidad));

export async function prepararFoto(archivo, { maxLado = LADO_MAXIMO, calidad = CALIDAD_INICIAL, maxBytes = BYTES_MAXIMOS } = {}) {
  let imagen;
  try { imagen = await decodificar(archivo, maxLado); }
  catch { throw new ErrorFoto(esHeic(archivo) ? MENSAJE_HEIC : MENSAJE_ILEGIBLE); }
  try {
    if (!imagen.ancho || !imagen.alto) throw new ErrorFoto(esHeic(archivo) ? MENSAJE_HEIC : MENSAJE_ILEGIBLE);
    let lado = maxLado;
    for (let intento = 0; intento < 4; intento++) {
      const { ancho, alto } = calcularDimensiones(imagen.ancho, imagen.alto, lado);
      const lienzo = document.createElement('canvas');
      lienzo.width = ancho; lienzo.height = alto;
      const c = lienzo.getContext('2d');
      c.fillStyle = '#fff';                      // PNG/WebP con transparencia: fondo blanco en vez de negro
      c.fillRect(0, 0, ancho, alto);
      c.drawImage(imagen.fuente, 0, 0, ancho, alto);
      let q = calidad;
      while (q !== null) {
        const blob = await aBlob(lienzo, q);
        if (!blob) throw new ErrorFoto(MENSAJE_ILEGIBLE);
        const siguiente = siguienteCalidad(q, blob.size, maxBytes);
        if (siguiente === q) return new File([blob], nombreJpeg(archivo.name), { type: 'image/jpeg' });
        q = siguiente;
      }
      lado = Math.round(Math.min(lado, Math.max(imagen.ancho, imagen.alto)) * 0.75);   // aún pesa: se achica y se reintenta
    }
    throw new ErrorFoto(MENSAJE_PESADA);
  } finally { imagen.liberar(); }
}

// Todo en uno para las vistas: valida el tipo, prepara la foto y comprueba el resultado.
// Lanza ErrorFoto con un mensaje listo para mostrar.
export async function prepararParaSubir(archivo, opciones) {
  const previo = validarFotoEntrada(archivo);
  if (previo) throw new ErrorFoto(previo);
  if (tipoAmbiguo(archivo.type)) {
    let tipo = null;
    try { tipo = tipoPorFirma(new Uint8Array(await archivo.slice(0, 12).arrayBuffer())); } catch { /* sin lectura: se usa la extensión */ }
    tipo = tipo || tipoPorExtension(archivo.name);
    if (!tipo || tipo === 'image/gif') throw new ErrorFoto(validarFotoEntrada({ type: tipo || 'application/x-desconocido', size: archivo.size }));
  }
  const lista = await prepararFoto(archivo, opciones);
  const final = validarFoto(lista);
  if (final) throw new ErrorFoto(final);
  return lista;
}
