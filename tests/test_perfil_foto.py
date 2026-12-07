"""Foto de perfil guardada en el servidor: subir, reemplazar, quitar, ver, validar y persistir en Supabase Auth."""
import asyncio
import json
import httpx
import pytest
from fastapi.testclient import TestClient
from services.gateway.composicion import crear_app
from services.identidad import composicion
from services.identidad.aplicacion import Acceso
from services.identidad.dominio import RUTA_PERFIL, AuthError, DatosInvalidos, Usuario, clave_de_avatar, url_foto
from services.identidad.infraestructura import Supabase
from tests.servidor_e2e import GoogleDoble

ORIGIN = 'http://127.0.0.1:8000'
H = {'Origin': ORIGIN}
JPG = b'\xff\xd8\xff\xe0' + b'0' * 64
PNG = b'\x89PNG\r\n\x1a\n' + b'0' * 64
WEBP = b'RIFF\x10\x00\x00\x00WEBPVP8 ' + b'0' * 16
UID = '00000000-0000-4000-8000-000000000001'


@pytest.fixture
def web(tmp_path, monkeypatch):
    monkeypatch.setenv('COMUNIDAD_FOTOS_DIR', str(tmp_path))
    c = TestClient(crear_app((ORIGIN, Acceso(GoogleDoble()))), base_url=ORIGIN, follow_redirects=False)
    c.registrar = lambda correo: c.post('/api/v1/auth/registro', json={'nombre': 'Ana', 'correo': correo, 'clave': 'ayacucho2026'}, headers=H)
    return c


def otro(web, correo):
    """Un segundo navegador con otra cuenta sobre el mismo servidor."""
    c = TestClient(web.app, base_url=ORIGIN, follow_redirects=False)
    assert c.post('/api/v1/auth/registro', json={'nombre': 'Beto', 'correo': correo, 'clave': 'ayacucho2026'}, headers=H).status_code == 200
    return c


def subir(c, datos=JPG, nombre='f.jpg', tipo='image/jpeg'):
    return c.put('/api/v1/perfil/foto', files={'foto': (nombre, datos, tipo)}, headers=H)


def test_sin_sesion_todo_da_401(web):
    assert subir(web).status_code == 401
    assert web.delete('/api/v1/perfil/foto', headers=H).status_code == 401
    assert web.get(f'/api/v1/perfil/{UID}/foto').status_code == 401


def test_subir_ver_y_me_devuelve_la_url(web):
    assert web.registrar('ana@gmail.com').status_code == 200
    r = subir(web)
    assert r.status_code == 200
    url = r.json()['avatar']
    yo = web.get('/api/v1/auth/me').json()
    assert url == url_foto(yo['id'], url.split('?v=')[1]) and url.endswith('.jpg')   # URL estable por persona
    assert yo['avatar'] == url
    foto = web.get(url)
    assert foto.status_code == 200 and foto.content == JPG and foto.headers['content-type'] == 'image/jpeg'
    assert foto.headers['cache-control'] == 'private, max-age=300' and foto.headers['vary'] == 'Cookie'
    # Otro viajero con sesión puede ver la foto (la muestran las publicaciones), pero sin sesión no.
    assert otro(web, 'beto@gmail.com').get(url).content == JPG
    web.post('/api/v1/auth/logout', headers=H)
    assert web.get(url).status_code == 401


def test_reemplazar_borra_la_anterior_y_acepta_png_y_webp(web):
    web.registrar('ana@gmail.com')
    primera = subir(web).json()['avatar']
    segunda = subir(web, PNG, 'f.png', 'image/png').json()['avatar']
    assert primera != segunda and segunda.endswith('.png')
    # La URL vieja (otro `v`) sirve la foto NUEVA: las publicaciones antiguas nunca se rompen.
    viejo = web.get(primera)
    assert viejo.status_code == 200 and viejo.content == PNG and viejo.headers['content-type'] == 'image/png'
    assert web.get(segunda).content == PNG
    tercera = subir(web, WEBP, 'f.webp', 'image/webp').json()['avatar']
    assert web.get(segunda).headers['content-type'] == 'image/webp' and web.get(tercera).content == WEBP
    assert web.get('/api/v1/auth/me').json()['avatar'] == tercera


