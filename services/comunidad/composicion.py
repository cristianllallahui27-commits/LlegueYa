import os
from pathlib import Path
from fastapi import FastAPI
from services.compartido.seguridad import aplicar_seguridad
from services.compartido.sesion import VerificadorHttp, sin_sesion
from .aplicacion import Comunidad
from services.compartido.almacen import crear_almacen
from .infraestructura import AlmacenComunidad, RepositorioMemoria, RepositorioPostgres
from .presentacion import crear_router

ROOT = Path(__file__).resolve().parents[2]


def crear_comunidad() -> Comunidad:
    dsn = os.getenv('DB_COMUNIDAD_DSN', '')
    repo = RepositorioPostgres(dsn) if dsn else RepositorioMemoria()
    almacen = AlmacenComunidad(crear_almacen(os.getenv('COMUNIDAD_FOTOS_DIR') or str(ROOT / 'data' / 'fotos'), 'comunidad'))
    # Se publica sin revisión previa; administración retira lo que incumpla (o fija COMUNIDAD_AUTOPUBLICAR=false para moderar antes).
    autopublicar = os.getenv('COMUNIDAD_AUTOPUBLICAR', 'true').lower() == 'true'
    return Comunidad(repo, almacen, autopublicar=autopublicar)


def crear_app():
    origin = os.getenv('APP_ORIGIN', 'http://127.0.0.1:8000').rstrip('/')
    identidad = os.getenv('IDENTIDAD_URL', '')
    app = FastAPI(title='LlegueYa · Comunidad', docs_url=None, redoc_url=None, openapi_url=None)
    aplicar_seguridad(app, origin)
    app.include_router(crear_router(crear_comunidad(), VerificadorHttp(identidad) if identidad else sin_sesion))
    return app
