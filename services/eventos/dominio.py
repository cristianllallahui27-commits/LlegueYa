import re
from dataclasses import dataclass, field
from datetime import date
from typing import Optional

_FOTO = re.compile(r'^(/api/v1/catalogo/fotos/[0-9a-f]{32}\.(jpg|png|webp)|https://[^\s]{4,280})$')


MAX_HISTORIA = 1200
MAX_DIAS_PROGRAMA = 31
MAX_TITULO_DIA = 80
MAX_DETALLE_DIA = 400


@dataclass(frozen=True)
class DiaPrograma:
    """Qué se hace un día concreto de una fiesta de varios días."""
    dia: date
    titulo: str
    detalle: str = ''


@dataclass(frozen=True)
class Evento:
    id: str
    titulo: str
    descripcion: str
    lugar_texto: str
    lugar_slug: Optional[str]
    inicio: date
    fin: date
    estado: str              # confirmado | cancelado | finalizado
    fecha_referencial: bool  # True: fecha tradicional, falta confirmación del organizador
    fuente: str
    fuente_url: str
    foto_url: Optional[str] = None   # foto pequeña que sube la administración
    historia: str = ''               # breve historia, origen y significado (opcional)
    programa: tuple = field(default=())   # DiaPrograma por día, dentro de [inicio, fin], sin repetir, ordenado

    def __post_init__(self):
        textos = [self.titulo, self.descripcion, self.lugar_texto, self.lugar_slug, self.fuente, self.fuente_url, self.foto_url,
                  self.historia] + [t for d in (self.programa or ()) for t in (getattr(d, 'titulo', None), getattr(d, 'detalle', None))]
        if any(isinstance(t, str) and '\x00' in t for t in textos):
            raise ValueError('El texto contiene caracteres no permitidos.')   # PostgreSQL no admite NUL en texto
        if self.fin < self.inicio:
            raise ValueError('El evento termina antes de empezar.')
        if self.foto_url is not None and not _FOTO.match(self.foto_url):
            raise ValueError('La foto del evento no es válida: sube una foto o usa un enlace https.')
        if self.estado not in ('confirmado', 'cancelado', 'finalizado'):
            raise ValueError('Estado de evento no válido.')
        historia = (self.historia or '').strip()
        if len(historia) > MAX_HISTORIA:
            raise ValueError(f'La breve historia admite hasta {MAX_HISTORIA} caracteres.')
        object.__setattr__(self, 'historia', historia)
        object.__setattr__(self, 'programa', self._validar_programa(self.programa))

    def _validar_programa(self, programa) -> tuple:
        dias = [d if isinstance(d, DiaPrograma) else DiaPrograma(d['dia'], d.get('titulo', ''), d.get('detalle', '')) for d in (programa or ())]
        if len(dias) > MAX_DIAS_PROGRAMA:
            raise ValueError(f'El programa admite hasta {MAX_DIAS_PROGRAMA} días.')
        vistos = set()
        limpios = []
        for d in dias:
            titulo, detalle = (d.titulo or '').strip(), (d.detalle or '').strip()
            if not titulo:
                raise ValueError('Cada día del programa necesita un título.')
            if len(titulo) > MAX_TITULO_DIA:
                raise ValueError(f'El título de cada día admite hasta {MAX_TITULO_DIA} caracteres.')
            if len(detalle) > MAX_DETALLE_DIA:
                raise ValueError(f'Lo que se hace cada día admite hasta {MAX_DETALLE_DIA} caracteres.')
            if not self.inicio <= d.dia <= self.fin:
                raise ValueError(f'El día {d.dia.isoformat()} del programa está fuera de las fechas del evento ({self.inicio.isoformat()} a {self.fin.isoformat()}). Ajusta el programa o las fechas.')
            if d.dia in vistos:
                raise ValueError(f'El día {d.dia.isoformat()} está repetido en el programa.')
            vistos.add(d.dia)
            limpios.append(DiaPrograma(d.dia, titulo, detalle))
        return tuple(sorted(limpios, key=lambda d: d.dia))