def test_quitar_foto_es_idempotente(web):
    web.registrar('ana@gmail.com')
    assert web.delete('/api/v1/perfil/foto', headers=H).status_code == 204   # no había: no falla
    url = subir(web).json()['avatar']
    assert web.delete('/api/v1/perfil/foto', headers=H).status_code == 204
    assert web.get('/api/v1/auth/me').json()['avatar'] is None
    assert web.get(url).status_code == 404   # sin foto vigente


def test_otro_usuario_no_puede_borrar_mi_foto(web):
    web.registrar('ana@gmail.com')
    url = subir(web).json()['avatar']
    beto = otro(web, 'beto@gmail.com')
    assert beto.delete('/api/v1/perfil/foto', headers=H).status_code == 204   # solo actúa sobre SU foto (no tiene)
    assert web.get('/api/v1/auth/me').json()['avatar'] == url
    assert web.get(url).status_code == 200
    # Y su subida no toca la mía.
    otra = subir(beto).json()['avatar']
    assert otra != url and web.get('/api/v1/auth/me').json()['avatar'] == url


def test_validacion_de_tipo_y_tamano(web):
    web.registrar('ana@gmail.com')
    assert subir(web, b'esto no es una imagen', 'f.jpg', 'image/jpeg').status_code == 422
    assert subir(web, b'GIF89a' + b'0' * 40, 'f.gif', 'image/gif').status_code == 422
    assert subir(web, b'RIFF\x10\x00\x00\x00WAVEfmt ' + b'0' * 16, 'f.webp', 'image/webp').status_code == 422   # RIFF que no es WebP
    grande = subir(web, JPG + b'0' * (2 * 1024 * 1024))
    assert grande.status_code == 413 and '2 MB' in grande.json()['detail']
    assert web.put('/api/v1/perfil/foto', headers=H).status_code == 422   # sin archivo
    assert web.get('/api/v1/auth/me').json()['avatar'] is None
    # Escritura sin el Origin del sitio: la protección CSRF común la rechaza.
    assert web.put('/api/v1/perfil/foto', files={'foto': ('f.jpg', JPG, 'image/jpeg')}).status_code == 403


@pytest.mark.parametrize('usuario_id', ['abc', 'A' * 36, '../x', UID])
def test_ids_invalidos_o_sin_foto_dan_404(web, usuario_id):
    web.registrar('ana@gmail.com')
    assert web.get(f'/api/v1/perfil/{usuario_id}/foto').status_code == 404


def test_clave_de_avatar_solo_reconoce_fotos_propias():
    assert clave_de_avatar(url_foto(UID, 'a' * 32 + '.png')) == 'a' * 32 + '.png'
    for no in (None, 5, 'https://lh3.googleusercontent.com/a/x', f'{RUTA_PERFIL}{UID}/foto?v=../x.jpg', f'{RUTA_PERFIL}x/foto?v=' + 'a' * 32 + '.jpg',
               f'{RUTA_PERFIL}{UID}/foto', f'{RUTA_PERFIL}{UID}/foto?v=a/foto?v=b'):
        assert clave_de_avatar(no) is None


# ------------------------------------------------------------------ casos de uso con un proveedor que persiste
class Persistente(GoogleDoble):
    fotos_persistentes = True

    def __init__(self, falla=False):
        super().__init__()
        self.guardadas, self.falla, self.falla_lectura, self.consultas = {}, falla, False, 0

    async def fijar_foto(self, usuario_id, clave):
        if self.falla:
            raise AuthError()
        self.guardadas[usuario_id] = clave

    async def usuario(self, token):
        self.usos = getattr(self, 'usos', 0) + 1
        u = await super().usuario(token)
        clave = self.guardadas.get(u.id)
        return Usuario(u.id, u.nombre, url_foto(u.id, clave) if clave else u.avatar, u.correo)

    async def foto_de(self, usuario_id):
        self.consultas += 1
        if self.falla_lectura:
            raise AuthError()
        return self.guardadas.get(usuario_id)


