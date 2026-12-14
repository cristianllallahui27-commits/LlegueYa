"""Publicidad y verificación de negocios turísticos.

Un negocio pide promocionarse; LlegueYa verifica sus requisitos, registra el
pago (en línea con Izipay o manual) y recién entonces se publica como
«Patrocinado». Pagar no garantiza aprobación (SDD).
"""
import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional
from zoneinfo import ZoneInfo

RUBROS = {
    'hospedaje': 'Hospedaje',
    'restaurante': 'Restaurante',
    'transporte': 'Movilidad y transporte turístico',
    'operador': 'Agencia y paquetes turísticos',
    'artesania': 'Artesanía',
    'guia': 'Guía de turismo',
    'otro': 'Otro servicio turístico',
}

# Rótulo de la carta en archivo según el rubro (es, en, pt, qu, zh). El quechua es el chanka, sin apóstrofos.
ROTULO_CARTA = {
    'restaurante': {'es': 'Carta', 'en': 'Menu', 'pt': 'Cardápio', 'qu': 'Carta', 'zh': '菜单'},
    'hospedaje': {'es': 'Tarifas y habitaciones', 'en': 'Rates and rooms', 'pt': 'Tarifas e quartos',
                  'qu': 'Chaninkuna hinallataq puñunakuna', 'zh': '房价与客房'},
    'operador': {'es': 'Itinerarios y paquetes', 'en': 'Itineraries and packages', 'pt': 'Roteiros e pacotes',
                 'qu': 'Purinakuna hinallataq paquetekuna', 'zh': '行程与套餐'},
    'transporte': {'es': 'Rutas y tarifas', 'en': 'Routes and fares', 'pt': 'Rotas e tarifas',
                   'qu': 'Ñankuna hinallataq chaninkuna', 'zh': '路线与票价'},
    'artesania': {'es': 'Catálogo de productos', 'en': 'Product catalog', 'pt': 'Catálogo de produtos',
                  'qu': 'Rurunakuna catalogo', 'zh': '产品目录'},
    'guia': {'es': 'Recorridos y tarifas', 'en': 'Tours and rates', 'pt': 'Passeios e tarifas',
             'qu': 'Purinakuna hinallataq chaninkuna', 'zh': '行程与费用'},
    'otro': {'es': 'Lista de precios', 'en': 'Price list', 'pt': 'Lista de preços',
             'qu': 'Chaninkuna qillqa', 'zh': '价目表'},
}

# Lista de verificación por rubro. Es configurable y debe revisarse con la
# normativa vigente (DIRCETUR Ayacucho, MTC, municipalidad); no reemplaza la norma.
REQUISITOS = {
    'hospedaje': ('RUC activo', 'Licencia municipal de funcionamiento',
                  'Registro o clasificación ante DIRCETUR', 'Fotos reales del establecimiento'),
    'restaurante': ('RUC activo', 'Licencia municipal de funcionamiento',
                    'Condiciones sanitarias vigentes', 'Fotos reales del local'),
    'transporte': ('RUC activo', 'Autorización de transporte turístico', 'SOAT vigente',
                   'Revisión técnica vigente'),
    'operador': ('RUC activo', 'Registro de agencia de viajes ante DIRCETUR',
                 'Guías de turismo identificados', 'Paquetes descritos con precio y qué incluyen'),
    'artesania': ('RUC o RUS', 'Fotos de productos propios', 'Dirección del taller o punto de venta'),
    'guia': ('Carné o credencial de guía oficial vigente (MINCETUR / DIRCETUR)', 'DNI'),
    'otro': ('RUC activo', 'Descripción verificable del servicio'),
}


# Tipos de servicio que puede marcar un guía (lista corta, en código: cambiarla exige cambiar también las claves de traducción `guia.srv.*`).
# Un guía no tiene local obligatorio: la solicitud lleva estos datos internos (nunca se muestran) si no declara uno en su ficha.
GUIA_SIN_LOCAL = ('Ayacucho, Perú', -13.1588, -74.2239)
NIVELES_GUIA = ('guia_prueba', 'guia')        # niveles exclusivos del rubro «guia»
SERVICIOS_GUIA = ('caminatas', 'arqueologia', 'naturaleza_aves', 'ciudad_historia', 'fiestas', 'aventura', 'vivencial', 'otro')


