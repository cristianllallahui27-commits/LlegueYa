"""API de Publicidad: planes públicos, solicitudes del negocio, cobro en línea (Izipay) y panel administrativo."""
import logging
from typing import Optional
from urllib.parse import parse_qsl, quote
from starlette.concurrency import run_in_threadpool
from fastapi import APIRouter, File, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from pydantic import BaseModel, Field
from services.compartido.limite import LimiteSimple
from services.compartido.sesion import VerificadorSesion
from .aplicacion import CARTA_MAX_BYTES, FOTO_MAX_BYTES, UUID_ORDEN, Publicidad
from .dominio import (NIVELES, NIVELES_GUIA, REQUISITOS, ROTULO_CARTA, RUBROS, ArchivoGrande, ConflictoVersion, NoEncontrada, NotificacionInvalida, PlanVigente,
                      PermisoDenegado, ReglaPublicidad, codigo_solicitud, ruc_publico)
from .pagina_simulador import pagina_error, pagina_pago

registro = logging.getLogger('llegueya.pagos')
log = logging.getLogger('llegueya.publicidad')
FORM_MAX_BYTES = 32 * 1024

SESION = {'detail': 'Inicia sesión para continuar.', 'requiere_sesion': True}
SOLO_ADMIN = {'detail': 'Solo administración puede hacer esto.'}


def plan_json(p):
    return {'id': p.id, 'nombre': p.nombre, 'descripcion': p.descripcion, 'precio': str(p.precio), 'moneda': p.moneda,
            'duracion_dias': p.duracion_dias, 'destacado': p.destacado, 'activo': p.activo,
            'gratuidad_inicial': p.gratuidad_inicial, 'nivel': p.nivel, 'nivel_nombre': NIVELES[p.nivel].nombre,
            'link_pago': p.link_pago}


def nivel_json(n):
    return {'id': n.id, 'nombre': n.nombre, 'lema': n.lema, 'beneficios': n.beneficios(),
            'limites': {'fotos': n.fotos, 'videos': n.videos, 'ofertas': n.ofertas, 'descripcion': n.descripcion,
                        'contacto': n.contacto, 'completo': n.completo, 'carta': n.carta, 'carta_archivo': n.carta_archivo,
                        'calificable': n.calificable, 'servicios': n.servicios, 'capacidad': n.capacidad}}


def extras_json(s, nivel, con_contacto):
    """Campos que dependen del nivel del plan. WhatsApp solo con sesión."""
    data = {'fotos': s.fotos[:nivel.fotos], 'videos': s.videos[:nivel.videos]}
    if nivel.contacto:
        data['whatsapp'] = s.whatsapp if con_contacto else None
    if nivel.completo:
        data['horario'] = s.horario
    if nivel.carta:
        data['carta'] = [oferta_json(o) for o in s.carta]
    if nivel.servicios:
        data['servicios'] = s.servicios
    if nivel.capacidad:
        data.update({'habitaciones': s.habitaciones, 'capacidad': s.capacidad})
    if nivel.carta_archivo and s.carta_archivo:
        data['carta_archivo'] = s.carta_archivo
    return data


def calificacion_json(s, nivel):
    """{promedio, total} de un negocio Plus o Premium (promedio con un decimal; None si aún no hay votos); None si su nivel no califica."""
    if not nivel.calificable or s.calificacion is None:
        return None
    return {'promedio': s.calificacion[0], 'total': s.calificacion[1]}


def baja_json(b):
    return {'permitida': b['permitida'], 'desde': b['desde'].isoformat() if b['desde'] else None, 'motivo': b['motivo']}


def solicitud_json(s, pub, admin=False):
    data = {'id': s.id, 'negocio': s.negocio, 'rubro': s.rubro, 'rubro_nombre': RUBROS[s.rubro],
            'descripcion': s.descripcion, 'contacto': s.contacto, 'enlace': s.enlace, 'lugar_slug': s.lugar_slug,
            'ruc': s.ruc, 'direccion': s.direccion, 'lat': s.lat, 'lon': s.lon, 'ofertas': [oferta_json(o) for o in s.ofertas],
            'plan': plan_json(pub.plan_de(s)), 'estado': s.estado, 'pago': s.pago, 'monto': str(s.monto),
            'requisitos': s.requisitos, 'motivo': s.motivo, 'creada_en': s.creada_en.isoformat(),
            'inicio': s.inicio.isoformat() if s.inicio else None, 'fin': s.fin.isoformat() if s.fin else None,
            'fotos': s.fotos, 'videos': s.videos, 'whatsapp': s.whatsapp, 'horario': s.horario,
            'carta': [oferta_json(o) for o in s.carta], 'servicios': s.servicios, 'habitaciones': s.habitaciones,
            'capacidad': s.capacidad, 'carta_archivo': s.carta_archivo, 'nivel': pub.nivel(s),
            # Solo la ven el dueño y administración (esta función no arma la ficha pública).
            'acreditacion': s.acreditacion, 'ficha': ficha_json(s, pub, con_contacto=True),
            'guia_acreditado': s.rubro == 'guia' and pub.guia_acreditado(s.usuario_id) is not None,
            'en_prueba': pub.nivel(s) == 'guia_prueba',
            'calificacion': calificacion_json(s, NIVELES[pub.nivel(s)]),
            'codigo_pago': codigo_solicitud(s.id), 'pago_reportado': pago_reportado_json(s),
            'suscripcion': suscripcion_json(pub.suscripcion(s)), 'baja': baja_json(pub.baja_info(s))}
    if admin:
        data.update({'solicitante': s.solicitante, 'usuario_id': s.usuario_id, 'referencia_pago': s.referencia_pago})
    return data


