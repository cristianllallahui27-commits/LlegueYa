"""Música de bienvenida de la puerta: ajuste global, subida de administración, validación por firma y Range."""
import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from services.catalogo.aplicacion import Catalogo
from services.catalogo.datos_demo import LUGARES
from services.catalogo.infraestructura import AjustesMemoria, AjustesPostgres, FavoritosMemoria, RepositorioMemoria
from services.catalogo.musica import MUSICA_MAX_BYTES, PISTA_ORIGINAL, Musica, detectar_medio, limpiar_nombre, rango_bytes
from services.catalogo.presentacion import crear_router as router_catalogo
from services.compartido.almacen import AlmacenMemoria, AlmacenSupabase
from services.compartido.documentacion import ENDPOINTS
from services.compartido.seguridad import CSP, aplicar_seguridad
from services.compartido.sesion import UsuarioSesion

ORIGIN = 'http://127.0.0.1:8000'
H = {'Origin': ORIGIN}
MP3 = b'ID3\x03\x00\x00\x00\x00\x00\x00' + bytes(range(256)) * 4
MP3_SYNC = b'\xff\xfb\x90\x00' + b'\x00' * 40
MP4 = b'\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom' + b'\x01' * 100
M4A = b'\x00\x00\x00\x18ftypM4A \x00\x00\x00\x00M4A mp42' + b'\x01' * 100
OGG = b'OggS\x00\x02' + b'\x00' * 40
WEBM = b'\x1a\x45\xdf\xa3' + b'\x00' * 40


def web(admin=True, almacen=None, ajustes=None):
    async def verificar(request):
        return UsuarioSesion('u1', 'Admin', admin=admin)
    app = FastAPI()
    aplicar_seguridad(app, ORIGIN)
    app.include_router(router_catalogo(Catalogo(RepositorioMemoria(LUGARES), FavoritosMemoria()), verificar, None,
                                       almacen or AlmacenMemoria(), ajustes or AjustesMemoria()))
    return TestClient(app, base_url=ORIGIN)


def subir(c, datos, nombre='pista.mp3', tipo='audio/mpeg'):
    return c.post('/api/v1/catalogo/admin/musica', files={'archivo': (nombre, datos, tipo)}, headers=H)


def test_sin_ajuste_devuelve_la_pista_original_y_es_publica():
    r = web(admin=False).get('/api/v1/catalogo/musica')
    assert r.status_code == 200
    d = r.json()
    assert d['predeterminada'] is True and d['url'] == PISTA_ORIGINAL['url'] and d['tipo'] == 'audio/mpeg' and d['actualizado'] is None


def test_solo_admin_sube_o_restablece():
    c = web(admin=False)
    assert subir(c, MP3).status_code == 403
    assert c.delete('/api/v1/catalogo/admin/musica', headers=H).status_code == 403


def test_subida_validada_por_firma_y_tamano():
    c = web()
    assert subir(c, b'GIF89a' + b'0' * 40, 'x.mp3').status_code == 422
    assert subir(c, b'ID3', 'corto.mp3').status_code == 422
    assert subir(c, MP3 + b'0' * MUSICA_MAX_BYTES, 'grande.mp3').status_code == 413
    assert c.get('/api/v1/catalogo/musica').json()['predeterminada'] is True   # nada cambió


@pytest.mark.parametrize('datos,ext,mime', [(MP3, 'mp3', 'audio/mpeg'), (MP3_SYNC, 'mp3', 'audio/mpeg'), (MP4, 'mp4', 'video/mp4'),
                                            (M4A, 'm4a', 'audio/mp4'), (OGG, 'ogg', 'audio/ogg'), (WEBM, 'webm', 'audio/webm')])
def test_subida_correcta_y_lectura_publica(datos, ext, mime):
    c = web()
    r = subir(c, datos, 'Mi canción (v2).' + ext, 'application/octet-stream')
    assert r.status_code == 201
    d = r.json()
    assert d['predeterminada'] is False and d['url'].endswith('.' + ext) and d['tipo'] == mime and d['nombre'] == 'Mi canción (v2)'
    anon = web(admin=False, almacen=None)
    assert c.get('/api/v1/catalogo/musica').json()['url'] == d['url']
    s = c.get(d['url'])
    assert s.status_code == 200 and s.content == datos and s.headers['content-type'] == mime
    assert s.headers['accept-ranges'] == 'bytes'
    assert s.headers['cache-control'] == 'public, max-age=31536000, immutable'
    assert anon.get(d['url']).status_code == 404   # otra instancia sin ese archivo


