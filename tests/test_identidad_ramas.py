"""Ramas de identidad poco frecuentes: contadores de intentos, cancelaciones, fallos de limpieza y rutas HTTP de error."""
import asyncio
import json
import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from services.compartido.limite import LimiteSimple
from services.compartido.seguridad import aplicar_seguridad
from services.identidad.aplicacion import Acceso
from services.identidad.dominio import CODIGO_USADO_MISMA_CLAVE, CUENTA_BLOQUEADA, AuthError
from services.identidad.infraestructura import Supabase
from services.identidad.presentacion import crear_api, crear_router
from tests.servidor_e2e import GoogleDoble

ORIGIN = 'http://127.0.0.1:8000'
H = {'Origin': ORIGIN}


def test_descontar_con_intentos_simultaneos_resta_uno_y_conserva_la_ventana():
    acceso = Acceso(GoogleDoble(), reloj=lambda: 1000.0)
    tabla = {}
    primera = acceso._reservar(tabla, 'a', 5, 600, 'x')
    segunda = acceso._reservar(tabla, 'a', 5, 600, 'x')
    assert tabla['a'][0] == 2
    acceso._descontar(tabla, 'a', primera)    # el contador ya cambió: solo resta uno
    assert tabla['a'] == (1, 1600.0)
    acceso._descontar(tabla, 'a', segunda)    # queda <= 1: se borra
    assert 'a' not in tabla
    acceso._descontar(tabla, 'a', segunda)    # nada que descontar: no falla
    assert tabla == {}
    # Si nadie tocó el contador y había una ventana vigente anterior, se restaura exactamente.
    tabla['b'] = (2, 1500.0)
    reserva = acceso._reservar(tabla, 'b', 5, 600, 'x')
    acceso._descontar(tabla, 'b', reserva)
    assert tabla['b'] == (2, 1500.0)
    # Con tres reservas simultáneas, descontar la primera deja el contador en 2 (rama fallos > 1).
    tabla.clear()
    reservas = [acceso._reservar(tabla, 'c', 5, 600, 'x') for _ in range(3)]
    acceso._descontar(tabla, 'c', reservas[0])
    assert tabla['c'] == (2, 1600.0)


def test_cancelacion_durante_la_verificacion_devuelve_el_intento():
    class Cancelado(GoogleDoble):
        async def verificar_codigo(self, correo, codigo):
            raise asyncio.CancelledError()

        async def entrar_con_clave(self, correo, clave):
            raise asyncio.CancelledError()

    acceso = Acceso(Cancelado())
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(acceso.verificar_correo('a@b.pe', '123456'))
    assert acceso.fallos_codigo == {}
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(acceso.entrar('a@b.pe', 'clave1234'))
    assert acceso.fallos_clave == {}


def test_entrar_con_clave_vacia_o_enorme_y_cuenta_bloqueada():
    acceso = Acceso(GoogleDoble(), reloj=lambda: 1000.0)
    for clave in ('', None, 'x' * 73):
        with pytest.raises(AuthError) as e:
            asyncio.run(acceso.entrar('a@b.pe', clave))
        assert 'incorrectos' in e.value.mensaje
    acceso.fallos_clave['a@b.pe'] = (5, 1900.0)
    with pytest.raises(AuthError) as e:
        asyncio.run(acceso.entrar('a@b.pe', ''))
    assert e.value.mensaje == CUENTA_BLOQUEADA
    with pytest.raises(AuthError) as e:
        asyncio.run(acceso.entrar('a@b.pe', 'clave1234'))
    assert e.value.mensaje == CUENTA_BLOQUEADA


def test_enviar_recuperacion_no_lanza_ni_con_errores_inesperados(caplog):
    class Roto(GoogleDoble):
        async def recuperar(self, correo):
            raise RuntimeError('boom')

    with caplog.at_level('WARNING', logger='llegueya.identidad'):
        asyncio.run(Acceso(Roto()).enviar_recuperacion('a@b.pe'))
    assert 'RuntimeError' in caplog.text and 'boom' not in caplog.text


class CambioFalla(GoogleDoble):
    def __init__(self, mensaje, cierre_falla=False):
        super().__init__()
        self.mensaje, self.cierre_falla, self.cerradas = mensaje, cierre_falla, []
        self.recuperaciones['a@b.pe'] = '246810'
        self.cuentas['a@b.pe'] = ['clave1234', 'Ana']

    async def cambiar_clave(self, token, clave):
        raise AuthError(self.mensaje)

    async def cerrar_sesion(self, token):
        self.cerradas.append(token)
        if self.cierre_falla:
            raise RuntimeError('sin red')


