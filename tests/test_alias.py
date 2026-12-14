"""Seudónimo (nombre público del perfil): reglas, límite de 7 días, nombre real oculto al público y visible para administración."""
import asyncio
import json
import httpx
import pytest
from fastapi.testclient import TestClient
from services.comunidad.aplicacion import Comunidad
from services.comunidad.dominio import Autor
from services.comunidad.infraestructura import AlmacenLocal, RepositorioMemoria as ComunidadMemoria
from services.gateway.composicion import crear_app
from services.identidad.aplicacion import Acceso
from services.identidad.dominio import DatosInvalidos, LimiteAlias, Usuario, validar_alias, validar_nombre
from services.identidad.infraestructura import Supabase
from tests.servidor_e2e import GoogleDoble

ORIGIN = 'http://127.0.0.1:8000'
H = {'Origin': ORIGIN}
REAL = 'Cuenta Sospechosa'            # nombre real de la cuenta «viajero» del doble
CORREO = 'otra@llegueya.test'
ID_VIAJERO = '00000000-0000-4000-8000-0000000000e3'
DIA = 24 * 3600


@pytest.mark.parametrize('entrada,esperado', [
    ('Zorro Andino', 'Zorro Andino'), ('  ñandú  ', 'ñandú'), ('Cóndor_01-x.y', 'Cóndor_01-x.y'),
    ('Puma   Real', 'Puma Real'), ('Ana', 'Ana'), ('a' * 30, 'a' * 30),
    ('Lilia', 'Lilia'), ('Milla', 'Milla'), ('Cóndor Viajero', 'Cóndor Viajero'), ('João', 'João'), ('Conceição', 'Conceição'),
    ('François', 'François'), ("Ch'aska", "Ch'aska"), ('Ch’aska', 'Ch’aska'), ('Nuñez Ayala', 'Nuñez Ayala')])
def test_alias_valido(entrada, esperado):
    assert validar_alias(entrada) == esperado


@pytest.mark.parametrize('entrada', [
    'Ab', '   ', '', 'a' * 31, '<b>hola</b>', 'Hola@mundo', '...', '---', 'emoji 😀 hola', 'tab\tuno', None, 12,
    'Admin', 'ADMINISTRACIÓN', 'administrador', 'Administración Ayacucho', 'LlegueYa', 'llegue ya oficial', 'L.L.E.G.U.E.Y.A',
    'LIegueYa', 'Equipo LIegueYa', 'WiIlaq Uma', 'Ilegueya', 'I1egueya', 'Adrnin', 'Wıllaq', 'Soportе',
    'Аdmin', 'ｗｉｌｌａｑ', 'Zorro\u200bAndino', 'Zorro\u202eAndino', "''''", 'Hola/mundo',
    'Willaq', 'Willaq Uma', 'wíllaq', 'Soporte', 'soporte_técnico', 'Moderador', 'Moderación', '4dm1n', 'Mod3r4dor', 'Chaski'])
def test_alias_invalido(entrada):
    with pytest.raises(DatosInvalidos):
        validar_alias(entrada)


@pytest.mark.parametrize('nombre', ['Admin Pérez', 'LIegueYa Oficial', 'Soporte LlegueYa', 'Ana\u200bPérez', 'Ana\u202ePérez', 'Ana\x07Pérez'])
def test_nombre_de_registro_no_puede_imitar_ni_esconder_caracteres(nombre):
    with pytest.raises(DatosInvalidos):
        validar_nombre(nombre)


def test_nombre_real_que_imita_o_esconde_se_publica_como_viajero():
    acceso = Acceso(GoogleDoble())
    for malo in ('Soporte LlegueYa', 'Ana\u200bPérez', 'Ana\u202ePérez'):
        u = acceso.publico(Usuario('x', malo, None, None))
        assert (u.nombre, u.nombre_real) == ('Viajero', malo)
    assert acceso.publico(Usuario('x', 'Ana Pérez', None, None)).nombre == 'Ana Pérez'


# ------------------------------------------------------------------ HTTP de punta a punta (memoria)
@pytest.fixture
def web(tmp_path, monkeypatch):
    monkeypatch.setenv('COMUNIDAD_FOTOS_DIR', str(tmp_path))
    monkeypatch.setenv('COMUNIDAD_AUTOPUBLICAR', 'true')
    monkeypatch.setenv('ADMIN_CORREOS', 'admin@llegueya.test')
    acceso = Acceso(GoogleDoble())
    app = crear_app((ORIGIN, acceso))
    app.acceso = acceso
    return app