def local_json(s):
    """Dirección y ubicación públicas: las del negocio; en un guía, solo las del local que declaró en su ficha (si no, ninguna)."""
    if s.rubro == 'guia':
        loc = (s.ficha or {}).get('local')
        return {'direccion': loc['direccion'] if loc else '', 'lat': loc['lat'] if loc else None, 'lon': loc['lon'] if loc else None}
    return {'direccion': s.direccion, 'lat': s.lat, 'lon': s.lon}


def ficha_json(s, pub, con_contacto):
    """Ficha del guía lista para mostrar (lugares con su nombre). El contacto solo con sesión; None si el negocio no es guía."""
    f = s.ficha
    if s.rubro != 'guia' or not f:
        return None
    salida = {k: v for k, v in f.items() if k not in ('numero', 'lugares', 'prueba_en')}
    nombres = pub.lugares_publicados(f.get('lugares', [])) or {}
    salida['lugares'] = [{'slug': x, 'nombre': nombres.get(x, x) if isinstance(nombres, dict) else x} for x in f.get('lugares', []) if x in nombres]
    if con_contacto:
        salida['numero'] = f.get('numero')
    return salida


def pago_reportado_json(s):
    """El pago hecho con el link de Izipay que espera verificación (dueño y administración lo ven igual)."""
    r = s.pago_reportado
    if not r or (r.get('cambio', 'inicial') != 'inicial' and r.get('cambio') != s.cambio_id):
        return None                                  # el reporte era de un cambio de plan que ya no está en curso
    return {'operacion': r['operacion'], 'monto': r['monto'], 'moneda': r['moneda'], 'fecha': r['fecha'],
            'codigo': codigo_solicitud(s.id), 'estado': 'por_verificar'}


def suscripcion_json(x):
    """Plan vigente del negocio, su vencimiento (el Básico no vence) y el cambio de plan en curso."""
    cambio = x['cambio']
    return {'plan': plan_json(x['plan']), 'nivel': x['nivel'], 'sin_vencimiento': x['sin_vencimiento'],
            'fin': x['fin'].isoformat() if x['fin'] else None, 'dias_restantes': x['dias_restantes'], 'por_vencer': x['por_vencer'],
            'cambio': {'tipo': cambio['tipo'], 'plan': plan_json(cambio['plan']), 'pago': cambio['pago'],
                       'aplica_desde': cambio['aplica_desde'].isoformat() if cambio['aplica_desde'] else None} if cambio else None,
            'vencio': {'plan': x['vencio']['plan'].nombre, 'en': x['vencio']['en'].isoformat()} if x['vencio'] else None}


def recortar(texto, maximo):
    return texto if len(texto) <= maximo else texto[:maximo - 1].rstrip() + '…'


def oferta_json(o):
    return {'nombre': o['nombre'], 'precio_desde': str(o['precio_desde']) if o['precio_desde'] is not None else None,
            'detalle': o['detalle']}


def negocio_json(s, pub, con_sesion, usuario_id=None):
    """Ficha pública según el nivel del plan. El contacto (Plus y Premium) se muestra solo con sesión (SDD)."""
    nivel = NIVELES[pub.nivel(s)]
    contacto = con_sesion and nivel.contacto
    return {'id': s.id, 'negocio': s.negocio, 'rubro': s.rubro, 'rubro_nombre': RUBROS[s.rubro],
            'descripcion': recortar(s.descripcion, nivel.descripcion), **({} if s.rubro == 'guia' else {'ruc': ruc_publico(s.ruc)}), **local_json(s),
            'ofertas': [oferta_json(o) for o in s.ofertas[:nivel.ofertas]], 'lugar_slug': s.lugar_slug,
            'patrocinado': pub.patrocinado(s), 'verificado': True, 'nivel': nivel.id, 'nivel_nombre': nivel.nombre,
            'contacto': s.contacto if contacto and nivel.completo else None,
            'enlace': s.enlace if (contacto and nivel.completo) or (s.rubro == 'guia' and nivel.id == 'guia') else None,
            'requiere_sesion': nivel.contacto and not con_sesion, 'calificacion': calificacion_json(s, nivel),
            **({'mi_calificacion': s.mi_calificacion, 'es_mio': usuario_id is not None and s.usuario_id == usuario_id}
               if con_sesion and nivel.calificable else {}), **extras_json(s, nivel, contacto),
            **({'ficha': ficha_json(s, pub, con_sesion)} if s.rubro == 'guia' else {})}