# Región de Ayacucho (aprox.): evita ubicaciones fuera de la zona por error.
LIMITES_AYACUCHO = (-15.7, -12.0, -75.3, -73.0)
PREFIJOS_RUC = ('10', '15', '17', '20')   # persona natural, otros, otros e institucionales, persona jurídica
_PESOS_RUC = (5, 4, 3, 2, 7, 6, 5, 4, 3, 2)


def ruc_valido(ruc) -> bool:
    """RUC peruano: 11 dígitos, prefijo válido y dígito verificador de SUNAT (módulo 11). No consulta a SUNAT."""
    if not isinstance(ruc, str) or len(ruc) != 11 or not ruc.isascii() or not ruc.isdigit():
        return False
    if ruc[:2] not in PREFIJOS_RUC:
        return False
    resto = sum(int(d) * p for d, p in zip(ruc, _PESOS_RUC)) % 11
    return int(ruc[10]) == (11 - resto) % 10


def ruc_publico(ruc: str) -> str:
    """Lo que ve el público: el RUC de persona jurídica (20…) completo; los demás, enmascarados, porque en el
    RUC de una persona natural los dígitos 3 a 10 contienen su DNI."""
    return ruc if ruc.startswith('20') else ruc[:2] + '•' * (len(ruc) - 4) + ruc[-2:]


PREFIJO_ACRED = 'acred-'   # acreditación de guía (carné o credencial): archivo PRIVADO, solo lo ven el dueño y administración
PREFIJO_CARTA = 'carta-'   # las cartas subidas viven en el mismo almacén que las fotos, con este prefijo en el nombre
MONEDAS = {'PEN': 'S/', 'USD': 'US$'}
MAX_OFERTAS = 20   # tope absoluto; cada nivel tiene el suyo


@dataclass(frozen=True)
class Nivel:
    """Lo que un negocio puede mostrar según su plan (como los planes Gratis/Plus/Pro de un servicio en línea)."""
    id: str
    nombre: str
    lema: str
    fotos: int
    videos: int
    ofertas: int
    descripcion: int          # caracteres
    contacto: bool            # botón de WhatsApp visible al viajero (Plus y Premium)
    completo: bool            # además teléfono, horario y página web (solo Premium)
    carta: int                # platos o productos de la carta / tarifario (ítems destacados con precio)
    carta_archivo: bool       # carta completa en un archivo PDF o imagen, según el rubro (Plus y Premium)
    calificable: bool         # los viajeros pueden calificar el negocio con estrellas (Plus y Premium)
    servicios: int            # servicios incluidos (wifi, desayuno, guía bilingüe…)
    capacidad: bool           # habitaciones y aforo
    prioridad: int            # orden en Inicio y Servicios

    def beneficios(self) -> list:
        if self.id == 'guia_prueba':
            return ['20 días gratis para probar tu ficha de guía', 'Apodo, tipos de servicio, experiencia, lugares donde guías y «Mi plus»',
                    'Tu número de celular con botones de WhatsApp y Llamar', 'Sin fotos, sin ubicación del local y sin enlaces: disponibles con el Plan Guía',
                    'Al terminar, tu ficha deja de verse hasta que pagues el Plan Guía']
        if self.id == 'guia':
            return [f'Ficha de guía acreditado con hasta {self.fotos} fotos', 'Tus servicios, experiencia, libro, «Mi plus» y lugares donde guías',
                    'Un solo número de celular con botones de WhatsApp y Llamar, y un enlace a tus servicios', 'Reseñas con estrellas y comentarios de los viajeros',
                    'Proponer lugares de Arqueología y Naturaleza mientras dure el plan', 'Sello «Verificado por LlegueYa»']
        b = [f'Hasta {self.fotos} fotos del local', 'Dirección y ubicación en el mapa', 'Sello «Verificado por LlegueYa»',
             f'Hasta {self.ofertas} productos o servicios con precio']
        if self.contacto:
            b.append('Botón de WhatsApp para que te escriban')
        if self.completo:
            b.append('Teléfono, horario de atención y página o red social')
        if self.videos:
            b.append(f'{self.videos} video' + ('s' if self.videos > 1 else '') + ' (YouTube, Facebook, TikTok o Instagram)')
        if self.carta:
            b.append(f'Carta o tarifario completo (hasta {self.carta} ítems)')
        if self.servicios:
            b.append('Servicios que incluyes (wifi, desayuno, guía, estacionamiento…)')
        if self.capacidad:
            b.append('Habitaciones y aforo')
        if self.carta_archivo:
            b.append('Tu carta, tarifas o catálogo en un archivo PDF o imagen, según tu rubro')
        if self.calificable:
            b.append('Calificación con estrellas de los viajeros')
        b.append({0: 'Aparece en el directorio de LlegueYa', 1: 'Patrocinado en Inicio mientras dure el plan',
                  2: 'Destacado arriba de todos en Inicio y Servicios'}[self.prioridad])
        b.append({0: 'Willaq Uma te menciona con tu dirección', 1: 'Willaq Uma te recomienda antes y comparte tu WhatsApp',
                  2: 'Willaq Uma te recomienda primero y con todo tu detalle'}[self.prioridad])
        return b