def test_con_proveedor_persistente_la_clave_va_al_proveedor():
    acceso = Acceso(Persistente())
    sesion = asyncio.run(acceso.registrar('ana@gmail.com', 'ayacucho2026', 'Ana'))[1]
    usuario = asyncio.run(acceso.actual(sesion))
    url = asyncio.run(acceso.subir_foto(usuario, JPG))
    assert acceso.fotos == {} and acceso.proveedor.guardadas[usuario.id] == url.split('?v=')[1]
    usuario = asyncio.run(acceso.actual(sesion))
    assert usuario.avatar == url
    nueva = asyncio.run(acceso.subir_foto(usuario, PNG))
    assert asyncio.run(acceso.leer_foto(url.split('?v=')[1])) is None and nueva != url
    asyncio.run(acceso.quitar_foto(asyncio.run(acceso.actual(sesion))))
    assert acceso.proveedor.guardadas[usuario.id] is None and asyncio.run(acceso.leer_foto(nueva.split('?v=')[1])) is None


def test_si_el_proveedor_falla_no_queda_archivo_huerfano():
    acceso = Acceso(Persistente(falla=True))
    sesion = asyncio.run(acceso.registrar('ana@gmail.com', 'ayacucho2026', 'Ana'))[1]
    usuario = asyncio.run(acceso.actual(sesion))
    with pytest.raises(AuthError):
        asyncio.run(acceso.subir_foto(usuario, JPG))
    assert acceso.almacen._datos == {}


def test_un_archivo_anterior_imposible_de_borrar_no_rompe_el_cambio():
    acceso = Acceso(GoogleDoble())
    sesion = asyncio.run(acceso.registrar('ana@gmail.com', 'ayacucho2026', 'Ana'))[1]
    primera = asyncio.run(acceso.subir_foto(asyncio.run(acceso.actual(sesion)), JPG))

    def falla(clave):
        raise OSError('disco')
    acceso.almacen.eliminar = falla
    segunda = asyncio.run(acceso.subir_foto(asyncio.run(acceso.actual(sesion)), PNG))
    assert segunda != primera and asyncio.run(acceso.actual(sesion)).avatar == segunda


def test_datos_invalidos_en_el_caso_de_uso():
    acceso = Acceso(GoogleDoble())
    with pytest.raises(DatosInvalidos):
        asyncio.run(acceso.subir_foto(Usuario('u', 'Ana'), b'texto'))
    assert asyncio.run(acceso.leer_foto(None)) is None


# ------------------------------------------------------------------ adaptador Supabase
def supabase(vistos, usuario_json=None, estado=200, secreta='sb_secret_x'):
    def handler(request):
        vistos.append((request.method, request.url.path, json.loads(request.content) if request.content else None, dict(request.headers)))
        return httpx.Response(estado, json=usuario_json or {})
    return Supabase('https://demo.supabase.co', 'sb_publishable_x', ORIGIN, httpx.MockTransport(handler), secreta=secreta)


def test_supabase_guarda_la_foto_en_app_metadata_con_la_clave_secreta():
    vistos = []
    s = supabase(vistos)
    assert s.fotos_persistentes
    asyncio.run(s.fijar_foto(UID, 'a' * 32 + '.jpg'))
    asyncio.run(s.fijar_foto(UID, None))
    metodo, ruta, cuerpo, cabeceras = vistos[0]
    assert (metodo, ruta) == ('PUT', f'/auth/v1/admin/users/{UID}')
    assert cuerpo == {'app_metadata': {'foto_perfil': 'a' * 32 + '.jpg'}} and vistos[1][2] == {'app_metadata': {'foto_perfil': None}}
    assert cabeceras['apikey'] == 'sb_secret_x' and 'authorization' not in cabeceras   # nunca la clave publishable ni un token de usuario


def test_supabase_sin_clave_secreta_o_con_id_raro_no_escribe():
    vistos = []
    sin = supabase(vistos, secreta=None)
    assert not sin.fotos_persistentes
    for s, uid in ((sin, UID), (supabase(vistos), '../../x'), (supabase(vistos), None)):
        with pytest.raises(AuthError):
            asyncio.run(s.fijar_foto(uid, None))
    assert vistos == []


@pytest.mark.parametrize('meta,esperado', [
    ({'foto_perfil': 'b' * 32 + '.png'}, url_foto(UID, 'b' * 32 + '.png')),     # la subida gana a la de Google
    ({'foto_perfil': '../etc/passwd'}, 'https://lh3.googleusercontent.com/a/g'),
    ({'foto_perfil': 7}, 'https://lh3.googleusercontent.com/a/g'),
    ('no-es-dict', 'https://lh3.googleusercontent.com/a/g'),
    (None, 'https://lh3.googleusercontent.com/a/g'),
])
def test_supabase_lee_la_foto_de_app_metadata_no_de_user_metadata(meta, esperado):
    s = supabase([], {'id': UID, 'email': 'a@b.pe', 'app_metadata': meta,
                      'user_metadata': {'name': 'Ana', 'picture': 'https://lh3.googleusercontent.com/a/g', 'foto_perfil': 'c' * 32 + '.jpg'}})
    assert asyncio.run(s.usuario('t')).avatar == esperado


