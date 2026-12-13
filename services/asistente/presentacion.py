from dataclasses import asdict
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from typing import Optional
from pydantic import BaseModel, Field, field_validator
from starlette.concurrency import run_in_threadpool
from services.compartido.limite import LimiteSimple
from services.compartido.sesion import VerificadorSesion
from services.compartido.seguridad import ip_cliente
from .aplicacion import WillaqUma
from .dominio import DIAS_MAX, DIAS_MIN, INTERESES, MAX_INTERESES
from .textos import normalizar_idioma


class Mensaje(BaseModel):
    texto: str = Field(min_length=1, max_length=500)
    idioma: str = Field(default='es', max_length=16, description='Idioma de la respuesta: es (por defecto), en, zh, pt o qu. Otro valor se trata como es.')

    dias: Optional[int] = Field(default=None, ge=DIAS_MIN, le=DIAS_MAX, description='Opcional: días del viaje (1 a 5). Con este campo o con `intereses`, Willaq Uma arma el plan sin interpretar el texto.')
    intereses: Optional[list[str]] = Field(default=None, max_length=MAX_INTERESES, description='Opcional: gustos (claves como naturaleza, historia, arqueologia, gastronomia, artesania, aventura, fiestas o tipos de lugar). Máximo 7.')

    @field_validator('intereses')
    @classmethod
    def _intereses_validos(cls, valor):
        if valor is None:
            return None
        if any(v not in INTERESES for v in valor):
            raise ValueError('Interés no reconocido.')
        return list(dict.fromkeys(valor))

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
                                  usuario_id=u.id, idioma=entrada.idioma,
                                  dias=entrada.dias, intereses=entrada.intereses)
        return {'asistente': 'Willaq Uma', **asdict(r)}

    return router