def anuncio_json(s, pub):
    nivel = pub.nivel(s)
    n = NIVELES[nivel]
    data = {'id': s.id, 'negocio': s.negocio, 'rubro': RUBROS[s.rubro], 'rubro_id': s.rubro, 'descripcion': recortar(s.descripcion, n.descripcion),
            'contacto': s.contacto if n.completo else None, 'enlace': s.enlace if n.completo else None,
            'whatsapp': s.whatsapp if n.contacto else None, 'lugar_slug': s.lugar_slug,
            'foto': s.fotos[0] if s.fotos else None,
            'destacado': nivel == 'premium', 'nivel': nivel, 'verificado': True, 'calificacion': calificacion_json(s, n)}
    if nivel != 'basico':   # más detalle cuanto mayor es el plan
        data.update({'direccion': s.direccion, 'ofertas': [oferta_json(o) for o in s.ofertas[:n.ofertas]]})
    if nivel == 'premium':
        data.update({'lat': s.lat, 'lon': s.lon})
    return data


class SolicitudEntrada(BaseModel):
    negocio: str = Field(max_length=150)
    rubro: str = Field(max_length=20)
    descripcion: str = Field(max_length=1200)
    contacto: str = Field(max_length=150)
    plan_id: str = Field(max_length=40)
    enlace: str = Field(default='', max_length=220)
    lugar_slug: Optional[str] = Field(default=None, max_length=80)
    ruc: str = Field(max_length=20)
    direccion: str = Field(default='', max_length=200)   # los guías no la envían: su local va (opcional) en la ficha
    lat: Optional[float] = None
    lon: Optional[float] = None
    ofertas: list = Field(default_factory=list, max_length=20)
    fotos: list = Field(default_factory=list, max_length=10)
    videos: list = Field(default_factory=list, max_length=3)
    whatsapp: str = Field(default='', max_length=20)
    horario: str = Field(default='', max_length=140)
    carta: list = Field(default_factory=list, max_length=40)
    servicios: list = Field(default_factory=list, max_length=20)
    habitaciones: Optional[int] = None
    capacidad: Optional[int] = None
    carta_archivo: Optional[dict] = None   # {url, nombre} de un archivo subido con POST /cartas
    acreditacion: Optional[dict] = None    # {url, nombre} de un archivo subido con POST /acreditaciones (obligatoria en el rubro guía)
    ficha: Optional[dict] = None           # ficha del guía (obligatoria en el rubro guía); los límites los valida la aplicación


class DatosEntrada(BaseModel):
    """Solo se cambia lo que se envía. El RUC, el rubro, el plan y la carta en archivo tienen su propio trámite."""
    negocio: Optional[str] = Field(default=None, max_length=150)
    descripcion: Optional[str] = Field(default=None, max_length=1200)
    contacto: Optional[str] = Field(default=None, max_length=150)
    enlace: Optional[str] = Field(default=None, max_length=220)
    lugar_slug: Optional[str] = Field(default=None, max_length=80)
    direccion: Optional[str] = Field(default=None, max_length=200)
    lat: Optional[float] = None
    lon: Optional[float] = None
    ofertas: Optional[list] = Field(default=None, max_length=20)
    fotos: Optional[list] = Field(default=None, max_length=10)
    videos: Optional[list] = Field(default=None, max_length=3)
    whatsapp: Optional[str] = Field(default=None, max_length=20)
    horario: Optional[str] = Field(default=None, max_length=140)
    carta: Optional[list] = Field(default=None, max_length=40)
    servicios: Optional[list] = Field(default=None, max_length=20)
    habitaciones: Optional[int] = None
    capacidad: Optional[int] = None


class CartaEntrada(BaseModel):
    carta_archivo: Optional[dict] = None   # None quita la carta


class CalificacionEntrada(BaseModel):
    estrellas: int = Field(ge=1, le=5)
    comentario: Optional[str] = Field(default=None, max_length=400)   # solo reseñas de guías; la aplicación limita a 200 y filtra enlaces


class FichaEntrada(BaseModel):
    ficha: dict
    fotos: Optional[list] = Field(default=None, max_length=6)
    enlace: Optional[str] = Field(default=None, max_length=220)
    carne: Optional[str] = Field(default=None, max_length=40)    # solo administración
    ruc: Optional[str] = Field(default=None, max_length=24)      # solo administración
    nombre_completo: Optional[str] = Field(default=None, max_length=80)   # solo administración


