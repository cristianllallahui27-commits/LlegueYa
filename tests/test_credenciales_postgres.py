"""El script de credenciales sobre una base que imita la real (migraciones hasta 20261118000200 y 8 lugares), en PostgreSQL de prueba.

Se ejecuta si existe TEST_DATABASE_URL (instancia DESECHABLE). Crea una base nueva y la borra al terminar.
"""
import importlib.util
import os
import re
import uuid
from pathlib import Path
import pytest

URL = os.getenv('TEST_DATABASE_URL')
pytestmark = pytest.mark.skipif(not URL, reason='TEST_DATABASE_URL no configurada')
ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('credenciales', ROOT / 'scripts' / 'preparar-credenciales-supabase.py')
cred = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cred)
ROLES = ['svc_identidad', 'svc_catalogo', 'svc_comunidad', 'svc_eventos', 'svc_publicidad', 'svc_recomendaciones',
         'svc_asistente', 'svc_notificaciones'] + [f'llegueya_{s}' for s in cred.SERVICIOS]
ENV = {'SUPABASE_PROJECT_URL': 'https://abcdefghij.supabase.co', 'SUPABASE_POOLER_HOST': 'aws-0-sa-east-1.pooler.supabase.com'}


@pytest.fixture(scope='module')
def base():
    import psycopg
    from psycopg.conninfo import make_conninfo, conninfo_to_dict
    nombre = 'llegueya_prueba_cred_' + uuid.uuid4().hex[:8]
    admin = psycopg.connect(URL, autocommit=True)
    admin.execute(f'create database {nombre}')
    params = dict(conninfo_to_dict(URL), dbname=nombre)
    con = psycopg.connect(make_conninfo(**params), autocommit=True)
    for r in ['anon', 'authenticated', 'service_role']:
        if not con.execute('select 1 from pg_roles where rolname=%s', (r,)).fetchone():
            con.execute(f'create role {r} nologin')
    for f in sorted((ROOT / 'supabase/migrations').glob('*.sql')):
        if f.name <= '20261118000200_catalogo_admin.sql':          # como la base real: faltan las migraciones posteriores
            con.execute(f.read_text(encoding='utf-8'))
    destinos = {}
    for l in cred._seed().LUGARES[:8]:                              # los 8 lugares que hoy tiene la base real
        if l.destino not in destinos:
            destinos[l.destino] = con.execute("insert into catalogo.destino(nombre, zona, estado) values (%s,'Ayacucho','publicado') returning id",
                                              (l.destino,)).fetchone()[0]
        con.execute("""insert into catalogo.lugar(id, destino_id, tipo, nombre, descripcion, lat, lon, estado, fuente_url, revisado_en, slug,
                       zona, resumen, como_llegar, recomendaciones, altitud_m) values (%s,%s,%s,%s,%s,%s,%s,'publicado',%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (l.id, destinos[l.destino], l.tipo, l.nombre, l.descripcion, l.lat, l.lon, l.fuente_url, l.revisado_en, l.slug,
                     l.zona, l.resumen, l.como_llegar, list(l.recomendaciones), l.altitud_m))
    con.execute("""insert into catalogo.foto_externa(lugar_id, orden, url, autor, licencia, fuente_url) values
                   ('c1a1e0de-0001-4000-8000-000000000001', 0, 'https://x.example/f.jpg', 'a', 'l', 'https://x.example')""")
    con.close()
    yield make_conninfo(**params), params
    admin.execute(f'drop database {nombre} with (force)')
    for r in ROLES:
        admin.execute(f'drop role if exists {r}')
    admin.close()


def test_sincroniza_el_catalogo_sin_pisar_nada_y_los_logins_conectan(base, tmp_path):
    import psycopg
    from psycopg.conninfo import make_conninfo
    dsn, params = base
    salida = tmp_path / 'dsn.txt'
    base_lugares = len(cred._seed().LUGARES)

    def correr(*extra):
        con = psycopg.connect(dsn)
        return cred.main(['--aplicar', '--salida', str(salida), *extra], env=ENV, conexion=con)

    def consulta(sql, *a):
        with psycopg.connect(dsn) as c:
            return c.execute(sql, a or None).fetchall()

    assert correr() == 0                                            # migraciones por defecto + logins, sin tocar el catálogo
    assert consulta('select count(*) from catalogo.lugar') == [(8,)] and consulta('select count(*) from catalogo.terminal') == [(0,)]
    with psycopg.connect(dsn) as c:                                  # el administrador ya había escrito la entrada de un lugar
        c.execute("update catalogo.lugar set entrada_costo = 'Editado por administración' where slug = 'plaza-mayor-huamanga'")
    ids_antes = {f[0] for f in consulta('select id::text from catalogo.lugar')}
    fotos_plaza = consulta("select count(*) from catalogo.foto_externa where lugar_id = 'c1a1e0de-0001-4000-8000-000000000001'")

    assert correr('--sin-migraciones', '--sincronizar-catalogo') == 0
    assert consulta('select count(*) from catalogo.lugar') == [(base_lugares,)]
    assert ids_antes <= {f[0] for f in consulta('select id::text from catalogo.lugar')}          # nada se borró
    assert consulta("select entrada_costo from catalogo.lugar where slug = 'plaza-mayor-huamanga'") == [('Editado por administración',)]
    esperadas = {l.slug: l.entrada_costo for l in cred._seed().LUGARES}
    for slug, costo in consulta('select slug, entrada_costo from catalogo.lugar'):
        assert costo == esperadas[slug] or slug == 'plaza-mayor-huamanga'                         # vacías rellenadas; lo editado intacto
    assert consulta("select count(*) from catalogo.foto_externa where lugar_id = 'c1a1e0de-0001-4000-8000-000000000001'") == fotos_plaza
    assert consulta('select count(*) from catalogo.terminal') == [(len(cred._seed().TERMINALES_INICIALES),)]
    assert consulta("select count(*) from catalogo.lugar where estado = 'publicado'") == [(base_lugares,)]
    total = consulta('select (select count(*) from catalogo.foto_externa), (select count(*) from catalogo.terminal)')
    assert correr('--sin-migraciones', '--sincronizar-catalogo') == 0                              # repetir no cambia nada
    assert consulta('select (select count(*) from catalogo.foto_externa), (select count(*) from catalogo.terminal)') == total
    assert consulta("select entrada_costo from catalogo.lugar where slug = 'plaza-mayor-huamanga'") == [('Editado por administración',)]

    # Cada login conecta con SU contraseña y ve el catálogo con su rol; la contraseña no quedó en texto plano en el servidor.
    texto = salida.read_text(encoding='utf-8')
    for s in cred.SERVICIOS:
        clave = re.search(rf'llegueya_{s}\.abcdefghij:([A-Za-z0-9]+)@', texto).group(1)
        with psycopg.connect(make_conninfo(**dict(params, user=f'llegueya_{s}', password=clave))) as c:
            c.execute(f'set local role svc_{s}')
            assert c.execute('select current_user').fetchone() == (f'svc_{s}',)
        guardado = consulta('select rolpassword from pg_authid where rolname = %s', f'llegueya_{s}')[0][0]
        assert guardado.startswith('SCRAM-SHA-256$') and clave not in guardado
        with pytest.raises(psycopg.OperationalError):
            psycopg.connect(make_conninfo(**dict(params, user=f'llegueya_{s}', password=clave + 'x')))
    assert consulta("select count(*) from pg_roles where rolname like 'llegueya_%' and (rolsuper or rolinherit or rolbypassrls)") == [(0,)]