def test_range_responde_206_con_content_range():
    c = web()
    url = subir(c, MP3).json()['url']
    total = len(MP3)
    r = c.get(url, headers={'Range': 'bytes=0-9'})
    assert r.status_code == 206 and r.content == MP3[:10]
    assert r.headers['content-range'] == f'bytes 0-9/{total}' and r.headers['accept-ranges'] == 'bytes'
    r = c.get(url, headers={'Range': 'bytes=100-'})
    assert r.status_code == 206 and r.content == MP3[100:] and r.headers['content-range'] == f'bytes 100-{total - 1}/{total}'
    r = c.get(url, headers={'Range': 'bytes=-5'})
    assert r.status_code == 206 and r.content == MP3[-5:]
    assert c.get(url, headers={'Range': f'bytes={total + 5}-'}).status_code == 416
    assert c.get(url, headers={'Range': 'basura'}).status_code == 200   # rango ilegible: se sirve completo


def test_restablecer_vuelve_a_la_original_y_borra_el_archivo():
    almacen = AlmacenMemoria()
    c = web(almacen=almacen)
    url = subir(c, MP3).json()['url']
    nombre = url.rsplit('/', 1)[1]
    assert almacen.leer(nombre) is not None
    d = c.delete('/api/v1/catalogo/admin/musica', headers=H).json()
    assert d['predeterminada'] is True and d['url'] == PISTA_ORIGINAL['url']
    assert almacen.leer(nombre) is None and c.get(url).status_code == 404


def test_reemplazar_borra_la_pista_anterior():
    almacen = AlmacenMemoria()
    c = web(almacen=almacen)
    primera = subir(c, MP3).json()['url'].rsplit('/', 1)[1]
    segunda = subir(c, OGG, 'b.ogg').json()['url'].rsplit('/', 1)[1]
    assert almacen.leer(primera) is None and almacen.leer(segunda) is not None


def test_nombres_no_validos_dan_404():
    c = web()
    for n in ('secreto.txt', '../x.mp3', 'a' * 32 + '.exe', 'a' * 31 + '.mp3'):
        assert c.get('/api/v1/catalogo/musica/' + n).status_code == 404


def test_ajuste_con_archivo_manipulado_cae_a_la_original():
    ajustes = AjustesMemoria()
    ajustes.guardar('musica_puerta', {'archivo': '../../etc/passwd', 'nombre': 'x'})
    assert web(ajustes=ajustes).get('/api/v1/catalogo/musica').json()['predeterminada'] is True


def test_firmas_nombres_y_rangos():
    assert detectar_medio(b'x' * 20) is None and detectar_medio(b'') is None
    assert limpiar_nombre('C:\\musica\\fiesta.mp3') == 'fiesta' and limpiar_nombre(None) == 'Música de bienvenida'
    assert len(limpiar_nombre('a' * 300 + '.mp3')) == 80
    assert rango_bytes('', 10) is None and rango_bytes('bytes=2-4', 10) == (2, 4) and rango_bytes('bytes=2-99', 10) == (2, 9)
    assert rango_bytes('bytes=10-', 10) == 'invalido' and rango_bytes('bytes=-0', 10) == 'invalido'


def test_ajustes_en_memoria_son_copias():
    a = AjustesMemoria()
    assert a.leer('k') is None
    a.guardar('k', {'x': 1})
    a.leer('k')['x'] = 2
    assert a.leer('k') == {'x': 1}
    a.eliminar('k'); a.eliminar('k')
    assert a.leer('k') is None


class Cursor:
    def __init__(self, bd):
        self.bd, self.fila = bd, None

    def __enter__(self): return self
    def __exit__(self, *a): return False

    def execute(self, sql, params=()):
        self.bd.append((' '.join(sql.split()), params))
        self.fila = ({'archivo': 'x'},) if sql.strip().startswith('select valor') else None

    def fetchone(self):
        return self.fila


class Conexion:
    def __init__(self, bd): self.bd = bd
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def cursor(self): return Cursor(self.bd)


