"""Registro con correo (personal o institucional), acceso con clave y recuperación."""
import asyncio
import json
import httpx
import pytest
from fastapi.testclient import TestClient
from services.compartido.limite import LimiteSimple
from services.gateway.composicion import crear_app
from services.identidad.aplicacion import Acceso, par_pkce
from services.identidad.dominio import (AuthError, DatosInvalidos, validar_clave, validar_codigo, validar_correo,
                                        validar_nombre)
from services.identidad.infraestructura import Supabase
from services.identidad.presentacion import crear_router
from tests.servidor_e2e import GoogleDoble

ORIGIN = 'http://127.0.0.1:8000'
H = {'Origin': ORIGIN}


def test_reglas_de_datos():
    assert validar_correo('  Cristian@UNSCH.edu.pe ') == 'cristian@unsch.edu.pe'
    for malo in ('', 'sin-arroba', 'a@b', 'a b@c.pe', None, 5):
        with pytest.raises(DatosInvalidos):
            validar_correo(malo)
    assert validar_clave('ayacucho2026') == 'ayacucho2026'
    for malo in ('corta1', 'solotexto', '12345678', 'x' * 73 + '1', None):
        with pytest.raises(DatosInvalidos):
            validar_clave(malo)
    assert validar_nombre(' Ana ') == 'Ana'
    for malo in ('', 'A', 'x' * 101, None):
        with pytest.raises(DatosInvalidos):
            validar_nombre(malo)


# ------------------------------------------------------------------ Adaptador Supabase (HTTP simulado)
def supabase(respuestas, vistos):
    def handler(request):
        cuerpo = json.loads(request.content) if request.content else None
        vistos.append((request.method, str(request.url), cuerpo, request.headers.get('authorization')))
        estado, datos = respuestas[request.url.path.rsplit('/', 1)[-1]]
        return httpx.Response(estado, json=datos)
    return Supabase('https://demo.supabase.co', 'sb_publishable_x', ORIGIN, httpx.MockTransport(handler))


def test_supabase_registro_con_y_sin_confirmacion():
    vistos = []
    s = supabase({'signup': (200, {'id': 'u'})}, vistos)
    assert asyncio.run(s.registrar('a@unsch.edu.pe', 'clave1234', 'Ana', 'reto')) is None
    metodo, url, cuerpo, _ = vistos[0]
    assert metodo == 'POST' and 'redirect_to=http%3A%2F%2F127.0.0.1%3A8000%2Fapi%2Fv1%2Fauth%2Fcallback' in url
    assert cuerpo == {'email': 'a@unsch.edu.pe', 'password': 'clave1234', 'data': {'full_name': 'Ana'},
                      'code_challenge': 'reto', 'code_challenge_method': 's256'}
    s = supabase({'signup': (200, {'access_token': 't', 'expires_in': 3600})}, [])
    assert asyncio.run(s.registrar('a@b.pe', 'clave1234', 'Ana', 'r')).token == 't'


@pytest.mark.parametrize('codigo,frase', [('user_already_exists', 'ya tiene una cuenta'), ('invalid_credentials', 'incorrectos'),
                                          ('email_not_confirmed', 'confirma tu correo'), ('over_email_send_rate_limit', 'muchos correos'),
                                          ('email_address_not_authorized', 'SMTP'), ('algo_nuevo', 'No pudimos completar')])
def test_supabase_traduce_errores(codigo, frase):
    s = supabase({'token': (400, {'error_code': codigo, 'msg': 'x'})}, [])
    with pytest.raises(AuthError) as e:
        asyncio.run(s.entrar_con_clave('a@b.pe', 'x'))
    assert frase in e.value.mensaje


