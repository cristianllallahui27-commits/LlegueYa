"""Casos de uso del Catálogo: explorar vistas previas, ver ficha y mapa.

La regla de acceso del SDD vive aquí: sin sesión solo hay vista previa;
el detalle (galería completa, cómo llegar, recomendaciones) exige sesión.
"""
import logging
import unicodedata
import uuid
from dataclasses import dataclass
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from typing import Optional, Protocol
from .dominio import (ESTADOS_APORTE, LIMITES_AYACUCHO, TIPOS, TIPOS_GUIA, DatosLugarInvalidos, Foto, GuiaNoAcreditado, LimiteAportes, Lugar,
                      LugarNoEncontrado, crear_slug)


log = logging.getLogger(__name__)


class RepositorioLugares(Protocol):
    def listar(self) -> list: ...
    def obtener(self, slug: str) -> Optional[Lugar]: ...
    # Solo administración:
    def listar_admin(self) -> list: ...                      # [(Lugar, estado)] incluidos los retirados
    def guardar(self, lugar: Lugar) -> None: ...              # crea o reemplaza (publicado)
    def cambiar_estado(self, lugar_id: str, estado: str) -> None: ...
    def eliminar(self, lugar_id: str) -> None: ...            # baja definitiva


@dataclass(frozen=True)
class Pagina:
    items: list
    total: int
    desde: int
    limite: int


@dataclass(frozen=True)
class Ficha:
    lugar: Lugar
    completa: bool


class RepositorioFavoritos(Protocol):
    def marcar(self, usuario: str, lugar_id: str, activo: bool) -> None: ...
    def de(self, usuario: str) -> list: ...