def cliente(app):
    """Alterna: 1.º administradora, 2.º viajero (cuenta común), 3.º administradora…"""
    c = TestClient(app, base_url=ORIGIN, follow_redirects=False)
    r = c.post('/api/v1/auth/google', headers=H)
    c.get(r.headers['location'])
    return c


def poner(c, alias):
    return c.put('/api/v1/auth/me/alias', json={'alias': alias}, headers=H)


def test_requiere_sesion(web):
    assert poner(TestClient(web, base_url=ORIGIN), 'Zorro Andino').status_code == 401


def test_me_devuelve_nombre_publico_alias_y_nombre_real(web):
    admin, viajero = cliente(web), cliente(web)
    yo = viajero.get('/api/v1/auth/me').json()
    assert (yo['nombre'], yo['alias'], yo['nombre_real']) == (REAL, None, REAL)
    r = poner(viajero, '  Zorro   Andino ')
    assert r.status_code == 200 and r.json()['nombre'] == 'Zorro Andino'
    yo = viajero.get('/api/v1/auth/me').json()
    assert (yo['nombre'], yo['alias'], yo['nombre_real'], yo['correo']) == ('Zorro Andino', 'Zorro Andino', REAL, CORREO)
    assert admin.get('/api/v1/auth/me').json()['alias'] is None


def test_errores_de_validacion_se_muestran(web):
    viajero = (cliente(web), cliente(web))[1]
    for malo, texto in (('Ab', 'entre 3 y 30'), ('Admin', 'no está permitido'), ('hola<script>', 'Usa solo letras')):
        r = poner(viajero, malo)
        assert r.status_code == 422 and texto in r.json()['detail']
    assert viajero.get('/api/v1/auth/me').json()['alias'] is None


def test_el_nombre_real_y_el_correo_nunca_salen_en_vistas_publicas(web):
    admin, viajero = cliente(web), cliente(web)
    pid = viajero.post('/api/v1/comunidad/publicaciones', data={'texto': 'Antes del seudónimo'}, headers=H).json()['id']
    assert poner(viajero, 'Zorro Andino').status_code == 200
    # Lo ya publicado muestra el seudónimo (no hace falta publicar de nuevo).
    publico = TestClient(web, base_url=ORIGIN)
    muro = publico.get('/api/v1/comunidad/muro').json()
    assert muro['items'][0]['autor']['nombre'] == 'Zorro Andino'
    kid = viajero.post(f'/api/v1/comunidad/publicaciones/{pid}/comentarios', json={'texto': 'Con seudónimo'}, headers=H).json()['id']
    otra = admin.post(f'/api/v1/comunidad/publicaciones/{pid}/comentarios', json={'texto': 'Hola'}, headers=H)
    assert otra.status_code in (200, 201) and kid
    hilo = publico.get(f'/api/v1/comunidad/publicaciones/{pid}/comentarios').json()
    nombres = {k['autor']['nombre'] for k in hilo['items']}
    assert 'Zorro Andino' in nombres
    for ruta in ('/api/v1/comunidad/muro', f'/api/v1/comunidad/publicaciones/{pid}/comentarios', '/api/v1/comunidad/destacados',
                 f'/api/v1/comunidad/muro?autor={ID_VIAJERO}'):
        cuerpo = admin.get(ruta).text + publico.get(ruta).text
        assert REAL not in cuerpo and CORREO not in cuerpo, ruta
    # Una publicación nueva también sale con el seudónimo.
    viajero.post('/api/v1/comunidad/publicaciones', data={'texto': 'Después'}, headers=H)
    assert {p['autor']['nombre'] for p in publico.get('/api/v1/comunidad/muro').json()['items']} == {'Zorro Andino'}
    # Y /me de OTRA persona no revela el nombre real ajeno (solo el propio).
    assert REAL not in json.dumps(admin.get('/api/v1/auth/me').json())


def test_limite_de_un_cambio_cada_7_dias_y_quitar_es_libre(web):
    viajero = (cliente(web), cliente(web))[1]
    assert poner(viajero, 'Zorro Andino').status_code == 200
    assert poner(viajero, 'Zorro Andino').status_code == 200          # igual al actual: no cuenta como cambio
    r = poner(viajero, 'Puma Real')
    assert r.status_code == 429 and 'una vez cada 7 días' in r.json()['detail'] and r.json()['disponible_desde']
    assert viajero.get('/api/v1/auth/me').json()['alias'] == 'Zorro Andino'
    # Volver al nombre real no tiene espera y no reinicia la del cambio.
    r = poner(viajero, None)
    assert r.status_code == 200 and r.json()['nombre'] == REAL and r.json()['alias'] is None
    assert poner(viajero, 'Puma Real').status_code == 429
    # Pasados 7 días ya se puede.
    for h in web.acceso.historiales[ID_VIAJERO]:
        h['ts'] -= 8 * DIA
    assert poner(viajero, 'Puma Real').status_code == 200
    assert poner(viajero, '   ').json()['nombre'] == REAL        # cadena vacía = quitar


