"""PostgreSQL real: el seudónimo cambia el nombre del autor en TODO lo ya publicado (se lee por unión, sin copias) y conserva su avatar.

Se ejecuta si existe TEST_DATABASE_URL (instancia DESECHABLE). Crea una base nueva y la borra al terminar.
"""
import os
import uuid
from pathlib import Path
import pytest

URL = os.getenv('TEST_DATABASE_URL')
pytestmark = pytest.mark.skipif(not URL, reason='TEST_DATABASE_URL no configurada')
ROOT = Path(__file__).resolve().parents[1]
ROLES = ['svc_identidad', 'svc_catalogo', 'svc_comunidad', 'svc_eventos', 'svc_publicidad',
         'svc_recomendaciones', 'svc_asistente', 'svc_notificaciones']
USUARIO = '00000000-0000-4000-8000-0000000000e5'
AVATAR = f'/api/v1/perfil/{USUARIO}/foto?v=' + 'b2' * 16 + '.jpg'


@pytest.fixture(scope='module')
def dsn():
    import psycopg
    from psycopg.conninfo import conninfo_to_dict, make_conninfo
    base = 'llegueya_alias_' + uuid.uuid4().hex[:8]
    admin = psycopg.connect(URL, autocommit=True)
    admin.execute(f'create database {base}')
    params = conninfo_to_dict(URL)
    params['dbname'] = base
    con = psycopg.connect(make_conninfo(**params), autocommit=True)
    for r in ['anon', 'authenticated', 'service_role']:
        if not con.execute('select 1 from pg_roles where rolname=%s', (r,)).fetchone():
            con.execute(f'create role {r} nologin')
    for f in sorted((ROOT / 'supabase/migrations').glob('*.sql')):
        con.execute(f.read_text(encoding='utf-8'))
    con.execute("create role prueba_alias login password 'clave-solo-prueba' noinherit")
    con.execute('grant svc_comunidad to prueba_alias')
    con.close()
    yield make_conninfo(**dict(params, user='prueba_alias', password='clave-solo-prueba'))
    admin.execute(f'drop database {base} with (force)')
    for r in ['prueba_alias'] + ROLES:
        admin.execute(f'drop role if exists {r}')
    admin.close()


def test_renombrar_autor_actualiza_lo_publicado_y_conserva_el_avatar(dsn, tmp_path):
    from services.comunidad.aplicacion import Comunidad
    from services.comunidad.dominio import Autor
    from services.comunidad.infraestructura import AlmacenLocal, RepositorioPostgres
    comunidad = Comunidad(RepositorioPostgres(dsn), AlmacenLocal(tmp_path), autopublicar=True)
    ana = Autor(USUARIO, 'Ana Real Gómez', AVATAR)
    pub = comunidad.publicar(ana, 'Antes del seudónimo')
    comunidad.comentar(ana, pub.publicacion.id, 'Un comentario')
    assert comunidad.muro(None)[0].publicacion.autor.nombre == 'Ana Real Gómez'
    comunidad.renombrar_autor(USUARIO, 'Zorro Andino')
    vista = comunidad.muro(None)[0].publicacion.autor
    assert (vista.nombre, vista.avatar) == ('Zorro Andino', AVATAR)
    assert comunidad.hilo(pub.publicacion.id, None)[0].comentario.autor.nombre == 'Zorro Andino'
    assert [(a.nombre, n) for a, n in comunidad.autores()] == [('Zorro Andino', 1)]
    comunidad.renombrar_autor(USUARIO, 'Ana Real Gómez')                 # quitar el seudónimo: vuelve el nombre real
    assert comunidad.muro(None)[0].publicacion.autor.nombre == 'Ana Real Gómez'
    comunidad.renombrar_autor(str(uuid.uuid4()), 'Nadie')               # un autor que nunca publicó: no crea filas
    assert len(comunidad.autores()) == 1
    comunidad.publicar(Autor(USUARIO, 'Zorro Andino', AVATAR), 'Después')    # publicar de nuevo refresca el nombre vigente
    assert {v.publicacion.autor.nombre for v in comunidad.muro(None)} == {'Zorro Andino'}
