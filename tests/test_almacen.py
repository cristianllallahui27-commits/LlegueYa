"""Almacén de fotos: disco, memoria y Supabase Storage (API REST simulada con MockTransport)."""
import httpx
import pytest
from datetime import datetime, timezone
from fastapi import FastAPI
from fastapi.testclient import TestClient
from services.catalogo.aplicacion import Catalogo
from services.catalogo.datos_demo import LUGARES
from services.catalogo.infraestructura import FavoritosMemoria, RepositorioMemoria
from services.catalogo.presentacion import crear_router as router_catalogo
from services.compartido.almacen import (AlmacenDisco, AlmacenMemoria, AlmacenNoDisponible, AlmacenSupabase,
                                         crear_almacen)
from services.compartido.seguridad import aplicar_seguridad
from services.compartido.sesion import UsuarioSesion
from services.comunidad.aplicacion import Comunidad
from services.comunidad.dominio import Autor
from services.comunidad.infraestructura import AlmacenComunidad, RepositorioMemoria as ComunidadMemoria
from services.comunidad.presentacion import crear_router as router_comunidad
from services.publicidad.infraestructura import AlmacenNegocios

URL = 'https://abcdefgh.supabase.co'
CLAVE = 'sb_secret_CLAVE_MUY_SECRETA_123'
JPG = b'\xff\xd8\xff\xe0' + b'x' * 64
ORIGIN = 'http://127.0.0.1:8000'
H = {'Origin': ORIGIN}


def supabase(manejador, prefijo='catalogo'):
    return AlmacenSupabase(URL, CLAVE, 'llegueya-fotos', prefijo,
                           cliente=httpx.Client(transport=httpx.MockTransport(manejador)))


def test_subir_usa_url_metodo_cabeceras_y_content_type():
    vistas = []

    def m(req):
        vistas.append(req)
        return httpx.Response(200, json={'Key': 'x'})
    supabase(m).guardar('a' * 32 + '.jpg', JPG, 'image/jpeg')
    r = vistas[0]
    assert r.method == 'POST'
    assert str(r.url) == f'{URL}/storage/v1/object/llegueya-fotos/catalogo/{"a" * 32}.jpg'
    assert r.headers['apikey'] == CLAVE and r.headers['content-type'] == 'image/jpeg' and r.headers['x-upsert'] == 'false'
    assert r.content == JPG


def test_leer_borrar_y_404():
    def m(req):
        if req.method == 'GET' and req.url.path.endswith('/si.jpg'):
            return httpx.Response(200, content=JPG, headers={'content-type': 'image/jpeg'})
        if req.method == 'DELETE':
            return httpx.Response(200, json={})
        return httpx.Response(404, json={'error': 'not_found'})
    a = supabase(m)
    assert a.leer('si.jpg') == (JPG, 'image/jpeg')
    assert a.leer('no.jpg') is None
    a.eliminar('si.jpg')
    assert a.bucket == 'supabase:llegueya-fotos'


def test_error_y_timeout_son_controlados_y_no_filtran_la_clave():
    def caido(req):
        return httpx.Response(500, text=f'boom {CLAVE}')

    def lento(req):
        raise httpx.ConnectTimeout('tiempo agotado ' + str(req.url), request=req)
    for m in (caido, lento):
        a = supabase(m)
        for op in (lambda: a.guardar('x.jpg', JPG, 'image/jpeg'), lambda: a.leer('x.jpg')):
            with pytest.raises(AlmacenNoDisponible) as e:
                op()
            assert CLAVE not in str(e.value) and URL not in str(e.value) and e.value.__cause__ is None
    assert CLAVE not in repr(supabase(caido))


@pytest.mark.parametrize('clave', ['../secreto', 'a/b.jpg', '..', '.env', '', 'a\\b', '%2e%2e/x'])
def test_traversal_rechazado(clave, tmp_path):
    llamadas = []
    a = supabase(lambda r: llamadas.append(r) or httpx.Response(200))
    assert a.leer(clave) is None
    with pytest.raises(ValueError):
        a.guardar(clave, JPG, 'image/jpeg')
    assert llamadas == []
    d = AlmacenDisco(tmp_path)
    assert d.leer(clave) is None
    with pytest.raises(ValueError):
        d.guardar(clave, JPG, 'image/jpeg')