# ------------------------------------------------------------------ composición
def test_composicion_pasa_la_clave_secreta_y_la_valida(monkeypatch):
    monkeypatch.setattr(composicion, 'load_dotenv', lambda *a, **k: None)
    monkeypatch.setenv('SUPABASE_PROJECT_URL', 'https://demo.supabase.co')
    monkeypatch.setenv('SUPABASE_PUBLISHABLE_KEY', 'sb_publishable_x')
    monkeypatch.setenv('SUPABASE_SECRET_KEY', 'sb_secret_x')
    assert composicion.leer_configuracion()[1].proveedor.fotos_persistentes
    monkeypatch.setenv('SUPABASE_SECRET_KEY', '')
    assert not composicion.leer_configuracion()[1].proveedor.fotos_persistentes
    monkeypatch.setenv('SUPABASE_SECRET_KEY', 'service_role_jwt')
    with pytest.raises(ValueError):
        composicion.leer_configuracion()


# ------------------------------------------------------------------ HTTP: errores del proveedor y cuentas sin configurar
def test_http_si_el_proveedor_falla_responde_el_error(tmp_path):
    from services.identidad.presentacion import crear_api
    doble = Persistente()
    c = TestClient(crear_api(Acceso(doble), ORIGIN, None), base_url=ORIGIN, follow_redirects=False)
    assert c.post('/api/v1/auth/registro', json={'nombre': 'Ana', 'correo': 'ana@gmail.com', 'clave': 'ayacucho2026'}, headers=H).status_code == 200
    assert subir(c).status_code == 200
    doble.falla = True
    assert subir(c).status_code == 400
    assert c.delete('/api/v1/perfil/foto', headers=H).status_code == 400
    assert c.get('/api/v1/auth/me').json()['avatar'].startswith(RUTA_PERFIL)   # la foto anterior sigue intacta


def test_http_sin_cuentas_configuradas_todo_da_401():
    from services.identidad.presentacion import crear_api
    c = TestClient(crear_api(None, ORIGIN, None), base_url=ORIGIN, follow_redirects=False)
    assert subir(c).status_code == 401 and c.delete('/api/v1/perfil/foto', headers=H).status_code == 401


# ------------------------------------------------------------------ foto vigente de otra persona (URL estable + caché)
def nueva_sesion(proveedor, reloj):
    acceso = Acceso(proveedor, reloj=reloj)
    sesion = asyncio.run(acceso.registrar('ana@gmail.com', 'ayacucho2026', 'Ana'))[1]
    return acceso, asyncio.run(acceso.actual(sesion))


def test_foto_vigente_con_cache_que_vence_y_se_invalida_al_cambiar():
    t = [1000.0]
    acceso, ana = nueva_sesion(Persistente(), lambda: t[0])
    vigente = lambda: asyncio.run(acceso.foto_vigente(ana.id))
    assert vigente() is None and acceso.proveedor.consultas == 1      # sin foto
    asyncio.run(acceso.subir_foto(ana, JPG))                          # subir invalida la caché
    assert vigente()[0] == JPG and acceso.proveedor.consultas == 2
    assert vigente()[0] == JPG and acceso.proveedor.consultas == 2    # segunda lectura: de la caché
    t[0] += Acceso.TTL_FOTOS + 1
    assert vigente()[0] == JPG and acceso.proveedor.consultas == 3    # venció: se vuelve a leer
    asyncio.run(acceso.quitar_foto(asyncio.run(acceso.actual(next(iter(acceso.sesiones))))))
    assert vigente() is None and acceso.proveedor.consultas == 4