class Catalogo:
    LIMITE_MAXIMO = 48
    PROPUESTAS_POR_DIA = 10            # lugares que un guía acreditado puede proponer en 24 horas

    def __init__(self, repositorio: RepositorioLugares, favoritos: Optional[RepositorioFavoritos] = None,
                 guia_acreditado=None, reloj=lambda: datetime.now(timezone.utc), notificador=None, avisar_admins=None):
        self.repositorio = repositorio
        self.favoritos = favoritos
        # Puerto hacia Publicidad: usuario_id -> nombre del guía si está acreditado (aprobado y vigente), o None.
        # El gateway lo conecta; el Catálogo no importa Publicidad.
        self.guia_acreditado = guia_acreditado or (lambda usuario_id: None)
        self.reloj = reloj
        # Puertos de aviso (campana): el gateway los conecta a Notificaciones; el Catálogo no la importa.
        self.notificador = notificador            # (usuario_id, tipo, titulo, texto, enlace, clave)
        self.avisar_admins = avisar_admins        # (tipo, titulo, texto, enlace, clave)

    def marcar_favorito(self, usuario: str, slug: str, activo: bool) -> bool:
        lugar = self.repositorio.obtener(slug)
        if lugar is None:
            raise LugarNoEncontrado(slug)
        self.favoritos.marcar(usuario, lugar.id, activo)
        return activo

    def mis_favoritos(self, usuario: str) -> list:
        ids = self.favoritos.de(usuario)
        por_id = {l.id: l for l in self.repositorio.listar()}
        # Si un lugar se retira, deja de mostrarse aunque siga guardado (RF61).
        return [por_id[i] for i in ids if i in por_id]

    def explorar(self, tipo: Optional[str] = None, texto: str = '', destino: Optional[str] = None,
                 desde: int = 0, limite: int = 24) -> Pagina:
        if tipo is not None and tipo not in TIPOS:
            raise ValueError('Tipo no válido.')
        desde = max(0, desde)
        limite = min(max(1, limite), self.LIMITE_MAXIMO)
        lugares = [l for l in self.repositorio.listar()
                   if (tipo is None or l.tipo == tipo)
                   and (destino is None or l.destino == destino)
                   and l.coincide(texto[:80])]
        return Pagina(lugares[desde:desde + limite], len(lugares), desde, limite)

    def ver(self, slug: str, autenticado: bool) -> Ficha:
        lugar = self.repositorio.obtener(slug)
        if lugar is None:
            raise LugarNoEncontrado(slug)
        return Ficha(lugar, completa=autenticado)

    def mapa(self) -> list:
        return [l for l in self.repositorio.listar() if l.tiene_coordenadas]

    def destinos(self) -> list:
        """Destinos con su portada, para la barra de historias."""
        def norma(t):
            return unicodedata.normalize('NFD', (t or '').lower()).encode('ascii', 'ignore').decode()

        vistos, propia = {}, set()
        for l in self.repositorio.listar():
            if l.destino not in vistos:
                vistos[l.destino] = {'nombre': l.destino, 'portada': l.portada, 'lugares': 0}
            d = vistos[l.destino]
            d['lugares'] += 1
            # Manda la foto del lugar que lleva el nombre del destino («Pueblo de Quinua» para Quinua);
            # si no hay, la del primer lugar con foto.
            if l.portada and l.destino not in propia and norma(l.destino) in norma(l.nombre):
                d['portada'] = l.portada
                propia.add(l.destino)
            elif d['portada'] is None:
                d['portada'] = l.portada
        return list(vistos.values())

    # ------------------------------------------------------------ Administración del catálogo
    def lugares_admin(self) -> list:
        return self.repositorio.listar_admin()

    def guardar_lugar(self, datos: dict, slug_actual: Optional[str] = None, hoy: Optional[date] = None) -> Lugar:
        """Crea un lugar (slug_actual=None) o edita uno existente. Queda publicado; una propuesta de guía en revisión o rechazada
        conserva su estado al editarla (se publica con `cambiar_estado_lugar`)."""
        existentes = {l.slug: (l, e) for l, e in self.repositorio.listar_admin()}
        if slug_actual is not None:
            if slug_actual not in existentes:
                raise LugarNoEncontrado(slug_actual)
            previo = existentes[slug_actual][0]
            id_, slug = previo.id, previo.slug          # el enlace del lugar no cambia al editar
        else:
            previo = None
            id_, slug = str(uuid.uuid4()), self._slug_libre(datos, existentes)
        lugar = construir_lugar(datos, id_, slug, hoy or date.today())
        estado = 'publicado'
        if previo is not None and previo.aportado_por:   # editar un lugar aportado por un guía conserva su autoría y su estado
            lugar = replace(lugar, fuente=previo.fuente, aportado_por=previo.aportado_por, aportado_nombre=previo.aportado_nombre,
                            aportado_en=previo.aportado_en, motivo_rechazo=previo.motivo_rechazo)
            if existentes[slug_actual][1] in ESTADOS_APORTE:
                estado = existentes[slug_actual][1]
        self.repositorio.guardar(lugar, estado)
        return lugar

    @staticmethod
    def _slug_libre(datos, existentes) -> str:
        slug = crear_slug(_texto(datos, 'nombre', 3, 120))
        base, n = slug, 2
        while slug in existentes:
            slug, n = f'{base}-{n}', n + 1
        return slug

    def proponer_lugar(self, usuario_id: str, datos: dict, hoy: Optional[date] = None) -> Lugar:
        """Un guía de turismo acreditado propone un lugar de arqueología o naturaleza: queda EN REVISIÓN (invisible)
        hasta que administración lo publique o lo rechace con un motivo. Fotos solo de las subidas a LlegueYa; coordenadas obligatorias."""
        nombre_guia = self.guia_acreditado(usuario_id)
        if not nombre_guia:
            raise GuiaNoAcreditado('Solo los guías de turismo acreditados pueden proponer lugares.')
        if str(datos.get('tipo') or '') not in TIPOS_GUIA:
            raise DatosLugarInvalidos('Puedes proponer lugares de Arqueología o de Naturaleza.')
        ahora = self.reloj()
        existentes = {l.slug: (l, e) for l, e in self.repositorio.listar_admin()}
        hoy_n = sum(1 for l, _ in existentes.values()
                    if l.aportado_por == usuario_id and l.aportado_en is not None and l.aportado_en > ahora - timedelta(hours=24))
        if hoy_n >= self.PROPUESTAS_POR_DIA:
            raise LimiteAportes(f'Llegaste al máximo de {self.PROPUESTAS_POR_DIA} propuestas por día. Inténtalo mañana.')
        datos = dict(datos)
        if not str(datos.get('resumen') or '').strip():
            datos['resumen'] = str(datos.get('descripcion') or '').strip()[:280]
        if datos.get('lat') is None or datos.get('lon') is None:
            raise DatosLugarInvalidos('Marca el lugar en el mapa.')
        fotos = datos.get('fotos') or []
        if not fotos:
            raise DatosLugarInvalidos('Sube al menos una foto del lugar.')
        if any(not (isinstance(f, dict) and str(f.get('url') or '').startswith(PREFIJO_FOTOS_PROPIAS)) for f in fotos):
            raise DatosLugarInvalidos('Las fotos deben subirse desde tu dispositivo.')
        for campo in ('entrada_costo', 'entrada_compra', 'entrada_url'):
            datos.pop(campo, None)
        lugar = construir_lugar(datos, str(uuid.uuid4()), self._slug_libre(datos, existentes), hoy or ahora.date())
        lugar = replace(lugar, fuente=f'Aportado por guía acreditado: {nombre_guia}', aportado_por=usuario_id,
                        aportado_nombre=nombre_guia, aportado_en=ahora)
        self.repositorio.guardar_aporte(lugar, usuario_id)         # queda EN REVISIÓN: invisible hasta que administración lo publique
        if self.avisar_admins is not None:
            try:
                self.avisar_admins('lugar_propuesto', 'Lugar propuesto por un guía', f'«{lugar.nombre}» espera tu revisión en Administración.',
                                   '#/admin', f'lugar:{lugar.id}:propuesto')
            except Exception as ex:                       # el aviso nunca debe dar error después de guardar
                log.warning('No se pudo avisar a administración de la propuesta %s: %s', lugar.id, ex)
        return lugar

    def mis_propuestas(self, usuario_id: str) -> list:
        """Lo que propuso este guía y en qué estado está: [(Lugar, 'en_revision' | 'publicado' | 'rechazado' | 'retirado')]."""
        return sorted(((l, e) for l, e in self.repositorio.listar_admin() if l.aportado_por == usuario_id),
                      key=lambda x: x[0].aportado_en or datetime.min.replace(tzinfo=timezone.utc), reverse=True)

    def _avisar_guia(self, lugar, tipo, titulo, texto_):
        if self.notificador is not None and lugar.aportado_por:
            try:
                self.notificador(lugar.aportado_por, tipo, titulo, texto_, '#/mi-espacio?pestana=negocio', f'lugar:{lugar.id}:{tipo}')
            except Exception as ex:                       # el aviso nunca debe dar error después de guardar
                log.warning('No se pudo avisar al guía del lugar %s: %s', lugar.id, ex)

    def rechazar_lugar(self, slug: str, motivo: str) -> str:
        """Administración rechaza una propuesta de guía con un motivo; se avisa al guía. Solo propuestas aún en revisión."""
        motivo = (motivo or '').strip()
        if not 3 <= len(motivo) <= 200:
            raise DatosLugarInvalidos('Escribe el motivo del rechazo (de 3 a 200 caracteres).')
        for l, e in self.repositorio.listar_admin():
            if l.slug == slug:
                if not l.aportado_por or e != 'en_revision':
                    raise DatosLugarInvalidos('Solo se rechazan propuestas de guías que esperan revisión.')
                self.repositorio.rechazar(l.id, motivo)
                self._avisar_guia(l, 'lugar_rechazado', 'Tu lugar no fue publicado', f'«{l.nombre}»: {motivo}')
                return 'rechazado'
        raise LugarNoEncontrado(slug)

    def cambiar_estado_lugar(self, slug: str, publicado: bool) -> str:
        for l, _ in self.repositorio.listar_admin():
            if l.slug == slug:
                estado = 'publicado' if publicado else 'retirado'
                antes = next(e for x, e in self.repositorio.listar_admin() if x.id == l.id)
                self.repositorio.cambiar_estado(l.id, estado)
                if publicado and l.aportado_por and antes in ESTADOS_APORTE:
                    self._avisar_guia(l, 'lugar_publicado', 'Tu lugar ya está publicado', f'«{l.nombre}» ya se ve en LlegueYa. Gracias por aportar.')
                return estado
        raise LugarNoEncontrado(slug)

    def eliminar_lugar(self, slug: str) -> str:
        """Baja definitiva (a diferencia de retirar, no se puede volver a publicar)."""
        for l, _ in self.repositorio.listar_admin():
            if l.slug == slug:
                self.repositorio.eliminar(l.id)
                return l.nombre
        raise LugarNoEncontrado(slug)

    def eliminar_demostracion(self) -> int:
        """Borra todos los lugares marcados como datos de demostración. Devuelve cuántos."""
        demo = [l for l, _ in self.repositorio.listar_admin() if l.demostracion]
        for l in demo:
            self.repositorio.eliminar(l.id)
        return len(demo)