def test_validacion_de_credenciales_y_url():
    for url, clave in [('http://abcdefgh.supabase.co', CLAVE), ('https://evil.com', CLAVE), (URL, 'sb_publishable_x'),
                       ('https://abcdefgh.supabase.co.evil.com', CLAVE), (URL, '')]:
        with pytest.raises(ValueError):
            AlmacenSupabase(url, clave)


def test_composicion_elige_supabase_solo_con_ambas_variables(tmp_path):
    assert isinstance(crear_almacen(tmp_path, 'catalogo', {}), AlmacenDisco)
    assert isinstance(crear_almacen(tmp_path, 'catalogo', {'SUPABASE_PROJECT_URL': URL}), AlmacenDisco)
    assert isinstance(crear_almacen(tmp_path, 'catalogo', {'SUPABASE_SECRET_KEY': CLAVE}), AlmacenDisco)
    a = crear_almacen(tmp_path, 'negocios', {'SUPABASE_PROJECT_URL': URL, 'SUPABASE_SECRET_KEY': CLAVE})
    assert isinstance(a, AlmacenSupabase) and a.prefijo == 'negocios' and a.bucket == 'supabase:llegueya-fotos'
    b = crear_almacen(tmp_path, 'x', {'SUPABASE_PROJECT_URL': URL, 'SUPABASE_SECRET_KEY': CLAVE,
                                      'SUPABASE_STORAGE_BUCKET': 'otro'})
    assert b.bucket == 'supabase:otro'
    with pytest.raises(ValueError):
        crear_almacen(tmp_path, 'x', {'SUPABASE_PROJECT_URL': URL, 'SUPABASE_SECRET_KEY': 'sb_publishable_x'})


def test_adaptadores_de_servicio_usan_su_prefijo_y_bucket():
    vistas = []
    almacen = supabase(lambda r: vistas.append(r) or httpx.Response(200), prefijo='comunidad')
    c = AlmacenComunidad(almacen)
    clave = c.guardar(JPG, 'image/jpeg')
    assert str(vistas[0].url).endswith('/comunidad/' + clave) and c.bucket == 'supabase:llegueya-fotos'
    AlmacenNegocios(supabase(lambda r: vistas.append(r) or httpx.Response(200), 'negocios')).guardar('a.png', JPG)
    assert vistas[1].headers['content-type'] == 'image/png' and '/negocios/a.png' in str(vistas[1].url)


def app_catalogo(almacen, admin=True):
    async def verificar(request):
        return UsuarioSesion('u1', 'Admin', admin=admin)
    app = FastAPI()
    aplicar_seguridad(app, ORIGIN)
    app.include_router(router_catalogo(Catalogo(RepositorioMemoria(LUGARES), FavoritosMemoria()), verificar, None, almacen))
    return TestClient(app, base_url=ORIGIN)


def test_endpoints_de_catalogo_con_almacen_en_memoria():
    web = app_catalogo(AlmacenMemoria())
    r = web.post('/api/v1/catalogo/admin/fotos', files={'foto': ('a.jpg', JPG, 'image/jpeg')}, headers=H)
    assert r.status_code == 201 and r.json()['url'].startswith('/api/v1/catalogo/fotos/')
    s = web.get(r.json()['url'])
    assert s.status_code == 200 and s.content == JPG and s.headers['content-type'] == 'image/jpeg'
    assert s.headers['cache-control'] == 'public, max-age=86400'
    assert web.get('/api/v1/catalogo/fotos/' + 'a' * 32 + '.jpg').status_code == 404
    otro = app_catalogo(AlmacenMemoria(), admin=False)
    assert otro.post('/api/v1/catalogo/admin/fotos', files={'foto': ('a.jpg', JPG, 'image/jpeg')},
                     headers=H).status_code == 403


def test_endpoint_responde_503_generico_si_supabase_cae():
    web = app_catalogo(supabase(lambda r: httpx.Response(500, text=CLAVE)))
    r = web.post('/api/v1/catalogo/admin/fotos', files={'foto': ('a.jpg', JPG, 'image/jpeg')}, headers=H)
    assert r.status_code == 503 and CLAVE not in r.text and 'supabase' not in r.text.lower()
    assert web.get('/api/v1/catalogo/fotos/' + 'a' * 32 + '.jpg').status_code == 503


