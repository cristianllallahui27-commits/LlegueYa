"""Música de bienvenida de la puerta de acceso (parte del Catálogo).

Administración puede subir un audio (MP3, M4A/AAC, OGG, WebM) o un video MP4; del video solo suena el audio,
porque el navegador lo reproduce con un elemento <audio> (no se extrae nada en el servidor).
El ajuste vive en la tabla catalogo.ajuste (claves «musica_puerta» y «sonido_aviso»); sin ajuste suena la pista original de la web.
"""
import logging
import re
import uuid
from datetime import datetime, timezone
from typing import Optional

MUSICA_MAX_BYTES = 20 * 1024 * 1024
AVISO_MAX_BYTES = 5 * 1024 * 1024   # el sonido de notificaciones debe ser corto
CLAVE_MUSICA = 'musica_puerta'
CLAVE_SONIDO_AVISO = 'sonido_aviso'
PREFIJO_URL = '/api/v1/catalogo/musica/'
PISTA_ORIGINAL = {'url': '/sonidos/fondo-stone-of-the-sun-v1.mp3', 'nombre': 'Stone of the Sun', 'tipo': 'audio/mpeg'}
registro = logging.getLogger(__name__)
MARCAS_MP4 = {b'isom', b'iso2', b'mp41', b'mp42', b'avc1', b'dash', b'3gp4'}   # heic, qt y otras marcas no son audio ni video MP4
MARCAS_M4A = {b'M4A ', b'M4B '}
SONIDO_AVISO_ORIGINAL = {'url': '/sonidos/chaski-aviso.mp3', 'nombre': 'Chaski', 'tipo': 'audio/mpeg'}
NOMBRE_MEDIA = re.compile(r'^[0-9a-f]{32}\.(mp3|m4a|mp4|ogg|webm)$')
MIME_MEDIA = {'mp3': 'audio/mpeg', 'm4a': 'audio/mp4', 'mp4': 'video/mp4', 'ogg': 'audio/ogg', 'webm': 'audio/webm'}


def detectar_medio(datos: bytes):
    """(extensión, mime) según los primeros bytes, o None. No se confía en lo que declara el navegador."""
    if len(datos) < 12:
        return None
    if datos.startswith(b'ID3'):
        return 'mp3', MIME_MEDIA['mp3']
    # Sincronía MPEG: 11 bits en 1, versión no reservada y capa distinta de 00 (así se descarta el AAC ADTS: FF F1 / FF F9).
    if datos[0] == 0xFF and datos[1] & 0xE0 == 0xE0 and datos[1] & 0x06 != 0 and (datos[1] >> 3) & 0x03 != 1:
        return 'mp3', MIME_MEDIA['mp3']
    if datos[4:8] == b'ftyp':
        marca = datos[8:12]
        if marca in MARCAS_M4A:
            return 'm4a', MIME_MEDIA['m4a']
        return ('mp4', MIME_MEDIA['mp4']) if marca in MARCAS_MP4 else None
    if datos.startswith(b'OggS'):
        return 'ogg', MIME_MEDIA['ogg']
    if datos.startswith(b'\x1a\x45\xdf\xa3'):
        return 'webm', MIME_MEDIA['webm']
    return None


def limpiar_nombre(nombre: Optional[str], por_defecto: str = 'Música de bienvenida') -> str:
    """Nombre legible para mostrar: sin ruta, sin extensión, sin caracteres de control y de hasta 80 letras."""
    base = (nombre or '').replace('\\', '/').rsplit('/', 1)[-1]
    base = re.sub(r'\.[A-Za-z0-9]{1,5}$', '', base)
    base = ''.join(c for c in base if c.isprintable()).strip()
    return base[:80] or por_defecto


