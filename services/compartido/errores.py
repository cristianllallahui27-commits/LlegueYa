"""Errores compartidos sin dependencias de tecnología (los pueden importar dominio y aplicación)."""


class AlmacenNoDisponible(Exception):
    """El almacén remoto falló. El mensaje es genérico: nunca incluye URL ni credenciales."""