def test_foto_vigente_no_consulta_con_id_invalido_ni_cachea_los_fallos():
    acceso, ana = nueva_sesion(Persistente(), lambda: 1000.0)
    for malo in ('../x', None, 'A' * 36, ''):
        assert asyncio.run(acceso.foto_vigente(malo)) is None
    assert acceso.proveedor.consultas == 0
    acceso.proveedor.falla_lectura = True
    assert asyncio.run(acceso.foto_vigente(ana.id)) is None and acceso.cache_fotos == {}


def test_la_cache_de_fotos_tiene_tope():
    t = [1000.0]
    acceso, _ = nueva_sesion(Persistente(), lambda: t[0])
    acceso.MAX_CACHE_FOTOS = 2
    ids = [f'00000000-0000-4000-8000-00000000010{i}' for i in range(5)]
    for i in ids[:2]:
        asyncio.run(acceso.foto_vigente(i))
    t[0] += Acceso.TTL_FOTOS + 1                 # las dos anteriores vencieron: se purgan
    asyncio.run(acceso.foto_vigente(ids[2]))
    assert list(acceso.cache_fotos) == [ids[2]]
    asyncio.run(acceso.foto_vigente(ids[3]))
    asyncio.run(acceso.foto_vigente(ids[4]))     # lleno y todo vigente: se vacía antes de guardar
    assert list(acceso.cache_fotos) == [ids[4]]


def test_supabase_lee_la_foto_vigente_de_otra_persona_con_la_clave_secreta():
    vistos = []
    clave = 'd' * 32 + '.webp'
    s = supabase(vistos, {'id': UID, 'app_metadata': {'foto_perfil': clave}})
    assert asyncio.run(s.foto_de(UID)) == clave
    metodo, ruta, cuerpo, cabeceras = vistos[0]
    assert (metodo, ruta, cuerpo) == ('GET', f'/auth/v1/admin/users/{UID}', None) and cabeceras['apikey'] == 'sb_secret_x'
    for meta in ({'foto_perfil': '../x'}, {'foto_perfil': 3}, 'raro', None):
        assert asyncio.run(supabase([], {'id': UID, 'app_metadata': meta}).foto_de(UID)) is None


def test_supabase_foto_de_no_llama_con_ids_raros_o_sin_clave_secreta():
    vistos = []
    for s, uid in ((supabase(vistos), '../../x'), (supabase(vistos), None), (supabase(vistos, secreta=None), UID)):
        with pytest.raises(AuthError):
            asyncio.run(s.foto_de(uid))
    assert vistos == []


# ------------------------------------------------------------------ carreras, caché de «sin foto», sesión reutilizada y límites
@pytest.mark.parametrize('momento', ['durante', 'despues'])
def test_una_lectura_iniciada_antes_del_cambio_no_cachea_la_clave_vieja(momento):
    async def escenario():
        class Lenta(Persistente):
            soltar = None

            async def foto_de(self, usuario_id):
                clave = self.guardadas.get(usuario_id)
                if self.soltar is not None:
                    await self.soltar.wait()     # la lectura «vio» la clave vieja y tarda en volver
                return clave

            async def fijar_foto(self, usuario_id, clave):
                await super().fijar_foto(usuario_id, clave)
                if momento == 'durante' and self.soltar is not None:   # la lectura vieja termina mientras el cambio sigue en curso
                    self.soltar.set()
                    for _ in range(5):
                        await asyncio.sleep(0)
        acceso = Acceso(Lenta(), reloj=lambda: 1000.0)
        sesion = (await acceso.registrar('ana@gmail.com', 'ayacucho2026', 'Ana'))[1]
        ana = await acceso.actual(sesion)
        await acceso.subir_foto(ana, JPG)
        acceso.cache_fotos.clear()
        acceso.proveedor.soltar = asyncio.Event()
        lectura = asyncio.create_task(acceso.foto_vigente(ana.id))
        await asyncio.sleep(0)
        nueva_url = await acceso.subir_foto(await acceso.actual(sesion), PNG)   # cambia la foto mientras la lectura estaba en vuelo
        acceso.proveedor.soltar.set()
        await lectura
        assert ana.id not in acceso.cache_fotos       # lo que leyó la lectura vieja no se guardó
        acceso.proveedor.soltar = None
        assert (await acceso.foto_vigente(ana.id))[0] == PNG and nueva_url
    asyncio.run(escenario())


