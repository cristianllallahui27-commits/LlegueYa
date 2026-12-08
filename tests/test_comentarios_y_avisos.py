"""Borrar y reportar comentarios, reportes que ven los administradores y avisos en la campana."""
import pytest
from fastapi.testclient import TestClient
from services.comunidad.aplicacion import Comunidad
from services.comunidad.composicion import crear_comunidad
from services.comunidad.dominio import Autor, NoEncontrado, ReglaVulnerada, SinPermiso
from services.comunidad.infraestructura import AlmacenLocal, RepositorioMemoria
from services.gateway.composicion import crear_app
from services.identidad.aplicacion import Acceso
from tests.servidor_e2e import GoogleDoble

ANA, BETO, CARLA = Autor('a', 'Ana'), Autor('b', 'Beto'), Autor('c', 'Carla')
ORIGIN = 'http://127.0.0.1:8000'
H = {'Origin': ORIGIN}


@pytest.fixture
def com(tmp_path):
    avisos = []
    c = Comunidad(RepositorioMemoria(), AlmacenLocal(tmp_path), avisar_admins=lambda *a: avisos.append(a))
    c.avisos = avisos
    return c


def test_autopublicar_por_defecto(tmp_path, monkeypatch):
    monkeypatch.delenv('COMUNIDAD_AUTOPUBLICAR', raising=False)
    monkeypatch.setenv('COMUNIDAD_FOTOS_DIR', str(tmp_path))
    monkeypatch.delenv('DB_COMUNIDAD_DSN', raising=False)
    c = crear_comunidad()
    p = c.publicar(ANA, 'Hola desde Quinua')
    assert p.publicacion.estado == 'publicado'
    assert c.comentar(BETO, p.publicacion.id, 'Qué lindo').comentario.estado == 'publicado'
    monkeypatch.setenv('COMUNIDAD_AUTOPUBLICAR', 'false')
    assert crear_comunidad().publicar(ANA, 'Otra').publicacion.estado == 'en_revision'


def test_borrar_comentario_solo_autor_o_admin_y_oculta_respuestas(com):
    pid = com.publicar(ANA, 'Quinua').publicacion.id
    k1 = com.comentar(BETO, pid, 'Raíz').comentario
    k2 = com.comentar(ANA, pid, 'Respuesta', k1.id).comentario
    k3 = com.comentar(BETO, pid, 'Respuesta de la respuesta', k2.id).comentario
    otro = com.comentar(ANA, pid, 'Otro hilo').comentario
    with pytest.raises(SinPermiso):
        com.borrar_comentario(ANA.id, k1.id)                      # ajeno
    with pytest.raises(NoEncontrado):
        com.borrar_comentario(ANA.id, 'no-existe')
    assert len(com.hilo(pid, None)) == 4
    com.borrar_comentario(BETO.id, k1.id)                         # propio
    assert [v.comentario.id for v in com.hilo(pid, ANA.id)] == [otro.id]      # k2 y k3 cuelgan de k1
    assert com.muro(None)[0].comentarios == 1
    assert com.repo.coms[k1.id].estado == 'retirado' and k1.id in com.repo.coms   # borrado lógico: la fila sigue
    with pytest.raises(NoEncontrado):
        com.borrar_comentario(BETO.id, k1.id)                     # ya borrado
    with pytest.raises(ReglaVulnerada):
        com.comentar(ANA, pid, 'No debería', k1.id)               # no se responde a un comentario borrado
    com.borrar_comentario('admin-x', otro.id, es_admin=True)      # admin borra el ajeno
    assert com.hilo(pid, None) == []