def test_supabase_acceso_recuperacion_y_cambio_de_clave():
    vistos = []
    s = supabase({'token': (200, {'access_token': 't', 'expires_in': 60}), 'recover': (200, {}), 'user': (200, {'id': 'u'})}, vistos)
    assert asyncio.run(s.entrar_con_clave('a@b.pe', 'clave1234')).segundos == 60
    asyncio.run(s.recuperar('a@b.pe'))
    # Recuperación por código: sin redirect_to ni PKCE, solo el correo.
    assert vistos[1][1] == 'https://demo.supabase.co/auth/v1/recover' and vistos[1][2] == {'email': 'a@b.pe'}
    asyncio.run(s.cambiar_clave('tok', 'nueva1234'))
    assert vistos[2][0] == 'PUT' and vistos[2][2] == {'password': 'nueva1234'} and vistos[2][3] == 'Bearer tok'
    with pytest.raises(AuthError):
        asyncio.run(supabase({'token': (200, {'access_token': ''})}, []).entrar_con_clave('a@b.pe', 'x'))
    rota = Supabase('https://demo.supabase.co', 'k', ORIGIN, httpx.MockTransport(lambda r: httpx.Response(200, content=b'no-json')))
    with pytest.raises(AuthError):
        asyncio.run(rota.recuperar('a@b.pe'))

    def caida(request):
        raise httpx.ConnectError('sin red')
    with pytest.raises(AuthError) as e:
        asyncio.run(Supabase('https://demo.supabase.co', 'k', ORIGIN, httpx.MockTransport(caida)).recuperar('a@b.pe'))
    assert 'conectar' in e.value.mensaje


# ------------------------------------------------------------------ Casos de uso
class SinConfirmar(GoogleDoble):
    async def registrar(self, correo, clave, nombre, challenge):
        self.cuentas[correo] = [clave, nombre]
        return None   # Supabase pidió confirmar el correo


def test_casos_de_uso_de_cuentas():
    doble = GoogleDoble()
    acceso = Acceso(doble)
    estado, sesion = asyncio.run(acceso.registrar('ana@unsch.edu.pe', 'ayacucho2026', 'Ana Quispe'))
    assert estado == 'sesion' and asyncio.run(acceso.actual(sesion)).correo == 'ana@unsch.edu.pe'
    with pytest.raises(AuthError):
        asyncio.run(acceso.entrar('ana@unsch.edu.pe', 'otra1234'))
    with pytest.raises(AuthError):
        asyncio.run(acceso.entrar('ana@unsch.edu.pe', ''))
    asyncio.run(doble.cambiar_clave('correo:ana@unsch.edu.pe', 'nueva2026'))
    assert asyncio.run(acceso.entrar('ana@unsch.edu.pe', 'nueva2026'))
    assert acceso.reservar_recuperacion('ana@unsch.edu.pe') is True
    asyncio.run(acceso.enviar_recuperacion('ana@unsch.edu.pe'))
    assert doble.recuperaciones == {'ana@unsch.edu.pe': '246810'}
    usuario = asyncio.run(acceso.actual(sesion))
    acceso.suspender(usuario.id, 'falsa')
    with pytest.raises(AuthError) as e:
        asyncio.run(acceso.entrar('ana@unsch.edu.pe', 'nueva2026'))
    assert 'suspendida' in e.value.mensaje
    pendiente = Acceso(SinConfirmar())
    estado, flujo = asyncio.run(pendiente.registrar('luis@gmail.com', 'clave1234', 'Luis'))
    assert estado == 'confirmar' and flujo in pendiente.flujos
    v, c = par_pkce()
    assert len(v) > 40 and len(c) == 43


# ------------------------------------------------------------------ HTTP
@pytest.fixture
def web(tmp_path, monkeypatch):
    monkeypatch.setenv('COMUNIDAD_FOTOS_DIR', str(tmp_path))
    doble = GoogleDoble()
    c = TestClient(crear_app((ORIGIN, Acceso(doble))), base_url=ORIGIN, follow_redirects=False)
    c.doble = doble
    return c