def test_admin_ve_la_foto_en_revision_pero_el_publico_no():
    comunidad = Comunidad(ComunidadMemoria(), AlmacenComunidad(AlmacenMemoria()), autopublicar=False,
                          reloj=lambda: datetime(2026, 12, 1, tzinfo=timezone.utc))
    fid = comunidad.publicar(Autor('a' * 8, 'Ana'), 'Quinua', foto=JPG).publicacion.foto_id
    usuarios = {'admin': UsuarioSesion('b' * 8, 'Admin', admin=True), 'otro': UsuarioSesion('c' * 8, 'Otro'),
                'autor': UsuarioSesion('a' * 8, 'Ana')}

    def web(quien):
        async def verificar(request):
            return usuarios.get(quien)
        app = FastAPI()
        app.include_router(router_comunidad(comunidad, verificar))
        return TestClient(app)
    ruta = f'/api/v1/comunidad/fotos/{fid}'
    assert web('admin').get(ruta).content == JPG
    assert web('autor').get(ruta).status_code == 200
    assert web('otro').get(ruta).status_code == 404
    assert web(None).get(ruta).status_code == 404


def test_solo_el_cuerpo_de_no_encontrado_cuenta_como_inexistente(caplog):
    def con(estado, cuerpo):
        return supabase(lambda r: httpx.Response(estado, json=cuerpo))
    for e, c in [(400, {'statusCode': '404', 'error': 'not_found', 'message': 'Object not found'}),
                 (404, {'statusCode': '404', 'error': 'not_found'})]:
        assert con(e, c).leer('x.jpg') is None
        con(e, c).eliminar('x.jpg')
    for e, c in [(400, {'statusCode': '400', 'error': 'invalid_jwt'}), (401, {'error': 'Unauthorized'}), (403, {'error': 'x'})]:
        with pytest.raises(AlmacenNoDisponible):
            con(e, c).leer('x.jpg')
        with pytest.raises(AlmacenNoDisponible):
            con(e, c).eliminar('x.jpg')
    assert CLAVE not in caplog.text


def test_quitar_foto_no_falla_si_el_almacen_cae_tras_desvincular():
    class Caido(AlmacenMemoria):
        def eliminar(self, clave):
            raise AlmacenNoDisponible('x')
    c = Comunidad(ComunidadMemoria(), AlmacenComunidad(Caido()), autopublicar=True,
                  reloj=lambda: datetime(2026, 12, 1, tzinfo=timezone.utc))
    pid = c.publicar(Autor('a' * 8, 'Ana'), 'Quinua', foto=JPG).publicacion.id
    c.quitar_foto(pid)
    assert c.muro(None)[0].publicacion.foto_id is None


def test_fotos_lentas_no_bloquean_el_bucle_de_eventos():
    import asyncio
    import time

    def lento(req):
        time.sleep(0.5)
        return httpx.Response(200, content=JPG, headers={'content-type': 'image/jpeg'})
    comunidad = Comunidad(ComunidadMemoria(), AlmacenComunidad(supabase(lento, 'comunidad')), autopublicar=True,
                          reloj=lambda: datetime(2026, 12, 1, tzinfo=timezone.utc))
    comunidad.repo.registrar_foto('f1', 'a' * 8, 'k.jpg', 'image/jpeg', 3, 'h', 'supabase:llegueya-fotos')
    comunidad.repo.guardar_autor(Autor('a' * 8, 'Ana'))
    from services.comunidad.dominio import Publicacion
    comunidad.repo.crear_publicacion(Publicacion('p1', Autor('a' * 8, 'Ana'), 'x', None, 'f1', 'publicado',
                                                 datetime(2026, 12, 1, tzinfo=timezone.utc)))

    async def verificar(request):
        return None
    app = FastAPI()
    app.include_router(router_comunidad(comunidad, verificar))

    @app.get('/rapida')
    async def rapida():
        return {'ok': True}

    async def correr():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://t') as c:
            t0 = time.perf_counter()
            lentas = [asyncio.create_task(c.get('/api/v1/comunidad/fotos/f1')) for _ in range(2)]
            await asyncio.sleep(0.1)
            t1 = time.perf_counter()
            r = await c.get('/rapida')
            espera = time.perf_counter() - t1
            resp = await asyncio.gather(*lentas)
            return r, espera, time.perf_counter() - t0, resp
    r, espera, total, resp = asyncio.run(correr())
    assert r.status_code == 200 and all(x.status_code == 200 for x in resp)
    assert espera < 0.3                  # una ruta ajena no espera a las fotos
    assert total < 0.9                   # dos fotos de 0,5 s en paralelo, no en serie
