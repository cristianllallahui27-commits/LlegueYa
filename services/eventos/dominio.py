import re
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Optional

_FOTO = re.compile(r'^(/api/v1/catalogo/fotos/[0-9a-f]{32}\.(jpg|png|webp)|https://[^\s]{4,280})$')


MAX_HISTORIA = 1200
MAX_DIAS_PROGRAMA = 31
REPETICIONES = ('no', 'anual', 'pascua')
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
    repeticion: str = 'no'           # no | anual (misma fecha cada año) | pascua (fecha móvil según el Domingo de Pascua)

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
        if self.repeticion not in REPETICIONES:
            raise ValueError("La repetición debe ser 'no', 'anual' o 'pascua'.")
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


def pascua(anio: int) -> date:
    """Domingo de Pascua (calendario gregoriano, algoritmo anónimo de Meeus/Jones/Butcher)."""
    a, b, c = anio % 19, anio // 100, anio % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mes, dia = divmod(h + l - 7 * m + 114, 31)
    return date(anio, mes, dia + 1)


def _mismo_dia_en(d: date, anio: int) -> date:
    try:
        return d.replace(year=anio)
    except ValueError:        # 29 de febrero en un año no bisiesto
        return d.replace(year=anio, day=28)


def ocurrencia(e: Evento, anio: int) -> Evento:
    """El evento tal como cae en el año `anio` (fechas y programa por día desplazados)."""
    if e.repeticion == 'anual':
        inicio = _mismo_dia_en(e.inicio, anio)
    elif e.repeticion == 'pascua':
        inicio = pascua(anio) + (e.inicio - pascua(e.inicio.year))
    else:
        return e
    desfase = inicio - e.inicio
    if not desfase:
        return e
    programa = tuple(DiaPrograma(d.dia + desfase, d.titulo, d.detalle) for d in e.programa)
    # Si el evento guardado ya terminó, la próxima edición queda confirmada (la repetición sigue vigente).
    estado = 'confirmado' if e.estado == 'finalizado' else e.estado
    return replace(e, inicio=inicio, fin=inicio + (e.fin - e.inicio), programa=programa, estado=estado)


def proxima_ocurrencia(e: Evento, hoy: date, mes=None):
    """La ocurrencia en curso o la siguiente (o la que toca en `mes`=(año, mes)); None si no hay ninguna vigente."""
    if e.repeticion == 'no' or e.estado == 'cancelado':
        candidatas = [e]
    else:
        ref = mes[0] if mes else hoy.year
        candidatas = [ocurrencia(e, y) for y in range(max(e.inicio.year, ref - 1), max(e.inicio.year, ref) + 2)]
    for o in sorted(candidatas, key=lambda x: x.inicio):
        if o.fin < hoy:
            continue
        if mes and not (o.inicio.year, o.inicio.month) <= mes <= (o.fin.year, o.fin.month):
            continue
        return o
    return None