def test_http_registro_entrar_y_salir(web):
    salud = web.get('/api/v1/health').json()
    assert salud['metodos'] == {'google': True, 'correo': True}
    assert web.post('/api/v1/auth/registro', json={'nombre': 'A', 'correo': 'x', 'clave': 'x'}, headers=H).status_code == 422
    r = web.post('/api/v1/auth/registro', json={'nombre': 'Cristian', 'correo': 'cristian@unsch.edu.pe', 'clave': 'ayacucho2026'}, headers=H)
    assert r.json()['estado'] == 'sesion' and 'Path=/api' in r.headers['set-cookie']
    yo = web.get('/api/v1/auth/me').json()
    assert yo['correo'] == 'cristian@unsch.edu.pe' and yo['nombre'] == 'Cristian'
    duplicado = web.post('/api/v1/auth/registro', json={'nombre': 'Otro', 'correo': 'cristian@unsch.edu.pe', 'clave': 'ayacucho2026'}, headers=H)
    assert duplicado.status_code == 409 and 'ya tiene una cuenta' in duplicado.json()['detail']
    assert web.post('/api/v1/auth/clave', json={'clave': 'nuevaClave1'}, headers=H).status_code in (404, 405)   # la clave solo cambia con código
    web.post('/api/v1/auth/logout', headers=H)
    web.cookies.clear()
    malo = web.post('/api/v1/auth/entrar', json={'correo': 'cristian@unsch.edu.pe', 'clave': 'otraClave1'}, headers=H)
    assert malo.status_code == 401 and malo.json()['detail'] == 'Correo o clave incorrectos.'
    assert web.post('/api/v1/auth/entrar', json={'correo': 'no-es-correo', 'clave': 'x'}, headers=H).status_code == 422
    assert web.post('/api/v1/auth/entrar', json={'correo': 'cristian@unsch.edu.pe', 'clave': 'ayacucho2026'}, headers=H).json()['estado'] == 'sesion'
    assert web.get('/api/v1/auth/me').status_code == 200


def test_http_recuperar_no_revela_si_existe_la_cuenta(web):
    web.post('/api/v1/auth/registro', json={'nombre': 'Ana', 'correo': 'ana@gmail.com', 'clave': 'ayacucho2026'}, headers=H)
    si = web.post('/api/v1/auth/recuperar', json={'correo': 'ana@gmail.com'}, headers=H)
    no = web.post('/api/v1/auth/recuperar', json={'correo': 'nadie@gmail.com'}, headers=H)
    assert si.json() == no.json() and si.status_code == no.status_code == 200
    assert 'código de 6 dígitos' in si.json()['detail'] and 'set-cookie' not in si.headers
    assert web.post('/api/v1/auth/recuperar', json={'correo': 'malo'}, headers=H).status_code == 422
    assert web.get('/api/v1/auth/recuperacion?code=x').status_code in (404, 405)   # el flujo por enlace ya no existe


def test_http_recuperar_misma_respuesta_y_envio_unico_en_65_segundos(tmp_path, monkeypatch):
    monkeypatch.setenv('COMUNIDAD_FOTOS_DIR', str(tmp_path))
    envios = []
    reloj = [1000.0]

    class Contador(GoogleDoble):
        async def recuperar(self, correo):
            envios.append(correo)
            await super().recuperar(correo)

        async def entrar_con_clave(self, correo, clave):
            raise AuthError()
    acceso = Acceso(Contador(), reloj=lambda: reloj[0])
    c = TestClient(crear_app((ORIGIN, acceso)), base_url=ORIGIN)
    asyncio.run(acceso.registrar('ana@gmail.com', 'ayacucho2026', 'Ana'))
    pedir = lambda correo: c.post('/api/v1/auth/recuperar', json={'correo': correo}, headers=H)
    existe, no_existe = pedir('ana@gmail.com'), pedir('nadie@gmail.com')
    en_enfriamiento = pedir('Ana@Gmail.com ')   # mismo correo normalizado, antes de 65 s
    assert existe.status_code == no_existe.status_code == en_enfriamiento.status_code == 200
    assert existe.json() == no_existe.json() == en_enfriamiento.json()
    assert envios == ['ana@gmail.com', 'nadie@gmail.com']   # Supabase se llamó una sola vez por correo
    reloj[0] += 64
    assert pedir('ana@gmail.com').json() == existe.json() and envios.count('ana@gmail.com') == 1   # aún en enfriamiento
    reloj[0] += 2
    assert pedir('ana@gmail.com').json() == existe.json()
    assert envios.count('ana@gmail.com') == 2   # pasado el minuto vuelve a enviar


def test_envio_de_recuperacion_en_segundo_plano_registra_solo_el_codigo_de_error(caplog):
    class Falla(GoogleDoble):
        async def recuperar(self, correo):
            raise AuthError('Se enviaron muchos correos seguidos. Espera unos minutos y vuelve a intentarlo.')
    acceso = Acceso(Falla())
    with caplog.at_level('WARNING', logger='llegueya.identidad'):
        asyncio.run(acceso.enviar_recuperacion('secreto@gmail.com'))
    assert 'muchos correos' in caplog.text and 'secreto@gmail.com' not in caplog.text