class Musica:
    """Casos de uso: ver la pista vigente, reemplazarla por una subida o volver a la original."""

    def __init__(self, ajustes, almacen, clave=CLAVE_MUSICA, original=PISTA_ORIGINAL, max_bytes=MUSICA_MAX_BYTES,
                 nombre_por_defecto='Música de bienvenida', cache=None):
        self.ajustes = ajustes
        self.almacen = almacen
        self.clave, self.original, self.max_bytes, self.nombre_por_defecto = clave, original, max_bytes, nombre_por_defecto
        # {nombre: (datos, mime)} de los 2 últimos archivos servidos (música y aviso no se pisan): evita bajarlos enteros del almacén en cada Range.
        self._cache = cache if cache is not None else {}

    def actual(self) -> dict:
        try:
            v = self.ajustes.leer(self.clave)
        except Exception:   # p. ej. la tabla aún no está migrada: la puerta sigue con la pista original
            registro.warning('No se pudo leer el ajuste de música; se usa la pista original.', exc_info=True)
            v = None
        if not v or not NOMBRE_MEDIA.match(str(v.get('archivo', ''))):
            return {**self.original, 'actualizado': None, 'predeterminada': True}
        return {'url': PREFIJO_URL + v['archivo'], 'nombre': v.get('nombre') or self.nombre_por_defecto,
                'tipo': v.get('tipo') or MIME_MEDIA[v['archivo'].rsplit('.', 1)[1]],
                'actualizado': v.get('actualizado'), 'predeterminada': False}

    def reemplazar(self, datos: bytes, extension: str, mime: str, nombre: str) -> dict:
        archivo = f'{uuid.uuid4().hex}.{extension}'
        self.almacen.guardar(archivo, datos, mime)
        previo = self.ajustes.leer(self.clave)
        try:
            self.ajustes.guardar(self.clave, {'archivo': archivo, 'nombre': limpiar_nombre(nombre, self.nombre_por_defecto), 'tipo': mime,
                                                'actualizado': datetime.now(timezone.utc).isoformat()})
        except Exception:
            self._borrar({'archivo': archivo})   # no deja un archivo huérfano en el almacén
            raise
        self._borrar(previo)
        return self.actual()

    def restablecer(self) -> dict:
        previo = self.ajustes.leer(self.clave)
        self.ajustes.eliminar(self.clave)
        self._borrar(previo)
        return self.actual()

    def _borrar(self, valor):
        archivo = (valor or {}).get('archivo', '')
        if NOMBRE_MEDIA.match(str(archivo)):
            self._cache.pop(archivo, None)
            try:
                self.almacen.eliminar(archivo)
            except Exception:   # la limpieza no debe romper el cambio de pista
                pass

    def archivo(self, nombre: str):
        """(bytes, mime) del archivo subido, o None."""
        if not NOMBRE_MEDIA.match(nombre):
            return None
        guardado = self._cache.get(nombre)
        if guardado:
            return guardado
        encontrado = self.almacen.leer(nombre)
        if encontrado is None:
            return None
        resultado = (encontrado[0], MIME_MEDIA[nombre.rsplit('.', 1)[1]])
        while len(self._cache) >= 2:
            self._cache.pop(next(iter(self._cache)), None)
        self._cache[nombre] = resultado
        return resultado


def rango_bytes(cabecera: str, total: int):
    """Interpreta «Range: bytes=a-b». None si no hay rango; (inicio, fin) inclusivo; 'invalido' si no se puede satisfacer."""
    if not cabecera:
        return None
    m = re.fullmatch(r'bytes=(\d*)-(\d*)', cabecera.strip())
    if not m or (m.group(1) == '' and m.group(2) == ''):
        return None
    if m.group(1) == '':                      # últimos N bytes
        n = int(m.group(2))
        return 'invalido' if n == 0 else (max(0, total - n), total - 1)
    inicio = int(m.group(1))
    fin = min(int(m.group(2)), total - 1) if m.group(2) else total - 1
    return 'invalido' if inicio >= total or fin < inicio else (inicio, fin)
