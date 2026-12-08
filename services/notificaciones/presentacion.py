"""API de Notificaciones: la campana del usuario con sesión."""
from starlette.concurrency import run_in_threadpool
from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse
from services.compartido.sesion import VerificadorSesion
from .aplicacion import Notificaciones
from .dominio import NoEncontrada

SESION = {'detail': 'Inicia sesión para continuar.', 'requiere_sesion': True}


def notificacion_json(n):
    return {'id': n.id, 'tipo': n.tipo, 'titulo': n.titulo, 'texto': n.texto, 'enlace': n.enlace or None,
            'creada': n.creada.isoformat(), 'leida': n.leida}


def crear_router(notificaciones: Notificaciones, verificar: VerificadorSesion) -> APIRouter:
    router = APIRouter(prefix='/api/v1/notificaciones')

    @router.get('')
    async def listar(request: Request, limite: int = Query(50, ge=1, le=200)):
        u = await verificar(request)
        if u is None:
            return JSONResponse(SESION, status_code=401)
        if getattr(u, 'admin', False):
            await run_in_threadpool(notificaciones.sincronizar_admin, u.id)   # los reportes nuevos llegan a la campana de cada administrador
        return JSONResponse({'items': [notificacion_json(n) for n in notificaciones.listar(u.id, limite)],
                             'sin_leer': notificaciones.sin_leer(u.id)}, headers={'Cache-Control': 'no-store'})

    @router.put('/leidas')
    async def todas_leidas(request: Request):
        u = await verificar(request)
        if u is None:
            return JSONResponse(SESION, status_code=401)
        return {'marcadas': notificaciones.marcar_todas(u.id)}

    @router.put('/{nid}/leida')
    async def leida(nid: str, request: Request):
        u = await verificar(request)
        if u is None:
            return JSONResponse(SESION, status_code=401)
        try:
            return notificacion_json(notificaciones.marcar_leida(u.id, nid[:60]))
        except NoEncontrada:
            return JSONResponse({'detail': 'No encontramos ese aviso.'}, status_code=404)

    return router