def test_sin_foto_se_recuerda_solo_un_minuto():
    t = [1000.0]
    acceso, ana = nueva_sesion(Persistente(), lambda: t[0])
    asyncio.run(acceso.foto_vigente(ana.id))
    t[0] += 30
    asyncio.run(acceso.foto_vigente(ana.id))
    assert acceso.proveedor.consultas == 1            # dentro del minuto: sin nueva consulta admin
    t[0] += 40
    asyncio.run(acceso.foto_vigente(ana.id))
    assert acceso.proveedor.consultas == 2


def test_actual_reciente_reutiliza_la_sesion_y_respeta_salida_y_suspension():
    t = [1000.0]
    acceso = Acceso(Persistente(), reloj=lambda: t[0])
    sesion = asyncio.run(acceso.registrar('ana@gmail.com', 'ayacucho2026', 'Ana'))[1]
    usos = lambda: acceso.proveedor.usos
    primero = asyncio.run(acceso.actual_reciente(sesion))
    antes = usos()
    for _ in range(5):
        assert asyncio.run(acceso.actual_reciente(sesion)).id == primero.id
    assert usos() == antes                              # cinco imágenes más: ninguna consulta al proveedor
    t[0] += Acceso.TTL_SESION_IMAGEN + 1
    asyncio.run(acceso.actual_reciente(sesion))
    assert usos() == antes + 1                          # venció el minuto: se valida otra vez
    acceso.suspender(primero.id)
    with pytest.raises(AuthError):
        asyncio.run(acceso.actual_reciente(sesion))     # suspendida: cae aunque estuviera en la caché
    acceso.reactivar(primero.id)
    with pytest.raises(AuthError):
        asyncio.run(acceso.actual_reciente(sesion))     # la sesión ya se cerró
    sesion = asyncio.run(acceso.entrar('ana@gmail.com', 'ayacucho2026'))
    asyncio.run(acceso.actual_reciente(sesion))
    acceso.salir(sesion)
    assert sesion not in acceso.recientes
    with pytest.raises(AuthError):
        asyncio.run(acceso.actual_reciente(sesion))
    sesion = asyncio.run(acceso.entrar('ana@gmail.com', 'ayacucho2026'))
    acceso.recientes = {str(i): (primero, 0) for i in range(2000)}
    asyncio.run(acceso.actual_reciente(sesion))
    assert list(acceso.recientes) == [sesion]            # tope: se vacía antes de guardar


def app_con_limites(**limites):
    from fastapi import FastAPI
    from services.compartido.limite import LimiteSimple
    from services.compartido.seguridad import aplicar_seguridad
    from services.identidad.presentacion import crear_router
    doble = Persistente()
    app = FastAPI()
    aplicar_seguridad(app, ORIGIN)
    app.include_router(crear_router(Acceso(doble), ORIGIN, limite=LimiteSimple(maximo=100, ventana=60), **limites))
    c = TestClient(app, base_url=ORIGIN, follow_redirects=False)
    assert c.post('/api/v1/auth/registro', json={'nombre': 'Ana', 'correo': 'ana@gmail.com', 'clave': 'ayacucho2026'}, headers=H).status_code == 200
    return c, doble


def test_limites_por_persona_en_subir_quitar_y_ver():
    from services.compartido.limite import LimiteSimple
    c, _ = app_con_limites(limite_foto=LimiteSimple(maximo=3, ventana=60), limite_imagenes=LimiteSimple(maximo=2, ventana=60))
    assert subir(c).status_code == 200 and c.delete('/api/v1/perfil/foto', headers=H).status_code == 204 and subir(c).status_code == 200
    r = subir(c)
    assert r.status_code == 429 and c.delete('/api/v1/perfil/foto', headers=H).status_code == 429
    uid = c.get('/api/v1/auth/me').json()['id']
    assert c.get(f'/api/v1/perfil/{uid}/foto').status_code == 200 and c.get(f'/api/v1/perfil/{uid}/foto').status_code == 200
    assert c.get(f'/api/v1/perfil/{uid}/foto').status_code == 429


def test_ver_imagenes_no_consulta_al_proveedor_por_cada_una():
    c, doble = app_con_limites()
    subir(c)
    uid = c.get('/api/v1/auth/me').json()['id']
    c.get(f'/api/v1/perfil/{uid}/foto')
    antes = doble.usos
    for _ in range(10):
        assert c.get(f'/api/v1/perfil/{uid}/foto').status_code == 200
    assert doble.usos == antes