NIVELES = {
    'basico': Nivel('basico', 'Básico', 'Para empezar: tu negocio verificado en el directorio.',
                    fotos=2, videos=0, ofertas=3, descripcion=300, contacto=False, completo=False,
                    carta=0, carta_archivo=False, calificable=False, servicios=0, capacidad=False, prioridad=0),
    'plus': Nivel('plus', 'Plus', 'Más fotos, un video, tu carta en archivo, calificación con estrellas y que te escriban por WhatsApp.',
                  fotos=4, videos=1, ofertas=8, descripcion=800, contacto=True, completo=False,
                  carta=0, carta_archivo=True, calificable=True, servicios=0, capacidad=False, prioridad=1),
    'guia_prueba': Nivel('guia_prueba', 'Prueba Guía', 'Veinte días gratis con lo básico de tu ficha de guía; una sola vez por persona.',
                         fotos=0, videos=0, ofertas=0, descripcion=800, contacto=False, completo=False,
                         carta=0, carta_archivo=False, calificable=True, servicios=0, capacidad=False, prioridad=1),
    'guia': Nivel('guia', 'Guía', 'Ficha de guía de turismo acreditado: la única que pueden elegir los guías.',
                  fotos=6, videos=0, ofertas=0, descripcion=800, contacto=False, completo=False,
                  carta=0, carta_archivo=False, calificable=True, servicios=0, capacidad=False, prioridad=2),
    'premium': Nivel('premium', 'Premium', 'Tu vitrina completa: carta, servicios, capacidad y calificación con estrellas.',
                     fotos=10, videos=3, ofertas=20, descripcion=2000, contacto=True, completo=True,
                     carta=40, carta_archivo=True, calificable=True, servicios=20, capacidad=True, prioridad=2),
}

# Planes con los que arranca la plataforma (administración puede crear otros o desactivarlos).
# (nombre, descripción, precio, moneda, días, nivel, gratuidad inicial)
PLANES_INICIALES = (
    ('Básico', 'Gratis y sin fecha límite. Tu negocio verificado con dirección, mapa y 2 fotos.', '0', 'PEN', 0, 'basico', True),
    ('Plus', 'Mensual. Más fotos, un video, tu WhatsApp, tu carta en archivo, calificación con estrellas y presencia en Inicio.', '25', 'PEN', 30, 'plus', False),
    ('Premium', 'Anual. Todo completo: teléfono, horario, web, carta, servicios, habitaciones, carta en archivo y calificación con estrellas.', '59', 'PEN', 365, 'premium', False),
    ('Prueba Guía', 'Gratis por 20 días, una sola vez. Lo básico de tu ficha de guía; al terminar, paga el Plan Guía para seguir visible.', '0', 'PEN', 20, 'guia_prueba', False),
    ('Plan Guía', 'Anual. Solo para guías de turismo acreditados: ficha con 6 fotos, reseñas y propuestas de lugares.', '20', 'PEN', 365, 'guia', False),
)


# Cobro con «Link de Pago» de Izipay (sin claves de API): cada plan de pago puede traer su link de monto fijo. Vence cada 180 días
# como máximo: administración crea otro en panel.izipay.pe y lo pega en Administración → Planes.
LINK_PAGO = re.compile(r'^https://checkout\.izipay\.pe/link/[A-Za-z0-9]{1,40}$')
LINK_PLAN_GUIA = 'https://checkout.izipay.pe/link/2b3fe0zoz4gq7a'   # S/ 20, vence el 31/05/2027 como los de Plus y Premium
LINKS_INICIALES = {'plus': 'https://checkout.izipay.pe/link/2b3fe0rw4wqium', 'premium': 'https://checkout.izipay.pe/link/2b3fe0e9xjbdt2', 'guia': LINK_PLAN_GUIA}
OPERACION = re.compile(r'^[A-Za-z0-9]{4,30}$')   # número de operación de Izipay que reporta el dueño
_ALFABETO_CODIGO = '23456789ABCDEFGHJKMNPQRSTUVWXYZ'   # sin 0, 1, I, L ni O: se dicta o copia sin confundir


