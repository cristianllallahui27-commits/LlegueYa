"""Casos de uso de Publicidad: planes, solicitudes, verificación, pago (en línea con Izipay o manual) y anuncios."""
import json
import logging
import re
import secrets
import uuid
from dataclasses import replace
from typing import Protocol
from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
import time
from .dominio import (LIMITES_AYACUCHO, LINKS_INICIALES, MAX_OFERTAS, NIVELES, OPERACION, PLANES_INICIALES, PREFIJO_ACRED, SERVICIOS_GUIA, NIVELES_GUIA, HITOS_PRUEBA_GUIA, GUIA_SIN_LOCAL, codigo_solicitud as _codigo, PREFIJO_CARTA, REQUISITOS, RUBROS, ArchivoGrande,
                      ConflictoVersion, NoEncontrada, NotificacionInvalida, PermisoDenegado, PlanVigente, ZONA, OrdenPago, Plan, ReglaPublicidad, Solicitud, activar_periodo, aplicar_vencimiento, dias_restantes, fecha_es, hito_aviso,
                      ruc_valido, codigo_solicitud)

PRECIO_PREMIUM = Decimal('100')   # planes creados sin nivel: desde este monto (S/) cuentan como premium
RUTA_FOTOS = '/api/v1/publicidad/fotos/'
registro = logging.getLogger('llegueya.pagos')
REUTILIZAR_ORDEN_S = 120           # un segundo clic reutiliza la orden recién creada en vez de abrir otra
MAX_ORDENES_ABIERTAS = 20          # órdenes «creada» (sin resultado) por negocio en 24 h
UUID_ORDEN = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')
FOTO_MAX_BYTES = 5 * 1024 * 1024
FOTOS_POR_USUARIO = 40             # evita que una cuenta llene el disco
NOMBRE_FOTO = re.compile(r'^[0-9a-f]{32}\.(jpg|png|webp)$')
MIME = {'jpg': 'image/jpeg', 'png': 'image/png', 'webp': 'image/webp', 'pdf': 'application/pdf'}
RUTA_CARTAS = '/api/v1/publicidad/cartas/'
CARTA_MAX_BYTES = 8 * 1024 * 1024
CARTAS_POR_USUARIO = 10            # cartas subidas y guardadas por cuenta (al reemplazar una se borra la anterior)
NOMBRE_CARTA = re.compile(r'^' + PREFIJO_CARTA + r'[0-9a-f]{32}\.(jpg|png|webp|pdf)$')
RUTA_ACRED = '/api/v1/publicidad/acreditaciones/'
NOMBRE_ACRED = re.compile(r'^' + PREFIJO_ACRED + r'[0-9a-f]{32}\.(jpg|png|webp|pdf)$')
ACRED_POR_USUARIO = 5              # acreditaciones subidas y aún sin usar en 24 h por cuenta
VIDEO = re.compile(r'^https://(www\.|m\.|vm\.)?(youtube\.com|youtu\.be|facebook\.com|fb\.watch|tiktok\.com|instagram\.com|vimeo\.com)/[^\s<>"]{1,250}$')


def ahora():
    return datetime.now(timezone.utc)


def texto(valor, maximo, campo, obligatorio=True):
    valor = (valor or '').strip() if isinstance(valor, str) or valor is None else None
    if valor is None or '\x00' in valor:          # PostgreSQL no admite NUL en texto
        raise ReglaPublicidad(f'{campo} no es válido.')
    if obligatorio and not valor:
        raise ReglaPublicidad(f'Completa: {campo}.')
    if len(valor) > maximo:
        raise ReglaPublicidad(f'{campo} supera los {maximo} caracteres.')
    return valor


def ubicacion(lat, lon):
    if lat is None or lon is None:
        raise ReglaPublicidad('Marca la ubicación de tu negocio en el mapa.')
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        raise ReglaPublicidad('La ubicación no es válida.')
    a, b, c, d = LIMITES_AYACUCHO
    if not (a <= lat <= b and c <= lon <= d):
        raise ReglaPublicidad('Marca la ubicación dentro de la región Ayacucho.')
    return round(lat, 6), round(lon, 6)


def formato_foto(datos: bytes):
    if datos.startswith(b'\xff\xd8\xff'):
        return 'jpg'
    if datos.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'png'
    if datos.startswith(b'RIFF') and datos[8:12] == b'WEBP':
        return 'webp'
    return None


def formato_carta(datos: bytes):
    """'pdf' (empieza con %PDF-) o el formato de imagen JPG/PNG/WebP; None si no es ninguno. Se mira el contenido, no el nombre."""
    return 'pdf' if datos.startswith(b'%PDF-') else formato_foto(datos)


def promedio_estrellas(suma: int, total: int):
    """Promedio con un decimal (mitad hacia arriba); None si nadie calificó."""
    if not total:
        return None
    return float((Decimal(suma) / Decimal(total)).quantize(Decimal('0.1'), rounding=ROUND_HALF_UP))


def whatsapp_valido(numero):
    numero = re.sub(r'[\s\-()+]', '', texto(numero, 20, 'WhatsApp', False))
    if not numero:
        return ''
    if len(numero) == 9:
        numero = '51' + numero
    if not re.fullmatch(r'519\d{8}', numero):
        raise ReglaPublicidad('Escribe un WhatsApp peruano de 9 dígitos (empieza con 9).')
    return numero


def entero(valor, campo, maximo=5000):
    if valor in (None, ''):
        return None
    try:
        valor = int(valor)
    except (TypeError, ValueError):
        raise ReglaPublicidad(f'{campo} debe ser un número.')
    if not 0 <= valor <= maximo:
        raise ReglaPublicidad(f'{campo} va de 0 a {maximo}.')
    return valor


ENLACE_EN_TEXTO = re.compile(r'(https?:|www\.|\b[\w-]+\.(com|pe|net|org|lat|io|me|info|co|ly)\b|@[\w.-]+\.\w+)', re.I)


def comentario_valido(valor):
    """Comentario corto de una reseña: hasta 200 caracteres, sin enlaces ni caracteres de control. Vacío = sin comentario."""
    if valor in (None, ''):
        return None
    if not isinstance(valor, str):
        raise ReglaPublicidad('El comentario no es válido.')
    limpio = re.sub(r'[\x00-\x08\x0b-\x1f\x7f<>]', '', valor).strip()
    if len(limpio) > 200:
        raise ReglaPublicidad('El comentario supera los 200 caracteres.')
    if ENLACE_EN_TEXTO.search(limpio):
        raise ReglaPublicidad('El comentario no puede llevar enlaces.')
    return limpio or None


def etiqueta_plan(plan):
    """«Plan Guía (S/ 20 al año)» con el precio, la moneda y la duración reales del plan; solo el nombre si no hay plan."""
    if plan is None:
        return 'Plan Guía'
    simbolo = {'PEN': 'S/', 'USD': 'US$'}.get(getattr(plan, 'moneda', 'PEN'), getattr(plan, 'moneda', 'PEN'))
    dias = plan.duracion_dias
    cuando = 'al año' if dias == 365 else 'al mes' if dias == 30 else f'por {dias} días'
    return f'{plan.nombre} ({simbolo} {plan.precio:.0f} {cuando})'


CARNE_GUIA = re.compile(r'^[A-Z0-9-]{4,20}$')


def carne_valido(valor):
    """Número de carné de guía de turismo: 4 a 20 caracteres (mayúsculas, dígitos y guion); None si no sirve. Se normaliza."""
    limpio = re.sub(r'\s', '', valor).upper() if isinstance(valor, str) else ''
    return limpio if CARNE_GUIA.match(limpio) else None


def ficha_faltantes(ficha) -> list:
    """Datos obligatorios de la ficha del guía que faltan (en la prueba y en el Plan Guía por igual)."""
    f = ficha if isinstance(ficha, dict) else {}
    lleno = lambda k: bool(str(f.get(k) or '').strip())
    faltan = [n for k, n in (('apodo', 'apodo'),) if not lleno(k)]
    if not f.get('servicios'):
        faltan.append('al menos un tipo de servicio')
    if f.get('anios') in (None, ''):
        faltan.append('años de experiencia')
    faltan += [n for k, n in (('experiencia', 'texto de experiencia'), ('plus', '«Mi plus»')) if not lleno(k)]
    if not f.get('lugares'):
        faltan.append('al menos un lugar donde guías')
    if not lleno('numero'):
        faltan.append('número de celular')
    return faltan


def faltantes_guia(s) -> list:
    """Todo lo que le falta a una ficha de guía para publicarse: carné, RUC válido, certificado y los datos de la ficha."""
    ac = s.acreditacion or {}
    falta = []
    if not ac.get('nombre_completo'):
        falta.append('nombre completo como figura en el carné')
    if not ac.get('carne'):
        falta.append('número de carné de guía')
    if not (isinstance(s.ruc, str) and ruc_valido(s.ruc) and s.ruc[:2] in ('10', '20')):
        falta.append('RUC válido')
    if not ac.get('url'):
        falta.append('certificado de guía')
    return falta + ficha_faltantes(s.ficha)


def ficha_guia_valida(ficha, lugares_publicados, prueba=False, plan_guia='Plan Guía'):
    """Ficha del guía de turismo, compacta (se guarda como un solo jsonb). Todos los campos con tope de longitud:
    apodo ≤40, hasta 6 tipos de servicio, experiencia ≤400 con años, libro (título ≤120 y enlace https opcional), hasta 10 lugares
    publicados del catálogo, «Mi plus» ≤200, UN número de celular (WhatsApp y llamada) y ubicación del local opcional.
    En la Prueba Guía (`prueba=True`) solo lo básico y TODO es obligatorio; libro, ubicación del local, fotos y enlaces no se permiten."""
    if not isinstance(ficha, dict):
        raise ReglaPublicidad('Completa la ficha del guía.')
    faltan = ficha_faltantes(ficha)
    if faltan:
        raise ReglaPublicidad('Completa los datos obligatorios de tu ficha: ' + ', '.join(faltan) + '.')
    if prueba and (ficha.get('libro') or ficha.get('local')):
        raise ReglaPublicidad(f'El libro y la ubicación del local están disponibles con el {plan_guia}.')
    servicios = lista(ficha.get('servicios'), 'Tipos de servicio')
    if not servicios or len(servicios) > 6 or len(set(map(str, servicios))) != len(servicios) or any(x not in SERVICIOS_GUIA for x in servicios):
        raise ReglaPublicidad('Elige de 1 a 6 tipos de servicio de la lista.')
    salida = {'apodo': texto(ficha.get('apodo'), 40, 'Apodo o nombre de guía'), 'servicios': list(servicios)}
    anios = entero(ficha.get('anios'), 'Años de experiencia', 70)
    if anios is None:
        raise ReglaPublicidad('Completa los años de experiencia.')
    if anios is not None:
        salida['anios'] = anios
    for clave, maximo, nombre in (('experiencia', 400, 'Experiencia'), ('plus', 200, 'Mi plus')):
        valor = texto(ficha.get(clave), maximo, nombre, True)
        if valor:
            salida[clave] = valor
    libro = ficha.get('libro')
    if libro:
        if not isinstance(libro, dict):
            raise ReglaPublicidad('El libro no es válido.')
        salida['libro'] = {'titulo': texto(libro.get('titulo'), 120, 'Título del libro')}
        url = texto(libro.get('url'), 200, 'Enlace del libro', False)
        if url:
            if not re.match(r'^https://[^\s<>"]+$', url):
                raise ReglaPublicidad('El enlace del libro debe empezar con https://')
            salida['libro']['url'] = url
    lugares = lista(ficha.get('lugares'), 'Lugares donde guías')
    if not lugares:
        raise ReglaPublicidad('Elige al menos un lugar donde guías.')
    if len(lugares) > 10 or len(set(map(str, lugares))) != len(lugares) or not all(isinstance(x, str) for x in lugares):
        raise ReglaPublicidad('Elige hasta 10 lugares distintos.')
    if lugares:
        existen = lugares_publicados(list(lugares))
        if any(x not in existen for x in lugares):
            raise ReglaPublicidad('Uno de los lugares no está publicado en LlegueYa.')
        salida['lugares'] = list(lugares)
    numero = whatsapp_valido(ficha.get('numero'))     # el mismo celular sirve para WhatsApp y para llamar: UN solo campo
    if not numero:
        raise ReglaPublicidad('Escribe tu número de celular (9 dígitos, empieza con 9).')
    salida['numero'] = '+' + numero
    local = ficha.get('local')
    if local:
        if not isinstance(local, dict):
            raise ReglaPublicidad('La ubicación del local no es válida.')
        lat, lon = ubicacion(local.get('lat'), local.get('lon'))
        direccion = texto(local.get('direccion'), 80, 'Dirección del local')
        if len(direccion) < 3:
            raise ReglaPublicidad('Escribe la dirección del local (mínimo 3 caracteres).')
        salida['local'] = {'lat': lat, 'lon': lon, 'direccion': direccion}
    if len(json.dumps(salida, ensure_ascii=False).encode('utf-8')) > 4000:
        raise ReglaPublicidad('La ficha es demasiado larga: acorta algún texto o quita lugares.')
    return salida