def test_ajustes_postgres_usa_rol_de_servicio_y_exige_admin_para_escribir():
    bd = []
    a = AjustesPostgres('dsn', conectar=lambda dsn: Conexion(bd))
    assert a.leer('musica') == {'archivo': 'x'}
    assert bd[0][0] == 'set local role svc_catalogo' and 'app.es_admin' not in str(bd)
    bd.clear()
    a.guardar('musica', {'archivo': 'y'})
    assert any('app.es_admin' in s for s, _ in bd) and any('on conflict (clave)' in s for s, _ in bd)
    bd.clear()
    a.eliminar('musica')
    assert any('delete from catalogo.ajuste' in s for s, _ in bd) and any('app.es_admin' in s for s, _ in bd)


def test_supabase_conserva_el_content_type_de_audio_y_video():
    def m(req):
        return httpx.Response(200, content=MP4, headers={'content-type': 'video/mp4'})
    almacen = AlmacenSupabase('https://abcdefgh.supabase.co', 'sb_secret_X', 'llegueya-fotos', 'catalogo',
                              cliente=httpx.Client(transport=httpx.MockTransport(m)))
    assert almacen.leer('a' * 32 + '.mp4') == (MP4, 'video/mp4')


def test_contrato_endpoints_y_csp():
    for clave, acceso in (('GET /api/v1/catalogo/musica', 'P'), ('POST /api/v1/catalogo/admin/musica', 'A'),
                          ('DELETE /api/v1/catalogo/admin/musica', 'A'), ('GET /api/v1/catalogo/musica/{nombre}', 'P')):
        assert ENDPOINTS[clave][1] == acceso
    assert "media-src 'self';" in CSP and 'supabase.co' not in CSP.split('media-src')[1].split(';')[0]
    cabecera = open('apps/web/_headers', encoding='utf-8').read()
    assert "media-src 'self';" in cabecera and CSP.split('connect-src')[1][:40].replace(' ', '') == \
        cabecera.split('connect-src')[1][:40].replace(' ', '')


def test_firmas_estrictas_rechazan_aac_heic_y_capa_invalida():
    assert detectar_medio(b'\xff\xf1\x50\x80' + b'\x00' * 20) is None      # AAC ADTS (capa 00)
    assert detectar_medio(b'\xff\xf9\x50\x80' + b'\x00' * 20) is None
    assert detectar_medio(b'\xff\xe1' + b'\x00' * 20) is None               # capa 00
    assert detectar_medio(b'\x00\x00\x00\x18ftypheic\x00\x00\x00\x00heicmif1') is None
    assert detectar_medio(b'\x00\x00\x00\x14ftypqt  \x00\x00\x00\x00qt  ') is None
    assert detectar_medio(b'\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2')[0] == 'mp4'
    assert subir(web(), b'\xff\xf1\x50\x80' + b'\x00' * 40, 'a.aac', 'audio/aac').status_code == 422


def test_el_permiso_se_comprueba_antes_de_leer_el_cuerpo():
    c = web(admin=False)
    r = c.post('/api/v1/catalogo/admin/musica', content=b'no es multipart', headers={**H, 'Content-Type': 'application/json'})
    assert r.status_code == 403
    r = web().post('/api/v1/catalogo/admin/musica', content=b'no es multipart', headers={**H, 'Content-Type': 'application/json'})
    assert r.status_code == 422
    assert web().post('/api/v1/catalogo/admin/musica', files={'otro': ('a.mp3', MP3, 'audio/mpeg')}, headers=H).status_code == 422


class AjustesRotos(AjustesMemoria):
    def __init__(self, falla_leer=False, falla_guardar=False):
        super().__init__()
        self.falla_leer, self.falla_guardar = falla_leer, falla_guardar

    def leer(self, clave):
        if self.falla_leer:
            raise RuntimeError('la tabla catalogo.ajuste no existe')
        return super().leer(clave)

    def guardar(self, clave, valor):
        if self.falla_guardar:
            raise RuntimeError('sin permiso')
        super().guardar(clave, valor)


def test_si_falla_la_lectura_del_ajuste_se_usa_la_pista_original():
    r = web(ajustes=AjustesRotos(falla_leer=True)).get('/api/v1/catalogo/musica')
    assert r.status_code == 200 and r.json()['predeterminada'] is True


