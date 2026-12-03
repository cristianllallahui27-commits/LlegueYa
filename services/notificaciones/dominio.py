"""Notificaciones al usuario (la campana): avisos creados por otros servicios, como el vencimiento de un plan.

Cada aviso pertenece a un solo usuario y puede apuntar a una pantalla interna de la app (`#/…`).
"""
from dataclasses import dataclass
from datetime import datetime
from typing import Optional


class ReglaNotificacion(ValueError):
    """Mensaje apto para mostrar al usuario."""


class NoEncontrada(LookupError):
    pass


@dataclass
class Notificacion:
    id: str
    usuario_id: str
    tipo: str                 # plan_por_vencer | plan_vencido | plan_activado | …
    titulo: str
    texto: str
    creada: datetime
    enlace: str = ''          # ruta interna de la app, p. ej. '#/mi-espacio'; nunca una URL externa
    leida: bool = False
    clave: str = ''           # idempotencia: la misma clave para el mismo usuario se crea una sola vez
