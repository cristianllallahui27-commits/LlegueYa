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
from .aplicacion import FOTO_MAX_BYTES, UUID_ORDEN, Publicidad
from .dominio import NIVELES, REQUISITOS, RUBROS, ConflictoVersion, NoEncontrada, NotificacionInvalida, ReglaPublicidad, ruc_publico
from .pagina_simulador import pagina_error, pagina_pago

registro = logging.getLogger('llegueya.pagos')
FORM_MAX_BYTES = 32 * 1024

SESION = {'detail': 'Inicia sesión para continuar.', 'requiere_sesion': True}
SOLO_ADMIN = {'detail': 'Solo administración puede hacer esto.'}


def plan_json(p):
    return {'id': p.id, 'nombre': p.nombre, 'descripcion': p.descripcion, 'precio': str(p.precio), 'moneda': p.moneda,
            'duracion_dias': p.duracion_dias, 'destacado': p.destacado, 'activo': p.activo,
            'gratuidad_inicial': p.gratuidad_inicial, 'nivel': p.nivel, 'nivel_nombre': NIVELES[p.nivel].nombre}


def nivel_json(n):
    return {'id': n.id, 'nombre': n.nombre, 'lema': n.lema, 'beneficios': n.beneficios(),
            'limites': {'fotos': n.fotos, 'videos': n.videos, 'ofertas': n.ofertas, 'descripcion': n.descripcion,
                        'contacto': n.contacto, 'completo': n.completo, 'carta': n.carta, 'testimonios': n.testimonios,
                        'servicios': n.servicios, 'capacidad': n.capacidad}}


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
    if nivel.testimonios:
        data['testimonios'] = s.testimonios
    return data


def solicitud_json(s, pub, admin=False):
    data = {'id': s.id, 'negocio': s.negocio, 'rubro': s.rubro, 'rubro_nombre': RUBROS[s.rubro],
            'descripcion': s.descripcion, 'contacto': s.contacto, 'enlace': s.enlace, 'lugar_slug': s.lugar_slug,
            'ruc': s.ruc, 'direccion': s.direccion, 'lat': s.lat, 'lon': s.lon, 'ofertas': [oferta_json(o) for o in s.ofertas],
            'plan': plan_json(pub.plan_de(s)), 'estado': s.estado, 'pago': s.pago, 'monto': str(s.monto),
            'requisitos': s.requisitos, 'motivo': s.motivo, 'creada_en': s.creada_en.isoformat(),
            'inicio': s.inicio.isoformat() if s.inicio else None, 'fin': s.fin.isoformat() if s.fin else None,
            'fotos': s.fotos, 'videos': s.videos, 'whatsapp': s.whatsapp, 'horario': s.horario,
            'carta': [oferta_json(o) for o in s.carta], 'servicios': s.servicios, 'habitaciones': s.habitaciones,
            'capacidad': s.capacidad, 'testimonios': s.testimonios, 'nivel': pub.nivel(s),
            'suscripcion': suscripcion_json(pub.suscripcion(s))}
    if admin:
        data.update({'solicitante': s.solicitante, 'usuario_id': s.usuario_id, 'referencia_pago': s.referencia_pago})
    return data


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


def negocio_json(s, pub, con_sesion):
    """Ficha pública según el nivel del plan. El contacto (Plus y Premium) se muestra solo con sesión (SDD)."""
    nivel = NIVELES[pub.nivel(s)]
    contacto = con_sesion and nivel.contacto
    return {'id': s.id, 'negocio': s.negocio, 'rubro': s.rubro, 'rubro_nombre': RUBROS[s.rubro],
            'descripcion': recortar(s.descripcion, nivel.descripcion), 'ruc': ruc_publico(s.ruc), 'direccion': s.direccion, 'lat': s.lat, 'lon': s.lon,
            'ofertas': [oferta_json(o) for o in s.ofertas[:nivel.ofertas]], 'lugar_slug': s.lugar_slug,
            'patrocinado': pub.patrocinado(s), 'verificado': True, 'nivel': nivel.id, 'nivel_nombre': nivel.nombre,
            'contacto': s.contacto if contacto and nivel.completo else None,
            'enlace': s.enlace if contacto and nivel.completo else None,
            'requiere_sesion': nivel.contacto and not con_sesion, **extras_json(s, nivel, contacto)}


