"""Entidades del Catálogo. Sin frameworks ni SQL."""
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Optional

TIPOS = ('arqueologico', 'natural', 'cultural', 'gastronomia', 'artesania', 'camping', 'aventura', 'otro')
# Lo único que puede proponer un guía de turismo acreditado; lo demás lo gestionan los prestadores con sus planes.
TIPOS_GUIA = ('arqueologico', 'natural')


class LugarNoEncontrado(Exception):
    """El lugar no existe o no está publicado."""


class GuiaNoAcreditado(PermissionError):
    """Quien propone no es un guía de turismo acreditado (solicitud aprobada y vigente, con credencial verificada)."""


class LimiteAportes(Exception):
    """El guía ya hizo todas las propuestas permitidas hoy."""


class DatosLugarInvalidos(ValueError):
    """Lo que envió administración no cumple las reglas del catálogo."""


# Región de Ayacucho con margen: un lugar fuera de aquí es casi seguro un error de tipeo.
LIMITES_AYACUCHO = (-15.7, -12.0, -75.3, -73.0)
ESTADOS_ADMIN = ('publicado', 'retirado')
ESTADOS_APORTE = ('en_revision', 'rechazado')   # una propuesta de guía espera revisión o fue rechazada; nunca es pública


def crear_slug(nombre: str) -> str:
    """«Mirador de Acuchimay» → «mirador-de-acuchimay» (sin tildes, solo a-z, 0-9 y guiones)."""
    base = unicodedata.normalize('NFKD', nombre).encode('ascii', 'ignore').decode().lower()
    slug = re.sub(r'[^a-z0-9]+', '-', base).strip('-')[:70].strip('-')
    if not slug:
        raise DatosLugarInvalidos('El nombre necesita letras o números.')
    return slug


@dataclass(frozen=True)
class Foto:
    url: str
    autor: str
    licencia: str
    fuente_url: str
    descripcion: str = ''


@dataclass(frozen=True)
class Lugar:
    id: str
    slug: str
    nombre: str
    tipo: str
    destino: str
    zona: str
    resumen: str
    descripcion: str
    lat: Optional[float]
    lon: Optional[float]
    fotos: tuple = ()
    como_llegar: str = ''
    recomendaciones: tuple = ()
    altitud_m: Optional[int] = None
    fuente: str = ''
    fuente_url: str = ''
    revisado_en: Optional[date] = None
    demostracion: bool = True
    # Entrada: costo de ingreso (texto libre, p. ej. «S/ 10 adultos · S/ 5 estudiantes» o «Gratis»)
    # y dónde se compra: 'lugar' (en el mismo lugar), 'web', 'ambos' o '' si no se sabe.
    entrada_costo: str = ''
    entrada_compra: str = ''
    entrada_url: str = ''
    # Lugar aportado por un guía acreditado: quién (id interno, nunca se muestra), con qué nombre y cuándo.
    aportado_por: Optional[str] = None
    aportado_nombre: str = ''
    aportado_en: Optional[datetime] = None
    motivo_rechazo: str = ''         # por qué administración rechazó una propuesta (la ve el guía que la hizo)

    def __post_init__(self):
        if self.tipo not in TIPOS:
            raise ValueError(f'Tipo de lugar no válido: {self.tipo}')
        if (self.lat is None) != (self.lon is None):
            raise ValueError('Latitud y longitud van juntas.')
        if self.lat is not None and not (-90 <= self.lat <= 90 and -180 <= self.lon <= 180):
            raise ValueError('Coordenadas fuera de rango.')

    @property
    def portada(self) -> Optional[Foto]:
        return self.fotos[0] if self.fotos else None

    @property
    def tiene_coordenadas(self) -> bool:
        return self.lat is not None

    def coincide(self, texto: str) -> bool:
        t = texto.strip().lower()
        return not t or any(t in campo.lower() for campo in (self.nombre, self.zona, self.destino, self.resumen))