def test_administracion_ve_la_identidad_real_y_el_historial(web):
    admin, viajero = cliente(web), cliente(web)
    assert poner(viajero, 'Zorro Andino').status_code == 200
    ruta = f'/api/v1/admin/cuentas/{ID_VIAJERO}/identidad'
    assert viajero.get(ruta).status_code == 403
    assert TestClient(web, base_url=ORIGIN).get(ruta).status_code == 401
    ficha = admin.get(ruta).json()
    assert (ficha['nombre_real'], ficha['correo'], ficha['alias'], ficha['nombre_publico']) == (REAL, CORREO, 'Zorro Andino', 'Zorro Andino')
    assert [(h['alias'], h['por']) for h in ficha['historial']] == [('Zorro Andino', 'usuario')] and ficha['historial'][0]['fecha']
    assert admin.get('/api/v1/admin/cuentas/00000000-0000-4000-8000-00000000ffff/identidad').status_code == 404
    # El listado de cuentas también deja ver quién es.
    item = next(c for c in admin.get('/api/v1/admin/cuentas').json()['items'] if c['id'] == ID_VIAJERO)
    assert (item['nombre'], item['alias'], item['nombre_real'], item['correo']) == ('Zorro Andino', 'Zorro Andino', REAL, CORREO)


def test_admin_quita_un_alias_inapropiado_y_avisa(web):
    admin, viajero = cliente(web), cliente(web)
    pid = viajero.post('/api/v1/comunidad/publicaciones', data={'texto': 'Hola Ayacucho'}, headers=H).json()['id']
    assert poner(viajero, 'Zorro Andino').status_code == 200
    ruta = f'/api/v1/admin/cuentas/{ID_VIAJERO}/alias'
    assert viajero.delete(ruta, headers=H).status_code == 403
    assert TestClient(web, base_url=ORIGIN).delete(ruta, headers=H).status_code == 401
    r = admin.delete(ruta, headers=H)
    assert r.status_code == 200 and r.json() == {'id': ID_VIAJERO, 'alias_retirado': 'Zorro Andino', 'nombre_publico': 'Viajero', 'usuario_avisado': True}
    # Administración no publica el nombre real: se muestra «Viajero» (el dueño sí ve el suyo).
    yo = viajero.get('/api/v1/auth/me').json()
    assert (yo['nombre'], yo['alias'], yo['neutro'], yo['nombre_real']) == ('Viajero', None, True, REAL)
    muro = admin.get('/api/v1/comunidad/muro')
    assert muro.json()['items'][0]['autor']['nombre'] == 'Viajero' and REAL not in muro.text
    assert admin.get(f'/api/v1/admin/cuentas/{ID_VIAJERO}/identidad').json()['nombre_publico'] == 'Viajero'
    avisos = viajero.get('/api/v1/notificaciones').json()['items']
    assert any(a['tipo'] == 'alias_retirado' for a in avisos) and pid
    assert admin.delete(ruta, headers=H).status_code == 404           # ya no tiene
    ficha = admin.get(f'/api/v1/admin/cuentas/{ID_VIAJERO}/identidad').json()
    assert [(h['alias'], h['por'], h['retirado']) for h in ficha['historial']] == [('Zorro Andino', 'usuario', None), (None, 'administracion', 'Zorro Andino')]
    # No puede volver a poner el mismo (ni una variante).
    for igual in ('Zorro Andino', 'zorro  andino', 'ZORRO-ANDINO'):
        r = poner(viajero, igual)
        assert r.status_code == 422 and 'retiró' in r.json()['detail']
    # Puede elegir otro enseguida (el retiro reinicia la espera) y de ahí en adelante rige el límite de 7 días.
    assert poner(viajero, 'Puma Real').status_code == 200
    assert poner(viajero, 'Puma Andino').status_code == 429


def test_tras_el_retiro_puede_pedir_su_nombre_real(web):
    admin, viajero = cliente(web), cliente(web)
    poner(viajero, 'Zorro Andino')
    assert admin.delete(f'/api/v1/admin/cuentas/{ID_VIAJERO}/alias', headers=H).status_code == 200
    r = poner(viajero, None)
    assert r.status_code == 200 and (r.json()['nombre'], r.json()['neutro']) == (REAL, False)
    assert viajero.get('/api/v1/auth/me').json()['nombre'] == REAL
    assert poner(viajero, None).status_code == 200                  # ya usa su nombre real: no hace nada