def codigo_solicitud(solicitud_id: str) -> str:
    """Código corto y estable que el dueño pega en el campo «Codigo de solicitud LlegueYa» del link de Izipay: LY- y 6 caracteres."""
    n = int.from_bytes(hashlib.sha256(solicitud_id.encode()).digest()[:8], 'big')
    letras = []
    for _ in range(6):
        n, r = divmod(n, len(_ALFABETO_CODIGO))
        letras.append(_ALFABETO_CODIGO[r])
    return 'LY-' + ''.join(letras)


class ReglaPublicidad(ValueError):
    """Mensaje apto para mostrar al usuario."""


class ConflictoVersion(ReglaPublicidad):
    """Otro proceso cambió el mismo negocio entre leerlo y guardarlo (control optimista de la base)."""

    def __init__(self):
        super().__init__('Otro cambio se aplicó al mismo tiempo en este negocio. Vuelve a intentarlo.')


class PlanVigente(ReglaPublicidad):
    """La baja del negocio espera a que termine el plan pagado (409)."""


class PermisoDenegado(ReglaPublicidad):
    """La persona no puede hacer esto en este negocio (p. ej. calificar el propio)."""


class ArchivoGrande(ReglaPublicidad):
    """El archivo supera el tamaño permitido (413)."""


class NoEncontrada(LookupError):
    pass


@dataclass
class Plan:
    id: str
    nombre: str
    descripcion: str
    precio: Decimal          # en la moneda del plan; 0 = gratuito
    duracion_dias: int       # 0 = sin fecha límite (solo el plan Básico); los demás planes duran de 1 a 365 días
    destacado: bool = False
    activo: bool = True
    gratuidad_inicial: bool = False   # solo una vez por usuario
    nivel: str = 'basico'             # basico | plus | premium (ver NIVELES)
    moneda: str = 'PEN'               # PEN (soles) o USD (dólares)
    link_pago: Optional[str] = None   # link de monto fijo de Izipay (https://checkout.izipay.pe/link/…); su monto debe ser el precio del plan

    def __post_init__(self):
        self.link_pago = (self.link_pago or '').strip() or None
        if self.link_pago is not None and not LINK_PAGO.match(self.link_pago):
            raise ReglaPublicidad('El link de pago debe ser de Izipay: https://checkout.izipay.pe/link/… (o déjalo vacío).')
        if self.nivel not in NIVELES:
            raise ReglaPublicidad('Nivel de plan no válido.')
        if self.moneda not in MONEDAS:
            raise ReglaPublicidad('La moneda debe ser soles (PEN) o dólares (USD).')
        if self.precio < 0:
            raise ReglaPublicidad('El precio no puede ser negativo.')
        if self.nivel == 'basico':
            self.duracion_dias = 0                     # el Básico nunca vence: no tiene duración
        elif not 1 <= self.duracion_dias <= 365:
            raise ReglaPublicidad('La duración va de 1 a 365 días.')

    @property
    def sin_fecha_limite(self) -> bool:
        """El Básico (gratis) nunca vence. Un plan de pago o de otro nivel, aunque se regale, sí lleva fecha de fin."""
        return self.nivel == 'basico'


