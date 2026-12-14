from dataclasses import dataclass
from typing import Optional


import re
import unicodedata

MENSAJE_GENERICO = 'No pudimos completar el acceso. Vuelve a intentarlo.'


CLAVE_INCORRECTA = 'Correo o clave incorrectos.'
CORREO_REGISTRADO = 'Ese correo ya tiene una cuenta. Inicia sesión o recupera tu clave.'
CUENTA_SUSPENDIDA = 'Esta cuenta está suspendida. Escribe a administración si crees que es un error.'
CODIGO_INVALIDO = 'El código no es correcto o ya venció. Revísalo o pide uno nuevo.'
CODIGO_USADO_MISMA_CLAVE = 'El código ya se usó. Pide uno nuevo y elige una clave distinta de la anterior.'
CODIGO_BLOQUEADO = 'Demasiados códigos incorrectos. Pide uno nuevo en unos minutos.'
CUENTA_BLOQUEADA = 'Por seguridad bloqueamos esta cuenta 15 minutos tras varios intentos fallidos. Si olvidaste tu clave, usa «¿Olvidaste tu clave?».'
CORREO_SIN_CONFIRMAR = 'Primero confirma tu correo: revisa tu bandeja de entrada o spam.'


def validar_codigo(codigo) -> str:
    codigo = re.sub(r'\s', '', codigo) if isinstance(codigo, str) else ''
    if not re.fullmatch(r'\d{6}', codigo):   # Supabase envía 6 dígitos por defecto (Email OTP Length = 6)
        raise DatosInvalidos('Escribe el código de 6 dígitos que te llegó al correo.')
    return codigo

# Código HTTP de cada fallo conocido (REST): 401 credenciales, 403 cuenta no habilitada,
# 409 conflicto con una cuenta existente, 429 límite del proveedor. El resto, 400.
ESTADOS_HTTP = {
    CLAVE_INCORRECTA: 401,
    CORREO_REGISTRADO: 409,
    CUENTA_SUSPENDIDA: 403,
    'Primero confirma tu correo: revisa tu bandeja de entrada o spam.': 403,
    'Se enviaron muchos correos seguidos. Espera unos minutos y vuelve a intentarlo.': 429,
    'Demasiados intentos. Espera unos minutos.': 429,
    CODIGO_INVALIDO: 401,
    CODIGO_BLOQUEADO: 429,
    CUENTA_BLOQUEADA: 429,
}


class AuthError(Exception):
    """El proveedor no pudo confirmar la identidad. `mensaje` es apto para el usuario."""

    def __init__(self, mensaje: str = MENSAJE_GENERICO):
        super().__init__(mensaje)
        self.mensaje = mensaje

    @property
    def estado_http(self) -> int:
        return ESTADOS_HTTP.get(self.mensaje, 400)


class DatosInvalidos(ValueError):
    """Datos de registro o acceso que no cumplen las reglas."""


CORREO = re.compile(r'^[^@\s<>"]{1,64}@[A-Za-z0-9.-]{1,185}\.[A-Za-z]{2,24}$')


def validar_correo(correo) -> str:
    correo = (correo or '').strip().lower() if isinstance(correo, str) else ''
    if not CORREO.match(correo):
        raise DatosInvalidos('Escribe un correo válido (personal o institucional).')
    return correo


def validar_clave(clave) -> str:
    if not isinstance(clave, str) or not 8 <= len(clave) <= 72:
        raise DatosInvalidos('La clave debe tener entre 8 y 72 caracteres.')
    if not re.search(r'[A-Za-zÁÉÍÓÚáéíóúÑñ]', clave) or not re.search(r'\d', clave):
        raise DatosInvalidos('La clave debe combinar letras y números.')
    return clave


def validar_nombre(nombre, reservado_ok=False) -> str:
    nombre = (nombre or '').strip() if isinstance(nombre, str) else ''
    if not 2 <= len(nombre) <= 100:
        raise DatosInvalidos('Escribe tu nombre (2 a 100 caracteres).')
    if tiene_invisibles(nombre):
        raise DatosInvalidos('Tu nombre tiene caracteres invisibles o de control. Escríbelo con letras normales.')
    if imita_a_la_plataforma(nombre) and not reservado_ok:
        raise DatosInvalidos('Ese nombre parece el de la plataforma o el de administración. Escribe tu nombre real.')
    return nombre


# Seudónimo (nombre público del perfil). Administración siempre puede ver el nombre real y el correo.
ALIAS_MIN, ALIAS_MAX = 3, 30
ALIAS_ESPERA = 7 * 24 * 3600   # un cambio cada 7 días: evita suplantaciones rápidas
ALIAS_HISTORIAL_MAX = 50
ALIAS_SIGNOS = " ._-'’"
NOMBRE_NEUTRO = 'Viajero'   # lo que se muestra cuando administración retira un seudónimo o el nombre de la cuenta imita a la plataforma
# Nombres que imitan a la plataforma o a administración (se comparan sin tildes, mayúsculas ni separadores).
ALIAS_RESERVADOS = ('admin', 'llegueya', 'willaq', 'soporte', 'moderador', 'moderacion', 'chaski')
_LEET = str.maketrans('034578@$', 'oeastbas')
_PARECIDAS = str.maketrans({'ı': 'i', 'ł': 'l', 'ø': 'o', 'đ': 'd', 'ɪ': 'i'})


class LimiteAlias(Exception):
    """Se intentó cambiar el seudónimo antes de tiempo. `disponible` = instante (epoch) en que podrá volver a hacerlo."""

    def __init__(self, mensaje: str, disponible: float = 0):
        super().__init__(mensaje)
        self.mensaje, self.disponible = mensaje, disponible