def test_http_recuperar_con_codigo_cambia_la_clave_y_abre_sesion(web):
    web.post('/api/v1/auth/registro', json={'nombre': 'Ana', 'correo': 'ana@gmail.com', 'clave': 'ayacucho2026'}, headers=H)
    web.post('/api/v1/auth/logout', headers=H)
    web.cookies.clear()
    web.post('/api/v1/auth/recuperar', json={'correo': 'ana@gmail.com'}, headers=H)
    assert web.doble.recuperaciones == {'ana@gmail.com': '246810'}   # el envío de fondo terminó
    datos = {'correo': 'ana@gmail.com', 'codigo': '246810', 'clave': 'nuevaClave9'}
    # Formato inválido: 422 antes de gastar el código.
    for malo in ({'codigo': '12345'}, {'codigo': 'abcdef'}, {'clave': 'corta'}, {'clave': 'sololetras'}, {'correo': 'x'}):
        assert web.post('/api/v1/auth/recuperar/confirmar', json={**datos, **malo}, headers=H).status_code == 422
    assert web.doble.recuperaciones == {'ana@gmail.com': '246810'}
    r = web.post('/api/v1/auth/recuperar/confirmar', json={**datos, 'codigo': '000000'}, headers=H)
    assert r.status_code == 401 and 'no es correcto' in r.json()['detail'] and 'ly_session' not in r.headers.get('set-cookie', '')
    r = web.post('/api/v1/auth/recuperar/confirmar', json=datos, headers=H)
    assert r.status_code == 200 and r.json() == {'estado': 'sesion'}
    assert 'ly_session=' in r.headers['set-cookie'] and 'HttpOnly' in r.headers['set-cookie']
    assert 'token' not in r.text.lower() and 'access' not in r.text.lower()
    assert web.get('/api/v1/auth/me').json()['correo'] == 'ana@gmail.com'
    web.cookies.clear()
    assert web.post('/api/v1/auth/entrar', json={'correo': 'ana@gmail.com', 'clave': 'nuevaClave9'}, headers=H).status_code == 200
    assert web.doble.recuperaciones == {}   # el código sirve una sola vez


def test_caso_de_uso_recuperacion_bloquea_tras_5_codigos_malos_y_valida_antes_de_supabase():
    class Espia(GoogleDoble):
        llamadas = 0

        async def verificar_recuperacion(self, correo, codigo):
            Espia.llamadas += 1
            return await super().verificar_recuperacion(correo, codigo)

    doble = Espia()
    acceso = Acceso(doble)
    asyncio.run(acceso.registrar('ana@gmail.com', 'ayacucho2026', 'Ana'))
    asyncio.run(acceso.enviar_recuperacion('ana@gmail.com'))
    for codigo, clave in (('12345', 'nuevaClave9'), ('246810', 'debil')):
        with pytest.raises(DatosInvalidos):
            asyncio.run(acceso.confirmar_recuperacion('ana@gmail.com', codigo, clave))
    assert Espia.llamadas == 0   # nada llegó a Supabase
    for _ in range(5):
        with pytest.raises(AuthError):
            asyncio.run(acceso.confirmar_recuperacion('ana@gmail.com', '111111', 'nuevaClave9'))
    with pytest.raises(AuthError) as e:
        asyncio.run(acceso.confirmar_recuperacion('ana@gmail.com', '246810', 'nuevaClave9'))   # ni el código bueno
    assert 'Demasiados códigos' in e.value.mensaje and Espia.llamadas == 5
    assert e.value.estado_http == 429
    # El contador es propio: no afecta a la verificación del registro.
    assert 'ana@gmail.com' not in acceso.fallos_codigo
    assert validar_codigo(' 246 810 ') == '246810'
    for malo in ('1234567', '12345', 'abcdef', None):   # una sola regla: 6 dígitos exactos, también en el registro
        with pytest.raises(DatosInvalidos):
            validar_codigo(malo)


def test_supabase_recuperacion_por_codigo_verifica_y_cambia_la_clave():
    vistos = []
    s = supabase({'verify': (200, {'access_token': 'tok-rec', 'expires_in': 3600, 'refresh_token': 'r'}), 'user': (200, {})}, vistos)
    acceso = Acceso(s)

    async def flujo():
        credencial = await s.verificar_recuperacion('a@b.pe', '246810')
        await s.cambiar_clave(credencial.token, 'nueva1234')
    asyncio.run(flujo())
    assert vistos[0][2] == {'type': 'recovery', 'email': 'a@b.pe', 'token': '246810'} and vistos[0][1].endswith('/auth/v1/verify')
    assert vistos[1][0] == 'PUT' and vistos[1][3] == 'Bearer tok-rec' and vistos[1][2] == {'password': 'nueva1234'}
    assert acceso.sesiones == {}