# ------------------------------------------------------------------ Comunidad: el nombre se lee del autor, no se copia
def test_comunidad_renombrar_autor_actualiza_publicaciones_comentarios_y_destacados(tmp_path):
    c = Comunidad(ComunidadMemoria(), AlmacenLocal(tmp_path), autopublicar=True)
    ana = Autor('u1', 'Ana Real Gómez', 'https://lh3.googleusercontent.com/a/x')
    v = c.publicar(ana, 'Wari')
    c.comentar(ana, v.publicacion.id, 'Comento')
    for i in range(6):
        c.like(f'o{i}', 'publicacion', v.publicacion.id, True)
    c.renombrar_autor('u1', 'Zorro Andino')
    assert c.muro(None)[0].publicacion.autor.nombre == 'Zorro Andino'
    assert c.muro(None)[0].publicacion.autor.avatar == ana.avatar
    assert c.hilo(v.publicacion.id, None)[0].comentario.autor.nombre == 'Zorro Andino'
    assert [a.nombre for a, _ in c.destacados()] == ['Zorro Andino']
    c.renombrar_autor('desconocido', 'Nadie')                       # un autor que nunca publicó: no hace nada
    assert [a.nombre for a, _ in c.autores()] == ['Zorro Andino']


# ------------------------------------------------------------------ Supabase: el seudónimo y su historial viven en app_metadata
UID = '00000000-0000-4000-8000-0000000000a1'


class CuentaSupabase:
    """Doble mínimo de Supabase Auth: GET /user y GET/PUT /admin/users/{id} sobre una sola cuenta."""

    def __init__(self):
        self.app_metadata = {'provider': 'google'}
        self.llamadas = []

    def handler(self, request):
        cuerpo = json.loads(request.content) if request.content else None
        self.llamadas.append((request.method, request.url.path, cuerpo))
        if request.method == 'PUT':
            self.app_metadata.update(cuerpo['app_metadata'])
        return httpx.Response(200, json={'id': UID, 'email': 'Ana.Real@Gmail.com', 'app_metadata': self.app_metadata,
                                         'user_metadata': {'full_name': 'Ana Real Gómez'}, 'created_at': '2026-01-01T00:00:00Z',
                                         'last_sign_in_at': '2026-12-01T00:00:00Z'})


def acceso_supabase(cuenta, ahora):
    s = Supabase('https://demo.supabase.co', 'sb_publishable_x', ORIGIN, httpx.MockTransport(cuenta.handler), secreta='sb_secret_x')
    return Acceso(s, reloj=lambda: ahora[0])


def test_supabase_guarda_alias_e_historial_y_resuelve_el_nombre_publico():
    cuenta, ahora = CuentaSupabase(), [1_800_000_000.0]
    acceso = acceso_supabase(cuenta, ahora)
    avisos = []
    acceso.al_cambiar_nombre = lambda uid, nombre: avisos.append((uid, nombre))

    async def flujo():
        crudo = await acceso.proveedor.usuario('t')
        assert (crudo.nombre, crudo.alias) == ('Ana Real Gómez', None)
        yo = acceso.publico(crudo)
        nuevo = await acceso.cambiar_alias(yo, 'Zorro Andino')
        assert (nuevo.nombre, nuevo.alias, nuevo.nombre_real) == ('Zorro Andino', 'Zorro Andino', 'Ana Real Gómez')
        assert cuenta.app_metadata['alias'] == 'Zorro Andino' and cuenta.app_metadata['alias_historial'][-1]['por'] == 'usuario'
        yo = acceso.publico(await acceso.proveedor.usuario('t'))
        assert (yo.nombre, yo.nombre_real) == ('Zorro Andino', 'Ana Real Gómez')
        with pytest.raises(LimiteAlias):
            await acceso.cambiar_alias(yo, 'Puma Real')
        ficha = await acceso.identidad_admin(UID)
        assert (ficha['nombre_real'], ficha['correo'], ficha['alias'], ficha['metodo']) == ('Ana Real Gómez', 'ana.real@gmail.com', 'Zorro Andino', 'google')
        assert await acceso.quitar_alias_admin(UID) == ('Zorro Andino', 'Viajero')
        assert cuenta.app_metadata['alias'] is None and cuenta.app_metadata['alias_neutro'] is True
        assert acceso.publico(await acceso.proveedor.usuario('t')).nombre == 'Viajero'
        assert (await acceso.quitar_alias_admin(UID)) is None
        ficha = await acceso.identidad_admin(UID)
        assert [h['por'] for h in ficha['historial']] == ['usuario', 'administracion']
        ahora[0] += 8 * DIA
        yo = acceso.publico(await acceso.proveedor.usuario('t'))
        assert (await acceso.cambiar_alias(yo, 'Puma Real')).nombre == 'Puma Real'
    asyncio.run(flujo())
    assert avisos == [(UID, 'Zorro Andino'), (UID, 'Viajero'), (UID, 'Puma Real')]
    assert cuenta.app_metadata['alias_neutro'] is False


