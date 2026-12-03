"""Tareas programadas (composición): las dispara un cron externo (GitHub Actions), no una persona.

POST /api/v1/tareas/vencimientos exige la cabecera X-LlegueYa-Tareas igual a la variable TAREAS_CLAVE. No usa sesión ni
cookies. Sin TAREAS_CLAVE configurada, la ruta queda cerrada (503). La respuesta solo trae conteos, sin datos personales.
"""
from starlette.concurrency import run_in_threadpool
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from services.compartido.seguridad import tareas_configuradas, tareas_valida


def crear_router(publicidad) -> APIRouter:
    router = APIRouter(prefix='/api/v1/tareas')

    # include_in_schema=False: es una ruta operativa, no parte de la API pública documentada.
    @router.post('/vencimientos', include_in_schema=False)
    async def vencimientos(request: Request):
        if not tareas_configuradas():
            return JSONResponse({'detail': 'Las tareas programadas no están configuradas en este servidor.'}, status_code=503)
        if not request.headers.get('x-llegueya-tareas'):
            return JSONResponse({'detail': 'Falta la clave de tareas.'}, status_code=401)
        if not tareas_valida(request):
            return JSONResponse({'detail': 'Clave de tareas no válida.'}, status_code=403)
        return JSONResponse(await run_in_threadpool(publicidad.procesar_vencimientos), headers={'Cache-Control': 'no-store'})

    return router