class PlanEntrada(BaseModel):
    nombre: str = Field(max_length=80)
    descripcion: str = Field(default='', max_length=320)
    precio: str = Field(max_length=12)
    duracion_dias: int = Field(default=0, ge=0, le=365)   # 0 solo para el Básico (sin fecha límite); el dominio lo valida
    destacado: bool = False
    nivel: Optional[str] = Field(default=None, max_length=10)
    moneda: str = Field(default='PEN', max_length=3)
    link_pago: Optional[str] = Field(default=None, max_length=120)


class PlanCambio(BaseModel):
    activo: Optional[bool] = None
    precio: Optional[str] = Field(default=None, max_length=12)
    moneda: Optional[str] = Field(default=None, max_length=3)
    duracion_dias: Optional[int] = Field(default=None, ge=0, le=365)
    nombre: Optional[str] = Field(default=None, max_length=80)
    descripcion: Optional[str] = Field(default=None, max_length=320)
    link_pago: Optional[str] = Field(default=None, max_length=120)   # '' lo quita


class PagoReportadoEntrada(BaseModel):
    operacion: str = Field(max_length=40)


class RechazoReporteEntrada(BaseModel):
    motivo: str = Field(default='', max_length=200)


class RequisitoEntrada(BaseModel):
    requisito: str = Field(max_length=120)
    cumple: bool


class PagoEntrada(BaseModel):
    referencia: str = Field(max_length=100)
    monto: Optional[str] = Field(default=None, max_length=12)
    moneda: Optional[str] = Field(default=None, max_length=3)


class CambioPlanEntrada(BaseModel):
    plan_id: str = Field(max_length=40)


class DecisionEntrada(BaseModel):
    aprobar: bool
    motivo: str = Field(default='', max_length=320)


def orden_json(o):
    return {'orden_id': o.id, 'estado': o.estado, 'tipo': o.tipo, 'monto': str(o.monto), 'moneda': o.moneda,
            'solicitud_id': o.solicitud_id, 'plan_id': o.plan_id, 'simulado': o.proveedor == 'simulador'}


