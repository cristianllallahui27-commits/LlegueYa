"""Pasarela de pagos de Publicidad (adaptadores del puerto `Pasarela` de aplicacion.py): Izipay y su simulador.

Protocolo: formulario de redirección «vads» (Lyra, el motor de Izipay). El navegador hace POST de campos `vads_*` firmados
a la página de pago; Izipay avisa el resultado por IPN (servidor a servidor) y devuelve a la persona por GET.
Sin scripts de terceros: compatible con nuestra CSP (solo hace falta `form-action` hacia el dominio de Izipay).

NOTA: estos detalles (campos, firma HMAC-SHA256, estados, rangos de trans_id) se tomaron de la documentación de Lyra y de los
repositorios oficiales izipay-pe (Redirect-PaymentForm-Php). DEBEN CONFIRMARSE con el asesor de Izipay al recibir la cuenta.

El simulador usa EXACTAMENTE el mismo protocolo y la misma firma; solo cambia `url_pago` (nuestra página de práctica) y la clave
(local). Así, pasar a Izipay real es solo configuración: PAGOS_PROVEEDOR=izipay + IZIPAY_SITE_ID + IZIPAY_CLAVE.
"""
import base64
import hashlib
import hmac
import secrets
from datetime import timezone

URL_PAGO_IZIPAY = 'https://secure.micuentaweb.pe/vads-payment/'
URL_PAGO_SIMULADOR = '/api/v1/pagos/simulador'
MODOS = ('TEST', 'PRODUCTION')
MONEDA_ISO = {'PEN': '604', 'USD': '840'}

PAGADO = frozenset({'AUTHORISED', 'CAPTURED', 'ACCEPTED'})
EN_PROCESO = frozenset({'AUTHORISED_TO_VALIDATE', 'WAITING_AUTHORISATION', 'UNDER_VERIFICATION'})
RECHAZADO = frozenset({'REFUSED', 'CANCELLED', 'ABANDONED', 'EXPIRED', 'ERROR'})


class ConfiguracionPagos(RuntimeError):
    """Configuración de pagos incompleta o inválida: se detecta al arrancar para no cobrar (ni fallar) en silencio."""


def firmar(campos: dict, clave: str) -> str:
    """Firma vads: valores de las claves `vads_*` ordenadas alfabéticamente, unidos con «+», más «+clave»; HMAC-SHA256 en base64."""
    cadena = '+'.join(str(campos[k]) for k in sorted(k for k in campos if k.startswith('vads_'))) + '+' + clave
    return base64.b64encode(hmac.new(clave.encode('utf-8'), cadena.encode('utf-8'), hashlib.sha256).digest()).decode('ascii')


class PasarelaVads:
    """Arma el formulario firmado, verifica las notificaciones y traduce el estado de la transacción."""

    def __init__(self, site_id: str, clave: str, modo: str, url_pago: str, proveedor: str):
        if modo not in MODOS:
            raise ConfiguracionPagos('IZIPAY_MODO debe ser TEST o PRODUCTION.')
        self.site_id, self._clave, self.modo, self.url_pago, self.proveedor = site_id, clave, modo, url_pago, proveedor

    @property
    def simulada(self) -> bool:
        return self.proveedor == 'simulador'

    def firmar(self, campos: dict) -> str:
        return firmar(campos, self._clave)

    def campos_pago(self, orden, url_retorno: str, url_ipn: str, idioma: str = 'es') -> dict:
        """Campos del formulario (incluida `signature`) que el navegador envía a `url_pago`."""
        campos = {
            'vads_action_mode': 'INTERACTIVE', 'vads_amount': str(int((orden.monto * 100).to_integral_value())),
            'vads_ctx_mode': self.modo, 'vads_currency': MONEDA_ISO[orden.moneda], 'vads_page_action': 'PAYMENT',
            'vads_payment_config': 'SINGLE', 'vads_site_id': self.site_id,
            'vads_trans_date': orden.trans_fecha.astimezone(timezone.utc).strftime('%Y%m%d%H%M%S'), 'vads_trans_id': orden.trans_id,
            'vads_version': 'V2', 'vads_order_id': orden.id, 'vads_url_return': url_retorno, 'vads_return_mode': 'GET',
            'vads_url_check': url_ipn, 'vads_language': idioma,
        }
        campos['signature'] = self.firmar(campos)
        return campos

    def firma_valida(self, campos: dict) -> bool:
        recibida = campos.get('signature')
        if not isinstance(recibida, str) or not recibida:
            return False
        return hmac.compare_digest(recibida.encode('utf-8'), self.firmar(campos).encode('utf-8'))

    def coincide(self, orden, campos: dict) -> bool:
        """La notificación habla de ESTA tienda y modo, y de EXACTAMENTE el monto y la moneda de la orden (nunca se confía en el aviso)."""
        return (campos.get('vads_site_id') == self.site_id and campos.get('vads_ctx_mode') == self.modo
                and campos.get('vads_amount') == str(int((orden.monto * 100).to_integral_value()))
                and campos.get('vads_currency') == MONEDA_ISO[orden.moneda])

    @staticmethod
    def resultado(campos: dict):
        """'pagada' | 'en_proceso' | 'rechazada' según vads_trans_status; None si el estado no se reconoce."""
        estado = campos.get('vads_trans_status')
        return 'pagada' if estado in PAGADO else 'en_proceso' if estado in EN_PROCESO else 'rechazada' if estado in RECHAZADO else None


def _clave_derivada(entorno):
    """Clave estable del simulador (no cambia al reiniciar) a partir de un secreto que el servidor ya tiene, con etiqueta fija."""
    base = entorno.get('BORDE_CLAVE') or entorno.get('SUPABASE_SECRET_KEY')
    return hmac.new(base.encode('utf-8'), b'llegueya-simulador-pagos-v1', hashlib.sha256).hexdigest() if base else None


def crear_pasarela(entorno) -> PasarelaVads:
    """Elige la pasarela según el entorno (por defecto, el simulador). Con izipay y datos incompletos falla al arrancar."""
    proveedor = (entorno.get('PAGOS_PROVEEDOR') or 'simulador').strip().lower()
    modo = (entorno.get('IZIPAY_MODO') or 'TEST').strip().upper()
    if proveedor == 'simulador':
        clave = entorno.get('PAGOS_SIMULADOR_CLAVE') or _clave_derivada(entorno) or secrets.token_hex(32)   # sin nada: aleatoria
        return PasarelaVads('SIMULADOR', clave, 'TEST', URL_PAGO_SIMULADOR, 'simulador')
    if proveedor != 'izipay':
        raise ConfiguracionPagos('PAGOS_PROVEEDOR debe ser «izipay» o «simulador».')
    site_id, clave = (entorno.get('IZIPAY_SITE_ID') or '').strip(), (entorno.get('IZIPAY_CLAVE') or '').strip()
    if not site_id or not clave:
        raise ConfiguracionPagos('PAGOS_PROVEEDOR=izipay requiere IZIPAY_SITE_ID e IZIPAY_CLAVE.')
    url = (entorno.get('IZIPAY_URL_PAGO') or URL_PAGO_IZIPAY).strip()
    if not url.startswith('https://'):
        raise ConfiguracionPagos('IZIPAY_URL_PAGO debe empezar con https://.')
    return PasarelaVads(site_id, clave, modo, url, 'izipay')