def test_reportar_comentario(com):
    pid = com.publicar(ANA, 'Quinua').publicacion.id
    k = com.comentar(BETO, pid, 'Comprad seguidores en mi web').comentario
    with pytest.raises(ReglaVulnerada):
        com.reportar_comentario(BETO.id, k.id, 'Otro')                       # propio
    with pytest.raises(ReglaVulnerada):
        com.reportar_comentario(CARLA.id, k.id, 'Me cae mal')                # motivo fuera de la lista
    with pytest.raises(NoEncontrado):
        com.reportar_comentario(CARLA.id, 'nada', 'Otro')
    r, nuevo = com.reportar_comentario(CARLA.id, k.id, 'Spam o publicidad engañosa', 'Vende seguidores')
    assert nuevo and r.tipo == 'comentario' and r.comentario_id == k.id and r.publicacion_id == pid
    r2, nuevo2 = com.reportar_comentario(CARLA.id, k.id, 'Otro')             # idempotente
    assert not nuevo2 and r2.id == r.id and len(com.repo.reportes('pendiente')) == 1
    # El aviso a administración sale una vez, sin nombres de personas.
    assert len(com.avisos) == 1
    tipo, titulo, texto, enlace, clave = com.avisos[0]
    assert titulo == 'Nuevo reporte de comentario: Spam o publicidad engañosa' and enlace == '#/admin'
    assert 'Beto' not in texto + titulo and 'Carla' not in texto + titulo
    # Un reporte de publicación también avisa y no choca con el de comentario.
    com.reportar(CARLA.id, pid, 'Otro')
    assert com.avisos[1][1] == 'Nuevo reporte de publicación: Otro'
    # Retirar desde el panel retira solo el comentario.
    com.resolver_reporte(r.id, True)
    assert com.hilo(pid, None) == [] and com.muro(None)[0].publicacion.estado == 'publicado'
    assert len(com.reportes()) == 1                                           # queda el de la publicación


def test_desestimar_reporte_de_comentario_no_retira(com):
    pid = com.publicar(ANA, 'Quinua').publicacion.id
    k = com.comentar(BETO, pid, 'Hola').comentario
    r, _ = com.reportar_comentario(CARLA.id, k.id, 'Otro')
    com.resolver_reporte(r.id, False)
    assert len(com.hilo(pid, None)) == 1 and com.repo.reportes('desestimado')[0].tipo == 'comentario'


# ------------------------------------------------------------------ HTTP
@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv('COMUNIDAD_FOTOS_DIR', str(tmp_path))
    monkeypatch.delenv('COMUNIDAD_AUTOPUBLICAR', raising=False)
    monkeypatch.setenv('ADMIN_CORREOS', 'admin@llegueya.test')
    return crear_app((ORIGIN, Acceso(GoogleDoble())))


def cliente(app):
    c = TestClient(app, base_url=ORIGIN, follow_redirects=False)
    r = c.post('/api/v1/auth/google', headers=H)
    c.get(r.headers['location'])
    return c


