from dataclasses import asdict
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from starlette.concurrency import run_in_threadpool
from services.compartido.limite import LimiteSimple
from services.compartido.sesion import VerificadorSesion
from services.compartido.seguridad import ip_cliente
from .aplicacion import WillaqUma
from .textos import normalizar_idioma


class Mensaje(BaseModel):
    texto: str = Field(min_length=1, max_length=500)
    idioma: str = Field(default='es', max_length=16, description='Idioma de la respuesta: es (por defecto), en, zh, pt o qu. Otro valor se trata como es.')

    @field_validator('idioma', mode='before')
    @classmethod
    def _idioma_valido(cls, valor):
        return normalizar_idioma(valor)


def crear_router(asistente: WillaqUma, verificar: VerificadorSesion, limite=None) -> APIRouter:
    router = APIRouter(prefix='/api/v1/asistente')
    limite = limite or LimiteSimple()

    @router.get('/presentacion')
    def presentacion(idioma: str = 'es'):
        return {'asistente': 'Willaq Uma', **asdict(asistente.presentacion(normalizar_idioma(idioma)))}

    @router.post('/mensajes')
    async def mensaje(request: Request, entrada: Mensaje):
        ip = ip_cliente(request)
        if not limite.permitir(ip):
            return JSONResponse({'detail': 'Vas muy rápido. Espera un minuto y vuelve a preguntar.'}, status_code=429)
        u = await verificar(request)
        if u is None:
            # Conversar con Willaq Uma es una función de la cuenta, como comentar o publicar.
            return JSONResponse({'detail': 'Inicia sesión para conversar con Willaq Uma.', 'requiere_sesion': True}, status_code=401)
        # Puede llamar a Gemini (red, hasta 8 s): fuera del bucle de eventos para no congelar el servidor.
        r = await run_in_threadpool(asistente.responder, entrada.texto, autenticado=True, nombre=u.nombre,
                                  usuario_id=u.id, idioma=entrada.idioma)
        return {'asistente': 'Willaq Uma', **asdict(r)}

    return router
