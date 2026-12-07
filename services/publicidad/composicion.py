"""Ensamblado de Publicidad: elige repositorio según configuración."""
import os
from .infraestructura import RepositorioMemoria, RepositorioPostgres


def crear_repositorio_publicidad():
    """PostgreSQL si existe DB_PUBLICIDAD_DSN; si no, memoria (se pierde al reiniciar)."""
    dsn = os.getenv('DB_PUBLICIDAD_DSN', '')
    return RepositorioPostgres(dsn) if dsn else RepositorioMemoria()