def normalizar_alias(alias: str) -> str:
    """Forma comparable: sin tildes, en minúsculas y solo letras y dígitos."""
    base = unicodedata.normalize('NFKD', alias).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]', '', base)


def _doblar(texto: str) -> str:
    """Forma para comparar suplantaciones: sin tildes ni separadores y con las letras que se confunden (I, l, 1, |, i) como una sola."""
    base = unicodedata.normalize('NFKD', texto.lower().translate(_PARECIDAS)).encode('ascii', 'ignore').decode()
    base = base.translate(_LEET).replace('|', 'l').replace('1', 'l').replace('!', 'l')   # «4dm1n», «Wi11aq»…
    base = re.sub(r'[^a-z]', '', base)
    return base.replace('rn', 'm').replace('vv', 'w').replace('i', 'l')


_RESERVADOS_DOBLADOS = tuple(_doblar(r) for r in ALIAS_RESERVADOS)


def imita_a_la_plataforma(alias: str) -> bool:
    doblado = _doblar(alias)
    return any(r in doblado for r in _RESERVADOS_DOBLADOS)


def tiene_invisibles(texto: str) -> bool:
    """Caracteres de control o de formato (ancho cero, marcas bidi…) que sirven para disfrazar un nombre."""
    return any(unicodedata.category(c) in ('Cc', 'Cf') for c in texto)


def _letra_latina(c: str) -> bool:
    return c.isalpha() and unicodedata.name(c, '').startswith('LATIN')


def nombre_publico_de(real: str, reservado_ok=False) -> str:
    """Nombre que se muestra cuando no hay seudónimo: el real, salvo que imite a la plataforma o esconda caracteres invisibles.

    `reservado_ok` (solo cuentas de administración, decidido por su correo verificado) permite nombres como «Administración»."""
    return NOMBRE_NEUTRO if (imita_a_la_plataforma(real) and not reservado_ok) or tiene_invisibles(real) else real


def validar_alias(alias) -> str:
    if not isinstance(alias, str):
        raise DatosInvalidos('Escribe un seudónimo válido.')
    alias = re.sub(r' {2,}', ' ', unicodedata.normalize('NFC', alias).strip())
    if not ALIAS_MIN <= len(alias) <= ALIAS_MAX:
        raise DatosInvalidos(f'El seudónimo debe tener entre {ALIAS_MIN} y {ALIAS_MAX} caracteres.')
    if not all(_letra_latina(c) or '0' <= c <= '9' or c in ALIAS_SIGNOS for c in alias) or not any(_letra_latina(c) or '0' <= c <= '9' for c in alias):
        raise DatosInvalidos('Usa solo letras latinas, números, espacios, punto, guion, guion bajo y apóstrofo.')
    if imita_a_la_plataforma(alias):
        raise DatosInvalidos('Ese seudónimo no está permitido: parece el de la plataforma o el de administración.')
    return alias


def alias_guardado(valor):
    """Alias leído de la cuenta (app_metadata): solo se acepta si cumple las reglas; si no, se ignora."""
    if not isinstance(valor, str):
        return None
    try:
        return validar_alias(valor)
    except DatosInvalidos:
        return None


# Foto de perfil subida por la persona: se sirve desde el propio backend (la CSP no permite imágenes externas).
RUTA_PERFIL = '/api/v1/perfil/'
UUID = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')
FOTO_MAX_BYTES = 2 * 1024 * 1024
NOMBRE_FOTO = re.compile(r'^[0-9a-f]{32}\.(jpg|png|webp)$')
FORMATOS_FOTO = {b'\xff\xd8\xff': ('jpg', 'image/jpeg'), b'\x89PNG\r\n\x1a\n': ('png', 'image/png'), b'RIFF': ('webp', 'image/webp')}
MIME_FOTO = {'jpg': 'image/jpeg', 'png': 'image/png', 'webp': 'image/webp'}


def detectar_formato_foto(datos: bytes):
    """(extensión, mime) según los primeros bytes (no según lo que declare el navegador), o None."""
    for firma, formato in FORMATOS_FOTO.items():
        if datos.startswith(firma) and (firma != b'RIFF' or datos[8:12] == b'WEBP'):
            return formato
    return None


def url_foto(usuario_id: str, clave: str) -> str:
    """URL ESTABLE de la foto de una persona: sirve siempre la foto vigente. `v` (la clave actual) solo rompe la caché del navegador."""
    return f'{RUTA_PERFIL}{usuario_id}/foto?v={clave}'


def clave_de_avatar(avatar) -> Optional[str]:
    """Clave del almacén si el avatar es una foto subida a LlegueYa; None si es de Google o no hay."""
    if isinstance(avatar, str) and avatar.startswith(RUTA_PERFIL):
        resto = avatar[len(RUTA_PERFIL):].split('/foto?v=')
        if len(resto) == 2 and UUID.match(resto[0]) and NOMBRE_FOTO.match(resto[1]):
            return resto[1]
    return None


@dataclass(frozen=True)
class Usuario:
    id: str
    nombre: str
    avatar: Optional[str] = None
    correo: Optional[str] = None
    alias: Optional[str] = None
    neutro: bool = False                # administración retiró el seudónimo: se muestra «Viajero» hasta que la persona elija otro
    nombre_real: Optional[str] = None   # nombre de la cuenta o de Google: solo se entrega a su dueño y a administración


@dataclass(frozen=True)
class Credencial:
    token: str
    segundos: int
    refresco: Optional[str] = None   # refresh token: renueva la sesión sin volver a pedir la clave