def crear_router(pub: Publicidad, verificar: VerificadorSesion, limite_pago: Optional[LimiteSimple] = None) -> APIRouter:
    router = APIRouter(prefix='/api/v1/publicidad')
    limite_pago = limite_pago or LimiteSimple(maximo=10, ventana=60.0)   # por usuario, no por IP

    def error(e):
        if isinstance(e, NoEncontrada):
            return JSONResponse({'detail': 'No encontramos ese registro.'}, status_code=404)
        if isinstance(e, PermisoDenegado):
            return JSONResponse({'detail': str(e)}, status_code=403)
        if isinstance(e, PlanVigente):
            return JSONResponse({'detail': str(e)}, status_code=409)
        if isinstance(e, ArchivoGrande):
            return JSONResponse({'detail': str(e)}, status_code=413)
        return JSONResponse({'detail': str(e)}, status_code=422)

    async def admin(request):
        u = await verificar(request)
        if u is None:
            return None, JSONResponse(SESION, status_code=401)
        if not u.admin:
            return None, JSONResponse(SOLO_ADMIN, status_code=403)
        return u, None

    @router.get('/rubros')
    def rubros():
        return {'rubros': [{'id': k, 'nombre': v, 'requisitos': list(REQUISITOS[k]), 'rotulo_carta': ROTULO_CARTA[k]}
                           for k, v in RUBROS.items()]}

    @router.get('/planes')
    async def planes(request: Request, rubro: Optional[str] = None):
        # Los planes del guía solo salen con `?rubro=guia`; sin rubro (o con otro) se devuelven los de los demás negocios.
        u = await verificar(request)
        guia = rubro == 'guia'
        lista = await run_in_threadpool(lambda: pub.planes_guia(u.id if u else None) if guia else [p for p in pub.planes() if p.nivel not in NIVELES_GUIA])
        # `pagos.simulador`: la pasarela es el simulador de demostración (solo si el servidor lo permite); la web ofrece «Simular pago».
        return {'planes': [plan_json(p) for p in lista], 'niveles': [nivel_json(n) for n in NIVELES.values()],
                'pagos': {'simulador': bool(pub.pasarela is not None and pub.pasarela.simulada)}}

    @router.post('/fotos')
    async def subir_foto(request: Request, foto: UploadFile = File(...)):
        u = await verificar(request)
        if u is None:
            return JSONResponse(SESION, status_code=401)
        try:
            url = await run_in_threadpool(pub.subir_foto, u.id, await foto.read(FOTO_MAX_BYTES + 1))
        except ReglaPublicidad as ex:
            return error(ex)
        return JSONResponse({'url': url}, status_code=201)

    @router.post('/cartas')
    async def subir_carta(request: Request, archivo: UploadFile = File(...)):
        u = await verificar(request)
        if u is None:
            return JSONResponse(SESION, status_code=401)
        try:
            cuerpo = await run_in_threadpool(pub.subir_carta, u.id, await archivo.read(CARTA_MAX_BYTES + 1))
        except ReglaPublicidad as ex:
            return error(ex)
        return JSONResponse({**cuerpo, 'nombre': (archivo.filename or '')[:80]}, status_code=201)

    @router.get('/cartas/{nombre}')
    async def ver_carta(nombre: str, request: Request):
        u = await verificar(request)
        r = await run_in_threadpool(pub.carta, nombre[:60], u.id if u else None, bool(u and u.admin))
        if r is None:
            return JSONResponse({'detail': 'Archivo no disponible.'}, status_code=404)
        # Pública solo si es la carta de un negocio aprobado; la vista previa del dueño o de administración no se guarda en caché.
        cache = 'public, max-age=86400' if r[2] else 'private, no-store'
        return Response(r[0], media_type=r[1], headers={'Cache-Control': cache, 'Content-Disposition': 'inline',
                                                        'X-Content-Type-Options': 'nosniff'})

    @router.post('/acreditaciones')
    async def subir_acreditacion(request: Request, archivo: UploadFile = File(...)):
        u = await verificar(request)
        if u is None:
            return JSONResponse(SESION, status_code=401)
        try:
            cuerpo = await run_in_threadpool(pub.subir_acreditacion, u.id, await archivo.read(CARTA_MAX_BYTES + 1))
        except ReglaPublicidad as ex:
            return error(ex)
        return JSONResponse({**cuerpo, 'nombre': (archivo.filename or '')[:80]}, status_code=201)

    @router.get('/acreditaciones/{nombre}')
    async def ver_acreditacion(nombre: str, request: Request):
        u = await verificar(request)
        if u is None:
            return JSONResponse(SESION, status_code=401)
        r = await run_in_threadpool(pub.acreditacion, nombre[:60], u.id, bool(u.admin))
        if r is None:
            return JSONResponse({'detail': 'Archivo no disponible.'}, status_code=404)
        # Privada: nunca se guarda en caché compartida ni se muestra al público, aunque el negocio esté aprobado.
        return Response(r[0], media_type=r[1], headers={'Cache-Control': 'private, no-store', 'Content-Disposition': 'inline',
                                                        'X-Content-Type-Options': 'nosniff'})

    @router.get('/fotos/{nombre}')
    def ver_foto(nombre: str):
        r = pub.foto(nombre[:60])
        if r is None:
            return JSONResponse({'detail': 'Foto no disponible.'}, status_code=404)
        return Response(r[0], media_type=r[1], headers={'Cache-Control': 'public, max-age=86400'})

    @router.get('/anuncios')
    def anuncios():
        return {'anuncios': [anuncio_json(s, pub) for s in pub.anuncios()]}

    @router.get('/directorio')
    async def directorio(request: Request, rubro: Optional[str] = None):
        u = await verificar(request)
        try:   # la base se consulta en un hilo: no bloquea el servidor mientras responde PostgreSQL
            cuerpo = await run_in_threadpool(lambda: {'items': [negocio_json(s, pub, u is not None, u.id if u else None) for s in pub.directorio(rubro, u.id if u else None)]})
        except ReglaPublicidad as ex:
            return error(ex)
        return JSONResponse(cuerpo, headers={'Cache-Control': 'private, no-store', 'Vary': 'Cookie'})

    @router.post('/solicitudes')
    async def solicitar(request: Request, e: SolicitudEntrada):
        u = await verificar(request)
        if u is None:
            return JSONResponse(SESION, status_code=401)
        try:
            cuerpo = await run_in_threadpool(lambda: solicitud_json(
                pub.solicitar(u.id, u.nombre, e.negocio, e.rubro, e.descripcion, e.contacto, e.plan_id, e.enlace,
                              e.lugar_slug, e.direccion, e.lat, e.lon, e.ofertas, e.fotos, e.videos, e.whatsapp,
                              e.horario, e.carta, e.servicios, e.habitaciones, e.capacidad, ruc=e.ruc, carta_archivo=e.carta_archivo,
                              acreditacion=e.acreditacion, ficha=e.ficha), pub))
        except (ReglaPublicidad, NoEncontrada) as ex:
            return error(ex)
        return JSONResponse(cuerpo, status_code=201)

    @router.get('/mis-solicitudes')
    async def mias(request: Request):
        u = await verificar(request)
        if u is None:
            return JSONResponse(SESION, status_code=401)
        return await run_in_threadpool(lambda: {'items': [solicitud_json(s, pub) for s in pub.mis_solicitudes(u.id)]})

    @router.put('/mis-solicitudes/{sid}/carta')
    async def cambiar_carta(sid: str, request: Request, e: CartaEntrada):
        u = await verificar(request)
        if u is None:
            return JSONResponse(SESION, status_code=401)
        try:
            return await run_in_threadpool(lambda: solicitud_json(pub.cambiar_carta(u.id, sid[:40], e.carta_archivo), pub))
        except (ReglaPublicidad, NoEncontrada) as ex:
            return error(ex)

    @router.put('/mis-solicitudes/{sid}/datos')
    async def cambiar_datos(sid: str, request: Request, e: DatosEntrada):
        u = await verificar(request)
        if u is None:
            return JSONResponse(SESION, status_code=401)
        try:
            return await run_in_threadpool(lambda: solicitud_json(pub.cambiar_datos(u.id, sid[:40], {k: getattr(e, k) for k in e.model_fields_set}), pub))
        except (ReglaPublicidad, NoEncontrada) as ex:
            return error(ex)

    @router.delete('/mis-solicitudes/{sid}')
    async def dar_de_baja(sid: str, request: Request):
        u = await verificar(request)
        if u is None:
            return JSONResponse(SESION, status_code=401)
        try:
            return await run_in_threadpool(lambda: solicitud_json(pub.dar_de_baja(u.id, sid[:40]), pub))
        except (ReglaPublicidad, NoEncontrada) as ex:
            return error(ex)

    @router.put('/negocios/{nid}/calificacion')
    async def calificar(nid: str, request: Request, e: CalificacionEntrada):
        u = await verificar(request)
        if u is None:
            return JSONResponse(SESION, status_code=401)
        try:
            return await run_in_threadpool(pub.calificar, u.id, nid[:40], e.estrellas, e.comentario, u.nombre)
        except (ReglaPublicidad, NoEncontrada) as ex:
            return error(ex)

    @router.delete('/negocios/{nid}/calificacion')
    async def quitar_calificacion(nid: str, request: Request):
        u = await verificar(request)
        if u is None:
            return JSONResponse(SESION, status_code=401)
        try:
            return await run_in_threadpool(pub.quitar_calificacion, u.id, nid[:40])
        except (ReglaPublicidad, NoEncontrada) as ex:
            return error(ex)

    @router.get('/negocios/{nid}/resenas')
    async def resenas(nid: str):
        try:
            cuerpo = await run_in_threadpool(lambda: pub.resenas(nid[:40]))
        except NoEncontrada as ex:
            return error(ex)
        # Nunca el id interno de quien reseñó: solo su nombre público.
        return JSONResponse({**cuerpo, 'items': [{'estrellas': i['estrellas'], 'comentario': i['comentario'], 'autor': i['autor'],
                                                    'fecha': i['fecha'].isoformat() if i['fecha'] else None} for i in cuerpo['items']]},
                            headers={'Cache-Control': 'no-store'})

    @router.put('/mis-solicitudes/{sid}/ficha')
    async def cambiar_ficha(sid: str, request: Request, e: FichaEntrada):
        u = await verificar(request)
        if u is None:
            return JSONResponse(SESION, status_code=401)
        try:
            return await run_in_threadpool(lambda: solicitud_json(pub.cambiar_ficha(sid[:40], e.ficha, usuario_id=u.id, fotos=e.fotos, enlace=e.enlace, carne=e.carne, ruc=e.ruc, nombre_completo=e.nombre_completo), pub))
        except (ReglaPublicidad, NoEncontrada, PermisoDenegado) as ex:
            return error(ex)

    @router.get('/admin/negocios/{nid}/resenas')
    async def resenas_admin(nid: str, request: Request):
        _, r = await admin(request)
        if r:
            return r
        try:
            cuerpo = await run_in_threadpool(lambda: pub.resenas(nid[:40], 50))
        except NoEncontrada as ex:
            return error(ex)
        return {**cuerpo, 'items': [{**i, 'fecha': i['fecha'].isoformat() if i['fecha'] else None} for i in cuerpo['items']]}

    @router.put('/admin/solicitudes/{sid}/ficha')
    async def admin_ficha(sid: str, request: Request, e: FichaEntrada):
        a, r = await admin(request)
        if r:
            return r
        try:
            cuerpo = await run_in_threadpool(lambda: solicitud_json(pub.cambiar_ficha(sid[:40], e.ficha, fotos=e.fotos, enlace=e.enlace, admin_id=a.id, carne=e.carne, ruc=e.ruc, nombre_completo=e.nombre_completo), pub, admin=True))
        except (ReglaPublicidad, NoEncontrada) as ex:
            return error(ex)
        log.info('admin %s editó la ficha del guía %s', a.id, sid[:40])
        return cuerpo

    @router.delete('/admin/negocios/{nid}/resenas/{usuario_id}')
    async def quitar_resena(nid: str, usuario_id: str, request: Request):
        a, r = await admin(request)
        if r:
            return r
        try:
            cuerpo = await run_in_threadpool(pub.quitar_resena, nid[:40], usuario_id[:64])
        except (ReglaPublicidad, NoEncontrada) as ex:
            return error(ex)
        log.info('admin %s quitó una reseña del negocio %s', a.id, nid[:40])
        return cuerpo

    @router.post('/mis-solicitudes/{sid}/cambio-plan')
    async def cambio_plan(sid: str, request: Request, e: CambioPlanEntrada):
        u = await verificar(request)
        if u is None:
            return JSONResponse(SESION, status_code=401)
        try:
            return await run_in_threadpool(lambda: solicitud_json(pub.solicitar_cambio_plan(u.id, sid[:40], e.plan_id[:40]), pub))
        except (ReglaPublicidad, NoEncontrada) as ex:
            return error(ex)

    @router.post('/mis-solicitudes/{sid}/pago-reportado')
    async def pago_reportado(sid: str, request: Request, e: PagoReportadoEntrada):
        u = await verificar(request)
        if u is None:
            return JSONResponse(SESION, status_code=401)
        if not limite_pago.permitir(u.id):
            return JSONResponse({'detail': 'Vas muy rápido. Espera un minuto y vuelve a intentarlo.'}, status_code=429)
        try:
            return await run_in_threadpool(lambda: solicitud_json(pub.reportar_pago(u.id, sid[:40], e.operacion), pub))
        except (ReglaPublicidad, NoEncontrada) as ex:
            return error(ex)

    @router.post('/mis-solicitudes/{sid}/pago')
    async def iniciar_pago(sid: str, request: Request):
        u = await verificar(request)
        if u is None:
            return JSONResponse(SESION, status_code=401)
        if not limite_pago.permitir(u.id):
            return JSONResponse({'detail': 'Vas muy rápido. Espera un minuto y vuelve a intentar el pago.'}, status_code=429)
        try:
            return await run_in_threadpool(lambda: pub.iniciar_pago(u.id, sid[:40]))
        except (ReglaPublicidad, NoEncontrada) as ex:
            return error(ex)

    @router.get('/pagos/{orden_id}')
    async def estado_pago(orden_id: str, request: Request):
        u = await verificar(request)
        if u is None:
            return JSONResponse(SESION, status_code=401)
        try:
            return orden_json(await run_in_threadpool(lambda: pub.estado_orden(u.id, orden_id[:40])))
        except (ReglaPublicidad, NoEncontrada) as ex:
            return error(ex)

    # --- administración --------------------------------------------------
    @router.get('/admin/solicitudes')
    async def todas(request: Request, estado: Optional[str] = None):
        _, r = await admin(request)
        if r:
            return r
        return await run_in_threadpool(lambda: {'items': [solicitud_json(s, pub, admin=True) for s in pub.solicitudes(estado)],
                                                'planes': [plan_json(p) for p in pub.planes(solo_activos=False)]})

    @router.post('/admin/planes')
    async def nuevo_plan(request: Request, e: PlanEntrada):
        _, r = await admin(request)
        if r:
            return r
        try:
            plan = await run_in_threadpool(lambda: pub.crear_plan(e.nombre, e.descripcion, e.precio, e.duracion_dias, e.destacado, nivel=e.nivel, moneda=e.moneda, link_pago=e.link_pago))
            return JSONResponse(plan_json(plan), status_code=201)
        except ReglaPublicidad as ex:
            return error(ex)

    @router.put('/admin/planes/{pid}')
    async def activar(pid: str, request: Request, e: PlanCambio):
        _, r = await admin(request)
        if r:
            return r
        try:
            return plan_json(await run_in_threadpool(lambda: pub.editar_plan(pid[:40], **e.model_dump())))
        except (NoEncontrada, ReglaPublicidad) as ex:
            return error(ex)

    @router.put('/admin/solicitudes/{sid}/requisitos')
    async def requisito(sid: str, request: Request, e: RequisitoEntrada):
        _, r = await admin(request)
        if r:
            return r
        try:
            return await run_in_threadpool(lambda: solicitud_json(pub.marcar_requisito(sid[:40], e.requisito, e.cumple), pub, admin=True))
        except (ReglaPublicidad, NoEncontrada) as ex:
            return error(ex)

    @router.post('/admin/solicitudes/{sid}/pago')
    async def pago(sid: str, request: Request, e: PagoEntrada):
        _, r = await admin(request)
        if r:
            return r
        try:
            return await run_in_threadpool(lambda: solicitud_json(pub.activar_pago(sid[:40], e.referencia, e.monto, e.moneda), pub, admin=True))
        except (ReglaPublicidad, NoEncontrada) as ex:
            return error(ex)

    @router.post('/admin/solicitudes/{sid}/pago-reportado/rechazo')
    async def rechazar_reporte(sid: str, request: Request, e: RechazoReporteEntrada):
        _, r = await admin(request)
        if r:
            return r
        try:
            return await run_in_threadpool(lambda: solicitud_json(pub.rechazar_reporte(sid[:40], e.motivo), pub, admin=True))
        except (ReglaPublicidad, NoEncontrada) as ex:
            return error(ex)

    @router.post('/admin/vencimientos')
    async def vencimientos(request: Request):
        _, r = await admin(request)
        if r:
            return r
        return await run_in_threadpool(pub.procesar_vencimientos)

    @router.post('/admin/solicitudes/{sid}/decision')
    async def decision(sid: str, request: Request, e: DecisionEntrada):
        _, r = await admin(request)
        if r:
            return r
        try:
            return await run_in_threadpool(lambda: solicitud_json(pub.decidir(sid[:40], e.aprobar, e.motivo), pub, admin=True))
        except (ReglaPublicidad, NoEncontrada) as ex:
            return error(ex)

    return router