@dataclass
class Solicitud:
    id: str
    usuario_id: str
    solicitante: str
    negocio: str
    rubro: str
    descripcion: str
    contacto: str
    plan_id: str
    creada_en: datetime
    enlace: str = ''
    lugar_slug: Optional[str] = None
    estado: str = 'pendiente'               # pendiente | aprobada | rechazada
    requisitos: dict = field(default_factory=dict)
    pago: str = 'pendiente'                 # no_requerido | pendiente | registrado
    referencia_pago: str = ''
    monto: Decimal = Decimal('0')
    motivo: str = ''
    inicio: Optional[datetime] = None
    fin: Optional[datetime] = None
    direccion: str = ''
    lat: Optional[float] = None
    lon: Optional[float] = None
    ruc: str = ''                           # formato y dígito verificador validados; el admin confirma en SUNAT
    ofertas: list = field(default_factory=list)   # [{nombre, precio_desde, detalle}] productos o servicios
    # Lo siguiente depende del nivel del plan (ver NIVELES)
    fotos: list = field(default_factory=list)        # rutas de fotos subidas por el mismo negocio
    videos: list = field(default_factory=list)       # enlaces https a YouTube, Facebook, TikTok o Instagram
    whatsapp: str = ''                               # 51 + 9 dígitos
    horario: str = ''
    carta: list = field(default_factory=list)        # [{nombre, precio_desde, detalle}]
    servicios: list = field(default_factory=list)    # ['Wifi', 'Desayuno', …]
    habitaciones: Optional[int] = None
    capacidad: Optional[int] = None                  # aforo o personas
    carta_archivo: Optional[dict] = None             # {url, nombre, tipo, bytes}: carta completa (PDF o imagen), Plus y Premium
    acreditacion: Optional[dict] = None              # {url, nombre, tipo, bytes}: credencial del guía (rubro 'guia'); nunca es pública
    ficha: Optional[dict] = None                     # ficha del guía (jsonb compacto): apodo, servicios, experiencia, libro, lugares, plus, contacto, local
    # Pago hecho con el link de Izipay que el dueño avisó y administración aún debe verificar: {operacion, monto, moneda, fecha, cambio, plan_id}
    pago_reportado: Optional[dict] = None
    nivel: str = 'basico'                            # nivel del plan vigente del negocio (lo usa Willaq Uma)
    # Cambio de plan en curso (ver solicitar_cambio_plan): subida y renovación esperan el pago; bajada se aplica al fin.
    plan_siguiente_id: Optional[str] = None
    cambio_tipo: str = ''                            # '' | subida | renovacion | bajada
    cambio_pago: str = ''                            # '' | no_requerido | pendiente | registrado
    cambio_referencia: str = ''
    cambio_id: str = ''                              # identifica ESTE pedido de cambio (para no confundir pagos)
    aplica_desde: Optional[datetime] = None          # bajada: cuándo empieza el plan menor (fin del periodo pagado)
    # Último plan de pago que terminó sin renovarse (para invitar a renovar; se borra al volver a pagar).
    plan_vencido_id: Optional[str] = None
    vencido_en: Optional[datetime] = None
    # Número de versión guardado en la base (0 = aún no guardada). Lo maneja el repositorio; no cuenta para comparar.
    version: int = field(default=0, compare=False, repr=False)
    # Solo para mostrar (no se guardan en la solicitud): calificación con estrellas que arma el directorio.
    calificacion: Optional[tuple] = field(default=None, compare=False, repr=False)   # (promedio, total)
    mi_calificacion: Optional[int] = field(default=None, compare=False, repr=False)  # lo que votó quien consulta

    @property
    def requisitos_completos(self) -> bool:
        return bool(self.requisitos) and all(self.requisitos.values())

    def vigente(self, ahora: datetime) -> bool:
        """Aprobada y dentro de su periodo. El plan Básico no tiene fin (nunca vence)."""
        return self.estado == 'aprobada' and self.inicio is not None and self.inicio <= ahora and (self.fin is None or ahora < self.fin)

    def limpiar_cambio(self):
        self.plan_siguiente_id, self.cambio_tipo, self.cambio_pago, self.cambio_referencia, self.aplica_desde = None, '', '', '', None
        self.cambio_id = ''
        self.pago_reportado = None          # un reporte de pago pertenece a un cambio: sin cambio, no queda reporte


class NotificacionInvalida(ValueError):
    """Notificación de la pasarela (IPN o simulador) que no se puede aceptar: firma, orden, monto o modo no coinciden.
    El mensaje es interno (registro); a quien llama solo se le dice «no válida»."""


ESTADOS_ORDEN = ('creada', 'en_proceso', 'pagada', 'rechazada', 'revisar')   # «revisar»: cobrado pero no se pudo aplicar al plan


@dataclass
class OrdenPago:
    """Intento de cobro en línea de un plan. La pasarela solo recibe su id (vads_order_id) y su trans_id de 6 dígitos."""
    id: str
    solicitud_id: str
    usuario_id: str
    tipo: str                    # inicial (pago al solicitar) | cambio (subida, renovación o bajada de plan)
    cambio_id: Optional[str]
    plan_id: str
    monto: Decimal
    moneda: str
    proveedor: str               # izipay | simulador
    trans_id: str                # 6 dígitos 000000-899999, único por día (UTC) y tienda
    trans_fecha: datetime
    creada_en: datetime
    actualizada_en: datetime
    estado: str = 'creada'
    trans_uuid: Optional[str] = None


