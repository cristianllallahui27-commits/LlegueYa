"""API HTTP del Catálogo (adaptador de entrada)."""
import hashlib
import json
import re
import uuid
from typing import Optional
from starlette.concurrency import run_in_threadpool
from fastapi import APIRouter, File, Query, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from services.compartido.almacen import AlmacenMemoria
from services.compartido.sesion import VerificadorSesion
from .aplicacion import Catalogo
from .geo import crear_router_geo
from .infraestructura import AjustesMemoria
from .musica import AVISO_MAX_BYTES, CLAVE_SONIDO_AVISO, SONIDO_AVISO_ORIGINAL, Musica, detectar_medio, rango_bytes
from .transporte import crear_router_transporte
from services.compartido.limite import LimiteSimple
from .dominio import DatosLugarInvalidos, GuiaNoAcreditado, LimiteAportes, LugarNoEncontrado, TIPOS

# Respuestas públicas: el navegador guarda 60 s y el CDN (Cloudflare) 5 min.
CACHE_PUBLICA = 'public, max-age=60, s-maxage=300, stale-while-revalidate=60'

# Fotos que sube administración desde su computadora: se guardan en el almacén inyectado (disco o Supabase Storage).
FOTO_MAX_BYTES = 5 * 1024 * 1024
FORMATOS_FOTO = {b'\xff\xd8\xff': ('jpg', 'image/jpeg'), b'\x89PNG\r\n\x1a\n': ('png', 'image/png'), b'RIFF': ('webp', 'image/webp')}
NOMBRE_FOTO = re.compile(r'^[0-9a-f]{32}\.(jpg|png|webp)$')


def detectar_formato(datos: bytes):
    """Valida por los primeros bytes (no por la extensión que declara el navegador)."""
    for firma, formato in FORMATOS_FOTO.items():
        if datos.startswith(firma) and (firma != b'RIFF' or datos[8:12] == b'WEBP'):
            return formato
    return None


def foto_json(f):
    return None if f is None else {'url': f.url, 'autor': f.autor, 'licencia': f.licencia,
                                   'fuente_url': f.fuente_url, 'descripcion': f.descripcion}


def vista_previa(l):
    return {
        'id': l.id, 'slug': l.slug, 'nombre': l.nombre, 'tipo': l.tipo, 'destino': l.destino,
        'zona': l.zona, 'resumen': l.resumen, 'portada': foto_json(l.portada),
        'fotos_total': len(l.fotos), 'lat': l.lat, 'lon': l.lon, 'demostracion': l.demostracion,
        'aportado_por_guia': l.aportado_nombre or None,   # nombre del guía acreditado que lo aportó (nunca su id)
    }


def detalle(l):
    data = vista_previa(l)
    data.update({
        'descripcion': l.descripcion, 'fotos': [foto_json(f) for f in l.fotos],
        'como_llegar': l.como_llegar, 'recomendaciones': list(l.recomendaciones),
        'altitud_m': l.altitud_m, 'fuente': l.fuente, 'fuente_url': l.fuente_url,
        'revisado_en': l.revisado_en.isoformat() if l.revisado_en else None,
        'entrada': {'costo': l.entrada_costo, 'compra': l.entrada_compra, 'url': l.entrada_url},
    })
    return data


def respuesta_publica(request: Request, data) -> Response:
    """JSON con ETag: el cliente o el CDN reciben 304 si nada cambió."""
    cuerpo = json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode()
    etag = '"' + hashlib.sha256(cuerpo).hexdigest()[:32] + '"'
    headers = {'Cache-Control': CACHE_PUBLICA, 'ETag': etag}
    if request.headers.get('if-none-match') == etag:
        return Response(status_code=304, headers=headers)
    return Response(cuerpo, media_type='application/json', headers=headers)


class FavoritoEntrada(BaseModel):
    activo: bool


class FotoEntrada(BaseModel):
    url: str = Field(max_length=500)
    autor: str = Field('', max_length=120)
    licencia: str = Field('', max_length=80)
    fuente_url: str = Field('', max_length=500)
    descripcion: str = Field('', max_length=200)