async def _formulario(request: Request):
    """Campos de un cuerpo application/x-www-form-urlencoded (IPN de Izipay, formulario del simulador); None si no es válido.
    Una clave repetida se rechaza: no debe haber dos valores posibles para un campo firmado."""
    if not request.headers.get('content-type', '').lower().startswith('application/x-www-form-urlencoded'):
        return None
    if int(request.headers.get('content-length') or 0) > FORM_MAX_BYTES:
        return None
    cuerpo = await request.body()
    if len(cuerpo) > FORM_MAX_BYTES:
        return None
    try:
        pares = parse_qsl(cuerpo.decode('utf-8'), keep_blank_values=True, max_num_fields=500)
    except (UnicodeDecodeError, ValueError):
        return None
    campos = dict(pares)
    return campos if len(campos) == len(pares) else None


def crear_router_pagos(pub: Publicidad, verificar: VerificadorSesion) -> APIRouter:
    """Rutas públicas del cobro en línea. La autenticidad de la IPN la da la FIRMA, no la sesión ni el origen (CSRF exento solo ahí)."""
    router = APIRouter(prefix='/api/v1/pagos')
    pagina = {'Cache-Control': 'no-store'}

    @router.post('/izipay/ipn')
    async def ipn(request: Request):
        campos = await _formulario(request)
        try:
            if campos is None:
                raise NotificacionInvalida('cuerpo no válido')
            await run_in_threadpool(pub.confirmar_notificacion, campos)
        except NotificacionInvalida as ex:
            registro.warning('IPN rechazada: %s', ex)
            return JSONResponse({'detail': 'Notificación no válida.'}, status_code=400)
        except ConflictoVersion:
            return JSONResponse({'detail': 'Intenta de nuevo.'}, status_code=503)   # la pasarela reintenta
        return PlainTextResponse('OK')

    @router.get('/retorno')
    def retorno(vads_order_id: str = ''):
        """La persona vuelve de la pasarela. NO activa nada (eso solo lo hace la IPN firmada): la lleva a ver el resultado."""
        destino = f'{pub.origen}/#/mi-espacio?pestana=negocio'          # ruta ya válida en la web (ENLACE_NEGOCIO)
        if UUID_ORDEN.match(vads_order_id):
            destino += '&pago=' + quote(vads_order_id)
        return RedirectResponse(destino, status_code=303)

    def simulador_activo():
        return pub.pasarela is not None and pub.pasarela.simulada

    @router.post('/simulador', include_in_schema=False)
    async def simulador(request: Request):
        if not simulador_activo():
            return JSONResponse({'detail': 'No encontramos esa página.'}, status_code=404)
        u = await verificar(request)
        if u is None:
            return JSONResponse(SESION, status_code=401)
        campos = await _formulario(request)
        try:
            if campos is None:
                raise NotificacionInvalida('cuerpo no válido')
            orden, plan = await run_in_threadpool(pub.datos_simulador, u.id, campos)
        except NotificacionInvalida:
            return HTMLResponse(pagina_error('El formulario de pago no es válido. Vuelve a LlegueYa e inténtalo de nuevo.'), status_code=400, headers=pagina)
        return HTMLResponse(pagina_pago(orden, plan.nombre), headers=pagina)

    @router.post('/simulador/decision', include_in_schema=False)
    async def decision(request: Request):
        if not simulador_activo():
            return JSONResponse({'detail': 'No encontramos esa página.'}, status_code=404)
        u = await verificar(request)
        if u is None:
            return JSONResponse(SESION, status_code=401)
        campos = await _formulario(request)
        try:
            if campos is None or campos.get('decision') not in ('aprobar', 'rechazar'):
                raise NotificacionInvalida('decisión no válida')
            orden = await run_in_threadpool(pub.decidir_simulador, u.id, campos.get('orden', ''), campos['decision'] == 'aprobar')
        except NotificacionInvalida:
            return HTMLResponse(pagina_error('No pudimos registrar tu decisión. Vuelve a LlegueYa e inténtalo de nuevo.'), status_code=400, headers=pagina)
        except ConflictoVersion:
            return HTMLResponse(pagina_error('Otro cambio se aplicó al mismo tiempo. Vuelve a intentarlo.'), status_code=503, headers=pagina)
        return RedirectResponse('/api/v1/pagos/retorno?vads_order_id=' + quote(orden.id), status_code=303)

    return router
