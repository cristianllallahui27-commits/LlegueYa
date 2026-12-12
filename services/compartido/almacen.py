"""Almacén de objetos (fotos) compartido: puerto común y adaptadores.

Render free tiene disco efímero, así que en producción las fotos van a Supabase Storage
(bucket PRIVADO, accedido solo por el backend con la clave secreta). Las fotos se siguen
sirviendo desde el backend (la CSP no permite imágenes de supabase.co).
En local, Docker y pruebas se usa el disco, como siempre.
"""
import logging
import os
import re
from pathlib import Path
from typing import Optional, Protocol
from urllib.parse import quote, urlparse

import httpx

from .errores import AlmacenNoDisponible  # noqa: F401  (se reexporta desde aquí)

CLAVE_VALIDA = re.compile(r'^[A-Za-z0-9_-][A-Za-z0-9._-]{0,127}$')
URL_SUPABASE = re.compile(r'^[a-z0-9-]+\.supabase\.co$')
BUCKET_VALIDO = re.compile(r'^[a-z0-9][a-z0-9._-]{1,62}$')
BUCKET_POR_DEFECTO = 'llegueya-fotos'
registro = logging.getLogger(__name__)
MIME_POR_EXTENSION = {'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'png': 'image/png', 'webp': 'image/webp',
                     'mp3': 'audio/mpeg', 'm4a': 'audio/mp4', 'mp4': 'video/mp4', 'ogg': 'audio/ogg', 'webm': 'audio/webm',
                     'pdf': 'application/pdf'}


class AlmacenObjetos(Protocol):
    bucket: str

    def guardar(self, clave: str, datos: bytes, mime: str) -> None: ...
    def leer(self, clave: str) -> Optional[tuple]: ...
    def eliminar(self, clave: str) -> None: ...


def mime_de_clave(clave: str, por_defecto='application/octet-stream') -> str:
    return MIME_POR_EXTENSION.get(clave.rsplit('.', 1)[-1].lower(), por_defecto) if '.' in clave else por_defecto


class AlmacenDisco:
    """Carpeta local. Rechaza claves con rutas (traversal)."""
    bucket = 'local'

    def __init__(self, carpeta):
        self.carpeta = Path(carpeta)

    def _ruta(self, clave):
        if not isinstance(clave, str) or not CLAVE_VALIDA.match(clave):
            return None
        return self.carpeta / clave

    def guardar(self, clave, datos, mime=None):
        ruta = self._ruta(clave)
        if ruta is None:
            raise ValueError('Clave de objeto no válida.')
        self.carpeta.mkdir(parents=True, exist_ok=True)
        ruta.write_bytes(datos)

    def leer(self, clave):
        ruta = self._ruta(clave)
        if ruta is None or not ruta.is_file():
            return None
        return ruta.read_bytes(), mime_de_clave(clave)

    def eliminar(self, clave):
        ruta = self._ruta(clave)
        if ruta is not None and ruta.is_file():
            ruta.unlink()


class AlmacenMemoria:
    bucket = 'local'

    def __init__(self):
        self._datos = {}

    def guardar(self, clave, datos, mime=None):
        if not isinstance(clave, str) or not CLAVE_VALIDA.match(clave):
            raise ValueError('Clave de objeto no válida.')
        self._datos[clave] = (bytes(datos), mime or mime_de_clave(clave))

    def leer(self, clave):
        return self._datos.get(clave)

    def eliminar(self, clave):
        self._datos.pop(clave, None)


def _no_existe(r) -> bool:
    """Supabase devuelve 400 o 404 con un cuerpo que dice que el objeto no existe; otros 400/401/403 son fallos."""
    if r.status_code not in (400, 404):
        return False
    try:
        c = r.json()
    except ValueError:
        return r.status_code == 404 and not r.content
    if not isinstance(c, dict):
        return False
    return (str(c.get('statusCode')) == '404' or c.get('error') in ('not_found', 'Not Found')
            or c.get('message') == 'Object not found')


