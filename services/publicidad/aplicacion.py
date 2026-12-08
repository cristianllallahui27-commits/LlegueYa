"""Casos de uso de Publicidad: planes, solicitudes, verificación, pago (en línea con Izipay o manual) y anuncios."""
import logging
import re
import secrets
import uuid
from dataclasses import replace
from typing import Protocol
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import time
from .dominio import (LIMITES_AYACUCHO, MAX_OFERTAS, NIVELES, PLANES_INICIALES, REQUISITOS, RUBROS, ConflictoVersion,
                      NoEncontrada, NotificacionInvalida, OrdenPago, Plan, ReglaPublicidad, Solicitud, activar_periodo, aplicar_vencimiento, dias_restantes, fecha_es, hito_aviso,
                      ruc_valido)

PRECIO_PREMIUM = Decimal('100')   # planes creados sin nivel: desde este monto (S/) cuentan como premium
RUTA_FOTOS = '/api/v1/publicidad/fotos/'
registro = logging.getLogger('llegueya.pagos')
REUTILIZAR_ORDEN_S = 120           # un segundo clic reutiliza la orden recién creada en vez de abrir otra
MAX_ORDENES_ABIERTAS = 20          # órdenes «creada» (sin resultado) por negocio en 24 h
UUID_ORDEN = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')
FOTO_MAX_BYTES = 5 * 1024 * 1024
FOTOS_POR_USUARIO = 40             # evita que una cuenta llene el disco
NOMBRE_FOTO = re.compile(r'^[0-9a-f]{32}\.(jpg|png|webp)$')
MIME = {'jpg': 'image/jpeg', 'png': 'image/png', 'webp': 'image/webp'}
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
    def guardar_foto(self, nombre, usuario_id) -> None: ...
    def dueno_foto(self, nombre): ...
    def fotos_de(self, usuario_id) -> int: ...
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


class Notificador(Protocol):
    """Puerto de avisos al dueño (lo implementa el servicio de Notificaciones, cableado en la composición).
    `clave` evita duplicados: con la misma clave el aviso se crea una sola vez. Devuelve True si se creó."""
    def avisar(self, usuario_id: str, tipo: str, titulo: str, texto: str, enlace: str = '', clave: str = '') -> bool: ...


ENLACE_NEGOCIO = '#/mi-espacio?pestana=negocio'