@pytest.mark.parametrize('codigo,frase', [('otp_expired', 'no es correcto o ya venció'), ('same_password', 'distinta de la anterior')])
def test_supabase_recuperacion_traduce_errores_y_no_deja_sesion(codigo, frase):
    respuestas = {'verify': (200, {'access_token': 't', 'expires_in': 3600}), 'user': (200, {}), 'logout': (204, {})}
    if codigo == 'otp_expired':
        respuestas['verify'] = (403, {'error_code': codigo})
    else:
        respuestas['user'] = (422, {'error_code': codigo})
    vistos = []
    acceso = Acceso(supabase(respuestas, vistos))
    with pytest.raises(AuthError) as e:
        asyncio.run(acceso.confirmar_recuperacion('a@b.pe', '246810', 'nueva1234'))
    assert frase in e.value.mensaje
    assert acceso.sesiones == {}
    if codigo == 'same_password':
        # El código ya se gastó: la sesión de recuperación se revoca y el intento no cuenta como código inválido.
        assert e.value.mensaje == 'El código ya se usó. Pide uno nuevo y elige una clave distinta de la anterior.'
        assert vistos[-1][0] == 'POST' and vistos[-1][1].endswith('/auth/v1/logout?scope=local') and vistos[-1][3] == 'Bearer t'
        assert acceso.fallos_codigo == {}


def test_errores_de_limite_o_de_red_no_cuentan_como_codigo_invalido():
    # over_request_rate_limit (30 por 5 min por IP del backend) y las caídas no gastan los 5 intentos del usuario.
    for respuesta in ((429, {'error_code': 'over_request_rate_limit'}), (500, {'msg': 'boom'})):
        for caso in ('registro', 'recuperacion'):
            acceso = Acceso(supabase({'verify': respuesta}, []))
            for _ in range(8):
                with pytest.raises(AuthError) as e:
                    if caso == 'registro':
                        asyncio.run(acceso.verificar_correo('a@b.pe', '123456'))
                    else:
                        asyncio.run(acceso.confirmar_recuperacion('a@b.pe', '123456', 'nueva1234'))
                assert 'Demasiados códigos' not in e.value.mensaje
            assert acceso.fallos_codigo == {}

    def caida(request):
        raise httpx.ConnectError('sin red')
    acceso = Acceso(Supabase('https://demo.supabase.co', 'k', ORIGIN, httpx.MockTransport(caida)))
    for _ in range(7):
        with pytest.raises(AuthError):
            asyncio.run(acceso.verificar_correo('a@b.pe', '123456'))
    assert acceso.fallos_codigo == {}
    # El código vencido o incorrecto sí cuenta, en el registro igual que en la recuperación.
    acceso = Acceso(supabase({'verify': (403, {'error_code': 'otp_expired'})}, []))
    for _ in range(5):
        with pytest.raises(AuthError):
            asyncio.run(acceso.verificar_correo('a@b.pe', '123456'))
    with pytest.raises(AuthError) as e:
        asyncio.run(acceso.verificar_correo('a@b.pe', '123456'))
    assert 'Demasiados códigos' in e.value.mensaje


def test_error_que_no_cuenta_restaura_la_ventana_de_bloqueo_anterior():
    reloj = [1000.0]
    modo = ['mal']

    class Doble(GoogleDoble):
        async def verificar_codigo(self, correo, codigo):
            if modo[0] == 'mal':
                raise AuthError('El código no es correcto o ya venció. Revísalo o pide uno nuevo.')
            raise AuthError('Demasiados intentos. Espera unos minutos.')
    acceso = Acceso(Doble(), reloj=lambda: reloj[0])
    with pytest.raises(AuthError):
        asyncio.run(acceso.verificar_correo('a@b.pe', '111111'))
    previo = acceso.fallos_codigo['a@b.pe']
    assert previo == (1, 1600.0)
    reloj[0] += 300
    modo[0] = 'limite'
    with pytest.raises(AuthError):
        asyncio.run(acceso.verificar_correo('a@b.pe', '222222'))
    assert acceso.fallos_codigo['a@b.pe'] == previo   # la ventana no se alargó