# --- Suscripción: vigencia, avisos y vencimiento (funciones puras; el reloj siempre llega de fuera) ------------------
ZONA = ZoneInfo('America/Lima')
HITOS_PRUEBA_GUIA = (3, 2)     # la Prueba Guía avisa solo 3 y 2 días antes y al terminar (sin aviso extra «hoy»)
HITOS_AVISO = (7, 3, 'hoy', 0)   # avisos al dueño: 7 y 3 días antes, el día que vence («hoy») y al vencer (0)
MESES = ('enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre',
         'diciembre')


def fecha_es(momento: datetime) -> str:
    """«12 de enero de 2027» según la fecha de Lima."""
    d = momento.astimezone(ZONA)
    return f'{d.day} de {MESES[d.month - 1]} de {d.year}'


def dias_restantes(fin: Optional[datetime], ahora: datetime) -> Optional[int]:
    """Días de calendario (zona America/Lima) entre hoy y el día del fin; None si no vence; negativo si ya pasó."""
    if fin is None:
        return None
    return (fin.astimezone(ZONA).date() - ahora.astimezone(ZONA).date()).days


def hito_aviso(fin: Optional[datetime], ahora: datetime, dias=(7, 3), con_hoy=True) -> Optional[int]:
    """El aviso que toca ahora: el más urgente ya alcanzado (7, 3, 'hoy' = vence hoy y sigue vigente, 0 = ya venció), o None.
    Al ser decreciente en el tiempo, usarlo como clave del aviso evita duplicados y, si un día no corrió el
    proceso, no se pierde el de «venció»."""
    if fin is None:
        return None
    if ahora >= fin:
        return 0
    d = dias_restantes(fin, ahora)
    if d == 0 and con_hoy:
        return 'hoy'
    return next((h for h in sorted(dias) if d <= h), None)


def activar_periodo(s: Solicitud, plan: Plan, ahora: datetime, monto: Decimal, referencia: str):
    """Pago confirmado de una subida o renovación: el plan queda vigente. Renovar el mismo nivel extiende desde el
    fin actual si aún está vigente; subir empieza hoy."""
    renueva = s.cambio_tipo == 'renovacion' and s.fin is not None and s.fin > ahora
    base = s.fin if renueva else ahora
    if not renueva:
        s.inicio = ahora
    s.fin = None if plan.sin_fecha_limite else base + timedelta(days=plan.duracion_dias)   # el Básico nunca vence
    s.plan_id, s.nivel = plan.id, plan.nivel
    s.pago, s.monto = ('registrado' if monto > 0 else 'no_requerido'), monto
    if referencia:
        s.referencia_pago = referencia
    s.plan_vencido_id, s.vencido_en = None, None
    s.limpiar_cambio()


def aplicar_vencimiento(s: Solicitud, ahora: datetime, plan_de, plan_basico: Plan) -> list:
    """Si el periodo pagado terminó, el negocio pasa al plan programado (si ya está pagado) o, si no, a Básico.
    Los datos del negocio no se tocan: la presentación los oculta según el nivel vigente. Devuelve los eventos:
    ('vencido' | 'cambiado', plan_anterior, plan_nuevo, fin_anterior)."""
    eventos = []
    while s.estado == 'aprobada' and s.fin is not None and ahora >= s.fin:
        anterior, fin_ant = plan_de(s.plan_id), s.fin
        siguiente = plan_de(s.plan_siguiente_id) if s.plan_siguiente_id else None
        if s.cambio_tipo == 'bajada' and siguiente is not None and s.cambio_pago in ('no_requerido', 'registrado'):
            s.plan_id, s.nivel, s.inicio = siguiente.id, siguiente.nivel, fin_ant
            s.fin = None if siguiente.sin_fecha_limite else fin_ant + timedelta(days=siguiente.duracion_dias)
            s.pago, s.monto = ('registrado' if siguiente.precio > 0 else 'no_requerido'), siguiente.precio
            if s.cambio_referencia:
                s.referencia_pago = s.cambio_referencia
            s.limpiar_cambio()
            eventos.append(('cambiado', anterior, siguiente, fin_ant))
            continue
        if s.cambio_tipo == 'bajada':
            s.limpiar_cambio()          # bajada a un plan de pago que no se pagó: se cae a Básico
        s.plan_id, s.nivel, s.inicio, s.fin = plan_basico.id, 'basico', fin_ant, None
        s.pago, s.monto = 'no_requerido', plan_basico.precio
        s.plan_vencido_id, s.vencido_en = anterior.id, fin_ant
        eventos.append(('vencido', anterior, plan_basico, fin_ant))
    return eventos
