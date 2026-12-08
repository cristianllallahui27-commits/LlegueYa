"""Ensamblado de Publicidad: elige repositorio según configuración."""
import os
from .infraestructura import RepositorioMemoria, RepositorioPostgres
from .pasarela import crear_pasarela


def crear_repositorio_publicidad():
    """PostgreSQL si existe DB_PUBLICIDAD_DSN; si no, memoria (se pierde al reiniciar)."""
    dsn = os.getenv('DB_PUBLICIDAD_DSN', '')
    return RepositorioPostgres(dsn) if dsn else RepositorioMemoria()


def simulador_bloqueado(entorno, origin: str) -> bool:
    """Con APP_ORIGIN https el simulador (activa planes sin cobrar) solo corre si PAGOS_SIMULADOR_PERMITIDO=true, explícito."""
    simulador = (entorno.get('PAGOS_PROVEEDOR') or 'simulador').strip().lower() == 'simulador'
    return simulador and origin.startswith('https://') and (entorno.get('PAGOS_SIMULADOR_PERMITIDO') or '').strip().lower() != 'true'


def crear_pasarela_pagos(entorno=None, origin=''):
    """Izipay con PAGOS_PROVEEDOR=izipay (+ IZIPAY_SITE_ID e IZIPAY_CLAVE); si no, el simulador. Con izipay incompleto, falla al arrancar.
    Simulador en https sin PAGOS_SIMULADOR_PERMITIDO=true: None (pagos «no disponibles por ahora»), sin romper el arranque."""
    entorno = os.environ if entorno is None else entorno
    if simulador_bloqueado(entorno, origin):
        return None
    return crear_pasarela(entorno)