def lista(valor, campo):
    if valor is None:
        return []
    if not isinstance(valor, list):
        raise ReglaPublicidad(f'{campo} no es válido.')
    return valor


def ofertas_validas(ofertas, maximo=MAX_OFERTAS, que='productos o servicios'):
    if ofertas is None:
        return []
    if not isinstance(ofertas, list) or len(ofertas) > maximo:
        raise ReglaPublicidad(f'Agrega hasta {maximo} {que}.')
    salida = []
    for o in ofertas:
        if not isinstance(o, dict):
            raise ReglaPublicidad('Producto o servicio no válido.')
        precio = o.get('precio_desde')
        if precio not in (None, ''):
            try:
                precio = Decimal(str(precio)).quantize(Decimal('0.01'))
            except (InvalidOperation, ValueError):
                raise ReglaPublicidad('El precio de un producto no es válido.')
            if precio < 0:
                raise ReglaPublicidad('El precio no puede ser negativo.')
        else:
            precio = None
        salida.append({'nombre': texto(o.get('nombre'), 80, 'Nombre del producto o servicio'),
                       'precio_desde': precio, 'detalle': texto(o.get('detalle'), 200, 'Detalle', False)})
    return salida


class RepositorioPublicidad(Protocol):
    def guardar_plan(self, plan) -> None: ...
    def sembrar_planes(self, planes) -> None: ...               # solo los ids que aún no existen
    def plan(self, plan_id): ...
    def planes(self) -> list: ...
    def guardar_solicitud(self, solicitud) -> None: ...
    def solicitud(self, solicitud_id): ...
    def solicitudes(self) -> list: ...
    def referencia_pago(self, referencia): ...          # -> (solicitud_id, cambio) o None
    def guardar_referencia(self, referencia, solicitud_id, cambio) -> None: ...
    def guardar_pago(self, referencia, solicitud, cambio) -> None: ...      # referencia + solicitud en UNA transacción
    def guardar_foto(self, nombre, usuario_id, creada=None) -> None: ...
    def cartas_recientes(self, usuario_id, desde) -> list: ...      # nombres de las cartas subidas desde `desde`
    def dueno_foto(self, nombre): ...
    def fotos_de(self, usuario_id) -> int: ...
    def cartas_de(self, usuario_id) -> int: ...
    def quitar_foto(self, nombre) -> None: ...
    def calificar(self, negocio_id, usuario_id, estrellas) -> None: ...                  # una por usuario y negocio (cambia si ya existía)
    def quitar_calificacion(self, negocio_id, usuario_id) -> None: ...
    def calificacion_negocio(self, negocio_id, usuario_id=None): ...                     # (suma, total, la de usuario_id o None)
    def solicitudes_con_calificaciones(self, usuario_id=None): ...                       # (solicitudes, {id: (suma, total)}, {id: estrellas})
    def crear_orden(self, orden) -> bool: ...             # False si (día UTC, trans_id) ya existe
    def orden(self, orden_id): ...
    def guardar_orden(self, orden, estado_previo) -> bool: ...   # condicional: False si otro cambió la orden antes
    def ordenes_de(self, solicitud_id) -> list: ...


class Pasarela(Protocol):
    """Puerto de cobro en línea (Izipay o su simulador; ver pasarela.py). Las notificaciones solo valen con firma válida."""
    proveedor: str                 # izipay | simulador
    site_id: str
    url_pago: str                  # a dónde el navegador envía el formulario
    simulada: bool
    def campos_pago(self, orden, url_retorno: str, url_ipn: str) -> dict: ...   # campos del formulario, con `signature`
    def firmar(self, campos: dict) -> str: ...
    def firma_valida(self, campos: dict) -> bool: ...
    def coincide(self, orden, campos: dict) -> bool: ...                       # tienda, modo, monto y moneda de la orden
    def resultado(self, campos: dict): ...                                      # pagada | en_proceso | rechazada | None


class AlmacenFotos(Protocol):
    def guardar(self, nombre: str, datos: bytes) -> None: ...
    def leer(self, nombre: str): ...
    def eliminar(self, nombre: str) -> None: ...


class Notificador(Protocol):
    """Puerto de avisos al dueño (lo implementa el servicio de Notificaciones, cableado en la composición).
    `clave` evita duplicados: con la misma clave el aviso se crea una sola vez. Devuelve True si se creó."""
    def avisar(self, usuario_id: str, tipo: str, titulo: str, texto: str, enlace: str = '', clave: str = '') -> bool: ...


ENLACE_NEGOCIO = '#/mi-espacio?pestana=negocio'


