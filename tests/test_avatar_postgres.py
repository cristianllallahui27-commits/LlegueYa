"""PostgreSQL real: el avatar propio (foto de perfil de LlegueYa) se puede guardar al publicar y comentar.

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
USUARIO = '00000000-0000-4000-8000-0000000000e2'
PROPIA = f'/api/v1/perfil/{USUARIO}/foto?v=' + 'a1' * 16 + '.jpg'


@pytest.fixture(scope='module')
def dsn():
    import psycopg
    from psycopg.conninfo import conninfo_to_dict, make_conninfo
    base = 'llegueya_avatar_' + uuid.uuid4().hex[:8]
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
    con.execute("create role prueba_avatar login password 'clave-solo-prueba' noinherit")
    con.execute('grant svc_comunidad to prueba_avatar')
    con.close()
    yield make_conninfo(**dict(params, user='prueba_avatar', password='clave-solo-prueba'))
    admin.execute(f'drop database {base} with (force)')
    for r in ['prueba_avatar'] + ROLES:   # los roles son de todo el clúster: se dejan como estaban
        admin.execute(f'drop role if exists {r}')
    admin.close()


def test_publicar_y_comentar_con_el_avatar_propio(dsn, tmp_path):
    from services.comunidad.aplicacion import Comunidad
    from services.comunidad.dominio import Autor
    from services.comunidad.infraestructura import AlmacenLocal, RepositorioPostgres
    repo = RepositorioPostgres(dsn)
    comunidad = Comunidad(repo, AlmacenLocal(tmp_path), autopublicar=True)
    ana = Autor(USUARIO, 'Ana', PROPIA)
    pub = comunidad.publicar(ana, 'Con mi foto de perfil')
    comunidad.comentar(ana, pub.publicacion.id, 'Y comento con ella')
    assert comunidad.muro(None)[0].publicacion.autor.avatar == PROPIA
    assert comunidad.hilo(pub.publicacion.id, None)[0].comentario.autor.avatar == PROPIA
    google = Autor(USUARIO, 'Ana', 'https://lh3.googleusercontent.com/a/foto')   # la de Google sigue valiendo
    comunidad.publicar(google, 'Otra vez con la de Google')
    comunidad.publicar(Autor(USUARIO, 'Ana'), 'Sin foto')


@pytest.mark.parametrize('avatar', ['/etc/passwd', '/api/v1/perfil/x/foto?v=' + 'a' * 32 + '.jpg', '//evil.com/x.jpg',
                                    f'/api/v1/perfil/{USUARIO}/foto', f'/api/v1/perfil/{USUARIO}/foto?v=' + 'a' * 32 + '.gif',
                                    'http://inseguro.pe/a.jpg', 'javascript:alert(1)'])
def test_rechaza_urls_relativas_o_raras(dsn, avatar):
    import psycopg
    with psycopg.connect(dsn) as con:
        con.execute('set local role svc_comunidad')
        otro = str(uuid.uuid4())
        con.execute("select set_config('app.usuario_id', %s, true)", (otro,))
        with pytest.raises(psycopg.errors.CheckViolation):
            con.execute('insert into comunidad.autor(usuario_id, nombre_visible, avatar_url) values (%s,%s,%s)', (otro, 'X', avatar))