MAX_FOTOS = 8
PREFIJO_FOTOS_PROPIAS = '/api/v1/catalogo/fotos/'

MAX_RECOMENDACIONES = 8


def _texto(datos, clave, minimo, maximo, nombre=None):
    valor = str(datos.get(clave) or '').strip()
    etiqueta = nombre or clave.replace('_', ' ')
    if len(valor) < minimo:
        raise DatosLugarInvalidos(f'Completa {etiqueta} (mínimo {minimo} caracteres).' if minimo else f'Revisa {etiqueta}.')
    if len(valor) > maximo:
        raise DatosLugarInvalidos(f'{etiqueta.capitalize()} admite como máximo {maximo} caracteres.')
    return valor


def _url(valor, etiqueta):
    v = str(valor or '').strip()
    if v and (not (v.startswith('https://') or v.startswith(PREFIJO_FOTOS_PROPIAS)) or len(v) > 500 or ' ' in v):
        raise DatosLugarInvalidos(f'{etiqueta} debe ser un enlace https://')
    return v


COMPRA_ENTRADA = ('', 'lugar', 'web', 'ambos')


def entrada_valida(datos: dict):
    """Costo de ingreso y dónde comprarlo. Si se compra por web, hace falta el enlace https."""
    costo = str(datos.get('entrada_costo') or '').strip()
    if len(costo) > 160:
        raise DatosLugarInvalidos('El costo de la entrada admite hasta 160 caracteres.')
    compra = str(datos.get('entrada_compra') or '').strip()
    if compra not in COMPRA_ENTRADA:
        raise DatosLugarInvalidos('Elige dónde se compra la entrada.')
    url = _url(datos.get('entrada_url'), 'El enlace de compra de entradas')
    if compra in ('web', 'ambos') and not url:
        raise DatosLugarInvalidos('Pega el enlace de la página donde se compran las entradas.')
    if url and url.startswith(PREFIJO_FOTOS_PROPIAS):
        raise DatosLugarInvalidos('El enlace de compra debe ser una página web (https://).')
    return costo, compra, (url if compra in ('web', 'ambos') else '')