class Publicidad:
    def __init__(self, repo: RepositorioPublicidad, reloj=ahora, nuevo_id=lambda: str(uuid.uuid4()), almacen: AlmacenFotos = None,
                 notificador: Notificador = None, ttl_planes: float = 0, pasarela: Pasarela = None, origen: str = '', avisar_admins=None,
                 lugares_publicados=None, nombre_publico=None):
        """`ttl_planes`: segundos que se recuerdan los planes (0 = siempre leerlos del repositorio). Evita abrir una conexión
        por cada plan al armar el directorio; se descarta al crear o editar un plan desde esta misma aplicación."""
        self.repo, self.reloj, self.nuevo_id, self.almacen, self.notificador = repo, reloj, nuevo_id, almacen, notificador
        self.ttl_planes, self._planes_cache, self._sembrado = ttl_planes, None, False
        self.pasarela, self.origen = pasarela, origen.rstrip('/')
        self.avisar_admins = avisar_admins     # (tipo, titulo, texto, enlace, clave) -> avisa al rol administrador
        # Puertos que conecta el gateway (Publicidad no importa Catálogo ni Comunidad):
        #   lugares_publicados(slugs) -> subconjunto de slugs que existen publicados; nombre_publico(usuario_id) -> seudónimo o None.
        self.lugares_publicados = lugares_publicados or (lambda slugs: set(slugs))
        self.nombre_publico = nombre_publico or (lambda usuario_id: None)

    def _sembrar(self):
        """Planes iniciales con los que arranca LlegueYa (ids fijos: dos procesos a la vez no los duplican). Es perezoso:
        si la base no responde al arrancar la aplicación no se cae; se reintenta en el primer uso."""
        if self._sembrado:
            return
        self.repo.sembrar_planes([Plan(nivel, nombre, descripcion, Decimal(precio).quantize(Decimal('0.01')), dias,
                                       nivel == 'premium', True, gratis, nivel, moneda, LINKS_INICIALES.get(nivel))
                                  for nombre, descripcion, precio, moneda, dias, nivel, gratis in PLANES_INICIALES])
        self._sembrado = True

    def _pls(self) -> list:
        self._sembrar()
        if self.ttl_planes <= 0:
            return self.repo.planes()
        if self._planes_cache is None or time.monotonic() - self._planes_cache[0] > self.ttl_planes:
            self._planes_cache = (time.monotonic(), {p.id: p for p in self.repo.planes()})
        return list(self._planes_cache[1].values())

    def _pl(self, plan_id):
        self._sembrar()
        if self.ttl_planes <= 0:
            return self.repo.plan(plan_id)
        plan = (self._pls() and self._planes_cache[1]).get(plan_id)
        if plan is None:                                 # un plan creado por otro proceso: se lee de la base, no se da por inexistente
            plan = self.repo.plan(plan_id)
            if plan is not None:
                self._planes_cache[1][plan_id] = plan
        return plan

    # --- planes --------------------------------------------------------
    def crear_plan(self, nombre, descripcion, precio, duracion_dias, destacado=False, gratuidad_inicial=False, nivel=None,
                   moneda='PEN', link_pago=None) -> Plan:
        try:
            monto = Decimal(str(precio)).quantize(Decimal('0.01'))
        except (InvalidOperation, ValueError):
            raise ReglaPublicidad('El precio no es válido.')
        self._sembrar()
        if nivel in (None, ''):
            nivel = 'premium' if destacado or monto >= PRECIO_PREMIUM else 'plus' if monto > 0 else 'basico'
        plan = Plan(self.nuevo_id(), texto(nombre, 60, 'Nombre del plan'), texto(descripcion, 300, 'Descripción', False),
                    monto, int(duracion_dias), bool(destacado), True, bool(gratuidad_inicial), nivel, (moneda or 'PEN').upper(),
                    texto(link_pago, 120, 'Link de pago', False) or None)
        self.repo.guardar_plan(plan)
        self._planes_cache = None
        return plan

    def activar_plan(self, plan_id, activo: bool) -> Plan:
        return self.editar_plan(plan_id, activo=activo)

    def editar_plan(self, plan_id, activo=None, precio=None, moneda=None, duracion_dias=None, nombre=None, descripcion=None,
                    link_pago=None) -> Plan:
        """Administración cambia precio, moneda, duración o textos, o activa/desactiva el plan.
        Los negocios ya aprobados conservan lo que pagaron (monto y fechas quedan en su solicitud)."""
        plan = self._plan(plan_id)
        cambios = {}
        if precio is not None:
            try:
                cambios['precio'] = Decimal(str(precio)).quantize(Decimal('0.01'))
            except (InvalidOperation, ValueError):
                raise ReglaPublicidad('El precio no es válido.')
            if plan.nivel == 'guia_prueba' and cambios['precio'] != 0:
                raise ReglaPublicidad('La Prueba Guía es gratis. Cambia el Plan Guía si quieres cobrar.')
            if plan.gratuidad_inicial and cambios['precio'] != 0:
                raise ReglaPublicidad('El plan gratuito queda en 0. Crea otro plan si quieres cobrar.')
        if moneda is not None:
            cambios['moneda'] = moneda.upper()
        if duracion_dias is not None:
            cambios['duracion_dias'] = int(duracion_dias)
        if nombre is not None:
            cambios['nombre'] = texto(nombre, 60, 'Nombre del plan')
        if descripcion is not None:
            cambios['descripcion'] = texto(descripcion, 300, 'Descripción', False)
        if activo is not None:
            cambios['activo'] = bool(activo)
        if link_pago is not None:                        # '' lo quita; el dominio valida que sea un link de Izipay
            cambios['link_pago'] = texto(link_pago, 120, 'Link de pago', False) or None
        vars(plan).update(vars(replace(plan, **cambios)))   # replace() vuelve a validar precio, duración y moneda
        self.repo.guardar_plan(plan)
        self._planes_cache = None
        return plan

    def planes(self, solo_activos=True) -> list:
        return [p for p in self._pls() if p.activo or not solo_activos]

    # --- fotos del negocio ----------------------------------------------
    def subir_foto(self, usuario_id, datos: bytes) -> str:
        """Guarda una foto JPG/PNG/WebP del negocio y devuelve su ruta pública."""
        if self.almacen is None:
            raise ReglaPublicidad('La subida de fotos no está disponible en este servidor.')
        if len(datos) > FOTO_MAX_BYTES:
            raise ReglaPublicidad('La foto supera los 5 MB.')
        fmt = formato_foto(datos)
        if fmt is None:
            raise ReglaPublicidad('Solo se aceptan fotos JPG, PNG o WebP.')
        if self.repo.fotos_de(usuario_id) >= FOTOS_POR_USUARIO:
            raise ReglaPublicidad('Llegaste al máximo de fotos subidas. Escribe a administración.')
        nombre = f'{uuid.uuid4().hex}.{fmt}'
        self.almacen.guardar(nombre, datos)
        self.repo.guardar_foto(nombre, usuario_id)
        return RUTA_FOTOS + nombre

    def foto(self, nombre):
        """(bytes, mime) de una foto subida, o None."""
        if not NOMBRE_FOTO.match(nombre or '') or self.almacen is None or self.repo.dueno_foto(nombre) is None:
            return None
        datos = self.almacen.leer(nombre)
        return (datos, MIME[nombre.rsplit('.', 1)[1]]) if datos else None

    # --- carta en archivo (PDF o imagen) según el rubro ------------------------------------------------
    def subir_carta(self, usuario_id, datos: bytes) -> dict:
        """Guarda una carta (un PDF o una imagen JPG/PNG/WebP, hasta 8 MB) y devuelve su ruta pública y su tipo.
        Recién se asocia a un negocio al crear la solicitud o con `cambiar_carta`, donde se revisa el plan."""
        if self.almacen is None:
            raise ReglaPublicidad('La subida de archivos no está disponible en este servidor.')
        if len(datos) > CARTA_MAX_BYTES:
            raise ArchivoGrande('El archivo supera los 8 MB.')
        fmt = formato_carta(datos)
        if fmt is None:
            raise ReglaPublicidad('Sube un PDF o una imagen JPG, PNG o WebP.')
        if self._cartas_sueltas(usuario_id) >= CARTAS_POR_USUARIO:
            raise ReglaPublicidad('Llegaste al máximo de archivos de carta subidos. Escribe a administración.')
        nombre = f'{PREFIJO_CARTA}{uuid.uuid4().hex}.{fmt}'
        self.almacen.guardar(nombre, datos)
        self.repo.guardar_foto(nombre, usuario_id, self.reloj())
        return {'url': RUTA_CARTAS + nombre, 'tipo': MIME[fmt], 'bytes': len(datos)}

    def _cartas_sueltas(self, usuario_id) -> int:
        """Cartas subidas en las últimas 24 h que aún no están en ningún negocio: solo esas cuentan para el tope, así un
        registro que falló no bloquea la cuenta para siempre."""
        usadas = {s.carta_archivo['url'] for s in self.repo.solicitudes() if s.carta_archivo}
        recientes = self.repo.cartas_recientes(usuario_id, self.reloj() - timedelta(hours=24))
        return sum(1 for n in recientes if RUTA_CARTAS + n not in usadas)

    def _carta_en_uso(self, url, excepto_id) -> bool:
        return any(s.id != excepto_id and s.carta_archivo and s.carta_archivo.get('url') == url for s in self.repo.solicitudes())

    def carta(self, nombre, usuario_id=None, es_admin=False):
        """(bytes, mime, publica) de una carta, o None. El público solo ve la de un negocio aprobado; quien la subió y
        administración también ven las que aún no se aprobaron (para revisarlas)."""
        if not NOMBRE_CARTA.match(nombre or '') or self.almacen is None:
            return None
        dueno = self.repo.dueno_foto(nombre)
        if dueno is None:
            return None
        url = RUTA_CARTAS + nombre
        publica = any(s.estado == 'aprobada' and s.carta_archivo and s.carta_archivo.get('url') == url for s in self.repo.solicitudes())
        if not publica and not es_admin and (usuario_id is None or usuario_id != dueno):
            return None
        datos = self.almacen.leer(nombre)
        return (datos, MIME[nombre.rsplit('.', 1)[1]], publica) if datos else None

    # --- acreditación del guía de turismo (carné o credencial): archivo PRIVADO ---------------------------------------
    def subir_acreditacion(self, usuario_id, datos: bytes) -> dict:
        """Guarda la credencial de guía (PDF o imagen JPG/PNG/WebP, hasta 8 MB). Se asocia a la solicitud al crearla y
        NUNCA es pública: solo la ven quien la subió y administración."""
        if self.almacen is None:
            raise ReglaPublicidad('La subida de archivos no está disponible en este servidor.')
        if len(datos) > CARTA_MAX_BYTES:
            raise ArchivoGrande('El archivo supera los 8 MB.')
        fmt = formato_carta(datos)
        if fmt is None:
            raise ReglaPublicidad('Sube un PDF o una imagen JPG, PNG o WebP.')
        usadas = {s.acreditacion['url'] for s in self.repo.solicitudes() if s.acreditacion}
        sueltas = [n for n in self.repo.cartas_recientes(usuario_id, self.reloj() - timedelta(hours=24), PREFIJO_ACRED)
                   if RUTA_ACRED + n not in usadas]
        if len(sueltas) >= ACRED_POR_USUARIO:
            raise ReglaPublicidad('Subiste demasiados archivos de acreditación hoy. Inténtalo mañana o escribe a administración.')
        nombre = f'{PREFIJO_ACRED}{uuid.uuid4().hex}.{fmt}'
        self.almacen.guardar(nombre, datos)
        self.repo.guardar_foto(nombre, usuario_id, self.reloj())
        return {'url': RUTA_ACRED + nombre, 'tipo': MIME[fmt], 'bytes': len(datos)}

    def acreditacion(self, nombre, usuario_id=None, es_admin=False):
        """(bytes, mime) de una acreditación, o None. Solo quien la subió y administración; nunca el público,
        aunque la solicitud ya esté aprobada."""
        if not NOMBRE_ACRED.match(nombre or '') or self.almacen is None or (usuario_id is None and not es_admin):
            return None
        dueno = self.repo.dueno_foto(nombre)
        if dueno is None or (not es_admin and dueno != usuario_id):
            return None
        datos = self.almacen.leer(nombre)
        return (datos, MIME[nombre.rsplit('.', 1)[1]]) if datos else None

    def _acreditacion_valida(self, usuario_id, valor, solicitud_id=''):
        """Acreditación del guía: {url, nombre, tipo, bytes}. Obligatoria; debe ser un archivo que la misma persona subió."""
        if not isinstance(valor, dict) or not valor:
            raise ReglaPublicidad('Sube tu certificado de guía (carné o credencial vigente) en PDF o imagen.')
        nombre_completo = texto(valor.get('nombre_completo'), 80, 'Nombre completo (como figura en tu carné)')
        if len(nombre_completo) < 5:
            raise ReglaPublicidad('Escribe tu nombre completo tal como figura en tu carné de guía.')
        carne = carne_valido(valor.get('carne'))
        if carne is None:
            raise ReglaPublicidad('El número de carné de guía no es válido: de 4 a 20 caracteres (letras mayúsculas, números y guion).')
        url = valor.get('url')
        nombre = url[len(RUTA_ACRED):] if isinstance(url, str) and url.startswith(RUTA_ACRED) else ''
        if not NOMBRE_ACRED.match(nombre) or self.repo.dueno_foto(nombre) != usuario_id:
            raise ReglaPublicidad('El archivo de la acreditación no es válido. Vuelve a subirlo.')
        if any(s.id != solicitud_id and s.acreditacion and s.acreditacion.get('url') == RUTA_ACRED + nombre
               for s in self.repo.solicitudes()):
            raise ReglaPublicidad('Ese archivo de acreditación ya se usó en otra solicitud. Sube uno nuevo.')
        datos = self.almacen.leer(nombre) if self.almacen is not None else None
        if not datos or formato_carta(datos) != nombre.rsplit('.', 1)[1]:
            raise ReglaPublicidad('El archivo de la acreditación no es válido. Vuelve a subirlo.')
        etiqueta = re.sub(r'[\x00-\x1f\x7f<>"/\\]', '', valor.get('nombre') if isinstance(valor.get('nombre'), str) else '').strip()[:80]
        ext = nombre.rsplit('.', 1)[1]
        return {'url': RUTA_ACRED + nombre, 'nombre': etiqueta or f'acreditacion.{ext}', 'tipo': MIME[ext], 'bytes': len(datos), 'carne': carne, 'nombre_completo': nombre_completo}

    def guia_acreditado(self, usuario_id):
        """Nombre con el que figura el guía si tiene una solicitud de rubro «guia» aprobada y vigente (su credencial la verificó
        administración); None si no. Es el puerto que usa el Catálogo para dejarle proponer lugares."""
        if not usuario_id:
            return None
        hoy = self.reloj()
        for s in self.repo.solicitudes():
            v = self.vista(s)
            if s.usuario_id == usuario_id and s.rubro == 'guia' and s.acreditacion and v.vigente(hoy) and self._pl(v.plan_id).nivel in NIVELES_GUIA and not faltantes_guia(s):
                return s.negocio
        return None

    def _carta_archivo(self, usuario_id, valor, nivel, solicitud_id=''):
        """Carta en archivo de un negocio: {url, nombre, tipo, bytes} o None. Solo Plus y Premium; el archivo debe ser uno que
        la misma persona subió (se vuelve a mirar su contenido: tipo real y tamaño)."""
        if valor in (None, '', {}):
            return None
        if not nivel.carta_archivo:
            raise ReglaPublicidad('Carta en archivo: disponible desde el plan Plus.')
        url = valor.get('url') if isinstance(valor, dict) else None
        nombre = url[len(RUTA_CARTAS):] if isinstance(url, str) and url.startswith(RUTA_CARTAS) else ''
        if not NOMBRE_CARTA.match(nombre) or self.repo.dueno_foto(nombre) != usuario_id:
            raise ReglaPublicidad('El archivo de la carta no es válido. Vuelve a subirlo.')
        if self._carta_en_uso(RUTA_CARTAS + nombre, solicitud_id):
            raise ReglaPublicidad('Ese archivo de carta ya lo usa otro negocio. Sube uno nuevo.')
        datos = self.almacen.leer(nombre) if self.almacen is not None else None
        if not datos or formato_carta(datos) != nombre.rsplit('.', 1)[1]:
            raise ReglaPublicidad('El archivo de la carta no es válido. Vuelve a subirlo.')
        etiqueta = re.sub(r'[\x00-\x1f\x7f<>"/\\]', '', valor.get('nombre') if isinstance(valor.get('nombre'), str) else '').strip()[:80]
        ext = nombre.rsplit('.', 1)[1]
        return {'url': RUTA_CARTAS + nombre, 'nombre': etiqueta or f'carta.{ext}', 'tipo': MIME[ext], 'bytes': len(datos)}

    def _borrar_carta(self, carta):
        """Quita del almacén el archivo de una carta que ya no se usa. Si falla, el archivo huérfano no estorba."""
        try:
            nombre = carta['url'][len(RUTA_CARTAS):]
            if NOMBRE_CARTA.match(nombre):
                self.almacen.eliminar(nombre)
                self.repo.quitar_foto(nombre)
        except Exception:                 # noqa: BLE001 — limpieza opcional
            registro.warning('No se pudo borrar una carta que ya no se usa.')

    def cambiar_carta(self, usuario_id, solicitud_id, valor) -> Solicitud:
        """El dueño reemplaza (valor = {url, nombre}) o quita (None) la carta en archivo de su negocio. No necesita nueva
        aprobación, pero queda visible para administración. Solo si su plan vigente la incluye."""
        s = self.repo.solicitud(solicitud_id)
        if s is None or s.usuario_id != usuario_id:
            raise NoEncontrada(solicitud_id)
        if s.estado in ('rechazada', 'retirada'):
            raise ReglaPublicidad('Este negocio fue rechazado o dado de baja: no se puede cambiar su carta.')
        nueva = self._carta_archivo(usuario_id, valor, NIVELES[self.nivel(s)], s.id)
        anterior = s.carta_archivo
        s.carta_archivo = nueva
        self.repo.guardar_solicitud(s)
        if anterior and (nueva is None or nueva['url'] != anterior['url']):
            self._borrar_carta(anterior)
        return s

    def _fotos(self, usuario_id, fotos, nivel, plan, tambien=None):
        fotos = lista(fotos, 'Fotos')
        if len(fotos) > nivel.fotos:
            raise ReglaPublicidad(f'El plan {plan.nombre} permite hasta {nivel.fotos} fotos.')
        for f in fotos:
            nombre = f[len(RUTA_FOTOS):] if isinstance(f, str) and f.startswith(RUTA_FOTOS) else ''
            if not NOMBRE_FOTO.match(nombre) or self.repo.dueno_foto(nombre) not in (usuario_id, tambien):
                raise ReglaPublicidad('Una de las fotos no es válida. Vuelve a subirla.')
        if len(set(fotos)) != len(fotos):
            raise ReglaPublicidad('Hay fotos repetidas.')
        return list(fotos)

    @staticmethod
    def _por_nivel(valor, permitido, campo, plan_minimo):
        if valor and not permitido:
            raise ReglaPublicidad(f'{campo}: disponible desde el plan {plan_minimo}.')
        return valor

    # --- solicitudes ---------------------------------------------------
    def solicitar(self, usuario_id, solicitante, negocio, rubro, descripcion, contacto, plan_id,
                  enlace='', lugar_slug=None, direccion='', lat=None, lon=None, ofertas=None, fotos=None, videos=None,
                  whatsapp='', horario='', carta=None, servicios=None, habitaciones=None, capacidad=None,
                  ruc='', carta_archivo=None, acreditacion=None, ficha=None) -> Solicitud:
        if rubro not in RUBROS:
            raise ReglaPublicidad('Elige un rubro de la lista.')
        if rubro != 'guia' and acreditacion not in (None, '', {}):
            raise ReglaPublicidad('La acreditación solo se pide a los guías de turismo.')
        plan = self._plan(plan_id)
        if not plan.activo:
            raise ReglaPublicidad('Ese plan ya no está disponible.')
        self._plan_del_rubro(rubro, plan)
        nivel = NIVELES[plan.nivel]
        if nivel.id == 'guia_prueba':
            if self.prueba_usada(usuario_id):
                raise ReglaPublicidad(f'La Prueba Guía se usa una sola vez. Elige el {self._plan_guia_txt()}.')
            if fotos or enlace or whatsapp:
                raise ReglaPublicidad(f'Las fotos, el enlace y los demás datos de contacto están disponibles con el {self._plan_guia_txt()}.')
        if rubro == 'guia':                                     # sin todo lo obligatorio la ficha no se publica
            falta = ([] if isinstance(acreditacion, dict) and str(acreditacion.get('nombre_completo') or '').strip() else ['nombre completo como figura en el carné']) \
                + ([] if str(ruc or '').strip() else ['número de RUC']) + ([] if isinstance(acreditacion, dict) and acreditacion.get('url') else ['certificado de guía']) \
                + ([] if isinstance(acreditacion, dict) and str(acreditacion.get('carne') or '').strip() else ['número de carné de guía']) + ficha_faltantes(ficha)
            if falta:
                raise ReglaPublicidad('Para registrarte como guía faltan: ' + ', '.join(falta) + '.')
        ruc = self._ruc(usuario_id, ruc, rubro)
        if rubro == 'guia':                                     # el local del guía es opcional y va en su ficha
            loc = ficha.get('local') if isinstance(ficha, dict) else None
            direccion, lat, lon = (loc.get('direccion'), loc.get('lat'), loc.get('lon')) if isinstance(loc, dict) and loc else GUIA_SIN_LOCAL
        direccion = texto(direccion, 160, 'Dirección')
        if len(direccion) < (3 if rubro == 'guia' else 8):
            raise ReglaPublicidad('Escribe la dirección completa de tu negocio (calle, número y distrito).')
        lat, lon = ubicacion(lat, lon)
        enlace = texto(enlace, 200, 'Enlace', False)
        if enlace and not re.match(r'^https://[^\s<>"]+$', enlace):
            raise ReglaPublicidad('El enlace debe empezar con https://')
        if plan.gratuidad_inicial and any(s.usuario_id == usuario_id and self._pl(s.plan_id).gratuidad_inicial
                                          and s.estado != 'rechazada' for s in self.repo.solicitudes()):
            raise ReglaPublicidad('El primer mes gratuito se usa una sola vez. Elige otro plan.')
        s = Solicitud(
            id=self.nuevo_id(), usuario_id=usuario_id, solicitante=texto(solicitante, 100, 'Nombre'),
            negocio=texto(negocio, 120, 'Nombre del negocio'), rubro=rubro,
            descripcion=texto(descripcion, nivel.descripcion, 'Descripción'), contacto=texto(contacto, 120, 'Contacto'),
            plan_id=plan.id, creada_en=self.reloj(), enlace=enlace, lugar_slug=lugar_slug or None,
            requisitos={r: False for r in REQUISITOS[rubro]},
            pago='no_requerido' if plan.precio == 0 else 'pendiente', monto=plan.precio,
            direccion=direccion, ruc=ruc, lat=lat, lon=lon,
            ofertas=ofertas_validas(ofertas, nivel.ofertas))
        self._extras(s, nivel, plan, enlace, fotos, videos, whatsapp, horario, carta, servicios, habitaciones,
                     capacidad, carta_archivo)
        if rubro == 'guia':
            s.acreditacion = self._acreditacion_valida(usuario_id, acreditacion, s.id)
            s.ficha = ficha_guia_valida(ficha, self.lugares_publicados, prueba=nivel.id == 'guia_prueba', plan_guia=self._plan_guia_txt())
        elif ficha:
            raise ReglaPublicidad('La ficha de guía solo se pide a los guías de turismo.')
        self.repo.guardar_solicitud(s)
        return s

    def _plan_guia_txt(self) -> str:
        return etiqueta_plan(next((p for p in self._pls() if p.nivel == 'guia'), None))

    def es_guia(self, usuario_id) -> bool:
        return any(s.usuario_id == usuario_id and s.rubro == 'guia' and s.estado not in ('rechazada', 'retirada') for s in self.repo.solicitudes())

    @staticmethod
    def _plan_del_rubro(rubro, plan):
        """El Plan Guía es exclusivo del rubro «guia»: los guías no eligen Básico, Plus ni Premium, y los demás rubros no eligen el Plan Guía."""
        if (rubro == 'guia') != (plan.nivel in NIVELES_GUIA):
            raise ReglaPublicidad('El Plan Guía es solo para guías de turismo, y los guías solo pueden elegir ese plan.' if rubro != 'guia'
                                  else 'Los guías de turismo eligen el Plan Guía o la Prueba Guía.')

    def prueba_usada(self, usuario_id) -> bool:
        """La Prueba Guía es una sola vez por persona, aunque vuelva a solicitar: cuenta si ya tiene una solicitud (no rechazada) con ella
        o si alguna ya la empezó (marca `prueba_en` en su ficha, que sobrevive al pasar a otro plan)."""
        prueba = [p.id for p in self._pls() if p.nivel == 'guia_prueba']
        return any(s.usuario_id == usuario_id and s.rubro == 'guia' and s.estado != 'rechazada'
                   and (s.plan_id in prueba or (s.ficha or {}).get('prueba_en')) for s in self.repo.solicitudes())

    def planes_guia(self, usuario_id=None) -> list:
        """Planes que ve un guía: el Plan Guía y, si no la usó ya y está activa, la Prueba Guía."""
        usada = usuario_id is not None and self.prueba_usada(usuario_id)
        return [p for p in self.planes() if p.nivel in NIVELES_GUIA and not (p.nivel == 'guia_prueba' and usada)]

    def cambiar_ficha(self, solicitud_id, ficha, usuario_id=None, fotos=None, enlace=None, admin_id=None, carne=None, ruc=None, nombre_completo=None) -> Solicitud:
        """El dueño (`usuario_id`) o administración (`admin_id`) cambia la ficha del guía; mismas validaciones y límites.
        `fotos` y `enlace` solo se cambian si se envían."""
        s = self.repo.solicitud(solicitud_id)
        if s is None or s.rubro != 'guia' or (usuario_id is not None and s.usuario_id != usuario_id):
            raise NoEncontrada(solicitud_id)
        if s.estado in ('rechazada', 'retirada'):
            raise ReglaPublicidad('Esta solicitud fue rechazada o dada de baja: no se puede cambiar su ficha.')
        nivel = self.nivel(s)
        prueba = nivel == 'guia_prueba'
        plan_txt = self._plan_guia_txt()
        antes = s.ficha or {}
        nueva = ficha_guia_valida(ficha, self.lugares_publicados, prueba=prueba, plan_guia=plan_txt)
        if nivel != 'guia':                                      # sin el Plan Guía no se agrega ni cambia lo que este habilita
            if (fotos is not None and list(fotos) != list(s.fotos)) or (enlace is not None and (enlace or '') != (s.enlace or '')) \
                    or nueva.get('libro') != antes.get('libro') or nueva.get('local') != antes.get('local'):
                raise ReglaPublicidad(f'Las fotos, el enlace, el libro y la ubicación del local están disponibles con el {plan_txt}.')
        if antes.get('prueba_en'):
            nueva['prueba_en'] = antes['prueba_en']             # la marca de que ya usó la prueba no se pierde al editar
        nuevas_fotos = self._fotos(s.usuario_id, fotos, NIVELES['guia'], self._pl(s.plan_id), tambien=admin_id) if fotos is not None else None
        if enlace is not None:
            enlace = texto(enlace, 200, 'Enlace', False)
            if enlace and not re.match(r'^https://[^\s<>"]+$', enlace):
                raise ReglaPublicidad('El enlace debe empezar con https://')
        if admin_id is None and (carne is not None or ruc is not None or nombre_completo is not None):
            raise PermisoDenegado('El nombre completo, el carné y el RUC los cambia administración.')
        nuevo_nombre = texto(nombre_completo, 80, 'Nombre completo') if nombre_completo is not None else None
        nuevo_ruc = self._ruc(s.usuario_id, ruc, 'guia') if ruc is not None else None
        nuevo_carne = carne_valido(carne) if carne is not None else None
        if carne is not None and nuevo_carne is None:
            raise ReglaPublicidad('El número de carné de guía no es válido: de 4 a 20 caracteres (letras mayúsculas, números y guion).')
        # Todo validado: recién ahora se asigna.
        if nuevo_ruc is not None:
            s.ruc = nuevo_ruc
        if nuevo_carne is not None:
            s.acreditacion = {**(s.acreditacion or {}), 'carne': nuevo_carne}
        if nuevo_nombre is not None:
            s.acreditacion = {**(s.acreditacion or {}), 'nombre_completo': nuevo_nombre}
        s.ficha = nueva
        loc = nueva.get('local')
        s.direccion, s.lat, s.lon = (loc['direccion'], loc['lat'], loc['lon']) if loc else GUIA_SIN_LOCAL
        if nuevas_fotos is not None:
            s.fotos = nuevas_fotos
        if enlace is not None:
            s.enlace = enlace
        self.repo.guardar_solicitud(s)
        return s

    def _ruc(self, usuario_id, ruc, rubro=None):
        """RUC con formato y dígito verificador válidos; un mismo RUC no puede estar a nombre de dos cuentas (suplantación)."""
        ruc = re.sub(r'[\s-]', '', texto(ruc, 24, 'RUC'))
        if not ruc_valido(ruc):
            raise ReglaPublicidad('El RUC no es válido: son 11 dígitos y empieza con 10, 15, 17 o 20. Revísalo.')
        if rubro == 'guia' and ruc[:2] not in ('10', '20'):
            raise ReglaPublicidad('El RUC de un guía empieza con 10 (persona natural) o 20 (empresa). Revísalo.')
        if any(s.ruc == ruc and s.usuario_id != usuario_id and s.estado not in ('rechazada', 'retirada') for s in self.repo.solicitudes()):
            raise ReglaPublicidad('Ese RUC ya está registrado por otra cuenta. Si es tu negocio, escríbenos para verificarlo.')
        return ruc

    def _extras(self, s, nivel, plan, enlace, fotos, videos, whatsapp, horario, carta, servicios, habitaciones,
                capacidad, carta_archivo):
        """Lo que solo muestran los planes superiores, como en los planes de un servicio en línea."""
        s.fotos = self._fotos(s.usuario_id, fotos, nivel, plan)
        videos = lista(videos, 'Videos')
        if len(videos) > nivel.videos:
            raise ReglaPublicidad(f'El plan {plan.nombre} permite {nivel.videos} video(s).' if nivel.videos
                                  else 'Videos: disponible desde el plan Plus.')
        if not all(isinstance(v, str) and VIDEO.match(v.strip()) for v in videos):
            raise ReglaPublicidad('El video debe ser un enlace https de YouTube, Facebook, TikTok, Instagram o Vimeo.')
        s.videos = [v.strip() for v in videos]
        s.whatsapp = self._por_nivel(whatsapp_valido(whatsapp), nivel.contacto, 'WhatsApp', 'Plus')
        s.horario = self._por_nivel(texto(horario, 120, 'Horario', False), nivel.completo, 'Horario', 'Premium')
        if nivel.id not in NIVELES_GUIA:                      # el guía lleva su enlace en la ficha
            self._por_nivel(enlace, nivel.completo, 'Página o red social', 'Premium')
        s.nivel = nivel.id
        carta = lista(carta, 'Carta')
        self._por_nivel(carta, nivel.carta, 'Carta o tarifario', 'Premium')
        s.carta = ofertas_validas(carta, nivel.carta, 'ítems en la carta')
        servicios = lista(servicios, 'Servicios')
        self._por_nivel(servicios, nivel.servicios, 'Servicios incluidos', 'Premium')
        if len(servicios) > nivel.servicios:
            raise ReglaPublicidad(f'Agrega hasta {nivel.servicios} servicios.')
        s.servicios = [texto(x, 40, 'Servicio') if isinstance(x, str) else texto(None, 40, 'Servicio') for x in servicios]
        s.habitaciones = self._por_nivel(entero(habitaciones, 'Habitaciones'), nivel.capacidad, 'Habitaciones', 'Premium')
        s.capacidad = self._por_nivel(entero(capacidad, 'Aforo'), nivel.capacidad, 'Aforo', 'Premium')
        s.carta_archivo = self._carta_archivo(s.usuario_id, carta_archivo, nivel, s.id)

    def mis_solicitudes(self, usuario_id) -> list:
        solicitudes, resumen, mias = self.repo.solicitudes_con_calificaciones(usuario_id)
        return sorted((self._con_estrellas(self.vista(s), resumen, mias) for s in solicitudes if s.usuario_id == usuario_id and s.estado != 'retirada'),
                      key=lambda s: s.creada_en, reverse=True)

    # --- edición y baja por el dueño ---------------------------------------------------------------------
    CAMPOS_DATOS = ('negocio', 'descripcion', 'contacto', 'enlace', 'lugar_slug', 'direccion', 'lat', 'lon', 'ofertas',
                    'fotos', 'videos', 'whatsapp', 'horario', 'carta', 'servicios', 'habitaciones', 'capacidad')

    def cambiar_datos(self, usuario_id, solicitud_id, campos: dict) -> Solicitud:
        """El dueño corrige los datos de su negocio (solo los que envía; el resto queda igual). Cada campo se valida como al
        solicitar y según el nivel del plan que tiene HOY. Un negocio aprobado sigue publicado, igual que al cambiar su carta
        o su ficha; administración ve los cambios en su panel. El RUC, el rubro y el plan no se cambian aquí."""
        s = self.repo.solicitud(solicitud_id)
        if s is None or s.usuario_id != usuario_id or s.estado not in ('pendiente', 'aprobada'):
            raise NoEncontrada(solicitud_id)
        if s.rubro == 'guia':
            raise ReglaPublicidad('Los guías de turismo editan su ficha de guía.')
        if not campos or set(campos) - set(self.CAMPOS_DATOS):
            raise ReglaPublicidad('No hay nada que guardar o hay datos que no se pueden cambiar aquí.')
        plan = self._pl(self.vista(s).plan_id)
        nivel = NIVELES[plan.nivel]
        n, c = replace(s), campos
        if 'negocio' in c:
            n.negocio = texto(c['negocio'], 120, 'Nombre del negocio')
        if 'descripcion' in c:
            n.descripcion = texto(c['descripcion'], nivel.descripcion, 'Descripción')
        if 'contacto' in c:
            n.contacto = texto(c['contacto'], 120, 'Contacto')
        if 'lugar_slug' in c:
            n.lugar_slug = c['lugar_slug'] or None
        if 'direccion' in c:
            n.direccion = texto(c['direccion'], 160, 'Dirección')
            if len(n.direccion) < 8:
                raise ReglaPublicidad('Escribe la dirección completa de tu negocio (calle, número y distrito).')
        if 'lat' in c or 'lon' in c:
            n.lat, n.lon = ubicacion(c.get('lat', s.lat), c.get('lon', s.lon))
        if 'enlace' in c:
            n.enlace = texto(c['enlace'], 200, 'Enlace', False)
            if n.enlace and not re.match(r'^https://[^\s<>"]+$', n.enlace):
                raise ReglaPublicidad('El enlace debe empezar con https://')
            self._por_nivel(n.enlace, nivel.completo, 'Página o red social', 'Premium')
        if 'ofertas' in c:
            n.ofertas = ofertas_validas(c['ofertas'], nivel.ofertas)
        if 'fotos' in c:
            n.fotos = self._fotos(usuario_id, c['fotos'], nivel, plan)
        if 'videos' in c:
            videos = lista(c['videos'], 'Videos')
            if len(videos) > nivel.videos:
                raise ReglaPublicidad(f'El plan {plan.nombre} permite {nivel.videos} video(s).' if nivel.videos
                                      else 'Videos: disponible desde el plan Plus.')
            if not all(isinstance(v, str) and VIDEO.match(v.strip()) for v in videos):
                raise ReglaPublicidad('El video debe ser un enlace https de YouTube, Facebook, TikTok, Instagram o Vimeo.')
            n.videos = [v.strip() for v in videos]
        if 'whatsapp' in c:
            n.whatsapp = self._por_nivel(whatsapp_valido(c['whatsapp']), nivel.contacto, 'WhatsApp', 'Plus')
        if 'horario' in c:
            n.horario = self._por_nivel(texto(c['horario'], 120, 'Horario', False), nivel.completo, 'Horario', 'Premium')
        if 'carta' in c:
            carta = lista(c['carta'], 'Carta')
            self._por_nivel(carta, nivel.carta, 'Carta o tarifario', 'Premium')
            n.carta = ofertas_validas(carta, nivel.carta, 'ítems en la carta')
        if 'servicios' in c:
            servicios = lista(c['servicios'], 'Servicios')
            self._por_nivel(servicios, nivel.servicios, 'Servicios incluidos', 'Premium')
            if len(servicios) > nivel.servicios:
                raise ReglaPublicidad(f'Agrega hasta {nivel.servicios} servicios.')
            n.servicios = [texto(x, 40, 'Servicio') if isinstance(x, str) else texto(None, 40, 'Servicio') for x in servicios]
        if 'habitaciones' in c:
            n.habitaciones = self._por_nivel(entero(c['habitaciones'], 'Habitaciones'), nivel.capacidad, 'Habitaciones', 'Premium')
        if 'capacidad' in c:
            n.capacidad = self._por_nivel(entero(c['capacidad'], 'Aforo'), nivel.capacidad, 'Aforo', 'Premium')
        self.repo.guardar_solicitud(n)
        return n

    def baja_info(self, solicitud: Solicitud) -> dict:
        """Si el dueño puede dar de baja el negocio ahora. Se bloquea (motivo) con un pago en curso ('pago') o con un plan DE PAGO
        vigente ('plan', con la fecha en `desde`). El Básico, la Prueba Guía (gratis) y un plan ya vencido no bloquean."""
        v = self.vista(solicitud)
        if v.estado not in ('pendiente', 'aprobada'):
            return {'permitida': False, 'desde': None, 'motivo': None}
        s = solicitud
        ahora_utc = self.reloj().astimezone(timezone.utc)
        # Una orden «creada» abandonada no bloquea para siempre: solo cuenta las últimas 24 h (como MAX_ORDENES_ABIERTAS).
        orden_abierta = any(o.estado == 'en_proceso' or (o.estado == 'creada' and ahora_utc - o.creada_en < timedelta(hours=24))
                            for o in self.repo.ordenes_de(s.id))
        if (s.estado == 'pendiente' and s.pago == 'registrado') or s.pago_reportado or s.cambio_pago == 'registrado' \
                or orden_abierta:
            return {'permitida': False, 'desde': None, 'motivo': 'pago'}
        if v.estado == 'aprobada' and v.fin is not None and v.vigente(self.reloj()) and self._pl(v.plan_id).precio > 0:
            return {'permitida': False, 'desde': v.fin, 'motivo': 'plan'}
        return {'permitida': True, 'desde': None, 'motivo': None}

    def dar_de_baja(self, usuario_id, solicitud_id) -> Solicitud:
        """Baja LÓGICA (estado «retirada»; no se borra ninguna fila ni archivo). No se permite con un pago en curso ni mientras
        haya un plan de pago vigente; el Básico, la Prueba Guía o un plan ya vencido sí."""
        s = self.repo.solicitud(solicitud_id)
        if s is None or s.usuario_id != usuario_id or s.estado not in ('pendiente', 'aprobada'):
            raise NoEncontrada(solicitud_id)
        info = self.baja_info(s)
        if info['motivo'] == 'pago':
            raise PlanVigente('No puedes darlo de baja mientras tengas un pago en curso. Espera a que administración lo verifique.')
        if not info['permitida']:
            raise PlanVigente('Podrás darlo de baja cuando termine tu plan (' + info['desde'].astimezone(ZONA).strftime('%d/%m/%Y') + ').')
        s.estado = 'retirada'
        s.limpiar_cambio()
        self.repo.guardar_solicitud(s)
        return s

    # --- calificación con estrellas (Plus y Premium) ---------------------------------------------------
    def _con_estrellas(self, v: Solicitud, resumen, mias) -> Solicitud:
        """Copia de la solicitud (ya vista al día de hoy) con su calificación, solo si hoy es Plus o Premium aprobado.
        Un negocio que bajó a Básico conserva sus votos en la base pero ya no los muestra."""
        if v.estado != 'aprobada' or not NIVELES[self._pl(v.plan_id).nivel].calificable:
            return v
        suma, total = resumen.get(v.id, (0, 0))
        return replace(v, calificacion=(promedio_estrellas(suma, total), total), mi_calificacion=mias.get(v.id))

    def _calificable(self, negocio_id, usuario_id, para_votar=True) -> Solicitud:
        s = self.repo.solicitud(negocio_id) if isinstance(negocio_id, str) else None
        if s is None or s.estado != 'aprobada':
            raise NoEncontrada(negocio_id)
        if para_votar:
            if s.usuario_id == usuario_id:
                raise PermisoDenegado('No puedes calificar tu propio negocio.')
            if not NIVELES[self.nivel(s)].calificable:
                raise ReglaPublicidad('Este negocio todavía no recibe calificaciones.')
        return s

    def _resumen_estrellas(self, negocio_id, usuario_id) -> dict:
        suma, total, mia = self.repo.calificacion_negocio(negocio_id, usuario_id)
        return {'promedio': promedio_estrellas(suma, total), 'total': total, 'mi_calificacion': mia}

    def calificar(self, usuario_id, negocio_id, estrellas, comentario=None, autor_nombre=None) -> dict:
        """Una calificación de 1 a 5 por persona y negocio; votar otra vez cambia la anterior. No el dueño; solo Plus, Premium y Guía.
        Los guías además admiten un comentario corto (hasta 200 caracteres, sin enlaces)."""
        s = self._calificable(negocio_id, usuario_id)
        if isinstance(estrellas, bool) or not isinstance(estrellas, int) or not 1 <= estrellas <= 5:
            raise ReglaPublicidad('Elige de 1 a 5 estrellas.')
        guia = s.rubro == 'guia'
        # Solo las reseñas de guías guardan nombre (el público de Comunidad: seudónimo o el nombre que la persona eligió mostrar);
        # las estrellas de restaurantes y hoteles siguen siendo anónimas.
        nombre = ((self.nombre_publico(usuario_id) or autor_nombre or '')[:100] or None) if guia else None
        self.repo.calificar(s.id, usuario_id, estrellas, comentario_valido(comentario) if guia else None, self.reloj(), nombre)
        return self._resumen_estrellas(s.id, usuario_id)

    def resenas(self, negocio_id, limite=5) -> dict:
        """Promedio y las reseñas más recientes de un negocio, con el nombre público de quien reseñó en Comunidad (su seudónimo si lo tiene)."""
        s = self.repo.solicitud(negocio_id) if isinstance(negocio_id, str) else None
        if s is None or s.estado != 'aprobada' or s.rubro != 'guia' or not NIVELES[self.nivel(s)].calificable or faltantes_guia(s):
            raise NoEncontrada(negocio_id)          # las reseñas con nombre y comentario son solo de guías
        suma, total, _ = self.repo.calificacion_negocio(s.id)
        items = [{'usuario_id': u, 'estrellas': e, 'comentario': c or '', 'autor': a or self.nombre_publico(u) or 'Viajero', 'fecha': f}
                 for u, e, c, f, a in self.repo.resenas_recientes(s.id, limite)]
        return {'promedio': promedio_estrellas(suma, total), 'total': total, 'items': items}

    def renombrar_autor(self, usuario_id, nombre) -> None:
        """Un seudónimo nuevo (o quitado) se refleja en TODAS las reseñas de esa persona: el nombre guardado se actualiza.
        Si se queda sin nombre guardado, la reseña muestra el nombre público actual de Comunidad o, si no hay, «Viajero».
        Identidad ya cambia a «Viajero» el nombre que imita a la plataforma antes de llamar aquí."""
        self.repo.renombrar_autor(usuario_id, (nombre or '').strip()[:100] or None)

    def quitar_resena(self, negocio_id, usuario_id) -> dict:
        """Administración quita la reseña de una persona sobre un negocio."""
        s = self.repo.solicitud(negocio_id) if isinstance(negocio_id, str) else None
        if s is None:
            raise NoEncontrada(negocio_id)
        self.repo.quitar_calificacion(s.id, usuario_id)
        return self._resumen_estrellas(s.id, None)

    def quitar_calificacion(self, usuario_id, negocio_id) -> dict:
        s = self._calificable(negocio_id, usuario_id, para_votar=False)
        self.repo.quitar_calificacion(s.id, usuario_id)
        return self._resumen_estrellas(s.id, usuario_id)

    def solicitudes(self, estado=None) -> list:
        return sorted((self.vista(s) for s in self.repo.solicitudes() if estado is None or s.estado == estado),
                      key=lambda s: s.creada_en)

    # --- verificación administrativa ----------------------------------
    def marcar_requisito(self, solicitud_id, requisito, cumple: bool) -> Solicitud:
        s = self._pendiente(solicitud_id)
        if requisito not in s.requisitos:
            raise ReglaPublicidad('Ese requisito no corresponde a este rubro.')
        s.requisitos[requisito] = bool(cumple)
        self.repo.guardar_solicitud(s)
        return s

    def registrar_pago(self, solicitud_id, referencia) -> Solicitud:
        """Pago registrado a mano (voucher, Yape, depósito). La pasarela se integrará después."""
        s = self._pendiente(solicitud_id)
        if s.pago == 'no_requerido':
            raise ReglaPublicidad('Este plan no requiere pago.')
        ref = texto(referencia, 80, 'Referencia del pago')
        if self._referencia_repetida(s, ref, 'inicial'):
            return s                                                  # reintento del mismo pago
        s.referencia_pago, s.pago, s.pago_reportado = ref, 'registrado', None
        self.repo.guardar_pago(self._clave_ref(ref), s, 'inicial')
        return s

    @staticmethod
    def _clave_ref(ref):
        return ref.strip().upper()

    def _referencia_repetida(self, s, ref, cambio) -> bool:
        """True si esta referencia ya se aplicó a ESTE mismo pago (reintento: no hay nada que hacer). `cambio` es el pedido
        que se está pagando ('inicial' o su cambio_id), o None si no hay ninguno pendiente. Si la referencia se usó en otro
        negocio o para otro cambio, rechaza: un comprobante solo vale una vez."""
        previo = self.repo.referencia_pago(self._clave_ref(ref))
        if previo is None:
            return False
        if previo[0] == s.id and (cambio is None or previo[1] == cambio):
            return True
        raise ReglaPublicidad('Esa referencia de pago ya se usó en otro pago. Revisa el comprobante.')

    @staticmethod
    def _monto(plan, monto, moneda) -> Decimal:
        """Monto pagado (el del plan si no se informa); debe cubrir el precio y, si se informa la moneda, ser la del plan."""
        if moneda is not None and moneda.upper() != plan.moneda:
            raise ReglaPublicidad(f'La moneda del pago no coincide con la del plan ({plan.moneda}).')
        if monto is None:
            return plan.precio
        try:
            monto = Decimal(str(monto)).quantize(Decimal('0.01'))
        except (InvalidOperation, ValueError):
            raise ReglaPublicidad('El monto no es válido.')
        if monto < plan.precio:
            raise ReglaPublicidad('El monto no cubre el precio del plan.')
        return monto

    def decidir(self, solicitud_id, aprobar: bool, motivo='') -> Solicitud:
        s = self._pendiente(solicitud_id)
        if aprobar:
            if not ruc_valido(s.ruc):
                raise ReglaPublicidad('La solicitud no tiene un RUC válido.')
            if s.rubro == 'guia' and faltantes_guia(s):         # ni la prueba ni el plan se activan sin la identificación completa
                raise ReglaPublicidad('A esta solicitud de guía le falta: ' + ', '.join(faltantes_guia(s)) + '.')
            if s.lat is None or s.lon is None or not s.direccion:
                raise ReglaPublicidad('La solicitud no tiene dirección y ubicación en el mapa.')
            if not s.requisitos_completos:
                raise ReglaPublicidad('Faltan requisitos por verificar.')
            if s.pago == 'pendiente':
                raise ReglaPublicidad('Falta registrar el pago.')
            plan = self._pl(s.plan_id)
            s.estado, s.inicio = 'aprobada', self.reloj()
            if plan.nivel == 'guia_prueba':                   # la prueba empieza al aprobar la acreditación y no se repite
                s.ficha = {**(s.ficha or {}), 'prueba_en': s.inicio.isoformat()}
            s.fin = None if plan.sin_fecha_limite else s.inicio + timedelta(days=plan.duracion_dias)   # Básico nunca vence
        else:
            s.estado, s.motivo = 'rechazada', texto(motivo, 300, 'Motivo del rechazo')
        self.repo.guardar_solicitud(s)
        return s

    def anuncios(self, limite=6) -> list:
        """Negocios con plan de pago vigente (Patrocinado en Inicio); el Básico y los planes vencidos no; los destacados primero."""
        hoy = self.reloj()
        solicitudes, resumen, mias = self.repo.solicitudes_con_calificaciones()
        vigentes = [self._con_estrellas(v, resumen, mias) for v in (self.vista(s) for s in solicitudes)
                    if v.vigente(hoy) and self.patrocinado(v) and v.rubro != 'guia']
        vigentes.sort(key=lambda s: (-NIVELES[self.nivel(s)].prioridad, -s.monto, s.inicio))
        return vigentes[:limite]

    def nivel(self, solicitud) -> str:
        """Nivel vigente del negocio: básico (gratis), plus o premium. Si el plan pagado ya terminó, es básico aunque
        el proceso diario todavía no haya corrido (evaluación al leer)."""
        return self._pl(self.vista(solicitud).plan_id).nivel

    def patrocinado(self, solicitud) -> bool:
        """Con plan de pago vigente (el Básico no es patrocinio)."""
        v = self.vista(solicitud)
        return v.vigente(self.reloj()) and self._pl(v.plan_id).nivel != 'basico'

    def directorio(self, rubro=None, usuario_id=None) -> list:
        """Negocios verificados por LlegueYa (aprobados). Los patrocinados vigentes van primero.
        Cada negocio llega con su nivel vigente (un plan vencido ya cuenta como Básico)."""
        if rubro is not None and rubro not in RUBROS:
            raise ReglaPublicidad('Rubro no válido.')
        hoy = self.reloj()
        solicitudes, resumen, mias = self.repo.solicitudes_con_calificaciones(usuario_id)   # una sola lectura, no una por negocio
        lista = [self._con_estrellas(v, resumen, mias) for v in (self.vista(s) for s in solicitudes)
                 if v.estado == 'aprobada' and (rubro is None or v.rubro == rubro)
                 and (v.rubro != 'guia' or (self._pl(v.plan_id).nivel in NIVELES_GUIA and not faltantes_guia(v)))]   # guía con el plan vencido o la ficha incompleta: oculta
        return sorted(lista, key=lambda s: (not s.vigente(hoy), -NIVELES[self.nivel(s)].prioridad if s.vigente(hoy) else 0,
                                             s.negocio.lower()))

    def plan_de(self, solicitud) -> Plan:
        return self._pl(self.vista(solicitud).plan_id)

    # --- suscripción: cambio de plan, pago, vencimiento y avisos -----------------------------------------
    def vista(self, solicitud: Solicitud) -> Solicitud:
        """La solicitud tal como está HOY: si el periodo pagado ya terminó, una copia ya pasada a Básico (o al plan
        programado), sin escribir nada. Así nunca se muestra Premium vencido aunque el proceso diario no haya corrido."""
        if solicitud.estado != 'aprobada' or solicitud.fin is None or self.reloj() < solicitud.fin:
            return solicitud
        copia = replace(solicitud)
        aplicar_vencimiento(copia, self.reloj(), self._plan, self._plan_basico())
        return copia

    def suscripcion(self, solicitud: Solicitud) -> dict:
        """Estado de la suscripción para mostrar al dueño y a administración."""
        v, hoy = self.vista(solicitud), self.reloj()
        plan = self._pl(v.plan_id)
        siguiente = self._pl(v.plan_siguiente_id) if v.plan_siguiente_id else None
        dias = dias_restantes(v.fin, hoy)
        return {'plan': plan, 'nivel': plan.nivel, 'fin': v.fin, 'dias_restantes': dias,
                'sin_vencimiento': v.fin is None, 'por_vencer': dias is not None and dias <= 7,
                'cambio': {'tipo': v.cambio_tipo, 'plan': siguiente, 'pago': v.cambio_pago, 'aplica_desde': v.aplica_desde}
                if siguiente is not None else None,
                'vencio': {'plan': self._pl(v.plan_vencido_id), 'en': v.vencido_en} if v.plan_vencido_id else None}

    def solicitar_cambio_plan(self, usuario_id, solicitud_id, plan_id) -> Solicitud:
        """El dueño elige otro plan (o renueva el suyo). Subir y renovar esperan el pago; bajar se aplica al terminar
        el periodo ya pagado. Un plan sin costo se aplica de inmediato."""
        s = self.repo.solicitud(solicitud_id)
        if s is None or s.usuario_id != usuario_id:
            raise NoEncontrada(solicitud_id)
        if s.estado != 'aprobada':
            raise ReglaPublicidad('Podrás cambiar de plan cuando LlegueYa apruebe tu negocio.')
        plan = self._plan(plan_id)
        if not plan.activo:
            raise ReglaPublicidad('Ese plan ya no está disponible.')
        self._plan_del_rubro(s.rubro, plan)
        if plan.nivel == 'guia_prueba':
            raise ReglaPublicidad('La Prueba Guía empieza al aprobar tu acreditación y se usa una sola vez.')
        self._vencer(s)
        if s.cambio_tipo and s.cambio_pago == 'registrado':
            raise ReglaPublicidad('Ya tienes un cambio pagado pendiente de aplicarse; escribe a administración si necesitas modificarlo.')
        actual = self._pl(s.plan_id)
        rango = NIVELES[plan.nivel].prioridad - NIVELES[actual.nivel].prioridad
        if rango == 0 and plan.nivel == 'basico':
            raise ReglaPublicidad('Tu negocio ya está en el plan Básico.')
        s.limpiar_cambio()
        s.plan_siguiente_id, s.cambio_id = plan.id, self.nuevo_id()
        s.cambio_tipo = 'renovacion' if rango == 0 else 'subida' if rango > 0 else 'bajada'
        s.cambio_pago = 'no_requerido' if plan.precio == 0 else 'pendiente'
        if s.cambio_tipo == 'bajada':
            s.aplica_desde = s.fin
        elif plan.precio == 0:
            activar_periodo(s, plan, self.reloj(), Decimal('0'), '')
        self.repo.guardar_solicitud(s)
        return s

    def activar_pago(self, solicitud_id, referencia, monto=None, moneda=None) -> Solicitud:
        """Punto único para confirmar un pago: lo llama administración a mano y la notificación (IPN) de
        Izipay con la referencia del cobro y el monto. Es idempotente (la misma referencia no se aplica dos veces).
        Negocio por aprobar: registra su pago. Negocio aprobado: activa o extiende el plan solicitado."""
        s = self.repo.solicitud(solicitud_id)
        if s is None:
            raise NoEncontrada(solicitud_id)
        if s.estado == 'pendiente':
            if s.pago == 'pendiente':
                self._monto(self._pl(s.plan_id), monto, moneda)
            return self.registrar_pago(solicitud_id, referencia)
        if s.estado != 'aprobada':
            raise ReglaPublicidad('Esta solicitud fue rechazada.')
        ref = texto(referencia, 80, 'Referencia del pago')
        self._vencer(s)
        if self._referencia_repetida(s, ref, s.cambio_id if s.cambio_tipo else None):
            return s                                                  # reintento del mismo pago (IPN repetida)
        if s.cambio_pago != 'pendiente':
            raise ReglaPublicidad('Este negocio no tiene un pago pendiente.')
        plan = self._plan(s.plan_siguiente_id)
        monto = self._monto(plan, monto, moneda)
        cambio, activado = s.cambio_id, False
        s.pago_reportado = None                                     # el pago ya se verificó: no queda nada por revisar
        if s.cambio_tipo == 'bajada':
            s.cambio_pago, s.cambio_referencia = 'registrado', ref   # el plan menor empieza al terminar el periodo actual
        else:
            activar_periodo(s, plan, self.reloj(), monto, ref)
            activado = True
        self.repo.guardar_pago(self._clave_ref(ref), s, cambio)     # referencia y negocio, juntos: no queda un pago sin aplicar
        if activado:
            self._avisar(s, 'plan_activado', f'Tu plan {plan.nombre} está activo',
                         f'«{s.negocio}» tiene el plan {plan.nombre}' + (f' hasta el {fecha_es(s.fin)}.' if s.fin else ', sin vencimiento.'),
                         clave=f'plan:{s.id}:activo:{ref}')
        return s

    # --- cobro con el Link de Pago de Izipay (sin claves de API): el dueño avisa y administración verifica ---------------
    def reportar_pago(self, usuario_id, solicitud_id, operacion) -> Solicitud:
        """El dueño avisa que pagó con el link de Izipay y da su número de operación. Queda «por verificar»: nada se activa
        hasta que administración lo confirme. Un solo reporte pendiente por negocio: reportar de nuevo reemplaza el número (y avisa de nuevo)."""
        s = self.repo.solicitud(solicitud_id)
        if s is None:
            raise NoEncontrada(solicitud_id)
        if s.usuario_id != usuario_id:
            raise PermisoDenegado('Este negocio no es tuyo.')
        if not isinstance(operacion, str) or not OPERACION.match(operacion.strip()):
            raise ReglaPublicidad('El número de operación son de 4 a 30 letras o números, sin espacios.')
        operacion = operacion.strip().upper()
        if s.estado == 'aprobada':
            self._vencer(s)
        if s.estado == 'pendiente' and s.pago == 'pendiente':
            plan, cambio = self._plan(s.plan_id), 'inicial'
        elif s.estado == 'aprobada' and s.cambio_pago == 'pendiente':
            plan, cambio = self._plan(s.plan_siguiente_id), s.cambio_id
        else:
            raise ReglaPublicidad('Este negocio no tiene un pago pendiente.')
        if not plan.link_pago:
            raise ReglaPublicidad('Este plan no tiene pago con link. Usa otra forma de pago o escribe a administración.')
        previo = s.pago_reportado if s.pago_reportado and s.pago_reportado.get('cambio') == cambio else None
        nuevo = previo is None or previo.get('operacion') != operacion
        s.pago_reportado = {'operacion': operacion, 'monto': str(plan.precio), 'moneda': plan.moneda, 'plan_id': plan.id,
                            'cambio': cambio, 'fecha': self.reloj().isoformat()}
        self.repo.guardar_solicitud(s)
        if nuevo and self.avisar_admins is not None:       # un aviso por cada número de operación distinto (repetir el mismo no avisa)
            try:
                self.avisar_admins('pago_reportado', f'Pago por verificar: {s.negocio}'[:120],
                                   f'Plan {plan.nombre}, código {codigo_solicitud(s.id)}. Revisa la operación en Administración.',
                                   '#/admin', f'pago:{s.id}:{cambio}:{operacion}')
            except Exception:                              # noqa: BLE001 — el aviso no debe romper el reporte
                registro.warning('No se pudo avisar a administración del pago reportado.', exc_info=True)
        return s

    def rechazar_reporte(self, solicitud_id, motivo='') -> Solicitud:
        """Administración no encontró el pago: el reporte se descarta y el dueño recibe un aviso para volver a intentarlo."""
        s = self.repo.solicitud(solicitud_id)
        if s is None:
            raise NoEncontrada(solicitud_id)
        if not s.pago_reportado:
            raise ReglaPublicidad('Esta solicitud no tiene un pago reportado.')
        operacion, cambio = s.pago_reportado['operacion'], s.pago_reportado.get('cambio', 'inicial')
        motivo = texto(motivo, 200, 'Motivo', False)
        s.pago_reportado = None
        self.repo.guardar_solicitud(s)
        self._avisar(s, 'pago_rechazado', 'No encontramos tu pago',
                     f'No pudimos verificar la operación {operacion} de «{s.negocio}».' + (f' {motivo}' if motivo else '')
                     + ' Revisa el número y vuelve a reportarlo.', clave=f'pago:{s.id}:{cambio}:{operacion}:rechazado')
        return s

    # --- cobro en línea (Izipay o simulador) ---------------------------------------------------------------
    def _url(self, ruta):
        return self.origen + ruta

    def iniciar_pago(self, usuario_id, solicitud_id) -> dict:
        """Orden de cobro del pago pendiente del negocio (el inicial o el de un cambio de plan) y los campos firmados
        que el navegador envía a la pasarela. Monto y moneda salen SIEMPRE del plan guardado, nunca de la petición."""
        if self.pasarela is None:
            raise ReglaPublicidad('Pagos no disponibles por ahora.')
        s = self.repo.solicitud(solicitud_id)
        if s is None or s.usuario_id != usuario_id:
            raise NoEncontrada(solicitud_id)
        if s.estado == 'aprobada':
            self._vencer(s)
        if s.estado == 'pendiente' and s.pago == 'pendiente':
            tipo, cambio, plan = 'inicial', None, self._plan(s.plan_id)
        elif s.estado == 'aprobada' and s.cambio_pago == 'pendiente':
            tipo, cambio, plan = 'cambio', s.cambio_id, self._plan(s.plan_siguiente_id)
        else:
            raise ReglaPublicidad('Este negocio no tiene un pago pendiente.')
        ahora_utc = self.reloj().astimezone(timezone.utc).replace(microsecond=0)
        previas = self.repo.ordenes_de(s.id)
        orden = next((o for o in previas if o.estado == 'creada' and (o.tipo, o.cambio_id, o.plan_id, o.proveedor) == (tipo, cambio, plan.id, self.pasarela.proveedor)
                      and (o.monto, o.moneda) == (plan.precio, plan.moneda) and 0 <= (ahora_utc - o.trans_fecha).total_seconds() < REUTILIZAR_ORDEN_S), None)
        if orden is None:
            if sum(1 for o in previas if o.estado == 'creada' and ahora_utc - o.creada_en < timedelta(hours=24)) >= MAX_ORDENES_ABIERTAS:
                raise ReglaPublicidad('Hay demasiados intentos de pago sin terminar. Espera un rato y vuelve a intentarlo.')
            for _ in range(8):                  # trans_id de 6 dígitos (000000-899999) único por día: si choca, se sortea otro
                orden = OrdenPago(str(uuid.uuid4()), s.id, usuario_id, tipo, cambio, plan.id, plan.precio, plan.moneda,
                                  self.pasarela.proveedor, f'{secrets.randbelow(900000):06d}', ahora_utc, ahora_utc, ahora_utc)
                if self.repo.crear_orden(orden):
                    break
                orden = None
            if orden is None:
                raise ReglaPublicidad('No pudimos preparar el pago. Intenta de nuevo en un momento.')
        campos = self.pasarela.campos_pago(orden, self._url('/api/v1/pagos/retorno'), self._url('/api/v1/pagos/izipay/ipn'))
        return {'orden_id': orden.id, 'accion': self.pasarela.url_pago, 'campos': campos, 'simulado': self.pasarela.simulada,
                'monto': str(orden.monto), 'moneda': orden.moneda}

    def estado_orden(self, usuario_id, orden_id) -> OrdenPago:
        orden = self.repo.orden(orden_id) if UUID_ORDEN.match(orden_id or '') else None
        if orden is None or orden.usuario_id != usuario_id:
            raise NoEncontrada(orden_id)
        return orden

    def confirmar_notificacion(self, campos: dict) -> OrdenPago:
        """IPN de la pasarela (servidor a servidor). Solo la FIRMA prueba que viene de Izipay: sin ella no se toca nada.
        Idempotente: una IPN repetida no cobra ni activa dos veces; una orden pagada no vuelve atrás."""
        if self.pasarela is None or not self.pasarela.firma_valida(campos):
            raise NotificacionInvalida('firma no válida')
        oid = campos.get('vads_order_id', '')
        orden = self.repo.orden(oid) if UUID_ORDEN.match(oid) else None
        if orden is None:
            raise NotificacionInvalida('orden desconocida')
        if orden.proveedor != self.pasarela.proveedor or not self.pasarela.coincide(orden, campos):
            registro.warning('Notificación de pago que no coincide con la orden %s (tienda, modo, monto o moneda).', orden.id)
            raise NotificacionInvalida('no coincide con la orden')
        resultado = self.pasarela.resultado(campos)
        trans_uuid = (campos.get('vads_trans_uuid') or '').strip()[:64]
        if resultado is None or orden.estado == 'pagada':
            return orden                                   # estado desconocido, o ya pagada: no hay nada que cambiar
        if resultado == 'pagada':
            if not re.fullmatch(r'[0-9A-Za-z_-]{1,64}', trans_uuid):
                raise NotificacionInvalida('falta vads_trans_uuid')
            return self._aplicar_orden(orden, trans_uuid)
        previo = orden.estado
        if resultado == 'rechazada' and previo in ('creada', 'en_proceso'):
            orden.estado = 'rechazada'
        elif resultado == 'en_proceso' and previo in ('creada', 'rechazada'):
            orden.estado = 'en_proceso'
        else:
            return orden
        orden.actualizada_en = self.reloj()
        if not self.repo.guardar_orden(orden, previo):      # otra IPN cambió la orden a la vez (p. ej. ya quedó pagada): gana lo guardado
            return self.repo.orden(orden.id) or orden
        return orden

    def _aplicar_orden(self, orden: OrdenPago, trans_uuid: str) -> OrdenPago:
        """Cobro confirmado: activa el plan por el mismo camino del pago manual (`activar_pago`). Si el negocio ya no
        espera ESE pago (cambió de plan, ya está pagado por otra vía...) la orden queda en «revisar» y se avisa en el log:
        el dinero ya se cobró y administración debe resolverlo (o reembolsar); nunca se activa un plan equivocado."""
        ref = ('SIM-' if orden.proveedor == 'simulador' else 'IZP-') + trans_uuid
        previo = self.repo.referencia_pago(self._clave_ref(ref))
        if previo is not None and previo[0] == orden.solicitud_id:
            nuevo = 'pagada'                               # ya se aplicó (IPN repetida o caída entre el plan y la orden)
        else:
            nuevo = 'revisar'
            for _ in range(3):
                s = self.repo.solicitud(orden.solicitud_id)
                if s is not None and s.estado == 'aprobada':
                    self._vencer(s)
                esperado = s is not None and ((orden.tipo == 'inicial' and s.estado == 'pendiente' and s.pago == 'pendiente' and s.plan_id == orden.plan_id)
                                              or (orden.tipo == 'cambio' and s.estado == 'aprobada' and s.cambio_pago == 'pendiente'
                                                  and s.cambio_id == orden.cambio_id and s.plan_siguiente_id == orden.plan_id))
                if not esperado:
                    previo2 = self.repo.referencia_pago(self._clave_ref(ref))
                    if previo2 is not None and previo2[0] == orden.solicitud_id:
                        nuevo = 'pagada'                   # otra IPN del mismo cobro lo aplicó mientras tanto
                    break
                try:
                    self.activar_pago(orden.solicitud_id, ref, orden.monto, orden.moneda)
                    nuevo = 'pagada'
                    break
                except ConflictoVersion:
                    continue                               # otro proceso cambió el negocio a la vez: se relee y se reintenta
                except ReglaPublicidad as ex:
                    registro.error('Pago cobrado y NO aplicado (orden %s): %s', orden.id, ex)
                    break
            else:
                raise ConflictoVersion()                   # la IPN responde con error y la pasarela reintenta
            if nuevo == 'revisar':
                registro.error('Pago cobrado que no corresponde al estado del negocio (orden %s, negocio %s): revisar a mano.', orden.id, orden.solicitud_id)
        previo = orden.estado
        orden.estado, orden.trans_uuid, orden.actualizada_en = nuevo, trans_uuid, self.reloj()
        if not self.repo.guardar_orden(orden, previo):
            return self.repo.orden(orden.id) or orden
        return orden

    # Simulador (solo con PAGOS_PROVEEDOR=simulador): mismo protocolo que Izipay, sin cobrar dinero.
    def datos_simulador(self, usuario_id, campos: dict):
        """Orden y plan de un formulario firmado enviado a la página del simulador (solo el dueño de la orden)."""
        if self.pasarela is None or not self.pasarela.simulada or not self.pasarela.firma_valida(campos):
            raise NotificacionInvalida('formulario no válido')
        oid = campos.get('vads_order_id', '')
        orden = self.repo.orden(oid) if UUID_ORDEN.match(oid) else None
        if orden is None or orden.proveedor != 'simulador' or orden.usuario_id != usuario_id or not self.pasarela.coincide(orden, campos):
            raise NotificacionInvalida('orden no válida')
        return orden, self._pl(orden.plan_id)

    def decidir_simulador(self, usuario_id, orden_id: str, aprobar: bool) -> OrdenPago:
        """La persona «aprobó» o «rechazó» en el simulador: se arma la IPN firmada y se procesa como si llegara de Izipay.
        Solo el dueño de la orden (con sesión) puede decidir; el plan se activa por `activar_pago`, como cualquier cobro."""
        orden = self.repo.orden(orden_id) if UUID_ORDEN.match(orden_id or '') else None
        if self.pasarela is None or not self.pasarela.simulada or orden is None or orden.proveedor != 'simulador' or orden.usuario_id != usuario_id:
            raise NotificacionInvalida('orden no válida')
        campos = self.pasarela.campos_pago(orden, '', '')
        ipn = {k: campos[k] for k in ('vads_order_id', 'vads_amount', 'vads_currency', 'vads_ctx_mode', 'vads_site_id', 'vads_trans_id')}
        ipn.update({'vads_trans_status': 'AUTHORISED' if aprobar else 'REFUSED', 'vads_trans_uuid': uuid.UUID(orden.id).hex})
        # trans_uuid fijo por orden: un doble clic cae en el atajo idempotente de la misma referencia.
        ipn['signature'] = self.pasarela.firmar(ipn)
        return self.confirmar_notificacion(ipn)

    def procesar_vencimientos(self, ahora=None) -> dict:
        """Tarea diaria (idempotente): pasa a Básico (o al plan programado) los negocios cuyo periodo terminó y avisa
        a sus dueños 7 y 3 días antes y el día que vence, una sola vez cada aviso."""
        ahora = ahora or self.reloj()
        cuenta = {'revisados': 0, 'vencidos': 0, 'cambiados': 0, 'avisos': 0}
        for s in self.repo.solicitudes():
            if s.estado != 'aprobada' or s.fin is None:
                continue                                          # Básico no vence
            cuenta['revisados'] += 1
            if ahora >= s.fin:
                eventos, avisos = self._vencer(s, ahora)
                cuenta['vencidos'] += sum(e[0] == 'vencido' for e in eventos)
                cuenta['cambiados'] += sum(e[0] == 'cambiado' for e in eventos)
                cuenta['avisos'] += avisos
            else:
                prueba = self._pl(s.plan_id).nivel == 'guia_prueba'
                hito = hito_aviso(s.fin, ahora, HITOS_PRUEBA_GUIA if prueba else (7, 3), con_hoy=not prueba)
                if hito is not None and self._aviso_por_vencer(s, hito, ahora):
                    cuenta['avisos'] += 1
        for s in self.repo.solicitudes():                        # ficha de guía incompleta: queda oculta (sin borrar nada) y se le avisa qué falta
            if s.rubro == 'guia' and s.estado == 'aprobada':
                falta = faltantes_guia(s)
                if falta:
                    ayuda = ' Si ya enviaste tu carné, nombre completo, RUC o certificado, escribe a administración (contacto@llegueya.lat).' \
                        if any(x in ' '.join(falta) for x in ('carné', 'nombre completo', 'RUC', 'certificado')) else ''
                    cuenta['avisos'] += self._avisar(s, 'ficha_incompleta', 'Tu ficha de guía está oculta',
                                                    'No se muestra en LlegueYa hasta que completes lo obligatorio. Te falta: ' + ', '.join(falta) + '.' + ayuda,
                                                    clave=f'ficha:{s.id}:' + '|'.join(falta)[:120])
        return cuenta

    def _vencer(self, s: Solicitud, ahora=None):
        """Aplica y guarda el vencimiento de una solicitud (si corresponde) y avisa al dueño. -> (eventos, avisos nuevos).
        Si otro proceso cambió el negocio mientras tanto (p. ej. una renovación pagada), se relee `s` y se vuelve a evaluar:
        el vencimiento nunca pisa un cambio más reciente."""
        ahora = ahora or self.reloj()
        for _ in range(3):
            eventos = aplicar_vencimiento(s, ahora, self._plan, self._plan_basico())
            if not eventos:
                return eventos, 0
            try:
                self.repo.guardar_solicitud(s)
                break
            except ConflictoVersion:
                actual = self.repo.solicitud(s.id)
                if actual is None:
                    raise
                vars(s).update(vars(actual))       # quien llamó sigue usando el mismo objeto, ahora al día
        else:
            raise ConflictoVersion()
        avisos = 0
        for tipo, anterior, nuevo, fin_ant in eventos:
            if tipo == 'vencido':
                titulo = f'Tu plan {anterior.nombre} venció'
                cuerpo = (f'«{s.negocio}» pasó al plan Básico. Tus fotos extra, horario, carta y WhatsApp siguen guardados: '
                          f'renueva para recuperar lo que se ocultó.') if s.rubro != 'guia' else (
                    f'Tu ficha de guía «{s.negocio}» ya no es visible y no puedes proponer lugares. Tus datos siguen guardados: '
                    f'{self._invitar_a_pagar(s)}')
            else:
                titulo = f'Tu plan {anterior.nombre} terminó'
                cuerpo = f'«{s.negocio}» ahora tiene el plan {nuevo.nombre}, como pediste.'
            avisos += self._avisar(s, 'plan_vencido', titulo, cuerpo, clave=f'plan:{s.id}:{fin_ant.isoformat()}:0')
        return eventos, avisos

    def _aviso_por_vencer(self, s: Solicitud, hito, ahora) -> bool:
        plan, dias = self._pl(s.plan_id), dias_restantes(s.fin, ahora)
        if plan.nivel == 'guia_prueba':
            cuando = 'termina hoy' if dias == 0 else 'termina mañana' if dias == 1 else f'termina en {dias} días'
            return self._avisar(s, 'plan_por_vencer', f'Tu Prueba Guía {cuando}',
                                f'Tu ficha «{s.negocio}» se podrá ver hasta el {fecha_es(s.fin)}. {self._invitar_a_pagar(s)}',
                                clave=f'plan:{s.id}:{s.fin.isoformat()}:{hito}')
        cuando = 'vence hoy' if dias == 0 else 'vence mañana' if dias == 1 else f'vence en {dias} días'
        base = f'«{s.negocio}» tiene el plan {plan.nombre} hasta el {fecha_es(s.fin)}. '
        siguiente = self._pl(s.plan_siguiente_id) if s.cambio_tipo == 'bajada' else None
        if siguiente is not None and s.cambio_pago == 'pendiente':
            cola = f'Paga el plan {siguiente.nombre} antes del {fecha_es(s.fin)} o pasarás a Básico.'
        elif siguiente is not None:
            cola = f'Después pasará al plan {siguiente.nombre}, como pediste.'
        else:
            cola = 'Renuévalo para no perder tus beneficios; si vence, tu negocio pasará al plan Básico.'
        return self._avisar(s, 'plan_por_vencer', f'Tu plan {plan.nombre} {cuando}', base + cola,
                            clave=f'plan:{s.id}:{s.fin.isoformat()}:{hito}')

    def _invitar_a_pagar(self, s: Solicitud) -> str:
        """Invitación a pagar el Plan Guía con el link de Izipay y el código LY de la solicitud."""
        plan = next((p for p in self._pls() if p.nivel == 'guia'), None)
        link = f' en {plan.link_pago}' if plan is not None and plan.link_pago else ''
        return f'Paga el {etiqueta_plan(plan)}{link} y escribe tu código {_codigo(s.id)} en «Codigo de solicitud LlegueYa» para seguir visible.'

    def _avisar(self, s: Solicitud, tipo, titulo, texto_, clave) -> int:
        if self.notificador is None:
            return 0
        return int(bool(self.notificador.avisar(s.usuario_id, tipo, titulo, texto_, ENLACE_NEGOCIO, clave)))

    def _plan_basico(self) -> Plan:
        """El plan gratuito al que vuelve un negocio cuyo plan de pago terminó (se crea si alguien lo quitó)."""
        planes = self._pls()
        basicos = [p for p in planes if p.nivel == 'basico']
        if basicos:
            return next((p for p in basicos if p.gratuidad_inicial), basicos[0])
        nombre, descripcion, precio, moneda, dias, nivel, gratis = PLANES_INICIALES[0]
        return self.crear_plan(nombre, descripcion, precio, dias, gratuidad_inicial=gratis, nivel=nivel, moneda=moneda)

    # --- apoyo ---------------------------------------------------------
    def _plan(self, plan_id) -> Plan:
        plan = self._pl(plan_id)
        if plan is None:
            raise NoEncontrada(plan_id)
        return plan

    def _pendiente(self, solicitud_id) -> Solicitud:
        s = self.repo.solicitud(solicitud_id)
        if s is None:
            raise NoEncontrada(solicitud_id)
        if s.estado != 'pendiente':
            raise ReglaPublicidad('Esta solicitud ya fue resuelta.')
        return s
