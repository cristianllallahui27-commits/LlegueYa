"""Publicidad y verificación de negocios turísticos.

Un negocio pide promocionarse; LlegueYa verifica sus requisitos, registra el
pago (en línea con Izipay o manual) y recién entonces se publica como
«Patrocinado». Pagar no garantiza aprobación (SDD).
"""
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
    'otro': 'Otro servicio turístico',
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
    'otro': ('RUC activo', 'Descripción verificable del servicio'),
}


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
    carta: int                # platos o productos de la carta / tarifario
    testimonios: int          # experiencias de clientes
    servicios: int            # servicios incluidos (wifi, desayuno, guía bilingüe…)
    capacidad: bool           # habitaciones y aforo
    prioridad: int            # orden en Inicio y Servicios

    def beneficios(self) -> list:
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
        if self.testimonios:
            b.append(f'Hasta {self.testimonios} experiencias de clientes')
        b.append({0: 'Aparece en el directorio de LlegueYa', 1: 'Patrocinado en Inicio mientras dure el plan',
                  2: 'Destacado arriba de todos en Inicio y Servicios'}[self.prioridad])
        b.append({0: 'Willaq Uma te menciona con tu dirección', 1: 'Willaq Uma te recomienda antes y comparte tu WhatsApp',
                  2: 'Willaq Uma te recomienda primero y con todo tu detalle'}[self.prioridad])
        return b


NIVELES = {
    'basico': Nivel('basico', 'Básico', 'Para empezar: tu negocio verificado en el directorio.',
                    fotos=2, videos=0, ofertas=3, descripcion=300, contacto=False, completo=False,
                    carta=0, testimonios=0, servicios=0, capacidad=False, prioridad=0),
    'plus': Nivel('plus', 'Plus', 'Más fotos, un video y que te escriban por WhatsApp.',
                  fotos=4, videos=1, ofertas=8, descripcion=800, contacto=True, completo=False,
                  carta=0, testimonios=0, servicios=0, capacidad=False, prioridad=1),
    'premium': Nivel('premium', 'Premium', 'Tu vitrina completa: carta, servicios, capacidad y experiencias de clientes.',
                     fotos=10, videos=3, ofertas=20, descripcion=2000, contacto=True, completo=True,
                     carta=40, testimonios=6, servicios=20, capacidad=True, prioridad=2),
}

# Planes con los que arranca la plataforma (administración puede crear otros o desactivarlos).
# (nombre, descripción, precio, moneda, días, nivel, gratuidad inicial)
PLANES_INICIALES = (
    ('Básico', 'Gratis. Tu negocio verificado con dirección, mapa y 2 fotos.', '0', 'PEN', 30, 'basico', True),
    ('Plus', 'Mensual. Más fotos, un video, tu WhatsApp y presencia en Inicio.', '20', 'PEN', 30, 'plus', False),
    ('Premium', 'Anual. Todo completo: teléfono, horario, web, carta, servicios, habitaciones y experiencias de clientes.', '59', 'PEN', 365, 'premium', False),
)


class ReglaPublicidad(ValueError):
    """Mensaje apto para mostrar al usuario."""


class ConflictoVersion(ReglaPublicidad):
    """Otro proceso cambió el mismo negocio entre leerlo y guardarlo (control optimista de la base)."""

    def __init__(self):
        super().__init__('Otro cambio se aplicó al mismo tiempo en este negocio. Vuelve a intentarlo.')


class NoEncontrada(LookupError):
    pass


@dataclass
class Plan:
    id: str
    nombre: str
    descripcion: str
    precio: Decimal          # en la moneda del plan; 0 = gratuito
    duracion_dias: int
    destacado: bool = False
    activo: bool = True
    gratuidad_inicial: bool = False   # solo una vez por usuario
    nivel: str = 'basico'             # basico | plus | premium (ver NIVELES)
    moneda: str = 'PEN'               # PEN (soles) o USD (dólares)

    def __post_init__(self):
        if self.nivel not in NIVELES:
            raise ReglaPublicidad('Nivel de plan no válido.')
        if self.moneda not in MONEDAS:
            raise ReglaPublicidad('La moneda debe ser soles (PEN) o dólares (USD).')
        if self.precio < 0:
            raise ReglaPublicidad('El precio no puede ser negativo.')
        if not 1 <= self.duracion_dias <= 365:
            raise ReglaPublicidad('La duración va de 1 a 365 días.')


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
    testimonios: list = field(default_factory=list)  # [{autor, texto}] contados por el negocio y revisados por admin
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

    @property
    def requisitos_completos(self) -> bool:
        return bool(self.requisitos) and all(self.requisitos.values())

    def vigente(self, ahora: datetime) -> bool:
        """Aprobada y dentro de su periodo. El plan Básico no tiene fin (nunca vence)."""
        return self.estado == 'aprobada' and self.inicio is not None and self.inicio <= ahora and (self.fin is None or ahora < self.fin)

    def limpiar_cambio(self):
        self.plan_siguiente_id, self.cambio_tipo, self.cambio_pago, self.cambio_referencia, self.aplica_desde = None, '', '', '', None
        self.cambio_id = ''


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


def hito_aviso(fin: Optional[datetime], ahora: datetime) -> Optional[int]:
    """El aviso que toca ahora: el más urgente ya alcanzado (7, 3, 'hoy' = vence hoy y sigue vigente, 0 = ya venció), o None.
    Al ser decreciente en el tiempo, usarlo como clave del aviso evita duplicados y, si un día no corrió el
    proceso, no se pierde el de «venció»."""
    if fin is None:
        return None
    if ahora >= fin:
        return 0
    d = dias_restantes(fin, ahora)
    return 'hoy' if d == 0 else 3 if d <= 3 else 7 if d <= 7 else None


def activar_periodo(s: Solicitud, plan: Plan, ahora: datetime, monto: Decimal, referencia: str):
    """Pago confirmado de una subida o renovación: el plan queda vigente. Renovar el mismo nivel extiende desde el
    fin actual si aún está vigente; subir empieza hoy."""
    renueva = s.cambio_tipo == 'renovacion' and s.fin is not None and s.fin > ahora
    base = s.fin if renueva else ahora
    if not renueva:
        s.inicio = ahora
    s.fin = base + timedelta(days=plan.duracion_dias)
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
            s.fin = None if siguiente.nivel == 'basico' else fin_ant + timedelta(days=siguiente.duracion_dias)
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
