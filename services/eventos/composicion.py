"""Ensamblado de Eventos: elige repositorio según configuración."""
import os
from .infraestructura import RepositorioMemoria, RepositorioPostgres


def crear_repositorio_eventos():
    """PostgreSQL si existe DB_EVENTOS_DSN; si no, memoria (se pierde al reiniciar)."""
    dsn = os.getenv('DB_EVENTOS_DSN', '')
    return RepositorioPostgres(dsn) if dsn else RepositorioMemoria()
