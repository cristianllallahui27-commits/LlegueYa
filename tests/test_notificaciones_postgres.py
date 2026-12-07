"""Notificaciones sobre PostgreSQL real: avisos, leído/sin leer y deduplicación por hito sobreviven a un reinicio.

Se ejecuta si existe TEST_DATABASE_URL (instancia DESECHABLE). Crea una base nueva con todas las migraciones y la borra.
"""
import os
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
import pytest
from services.notificaciones.aplicacion import MAX_POR_USUARIO, Notificaciones
from services.notificaciones.dominio import NoEncontrada, ReglaNotificacion
from services.notificaciones.infraestructura import RepositorioPostgres

URL = os.getenv('TEST_DATABASE_URL')
pytestmark = pytest.mark.skipif(not URL, reason='TEST_DATABASE_URL no configurada')
ROOT = Path(__file__).resolve().parents[1]
INICIO = datetime(2026, 12, 1, 15, 0, tzinfo=timezone.utc)
ROLES = ['svc_identidad', 'svc_catalogo', 'svc_comunidad', 'svc_eventos', 'svc_publicidad', 'svc_recomendaciones',
         'svc_asistente', 'svc_notificaciones']


@pytest.fixture(scope='module')
def dsn():
    import psycopg
    from psycopg.conninfo import make_conninfo, conninfo_to_dict
    base = 'llegueya_prueba_not_' + uuid.uuid4().hex[:8]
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
    con.execute("create role prueba_notificaciones login password 'clave-solo-prueba' noinherit")
    con.execute('grant svc_notificaciones to prueba_notificaciones')
    con.close()
    yield make_conninfo(**dict(params, user='prueba_notificaciones', password='clave-solo-prueba'))
    admin.execute(f'drop database {base} with (force)')
    for r in ['prueba_notificaciones'] + ROLES:
        admin.execute(f'drop role if exists {r}')
    admin.close()


def servicio(dsn, t):
    return Notificaciones(RepositorioPostgres(dsn), reloj=lambda: t[0])


def test_avisos_leidos_y_dedupl_sobreviven_al_reinicio(dsn):
    t = [INICIO]
    a = servicio(dsn, t)
    u, otro = 'n-' + uuid.uuid4().hex, 'n-' + uuid.uuid4().hex
    n1 = a.crear(u, 'plan_por_vencer', 'Vence en 7 días', 'Renueva tu plan', '#/mi-espacio', clave='plan:x:7')
    t[0] += timedelta(hours=1)
    n2 = a.crear(u, 'plan_vencido', 'Venció', 'Pasó a Básico', clave='plan:x:0')
    assert a.crear(u, 'plan_por_vencer', 'Otra vez', 'Duplicado', clave='plan:x:7') is None
    assert a.avisar(otro, 'x', 'Ajeno', 'Solo de otro') is True
    a.marcar_leida(u, n1.id)

    b = servicio(dsn, [INICIO + timedelta(days=1)])               # «reinicio»
    lista = b.listar(u)
    assert [n.id for n in lista] == [n2.id, n1.id]                # más recientes primero
    assert (lista[1].titulo, lista[1].enlace, lista[1].leida, lista[1].clave) == ('Vence en 7 días', '#/mi-espacio', True, 'plan:x:7')
    assert lista[0].creada == n2.creada and lista[0].leida is False
    assert b.sin_leer(u) == 1
    assert b.avisar(u, 'plan_por_vencer', 'Repetido', 'Duplicado tras reinicio', clave='plan:x:7') is False
    assert len(b.listar(u)) == 2
    with pytest.raises(ReglaNotificacion):
        b.crear(u, 'x', 'Enlace externo', 'texto', 'https://malo.example')
    assert b.marcar_todas(u) == 1 and b.sin_leer(u) == 0
    assert servicio(dsn, t).marcar_todas(u) == 0
    assert [n.titulo for n in b.listar(otro)] == ['Ajeno']        # cada usuario solo ve lo suyo
    with pytest.raises(NoEncontrada):
        b.marcar_leida(otro, n1.id)                               # aviso ajeno: no existe para este usuario
    with pytest.raises(NoEncontrada):
        b.marcar_leida(u, str(uuid.uuid4()))


def test_poda_conserva_las_mas_recientes(dsn):
    t = [INICIO]
    n = servicio(dsn, t)
    u = 'poda-' + uuid.uuid4().hex
    repo = RepositorioPostgres(dsn)
    for i in range(5):
        t[0] += timedelta(minutes=1)
        n.crear(u, 'x', f'Aviso {i}', 'texto')
    repo.podar(u, 3)
    assert [x.titulo for x in n.listar(u)] == ['Aviso 4', 'Aviso 3', 'Aviso 2']
    assert MAX_POR_USUARIO >= 3


def test_rls_aisla_usuarios_y_exige_contexto(dsn):
    import psycopg
    a, b = 'rls-' + uuid.uuid4().hex, 'rls-' + uuid.uuid4().hex
    servicio(dsn, [INICIO]).crear(a, 'x', 'Privado', 'texto')
    with psycopg.connect(dsn) as c:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute('select * from notificaciones.aviso')      # sin set role no hay permisos
    with psycopg.connect(dsn) as c:
        c.execute('set local role svc_notificaciones')
        assert c.execute('select count(*) from notificaciones.aviso').fetchone()[0] == 0     # sin contexto no se ve nada
        c.execute("select set_config('app.usuario_id', %s, true)", (b,))
        assert c.execute('select count(*) from notificaciones.aviso').fetchone()[0] == 0     # otro usuario tampoco
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("insert into notificaciones.aviso(id,usuario_id,tipo,titulo,texto,creada) values ('z',%s,'x','t','t',now())", (a,))


def test_duplicado_por_clave_de_otro_proceso_se_descarta_y_nul_se_rechaza(dsn):
    from services.notificaciones.dominio import Notificacion
    t = [INICIO]
    n = servicio(dsn, t)
    repo = RepositorioPostgres(dsn)
    u = 'dup-' + uuid.uuid4().hex
    primero = n.crear(u, 'x', 'Hito', 'texto', clave='hito:1')
    # Otro proceso que no vio el aviso crea el mismo hito con otro id: la base lo descarta y se informa.
    gemelo = Notificacion(str(uuid.uuid4()), u, 'x', 'Hito', 'texto', INICIO, '', False, 'hito:1')
    assert repo.guardar(gemelo) is False
    assert repo.guardar(primero) is True                              # actualizar el mismo aviso sí funciona
    assert [x.id for x in n.listar(u)] == [primero.id]
    with pytest.raises(ReglaNotificacion):
        n.crear(u, 'x', 'Con\x00NUL', 'texto')
    assert len(n.listar(u)) == 1