def test_supabase_ignora_alias_invalido_o_historial_manipulado_en_la_cuenta():
    cuenta = CuentaSupabase()
    cuenta.app_metadata.update({'alias': 'Admin', 'alias_historial': ['x', {'ts': 'ayer', 'por': 'usuario'}, {'ts': 5, 'por': 'otro'},
                                                                    {'ts': 5, 'por': 'usuario', 'alias': 'Zorro'}]})
    s = Supabase('https://demo.supabase.co', 'sb_publishable_x', ORIGIN, httpx.MockTransport(cuenta.handler), secreta='sb_secret_x')
    assert asyncio.run(s.usuario('t')).alias is None
    ficha = asyncio.run(s.ficha_admin(UID))
    assert ficha['alias'] is None and ficha['historial'] == [{'alias': 'Zorro', 'ts': 5, 'por': 'usuario', 'retirado': None}]


def test_supabase_sin_clave_secreta_no_escribe_alias():
    s = Supabase('https://demo.supabase.co', 'sb_publishable_x', ORIGIN, httpx.MockTransport(CuentaSupabase().handler))
    from services.identidad.dominio import AuthError
    for llamada in (s.fijar_alias(UID, 'Zorro', []), s.ficha_admin(UID)):
        with pytest.raises(AuthError):
            asyncio.run(llamada)
    with pytest.raises(AuthError):
        asyncio.run(Supabase('https://demo.supabase.co', 'sb_publishable_x', ORIGIN, secreta='sb_secret_x').ficha_admin('no-es-uuid'))


def test_usuario_sin_datos_de_alias_sigue_funcionando():
    acceso = Acceso(GoogleDoble())
    u = acceso.publico(Usuario('x', 'Ana', None, None))
    assert (u.nombre, u.alias, u.nombre_real) == ('Ana', None, 'Ana')


# ------------------------------------------------------------------ las cuentas de administración sí pueden llamarse «Administración»
def test_admin_puede_registrarse_con_nombre_reservado_y_un_usuario_comun_no(tmp_path, monkeypatch):
    monkeypatch.setenv('COMUNIDAD_FOTOS_DIR', str(tmp_path))
    monkeypatch.setenv('ADMIN_CORREOS', 'admin@llegueya.test')
    web = TestClient(crear_app((ORIGIN, Acceso(GoogleDoble()))), base_url=ORIGIN, follow_redirects=False)
    comun = web.post('/api/v1/auth/registro', json={'nombre': 'Administración', 'correo': 'otra@llegueya.test', 'clave': 'ayacucho2026'}, headers=H)
    assert comun.status_code == 422 and 'administración' in comun.json()['detail']
    admin = web.post('/api/v1/auth/registro', json={'nombre': 'Administración', 'correo': 'admin@llegueya.test', 'clave': 'ayacucho2026'}, headers=H)
    assert admin.status_code == 200
    yo = web.get('/api/v1/auth/me').json()
    assert (yo['nombre'], yo['admin']) == ('Administración', True)
    # Los caracteres invisibles siguen prohibidos incluso para administración.
    r = web.post('/api/v1/auth/registro', json={'nombre': 'Admin\u200bistración', 'correo': 'admin@llegueya.test', 'clave': 'ayacucho2026'}, headers=H)
    assert r.status_code == 422


def test_el_nombre_reservado_depende_del_correo_verificado_no_del_cliente():
    acceso = Acceso(GoogleDoble())
    acceso.es_admin = lambda correo: correo == 'admin@llegueya.test'
    assert acceso.publico(Usuario('a', 'Administración', None, 'admin@llegueya.test')).nombre == 'Administración'
    assert acceso.publico(Usuario('b', 'Administración', None, 'otra@llegueya.test')).nombre == 'Viajero'
    assert acceso.publico(Usuario('c', 'Administración', None, None)).nombre == 'Viajero'