def test_http_borrar_reportar_y_avisar(app):
    admin, viajero = cliente(app), cliente(app)
    pid = viajero.post('/api/v1/comunidad/publicaciones', data={'texto': 'Mi viaje'}, headers=H).json()
    assert pid['estado'] == 'publicado' and pid['es_mia'] is True
    pid = pid['id']
    mio = viajero.post(f'/api/v1/comunidad/publicaciones/{pid}/comentarios', json={'texto': 'Mío'}, headers=H).json()
    ajeno = admin.post(f'/api/v1/comunidad/publicaciones/{pid}/comentarios', json={'texto': 'Del admin'}, headers=H).json()
    items = {i['id']: i for i in viajero.get(f'/api/v1/comunidad/publicaciones/{pid}/comentarios').json()['items']}
    assert items[mio['id']]['es_mio'] and items[mio['id']]['puede_borrar']
    assert not items[ajeno['id']]['es_mio'] and not items[ajeno['id']]['puede_borrar']
    assert all(i['puede_borrar'] for i in admin.get(f'/api/v1/comunidad/publicaciones/{pid}/comentarios').json()['items'])
    muro = admin.get('/api/v1/comunidad/muro').json()['items'][0]
    assert muro['comentarios'] == 2 and muro['es_mia'] is False
    # Permisos y sesión.
    assert TestClient(app, base_url=ORIGIN).delete(f'/api/v1/comunidad/comentarios/{mio["id"]}', headers=H).status_code == 401
    assert viajero.delete(f'/api/v1/comunidad/comentarios/{ajeno["id"]}', headers=H).status_code == 403
    assert viajero.delete('/api/v1/comunidad/comentarios/nada', headers=H).status_code == 404
    # Reportar: no el propio; el ajeno sí, y repetirlo responde 200 sin duplicar.
    cuerpo = {'motivo': 'Spam o publicidad engañosa', 'detalle': 'Vende cosas'}
    assert viajero.post(f'/api/v1/comunidad/comentarios/{mio["id"]}/reportes', json=cuerpo, headers=H).status_code == 422
    assert viajero.post(f'/api/v1/comunidad/comentarios/{ajeno["id"]}/reportes', json={'motivo': 'x'}, headers=H).status_code == 422
    assert viajero.post(f'/api/v1/comunidad/comentarios/{ajeno["id"]}/reportes', json=cuerpo, headers=H).status_code == 201
    assert viajero.post(f'/api/v1/comunidad/comentarios/{ajeno["id"]}/reportes', json=cuerpo, headers=H).status_code == 200
    # El admin ve el reporte (tipo comentario, texto, autor, publicación) y el aviso en la campana.
    rep = admin.get('/api/v1/admin/reportes').json()['items']
    assert len(rep) == 1 and rep[0]['tipo'] == 'comentario' and rep[0]['comentario']['texto'] == 'Del admin'
    assert rep[0]['comentario']['autor']['nombre'] and rep[0]['publicacion']['id'] == pid
    n = admin.get('/api/v1/notificaciones').json()
    assert n['sin_leer'] == 1 and n['items'][0]['titulo'] == 'Nuevo reporte de comentario: Spam o publicidad engañosa'
    assert n['items'][0]['enlace'] == '#/admin'
    assert admin.get('/api/v1/notificaciones').json()['sin_leer'] == 1          # sin duplicar al volver a abrir
    assert viajero.get('/api/v1/notificaciones').json()['items'] == []         # solo administradores
    # El admin retira el comentario reportado desde el panel.
    assert admin.post(f'/api/v1/admin/reportes/{rep[0]["id"]}', json={'retirar': True}, headers=H).json()['retirado'] is True
    assert ajeno['id'] not in [i['id'] for i in viajero.get(f'/api/v1/comunidad/publicaciones/{pid}/comentarios').json()['items']]
    assert admin.get('/api/v1/admin/reportes').json()['items'] == []
    # El autor borra el suyo (204) y desaparece.
    assert viajero.delete(f'/api/v1/comunidad/comentarios/{mio["id"]}', headers=H).status_code == 204
    assert viajero.get(f'/api/v1/comunidad/publicaciones/{pid}/comentarios').json()['items'] == []
    assert admin.get('/api/v1/comunidad/muro').json()['items'][0]['comentarios'] == 0


def test_http_reporte_de_publicacion_avisa_al_admin(app):
    admin, viajero = cliente(app), cliente(app)
    pid = admin.post('/api/v1/comunidad/publicaciones', data={'texto': 'Anuncio sospechoso'}, headers=H).json()['id']
    assert viajero.post(f'/api/v1/comunidad/publicaciones/{pid}/reportes', json={'motivo': 'Otro'}, headers=H).status_code == 201
    n = admin.get('/api/v1/notificaciones').json()
    assert n['items'][0]['titulo'] == 'Nuevo reporte de publicación: Otro' and n['items'][0]['tipo'] == 'reporte_publicacion'
    rep = admin.get('/api/v1/admin/reportes').json()['items']
    assert rep[0]['tipo'] == 'publicacion' and rep[0]['comentario'] is None