def test_si_falla_guardar_el_ajuste_no_queda_archivo_huerfano():
    almacen = AlmacenMemoria()
    m = Musica(AjustesRotos(falla_guardar=True), almacen)
    with pytest.raises(RuntimeError):
        m.reemplazar(MP3, 'mp3', 'audio/mpeg', 'x.mp3')
    assert almacen._datos == {}


def test_el_ultimo_archivo_se_sirve_de_memoria_sin_releer_el_almacen():
    class Contador(AlmacenMemoria):
        lecturas = 0

        def leer(self, clave):
            Contador.lecturas += 1
            return super().leer(clave)
    almacen = Contador()
    m = Musica(AjustesMemoria(), almacen)
    nombre = m.reemplazar(MP3, 'mp3', 'audio/mpeg', 'x.mp3')['url'].rsplit('/', 1)[1]
    for _ in range(3):
        assert m.archivo(nombre) == (MP3, 'audio/mpeg')
    assert Contador.lecturas == 1
    m.restablecer()
    assert m.archivo(nombre) is None


# ---- Sonido de notificaciones (Chaski): mismo mecanismo, ajuste propio y límite de 5 MB ----
AVISO = '/api/v1/catalogo/sonido-aviso'
ADMIN_AVISO = '/api/v1/catalogo/admin/sonido-aviso'


def subir_aviso(c, datos, nombre='ding.mp3'):
    return c.post(ADMIN_AVISO, files={'archivo': (nombre, datos, 'audio/mpeg')}, headers=H)


def test_sonido_de_aviso_original_publico_y_solo_admin_cambia():
    anon = web(admin=False)
    d = anon.get(AVISO).json()
    assert d['predeterminada'] is True and d['url'] == '/sonidos/chaski-aviso.mp3'
    assert subir_aviso(anon, MP3).status_code == 403 and anon.delete(ADMIN_AVISO, headers=H).status_code == 403


def test_sonido_de_aviso_sube_valida_limite_y_no_toca_la_musica():
    almacen = AlmacenMemoria()
    c = web(almacen=almacen)
    assert subir_aviso(c, b'GIF89a' + b'0' * 40).status_code == 422
    assert subir_aviso(c, MP3 + b'0' * (5 * 1024 * 1024)).status_code == 413
    r = subir_aviso(c, MP3, 'Ding corto.mp3')
    assert r.status_code == 201 and r.json()['nombre'] == 'Ding corto' and r.json()['predeterminada'] is False
    assert c.get(AVISO).json()['url'] == r.json()['url']
    assert c.get('/api/v1/catalogo/musica').json()['predeterminada'] is True       # la música de la puerta sigue igual
    s = c.get(r.json()['url'], headers={'Range': 'bytes=0-3'})                       # se sirve por el mismo GET con Range
    assert s.status_code == 206 and s.content == MP3[:4]
    musica = subir(c, OGG, 'b.ogg').json()
    assert len(almacen._datos) == 2 and musica['url'] != r.json()['url']            # cada ajuste guarda y borra lo suyo
    d = c.delete(ADMIN_AVISO, headers=H).json()
    assert d['predeterminada'] is True and len(almacen._datos) == 1
    assert c.get('/api/v1/catalogo/musica').json()['url'] == musica['url']


def test_contrato_del_sonido_de_aviso():
    for clave, acceso in (('GET ' + AVISO, 'P'), ('POST ' + ADMIN_AVISO, 'A'), ('DELETE ' + ADMIN_AVISO, 'A')):
        assert ENDPOINTS[clave][1] == acceso


def test_la_cache_guarda_dos_archivos_para_que_musica_y_aviso_no_se_pisen():
    class Contador(AlmacenMemoria):
        lecturas = 0

        def leer(self, clave):
            Contador.lecturas += 1
            return super().leer(clave)
    ajustes, almacen = AjustesMemoria(), Contador()
    c = web(almacen=almacen, ajustes=ajustes)
    m = c.post('/api/v1/catalogo/admin/musica', files={'archivo': ('a.mp3', MP3, 'audio/mpeg')}, headers=H).json()['url']
    a = subir_aviso(c, OGG, 'b.ogg').json()['url']
    Contador.lecturas = 0
    for _ in range(2):
        assert c.get(m).status_code == 200 and c.get(a).status_code == 200
    assert Contador.lecturas == 2   # una lectura por archivo; después salen de memoria
