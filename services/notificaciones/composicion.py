"""Ensamblado de Notificaciones: elige repositorio según configuración."""
import os
from .infraestructura import RepositorioMemoria, RepositorioPostgres


def crear_repositorio_notificaciones():
    """PostgreSQL si existe DB_NOTIFICACIONES_DSN (esquema `notificaciones`, rol svc_notificaciones); si no, memoria."""
    dsn = os.getenv('DB_NOTIFICACIONES_DSN', '')
    return RepositorioPostgres(dsn) if dsn else RepositorioMemoria()