def anuncio_json(s, pub):
    nivel = pub.nivel(s)
    n = NIVELES[nivel]
    data = {'id': s.id, 'negocio': s.negocio, 'rubro': RUBROS[s.rubro], 'descripcion': recortar(s.descripcion, n.descripcion),
            'contacto': s.contacto if n.completo else None, 'enlace': s.enlace if n.completo else None,
            'whatsapp': s.whatsapp if n.contacto else None, 'lugar_slug': s.lugar_slug,
            'foto': s.fotos[0] if s.fotos else None,
            'destacado': nivel == 'premium', 'nivel': nivel, 'verificado': True}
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
    direccion: str = Field(max_length=200)
    lat: float
    lon: float
    ofertas: list = Field(default_factory=list, max_length=20)
    fotos: list = Field(default_factory=list, max_length=10)
    videos: list = Field(default_factory=list, max_length=3)
    whatsapp: str = Field(default='', max_length=20)
    horario: str = Field(default='', max_length=140)
    carta: list = Field(default_factory=list, max_length=40)
    servicios: list = Field(default_factory=list, max_length=20)
    habitaciones: Optional[int] = None
    capacidad: Optional[int] = None
    testimonios: list = Field(default_factory=list, max_length=6)


class PlanEntrada(BaseModel):
    nombre: str = Field(max_length=80)
    descripcion: str = Field(default='', max_length=320)
    precio: str = Field(max_length=12)
    duracion_dias: int = Field(ge=1, le=365)
    destacado: bool = False
    nivel: Optional[str] = Field(default=None, max_length=10)
    moneda: str = Field(default='PEN', max_length=3)


class PlanCambio(BaseModel):
    activo: Optional[bool] = None
    precio: Optional[str] = Field(default=None, max_length=12)
    moneda: Optional[str] = Field(default=None, max_length=3)
    duracion_dias: Optional[int] = Field(default=None, ge=1, le=365)
    nombre: Optional[str] = Field(default=None, max_length=80)
    descripcion: Optional[str] = Field(default=None, max_length=320)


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
        return {'rubros': [{'id': k, 'nombre': v, 'requisitos': list(REQUISITOS[k])} for k, v in RUBROS.items()]}

    @router.get('/planes')
    def planes():
        return {'planes': [plan_json(p) for p in pub.planes()], 'niveles': [nivel_json(n) for n in NIVELES.values()]}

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
            cuerpo = await run_in_threadpool(lambda: {'items': [negocio_json(s, pub, u is not None) for s in pub.directorio(rubro)]})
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
                              e.horario, e.carta, e.servicios, e.habitaciones, e.capacidad, e.testimonios, e.ruc), pub))
        except (ReglaPublicidad, NoEncontrada) as ex:
            return error(ex)
        return JSONResponse(cuerpo, status_code=201)

    @router.get('/mis-solicitudes')
    async def mias(request: Request):
        u = await verificar(request)
        if u is None:
            return JSONResponse(SESION, status_code=401)
        return await run_in_threadpool(lambda: {'items': [solicitud_json(s, pub) for s in pub.mis_solicitudes(u.id)]})

    @router.post('/mis-solicitudes/{sid}/cambio-plan')
    async def cambio_plan(sid: str, request: Request, e: CambioPlanEntrada):
        u = await verificar(request)
        if u is None:
            return JSONResponse(SESION, status_code=401)
        try:
            return await run_in_threadpool(lambda: solicitud_json(pub.solicitar_cambio_plan(u.id, sid[:40], e.plan_id[:40]), pub))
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
            plan = await run_in_threadpool(lambda: pub.crear_plan(e.nombre, e.descripcion, e.precio, e.duracion_dias, e.destacado, nivel=e.nivel, moneda=e.moneda))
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
