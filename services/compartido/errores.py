"""Errores compartidos sin dependencias de tecnología (los pueden importar dominio y aplicación)."""


class AlmacenNoDisponible(Exception):
    """El almacén remoto falló. El mensaje es genérico: nunca incluye URL ni credenciales."""


class FuncionEnPreparacion(Exception):
    """La función necesita una migración que la base aún no tiene (se responde 503, nunca 500)."""