class LugarEntrada(BaseModel):
    nombre: str = Field(max_length=120)
    tipo: str = Field(max_length=20)
    destino: str = Field(max_length=120)
    zona: str = Field('', max_length=120)
    resumen: str = Field(max_length=280)
    descripcion: str = Field(max_length=4000)
    lat: Optional[float] = None
    lon: Optional[float] = None
    altitud_m: Optional[int] = None
    como_llegar: str = Field('', max_length=1000)
    recomendaciones: list[str] = Field(default_factory=list, max_length=8)
    fuente_url: str = Field('', max_length=500)
    fotos: list[FotoEntrada] = Field(default_factory=list, max_length=8)
    entrada_costo: str = Field('', max_length=160)
    entrada_compra: str = Field('', max_length=10)
    entrada_url: str = Field('', max_length=500)


class PropuestaEntrada(BaseModel):
    """Lugar que propone un guía acreditado: solo arqueología o naturaleza, con foto y punto en el mapa."""
    nombre: str = Field(max_length=120)
    tipo: str = Field(max_length=20)
    destino: str = Field(max_length=120)
    resumen: str = Field('', max_length=280)
    descripcion: str = Field(max_length=4000)
    lat: Optional[float] = None
    lon: Optional[float] = None
    como_llegar: str = Field('', max_length=1000)
    fuente_url: str = Field('', max_length=500)   # fuente o referencia opcional (https)
    fotos: list[FotoEntrada] = Field(default_factory=list, max_length=8)


class EstadoEntrada(BaseModel):
    publicado: bool


class RechazoEntrada(BaseModel):
    motivo: str = Field(max_length=200)