def construir_lugar(datos: dict, id_: str, slug: str, hoy: date) -> Lugar:
    tipo = str(datos.get('tipo') or '')
    if tipo not in TIPOS:
        raise DatosLugarInvalidos('Elige un tipo de lugar válido.')
    lat, lon = datos.get('lat'), datos.get('lon')
    if (lat is None) != (lon is None):
        raise DatosLugarInvalidos('Marca el lugar en el mapa (latitud y longitud van juntas).')
    if lat is not None:
        try:
            lat, lon = round(float(lat), 6), round(float(lon), 6)
        except (TypeError, ValueError):
            raise DatosLugarInvalidos('Coordenadas no válidas.')
        s, n, o, e = LIMITES_AYACUCHO
        if not (s <= lat <= n and o <= lon <= e):
            raise DatosLugarInvalidos('La ubicación está fuera de Ayacucho. Revisa el punto en el mapa.')
    altitud = datos.get('altitud_m')
    if altitud in ('', None):
        altitud = None
    else:
        try:
            altitud = int(altitud)
        except (TypeError, ValueError):
            raise DatosLugarInvalidos('La altitud debe ser un número.')
        if not 0 <= altitud <= 7000:
            raise DatosLugarInvalidos('La altitud debe estar entre 0 y 7000 m.')
    recomendaciones = [str(r).strip() for r in (datos.get('recomendaciones') or []) if str(r).strip()]
    if len(recomendaciones) > MAX_RECOMENDACIONES or any(len(r) > 200 for r in recomendaciones):
        raise DatosLugarInvalidos(f'Hasta {MAX_RECOMENDACIONES} recomendaciones de 200 caracteres.')
    fotos = []
    for i, f in enumerate(datos.get('fotos') or [], 1):
        if not isinstance(f, dict):
            raise DatosLugarInvalidos('Formato de foto no válido.')
        url = _url(f.get('url'), f'La foto {i}')
        if not url:
            continue
        propia = url.startswith(PREFIJO_FOTOS_PROPIAS)
        autor = str(f.get('autor') or '').strip()[:120] or ('LlegueYa' if propia else '')
        licencia = str(f.get('licencia') or '').strip()[:80] or ('Foto propia' if propia else '')
        if not autor or not licencia:
            raise DatosLugarInvalidos(f'La foto {i} es de otra web: indica autor y licencia para citar la fuente.')
        fotos.append(Foto(url=url, autor=autor, licencia=licencia,
                          fuente_url=_url(f.get('fuente_url'), f'La fuente de la foto {i}') or url,
                          descripcion=str(f.get('descripcion') or '').strip()[:200]))
    if len(fotos) > MAX_FOTOS:
        raise DatosLugarInvalidos(f'Hasta {MAX_FOTOS} fotos por lugar.')
    costo, compra, url_entrada = entrada_valida(datos)
    return Lugar(
        id=id_, slug=slug, nombre=_texto(datos, 'nombre', 3, 120), tipo=tipo,
        destino=_texto(datos, 'destino', 2, 120), zona=_texto(datos, 'zona', 0, 120) or _texto(datos, 'destino', 2, 120),
        resumen=_texto(datos, 'resumen', 10, 280), descripcion=_texto(datos, 'descripcion', 20, 4000, 'la descripción'),
        lat=lat, lon=lon, fotos=tuple(fotos), como_llegar=_texto(datos, 'como_llegar', 0, 1000, 'cómo llegar'),
        recomendaciones=tuple(recomendaciones), altitud_m=altitud,
        fuente='Registrado por administración de LlegueYa', fuente_url=_url(datos.get('fuente_url'), 'La fuente'),
        revisado_en=hoy, demostracion=False,
        entrada_costo=costo, entrada_compra=compra, entrada_url=url_entrada)