class Publicidad:
    def __init__(self, repo: RepositorioPublicidad, reloj=ahora, nuevo_id=lambda: str(uuid.uuid4()), almacen: AlmacenFotos = None,
                 notificador: Notificador = None, ttl_planes: float = 0, pasarela: Pasarela = None, origen: str = ''):
        """`ttl_planes`: segundos que se recuerdan los planes (0 = siempre leerlos del repositorio). Evita abrir una conexión
        por cada plan al armar el directorio; se descarta al crear o editar un plan desde esta misma aplicación."""
        self.repo, self.reloj, self.nuevo_id, self.almacen, self.notificador = repo, reloj, nuevo_id, almacen, notificador
        self.ttl_planes, self._planes_cache, self._sembrado = ttl_planes, None, False
        self.pasarela, self.origen = pasarela, origen.rstrip('/')

    def _sembrar(self):
        """Planes iniciales con los que arranca LlegueYa (ids fijos: dos procesos a la vez no los duplican). Es perezoso:
        si la base no responde al arrancar la aplicación no se cae; se reintenta en el primer uso."""
        if self._sembrado:
            return
        self.repo.sembrar_planes([Plan(nivel, nombre, descripcion, Decimal(precio).quantize(Decimal('0.01')), dias,
                                       nivel == 'premium', True, gratis, nivel, moneda)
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
                   moneda='PEN') -> Plan:
        try:
            monto = Decimal(str(precio)).quantize(Decimal('0.01'))
        except (InvalidOperation, ValueError):
            raise ReglaPublicidad('El precio no es válido.')
        self._sembrar()
        if nivel in (None, ''):
            nivel = 'premium' if destacado or monto >= PRECIO_PREMIUM else 'plus' if monto > 0 else 'basico'
        plan = Plan(self.nuevo_id(), texto(nombre, 60, 'Nombre del plan'), texto(descripcion, 300, 'Descripción', False),
                    monto, int(duracion_dias), bool(destacado), True, bool(gratuidad_inicial), nivel, (moneda or 'PEN').upper())
        self.repo.guardar_plan(plan)
        self._planes_cache = None
        return plan

    def activar_plan(self, plan_id, activo: bool) -> Plan:
        return self.editar_plan(plan_id, activo=activo)

    def editar_plan(self, plan_id, activo=None, precio=None, moneda=None, duracion_dias=None, nombre=None, descripcion=None) -> Plan:
        """Administración cambia precio, moneda, duración o textos, o activa/desactiva el plan.
        Los negocios ya aprobados conservan lo que pagaron (monto y fechas quedan en su solicitud)."""
        plan = self._plan(plan_id)
        cambios = {}
        if precio is not None:
            try:
                cambios['precio'] = Decimal(str(precio)).quantize(Decimal('0.01'))
            except (InvalidOperation, ValueError):
                raise ReglaPublicidad('El precio no es válido.')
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

    def _fotos(self, usuario_id, fotos, nivel, plan):
        fotos = lista(fotos, 'Fotos')
        if len(fotos) > nivel.fotos:
            raise ReglaPublicidad(f'El plan {plan.nombre} permite hasta {nivel.fotos} fotos.')
        for f in fotos:
            nombre = f[len(RUTA_FOTOS):] if isinstance(f, str) and f.startswith(RUTA_FOTOS) else ''
            if not NOMBRE_FOTO.match(nombre) or self.repo.dueno_foto(nombre) != usuario_id:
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
                  testimonios=None, ruc='') -> Solicitud:
        if rubro not in RUBROS:
            raise ReglaPublicidad('Elige un rubro de la lista.')
        plan = self._plan(plan_id)
        if not plan.activo:
            raise ReglaPublicidad('Ese plan ya no está disponible.')
        nivel = NIVELES[plan.nivel]
        ruc = self._ruc(usuario_id, ruc)
        direccion = texto(direccion, 160, 'Dirección')
        if len(direccion) < 8:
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
                     capacidad, testimonios)
        self.repo.guardar_solicitud(s)
        return s

    def _ruc(self, usuario_id, ruc):
        """RUC con formato y dígito verificador válidos; un mismo RUC no puede estar a nombre de dos cuentas (suplantación)."""
        ruc = re.sub(r'[\s-]', '', texto(ruc, 24, 'RUC'))
        if not ruc_valido(ruc):
            raise ReglaPublicidad('El RUC no es válido: son 11 dígitos y empieza con 10, 15, 17 o 20. Revísalo.')
        if any(s.ruc == ruc and s.usuario_id != usuario_id and s.estado != 'rechazada' for s in self.repo.solicitudes()):
            raise ReglaPublicidad('Ese RUC ya está registrado por otra cuenta. Si es tu negocio, escríbenos para verificarlo.')
        return ruc

    def _extras(self, s, nivel, plan, enlace, fotos, videos, whatsapp, horario, carta, servicios, habitaciones,
                capacidad, testimonios):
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
        testimonios = lista(testimonios, 'Experiencias de clientes')
        self._por_nivel(testimonios, nivel.testimonios, 'Experiencias de clientes', 'Premium')
        if len(testimonios) > nivel.testimonios:
            raise ReglaPublicidad(f'Agrega hasta {nivel.testimonios} experiencias de clientes.')
        s.testimonios = [self._testimonio(t) for t in testimonios]

    @staticmethod
    def _testimonio(t):
        if not isinstance(t, dict):
            raise ReglaPublicidad('Experiencia de cliente no válida.')
        return {'autor': texto(t.get('autor'), 60, 'Nombre del cliente'), 'texto': texto(t.get('texto'), 300, 'Experiencia del cliente')}

    def mis_solicitudes(self, usuario_id) -> list:
        return sorted((self.vista(s) for s in self.repo.solicitudes() if s.usuario_id == usuario_id),
                      key=lambda s: s.creada_en, reverse=True)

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
        s.referencia_pago, s.pago = ref, 'registrado'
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
            if s.lat is None or s.lon is None or not s.direccion:
                raise ReglaPublicidad('La solicitud no tiene dirección y ubicación en el mapa.')
            if not s.requisitos_completos:
                raise ReglaPublicidad('Faltan requisitos por verificar.')
            if s.pago == 'pendiente':
                raise ReglaPublicidad('Falta registrar el pago.')
            plan = self._pl(s.plan_id)
            s.estado, s.inicio = 'aprobada', self.reloj()
            s.fin = None if plan.nivel == 'basico' else s.inicio + timedelta(days=plan.duracion_dias)   # Básico nunca vence
        else:
            s.estado, s.motivo = 'rechazada', texto(motivo, 300, 'Motivo del rechazo')
        self.repo.guardar_solicitud(s)
        return s

    def anuncios(self, limite=6) -> list:
        """Negocios con plan de pago vigente (Patrocinado en Inicio); el Básico y los planes vencidos no; los destacados primero."""
        hoy = self.reloj()
        vigentes = [v for v in (self.vista(s) for s in self.repo.solicitudes()) if v.vigente(hoy) and self.patrocinado(v)]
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

    def directorio(self, rubro=None) -> list:
        """Negocios verificados por LlegueYa (aprobados). Los patrocinados vigentes van primero.
        Cada negocio llega con su nivel vigente (un plan vencido ya cuenta como Básico)."""
        if rubro is not None and rubro not in RUBROS:
            raise ReglaPublicidad('Rubro no válido.')
        hoy = self.reloj()
        lista = [v for v in (self.vista(s) for s in self.repo.solicitudes()) if v.estado == 'aprobada' and (rubro is None or v.rubro == rubro)]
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
                hito = hito_aviso(s.fin, ahora)
                if hito is not None and self._aviso_por_vencer(s, hito, ahora):
                    cuenta['avisos'] += 1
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
                          f'renueva para recuperar lo que se ocultó.')
            else:
                titulo = f'Tu plan {anterior.nombre} terminó'
                cuerpo = f'«{s.negocio}» ahora tiene el plan {nuevo.nombre}, como pediste.'
            avisos += self._avisar(s, 'plan_vencido', titulo, cuerpo, clave=f'plan:{s.id}:{fin_ant.isoformat()}:0')
        return eventos, avisos

    def _aviso_por_vencer(self, s: Solicitud, hito, ahora) -> bool:
        plan, dias = self._pl(s.plan_id), dias_restantes(s.fin, ahora)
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