def crear_router(catalogo: Catalogo, verificar: VerificadorSesion, terminales=None, almacen=None, ajustes=None) -> APIRouter:
    almacen = almacen if almacen is not None else AlmacenMemoria()
    ajustes = ajustes if ajustes is not None else AjustesMemoria()
    musica = Musica(ajustes, almacen)
    sonido_aviso = Musica(ajustes, almacen, clave=CLAVE_SONIDO_AVISO, original=SONIDO_AVISO_ORIGINAL, max_bytes=AVISO_MAX_BYTES,
                          nombre_por_defecto='Sonido de notificaciones', cache=musica._cache)
    router = APIRouter(prefix='/api/v1/catalogo')
    limite_fotos_guia = LimiteSimple(maximo=30, ventana=3600.0)   # fotos que un guía puede subir por hora

    @router.get('/lugares')
    def lugares(request: Request, tipo: Optional[str] = None, q: str = Query('', max_length=80),
                destino: Optional[str] = Query(None, max_length=120),
                desde: int = Query(0, ge=0), limite: int = Query(24, ge=1, le=48)):
        if tipo is not None and tipo not in TIPOS:
            return JSONResponse({'detail': 'Tipo no válido.'}, status_code=422)
        p = catalogo.explorar(tipo, q, destino, desde, limite)
        return respuesta_publica(request, {'items': [vista_previa(l) for l in p.items], 'total': p.total,
                                           'desde': p.desde, 'limite': p.limite})

    @router.get('/lugares/{slug}')
    async def lugar(slug: str, request: Request):
        usuario = await verificar(request)
        try:
            ficha = catalogo.ver(slug[:80], autenticado=usuario is not None)
        except LugarNoEncontrado:
            return JSONResponse({'detail': 'No encontramos ese lugar.'}, status_code=404)
        if ficha.completa:
            # Detalle personal: nunca debe quedar en una caché compartida.
            return JSONResponse({**detalle(ficha.lugar), 'requiere_sesion': False},
                                headers={'Cache-Control': 'private, no-store', 'Vary': 'Cookie'})
        return JSONResponse({**vista_previa(ficha.lugar), 'requiere_sesion': True},
                            headers={'Cache-Control': 'private, no-store', 'Vary': 'Cookie'})

    router.include_router(crear_router_geo())
    router.include_router(crear_router_transporte(terminales, verificar))

    @router.get('/mapa')
    def mapa(request: Request):
        return respuesta_publica(request, {'marcadores': [
            {'slug': l.slug, 'nombre': l.nombre, 'tipo': l.tipo, 'lat': l.lat, 'lon': l.lon,
             'zona': l.zona, 'portada': foto_json(l.portada)} for l in catalogo.mapa()]})

    @router.get('/destinos')
    def destinos(request: Request):
        return respuesta_publica(request, {'destinos': [
            {'nombre': d['nombre'], 'lugares': d['lugares'], 'portada': foto_json(d['portada'])}
            for d in catalogo.destinos()]})

    @router.put('/favoritos/{slug}')
    async def marcar(slug: str, request: Request, entrada: FavoritoEntrada):
        u = await verificar(request)
        if u is None:
            return JSONResponse({'detail': 'Inicia sesión para guardar lugares.', 'requiere_sesion': True}, status_code=401)
        try:
            catalogo.marcar_favorito(u.id, slug[:80], entrada.activo)
        except LugarNoEncontrado:
            return JSONResponse({'detail': 'No encontramos ese lugar.'}, status_code=404)
        return {'slug': slug, 'guardado': entrada.activo}

    @router.get('/favoritos')
    async def favoritos(request: Request):
        u = await verificar(request)
        if u is None:
            return JSONResponse({'detail': 'Inicia sesión para ver tus lugares guardados.', 'requiere_sesion': True}, status_code=401)
        return {'items': [vista_previa(l) for l in catalogo.mis_favoritos(u.id)]}

    async def guardar_foto_subida(foto):
        datos = await foto.read(FOTO_MAX_BYTES + 1)
        if len(datos) > FOTO_MAX_BYTES:
            return JSONResponse({'detail': 'La foto supera los 5 MB.'}, status_code=413)
        formato = detectar_formato(datos)
        if formato is None:
            return JSONResponse({'detail': 'Solo se aceptan fotos JPG, PNG o WebP.'}, status_code=422)
        nombre = f'{uuid.uuid4().hex}.{formato[0]}'
        await run_in_threadpool(almacen.guardar, nombre, datos, formato[1])
        return JSONResponse({'url': f'/api/v1/catalogo/fotos/{nombre}'}, status_code=201)

    # ------------------------------------------------------------ Guía de turismo acreditado
    async def guia(request):
        """(usuario, None) si es un guía acreditado; si no, (None, respuesta de error)."""
        u = await verificar(request)
        if u is None:
            return None, JSONResponse({'detail': 'Inicia sesión.', 'requiere_sesion': True}, status_code=401)
        if not await run_in_threadpool(catalogo.guia_acreditado, u.id):
            return None, JSONResponse({'detail': 'Solo los guías de turismo acreditados pueden proponer lugares.'}, status_code=403)
        return u, None

    @router.post('/lugares/propuestos')
    async def proponer(request: Request, entrada: PropuestaEntrada):
        u, r = await guia(request)
        if r:
            return r
        try:
            l = await run_in_threadpool(catalogo.proponer_lugar, u.id, entrada.model_dump())
        except GuiaNoAcreditado as ex:
            return JSONResponse({'detail': str(ex)}, status_code=403)
        except LimiteAportes as ex:
            return JSONResponse({'detail': str(ex)}, status_code=429)
        except DatosLugarInvalidos as ex:
            return JSONResponse({'detail': str(ex)}, status_code=422)
        return JSONResponse({**detalle(l), 'estado': 'en_revision'}, status_code=201)     # nunca publicado al instante

    @router.get('/mis-propuestas')
    async def mis_propuestas(request: Request):
        """Lo que propuso el guía y en qué estado está (en revisión, publicado, rechazado con su motivo, retirado)."""
        u, r = await guia(request)
        if r:
            return r
        items = await run_in_threadpool(catalogo.mis_propuestas, u.id)
        return JSONResponse({'items': [{'slug': l.slug, 'nombre': l.nombre, 'tipo': l.tipo, 'estado': e, 'motivo_rechazo': l.motivo_rechazo or None,
                                        'portada': foto_json(l.portada)} for l, e in items]}, headers={'Cache-Control': 'no-store'})

    @router.post('/lugares/propuestos/fotos')
    async def proponer_foto(request: Request, foto: UploadFile = File(...)):
        u, r = await guia(request)
        if r:
            return r
        if not limite_fotos_guia.permitir(u.id):
            return JSONResponse({'detail': 'Subiste muchas fotos seguidas. Espera un rato.'}, status_code=429)
        return await guardar_foto_subida(foto)

    # ------------------------------------------------------------ Administración
    async def solo_admin(request):
        u = await verificar(request)
        if u is None:
            return JSONResponse({'detail': 'Inicia sesión.', 'requiere_sesion': True}, status_code=401)
        if not u.admin:
            return JSONResponse({'detail': 'Solo administración puede gestionar lugares.'}, status_code=403)
        return None

    def guardar(entrada, slug=None, codigo=200):
        try:
            l = catalogo.guardar_lugar(entrada.model_dump(), slug)
        except DatosLugarInvalidos as ex:
            return JSONResponse({'detail': str(ex)}, status_code=422)
        except LugarNoEncontrado:
            return JSONResponse({'detail': 'No encontramos ese lugar.'}, status_code=404)
        estado = next((e for x, e in catalogo.lugares_admin() if x.slug == l.slug), 'publicado')
        return JSONResponse({**detalle(l), 'estado': estado}, status_code=codigo)

    @router.get('/admin/lugares')
    async def admin_lugares(request: Request):
        r = await solo_admin(request)
        if r:
            return r
        return JSONResponse({'items': [{**detalle(l), 'estado': e, 'motivo_rechazo': l.motivo_rechazo or None} for l, e in catalogo.lugares_admin()]},
                            headers={'Cache-Control': 'no-store'})

    @router.post('/admin/lugares')
    async def admin_crear(request: Request, entrada: LugarEntrada):
        return await solo_admin(request) or guardar(entrada, codigo=201)

    @router.put('/admin/lugares/{slug}')
    async def admin_editar(slug: str, request: Request, entrada: LugarEntrada):
        return await solo_admin(request) or guardar(entrada, slug[:80])

    @router.post('/admin/lugares/{slug}/estado')
    async def admin_estado(slug: str, request: Request, entrada: EstadoEntrada):
        r = await solo_admin(request)
        if r:
            return r
        try:
            return {'slug': slug, 'estado': catalogo.cambiar_estado_lugar(slug[:80], entrada.publicado)}
        except LugarNoEncontrado:
            return JSONResponse({'detail': 'No encontramos ese lugar.'}, status_code=404)

    @router.post('/admin/lugares/{slug}/rechazar')
    async def admin_rechazar(slug: str, request: Request, entrada: RechazoEntrada):
        r = await solo_admin(request)
        if r:
            return r
        try:
            return {'slug': slug, 'estado': catalogo.rechazar_lugar(slug[:80], entrada.motivo)}
        except DatosLugarInvalidos as ex:
            return JSONResponse({'detail': str(ex)}, status_code=422)
        except LugarNoEncontrado:
            return JSONResponse({'detail': 'No encontramos ese lugar.'}, status_code=404)

    @router.delete('/admin/lugares/{slug}')
    async def admin_eliminar(slug: str, request: Request):
        r = await solo_admin(request)
        if r:
            return r
        try:
            nombre = catalogo.eliminar_lugar(slug[:80])
        except LugarNoEncontrado:
            return JSONResponse({'detail': 'No encontramos ese lugar.'}, status_code=404)
        return {'slug': slug, 'eliminado': nombre}

    @router.delete('/admin/demostracion')
    async def admin_quitar_demostracion(request: Request):
        r = await solo_admin(request)
        if r:
            return r
        return {'eliminados': catalogo.eliminar_demostracion()}

    @router.post('/admin/fotos')
    async def admin_subir_foto(request: Request, foto: UploadFile = File(...)):
        r = await solo_admin(request)
        if r:
            return r
        return await guardar_foto_subida(foto)

    @router.get('/fotos/{nombre}')
    def foto_propia(nombre: str):
        if not NOMBRE_FOTO.match(nombre):
            return JSONResponse({'detail': 'Foto no disponible.'}, status_code=404)
        encontrada = almacen.leer(nombre)
        if encontrada is None:
            return JSONResponse({'detail': 'Foto no disponible.'}, status_code=404)
        mime = {'jpg': 'image/jpeg', 'png': 'image/png', 'webp': 'image/webp'}[nombre.rsplit('.', 1)[1]]
        return Response(encontrada[0], media_type=mime, headers={'Cache-Control': 'public, max-age=86400'})

    # ------------------------------------------------------------ Sonidos que administración puede cambiar
    # Dos ajustes iguales: la música de la puerta de acceso y el sonido de las notificaciones (Chaski). Comparten validación,
    # almacén y el GET de archivos (/musica/{nombre}, con Range y caché inmutable).
    def rutas_sonido(sonido, ruta, etiqueta, max_mb, formatos):
        extra = {'requestBody': {'required': True, 'content': {'multipart/form-data': {'schema': {
            'type': 'object', 'required': ['archivo'], 'properties': {'archivo': {'type': 'string', 'format': 'binary'}}}}}}}

        def actual():
            return JSONResponse(sonido.actual(), headers={'Cache-Control': 'public, max-age=30, s-maxage=30'})

        async def subir(request: Request):
            r = await solo_admin(request)   # primero el permiso: a quien no es admin no se le lee el cuerpo
            if r:
                return r
            try:
                form = await request.form()
            except Exception:
                return JSONResponse({'detail': 'Envía el archivo como formulario (campo «archivo»).'}, status_code=422)
            archivo = form.get('archivo')
            if not hasattr(archivo, 'read'):
                return JSONResponse({'detail': 'Falta el archivo de audio o video.'}, status_code=422)
            datos = await archivo.read(sonido.max_bytes + 1)
            if len(datos) > sonido.max_bytes:
                return JSONResponse({'detail': f'El archivo supera los {max_mb} MB.'}, status_code=413)
            formato = detectar_medio(datos)
            if formato is None:
                return JSONResponse({'detail': formatos}, status_code=422)
            nueva = await run_in_threadpool(sonido.reemplazar, datos, formato[0], formato[1], archivo.filename)
            return JSONResponse(nueva, status_code=201)

        async def restablecer(request: Request):
            r = await solo_admin(request)
            if r:
                return r
            return await run_in_threadpool(sonido.restablecer)

        router.add_api_route(f'/{ruta}', actual, methods=['GET'], name=f'{etiqueta}_actual')
        router.add_api_route(f'/admin/{ruta}', subir, methods=['POST'], name=f'{etiqueta}_subir', openapi_extra=extra, status_code=201)
        router.add_api_route(f'/admin/{ruta}', restablecer, methods=['DELETE'], name=f'{etiqueta}_restablecer')

    formatos = 'Solo se aceptan audio MP3, M4A, OGG o WebM, o video MP4.'
    rutas_sonido(musica, 'musica', 'musica', 20, formatos)
    rutas_sonido(sonido_aviso, 'sonido-aviso', 'sonido_aviso', 5, formatos)

    @router.get('/musica/{nombre}')
    def musica_archivo(nombre: str, request: Request):
        encontrado = musica.archivo(nombre)
        if encontrado is None:
            return JSONResponse({'detail': 'Música no disponible.'}, status_code=404)
        datos, mime = encontrado
        total = len(datos)
        cabeceras = {'Accept-Ranges': 'bytes', 'Cache-Control': 'public, max-age=31536000, immutable'}
        rango = rango_bytes(request.headers.get('range', ''), total)
        if rango == 'invalido':
            return Response(status_code=416, headers={**cabeceras, 'Content-Range': f'bytes */{total}'})
        if rango is None:
            return Response(datos, media_type=mime, headers=cabeceras)
        ini, fin = rango
        return Response(datos[ini:fin + 1], status_code=206, media_type=mime,
                        headers={**cabeceras, 'Content-Range': f'bytes {ini}-{fin}/{total}'})

    return router