@pytest.mark.parametrize('mensaje,cierre_falla,esperado', [
    ('La nueva clave debe ser distinta de la anterior.', False, CODIGO_USADO_MISMA_CLAVE),
    ('La nueva clave debe ser distinta de la anterior.', True, CODIGO_USADO_MISMA_CLAVE),
    ('La clave es muy débil.', False, 'El código ya se usó. La clave es muy débil. Pide uno nuevo'),
    (AuthError().mensaje, True, 'El código ya se usó. Pide uno nuevo'),
])
def test_cambio_de_clave_fallido_revoca_la_sesion_y_pide_otro_codigo(mensaje, cierre_falla, esperado):
    doble = CambioFalla(mensaje, cierre_falla)
    acceso = Acceso(doble)
    with pytest.raises(AuthError) as e:
        asyncio.run(acceso.confirmar_recuperacion('a@b.pe', '246810', 'nuevaClave9'))
    assert esperado in e.value.mensaje
    assert doble.cerradas == ['correo:a@b.pe']   # la sesión de recuperación se revocó siempre
    assert acceso.sesiones == {}                  # y no se abrió ninguna sesión


def test_supabase_refresca_y_filtra_avatares():
    vistos = []

    def handler(request):
        vistos.append((str(request.url), json.loads(request.content) if request.content else None))
        if request.url.path.endswith('/token'):
            return httpx.Response(200, json={'access_token': 'nuevo', 'expires_in': 3600, 'refresh_token': 'r2'})
        return httpx.Response(200, json={'id': 'u1', 'email': 'ANA@B.PE', 'user_metadata': {
            'name': 'Ana', 'picture': 'https://lh3.googleusercontent.com/a/foto'}})
    s = Supabase('https://demo.supabase.co', 'k', ORIGIN, httpx.MockTransport(handler))
    cred = asyncio.run(s.refrescar('r1'))
    assert (cred.token, cred.refresco) == ('nuevo', 'r2')
    assert vistos[0][0].endswith('/auth/v1/token?grant_type=refresh_token') and vistos[0][1] == {'refresh_token': 'r1'}
    usuario = asyncio.run(s.usuario('nuevo'))
    assert usuario.avatar == 'https://lh3.googleusercontent.com/a/foto' and usuario.correo == 'ana@b.pe'


def cliente(doble=None, limite=None):
    app = FastAPI()
    aplicar_seguridad(app, ORIGIN)
    app.include_router(crear_router(Acceso(doble or GoogleDoble()), ORIGIN, limite=limite or LimiteSimple(maximo=100, ventana=60)))
    return TestClient(app, base_url=ORIGIN)


def test_http_verificar_y_reenviar_rutas_de_error():
    class Limitado(GoogleDoble):
        modo = 'limite'

        async def reenviar_codigo(self, correo):
            if Limitado.modo == 'limite':
                raise AuthError('Ya te enviamos un código hace poco. Espera un minuto y vuelve a pedirlo.')
            raise AuthError()
    c = cliente(Limitado())
    assert c.post('/api/v1/auth/verificar', json={'correo': 'a@b.pe', 'codigo': '123456'}, headers=H).status_code == 401
    assert c.post('/api/v1/auth/verificar', json={'correo': 'a@b.pe', 'codigo': '12'}, headers=H).status_code == 422
    assert c.post('/api/v1/auth/reenviar', json={'correo': 'malo'}, headers=H).status_code == 422
    r = c.post('/api/v1/auth/reenviar', json={'correo': 'a@b.pe'}, headers=H)
    assert r.status_code == 400 and 'hace poco' in r.json()['detail']
    Limitado.modo = 'generico'   # el error genérico no revela si la cuenta existe: respuesta neutra
    r = c.post('/api/v1/auth/reenviar', json={'correo': 'a@b.pe'}, headers=H)
    assert r.status_code == 200 and 'pendiente de confirmar' in r.json()['detail']


def test_http_bloqueo_por_ip_y_errores_en_verificar_reenviar_y_confirmar():
    cuerpos = {'/api/v1/auth/verificar': {'correo': 'a@b.pe', 'codigo': '123456'},
               '/api/v1/auth/reenviar': {'correo': 'a@b.pe'},
               '/api/v1/auth/recuperar/confirmar': {'correo': 'a@b.pe', 'codigo': '123456', 'clave': 'nueva1234'}}
    for ruta, cuerpo in cuerpos.items():
        c = cliente(limite=LimiteSimple(maximo=1, ventana=60))
        c.post(ruta, json=cuerpo, headers=H)   # consume el único permiso
        assert c.post(ruta, json=cuerpo, headers=H).status_code == 429
    c = cliente()
    assert c.post('/api/v1/auth/recuperar/confirmar', json={'correo': 'a@b.pe', 'codigo': '123456', 'clave': 'debil'}, headers=H).status_code == 422
    assert c.post('/api/v1/auth/recuperar/confirmar', json={'correo': 'a@b.pe', 'codigo': '123456', 'clave': 'nueva1234'}, headers=H).status_code == 401


def test_crear_api_sin_web_no_monta_estaticos():
    c = TestClient(crear_api(Acceso(GoogleDoble()), ORIGIN, None), base_url=ORIGIN)
    assert c.get('/api/v1/health').status_code == 200
    assert c.get('/index.html').status_code == 404