def test_intentos_simultaneos_no_superan_el_limite():
    llamadas = []

    class Lento(GoogleDoble):
        async def verificar_codigo(self, correo, codigo):
            llamadas.append(codigo)
            await asyncio.sleep(0.01)
            raise AuthError('El código no es correcto o ya venció. Revísalo o pide uno nuevo.')

        async def entrar_con_clave(self, correo, clave):
            llamadas.append(clave)
            await asyncio.sleep(0.01)
            raise AuthError('Correo o clave incorrectos.')

    async def rafaga(f):
        return await asyncio.gather(*[f(i) for i in range(20)], return_exceptions=True)

    acceso = Acceso(Lento())
    asyncio.run(rafaga(lambda i: acceso.verificar_correo('a@b.pe', f'{i:06d}')))
    assert len(llamadas) == 5   # los otros 15 ni llegaron a Supabase
    llamadas.clear()
    asyncio.run(rafaga(lambda i: acceso.entrar('b@b.pe', f'clave{i:04d}')))
    assert len(llamadas) == 5


def test_http_limites_y_errores_de_envio(tmp_path, monkeypatch):
    from fastapi import FastAPI
    from services.compartido.seguridad import aplicar_seguridad

    class EnvioLimitado(GoogleDoble):
        async def recuperar(self, correo):
            raise AuthError('Se enviaron muchos correos seguidos. Espera unos minutos y vuelve a intentarlo.')

        async def entrar_con_clave(self, correo, clave):
            raise AuthError()

    app = FastAPI()
    aplicar_seguridad(app, ORIGIN)
    app.include_router(crear_router(Acceso(EnvioLimitado()), ORIGIN, limite=LimiteSimple(maximo=3, ventana=60)))
    c = TestClient(app, base_url=ORIGIN)
    # El envío falla en segundo plano (límite de correos), pero la respuesta es la neutra de siempre.
    r = c.post('/api/v1/auth/recuperar', json={'correo': 'a@b.pe'}, headers=H)
    assert r.status_code == 200 and 'código de 6 dígitos' in r.json()['detail']
    for _ in range(2):
        assert c.post('/api/v1/auth/entrar', json={'correo': 'a@b.pe', 'clave': 'x1234567'}, headers=H).status_code == 400
    assert c.post('/api/v1/auth/entrar', json={'correo': 'a@b.pe', 'clave': 'x1234567'}, headers=H).status_code == 429
    sin = FastAPI()
    sin.include_router(crear_router(None, ORIGIN))
    s = TestClient(sin, base_url=ORIGIN)
    assert s.post('/api/v1/auth/registro', json={'nombre': 'Ana', 'correo': 'a@b.pe', 'clave': 'clave1234'}).status_code == 503
    assert s.post('/api/v1/auth/recuperar', json={'correo': 'a@b.pe'}).status_code == 503
    assert s.get('/api/v1/health').json()['metodos'] == {'google': False, 'correo': False}


def test_http_registro_pendiente_de_confirmacion(tmp_path, monkeypatch):
    monkeypatch.setenv('COMUNIDAD_FOTOS_DIR', str(tmp_path))
    c = TestClient(crear_app((ORIGIN, Acceso(SinConfirmar()))), base_url=ORIGIN)
    r = c.post('/api/v1/auth/registro', json={'nombre': 'Luis', 'correo': 'luis@unsch.edu.pe', 'clave': 'clave1234'}, headers=H)
    assert r.json()['estado'] == 'confirmar' and 'ly_flow' in r.headers['set-cookie']
    assert c.get('/api/v1/auth/me').status_code == 401


def test_cuenta_suspendida_vuelve_con_aviso(tmp_path, monkeypatch):
    monkeypatch.setenv('COMUNIDAD_FOTOS_DIR', str(tmp_path))
    acceso = Acceso(GoogleDoble())
    c = TestClient(crear_app((ORIGIN, acceso)), base_url=ORIGIN, follow_redirects=False)
    acceso.suspender('00000000-0000-4000-8000-0000000000e2', 'Cuenta falsa')
    r = c.post('/api/v1/auth/google', headers=H)
    assert c.get(r.headers['location']).headers['location'] == '/?estado=suspendida'