class AlmacenSupabase:
    """Supabase Storage por su API REST (bucket privado, clave secreta sb_secret_ en `apikey`)."""

    def __init__(self, url_proyecto, clave_secreta, bucket=BUCKET_POR_DEFECTO, prefijo='', cliente=None, timeout=10.0):
        url = urlparse(url_proyecto or '')
        if url.scheme != 'https' or not URL_SUPABASE.match(url.hostname or '') or url.port not in (None, 443):
            raise ValueError('SUPABASE_PROJECT_URL debe ser https://<proyecto>.supabase.co')
        if not (clave_secreta or '').startswith('sb_secret_'):
            raise ValueError('SUPABASE_SECRET_KEY debe ser una clave sb_secret_ (solo del servidor).')
        if not BUCKET_VALIDO.match(bucket or ''):
            raise ValueError('SUPABASE_STORAGE_BUCKET no es un nombre de bucket válido.')
        self.base = f'https://{url.hostname}/storage/v1/object/{bucket}'
        self.bucket = f'supabase:{bucket}'
        self.prefijo = prefijo.strip('/')
        self._cabeceras = {'apikey': clave_secreta}
        self._cliente = cliente or httpx.Client(timeout=timeout, follow_redirects=False)

    def __repr__(self):
        return f'AlmacenSupabase(bucket={self.bucket!r}, prefijo={self.prefijo!r})'

    def _url(self, clave):
        if not isinstance(clave, str) or not CLAVE_VALIDA.match(clave):
            return None
        ruta = f'{self.prefijo}/{clave}' if self.prefijo else clave
        return f'{self.base}/{quote(ruta, safe="/")}'

    def _enviar(self, metodo, url, **kw):
        try:
            return self._cliente.request(metodo, url, headers={**self._cabeceras, **kw.pop('headers', {})}, **kw)
        except httpx.HTTPError:
            # Sin detalles: la excepción original podría incluir la URL.
            raise AlmacenNoDisponible('El almacén de fotos no responde.') from None

    def guardar(self, clave, datos, mime=None):
        url = self._url(clave)
        if url is None:
            raise ValueError('Clave de objeto no válida.')
        r = self._enviar('POST', url, content=datos,
                         headers={'Content-Type': mime or mime_de_clave(clave), 'x-upsert': 'false'})
        if r.status_code not in (200, 201):
            registro.warning('Supabase Storage: subida respondió %s', r.status_code)
            raise AlmacenNoDisponible('No se pudo guardar la foto.')

    def leer(self, clave):
        url = self._url(clave)
        if url is None:
            return None
        r = self._enviar('GET', url)
        if _no_existe(r):
            return None
        if r.status_code != 200:
            registro.warning('Supabase Storage: lectura respondió %s', r.status_code)
            raise AlmacenNoDisponible('No se pudo leer la foto.')
        mime = r.headers.get('content-type', '').split(';')[0].strip()
        return r.content, mime if mime.startswith(('image/', 'audio/', 'video/')) or mime == 'application/pdf' else mime_de_clave(clave)

    def eliminar(self, clave):
        url = self._url(clave)
        if url is None:
            return
        r = self._enviar('DELETE', url)
        if r.status_code not in (200, 204) and not _no_existe(r):
            registro.warning('Supabase Storage: borrado respondió %s', r.status_code)
            raise AlmacenNoDisponible('No se pudo eliminar la foto.')


def crear_almacen(carpeta_disco, prefijo, entorno=None):
    """Supabase Storage si hay SUPABASE_PROJECT_URL y SUPABASE_SECRET_KEY; si no, disco."""
    env = os.environ if entorno is None else entorno
    url, clave = (env.get('SUPABASE_PROJECT_URL') or '').strip(), (env.get('SUPABASE_SECRET_KEY') or '').strip()
    if url and clave:
        return AlmacenSupabase(url, clave, (env.get('SUPABASE_STORAGE_BUCKET') or BUCKET_POR_DEFECTO).strip(), prefijo)
    return AlmacenDisco(carpeta_disco)
