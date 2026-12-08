"""Persistencia de eventos: adaptador PostgreSQL (foto, historia y programa por día).

Parte 1 (siempre): el adaptador con una conexión simulada, para comprobar el SQL y la conversión.
Parte 2 (con TEST_DATABASE_URL, instancia DESECHABLE): migraciones + RLS reales; un repositorio nuevo
sobre la misma base simula el reinicio del servidor.
"""
import os
import uuid
from datetime import date
from pathlib import Path
import pytest
from services.eventos.aplicacion import Calendario
from services.eventos.composicion import crear_repositorio_eventos
from services.eventos.dominio import DiaPrograma, Evento
from services.eventos.infraestructura import EVENTOS_DEMO, RepositorioMemoria, RepositorioPostgres

URL = os.getenv('TEST_DATABASE_URL')
ROOT = Path(__file__).resolve().parents[1]
FOTO = '/api/v1/catalogo/fotos/' + 'a' * 32 + '.jpg'


def _evento(**extra):
    base = dict(id=str(uuid.uuid4()), titulo='Fiesta de prueba', descripcion='d', lugar_texto='Huamanga', lugar_slug=None,
                inicio=date(2027, 5, 1), fin=date(2027, 5, 3), estado='confirmado', fecha_referencial=False,
                fuente='f', fuente_url='')
    base.update(extra)
    return Evento(**base)


# ------------------------------------------------------------ conexión simulada
class _Cur:
    def __init__(self, con):
        self.con = con

    def execute(self, sql, params=()):
        self.con.log.append((sql, params))

    def fetchone(self):
        return self.con.siembra

    def fetchall(self):
        return self.con.filas

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class _Con:
    def __init__(self, filas=(), siembra=None):
        self.log, self.filas, self.siembra = [], list(filas), siembra

    def cursor(self):
        return _Cur(self)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_adaptador_simulado_guarda_lee_y_siembra_una_vez():
    con = _Con(siembra=('iniciales',))
    repo = RepositorioPostgres('dsn', conectar=lambda dsn: con, iniciales=EVENTOS_DEMO[:2])
    e = _evento(foto_url=FOTO, historia=' Origen. ', programa=[DiaPrograma(date(2027, 5, 2), 'Procesión', 'Plaza')])
    con.filas = [(e.id, e.titulo, e.descripcion, e.lugar_texto, None, e.inicio, e.fin, e.estado, False, e.fuente,
                  e.fuente_url, FOTO, 'Origen.', [{'dia': '2027-05-02', 'titulo': 'Procesión', 'detalle': 'Plaza'}], 'no')]
    assert repo.listar() == [e]
    insertados = [p for s, p in con.log if s.lstrip().startswith('insert into eventos.calendario(')]
    assert len(insertados) == 2                       # siembra inicial
    con.log.clear()
    repo.listar()                                     # no vuelve a sembrar en la misma instancia
    assert not any('calendario_siembra' in s for s, _ in con.log)
    con.log.clear()
    repo.guardar(e)
    assert any("app.es_admin" in s for s, _ in con.log) and any(p and p[11] == FOTO for s, p in con.log)
    repo.eliminar(e.id)
    u, ev = '11111111-1111-4111-8111-111111111111', '22222222-2222-4222-8222-222222222222'
    con.filas = [(ev,)]
    assert repo.suscripciones(u) == {ev}
    repo.suscribir(u, ev, True)
    repo.suscribir(u, ev, False)
    assert any('app.usuario_id' in s for s, _ in con.log)
    # Un identificador que no es UUID no llega a la base (daría error 500): sin suscripciones y sin efecto.
    con.log.clear()
    assert repo.suscripciones('u1') == set()
    repo.suscribir('u1', ev, True)
    repo.suscribir(u, 'e1', True)
    assert con.log == []


def test_siembra_no_repite_si_ya_se_hizo():
    con = _Con(siembra=None)
    repo = RepositorioPostgres('dsn', conectar=lambda dsn: con)
    repo.listar()
    assert not any(s.lstrip().startswith('insert into eventos.calendario(') for s, _ in con.log)


def test_composicion_elige_repositorio(monkeypatch):
    monkeypatch.delenv('DB_EVENTOS_DSN', raising=False)
    assert isinstance(crear_repositorio_eventos(), RepositorioMemoria)
    monkeypatch.setenv('DB_EVENTOS_DSN', 'postgresql://x:y@localhost/z')
    repo = crear_repositorio_eventos()
    assert isinstance(repo, RepositorioPostgres) and repo.dsn == 'postgresql://x:y@localhost/z'


# ------------------------------------------------------------ PostgreSQL real
@pytest.fixture(scope='module')
def dsn_eventos():
    if not URL:
        pytest.skip('TEST_DATABASE_URL no configurada')
    import psycopg
    from psycopg.conninfo import make_conninfo, conninfo_to_dict
    base = 'llegueya_prueba_' + uuid.uuid4().hex[:8]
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
    con.execute((ROOT / 'supabase/migrations/20261203000100_eventos_persistencia.sql').read_text(encoding='utf-8'))  # idempotente
    con.execute("create role prueba_eventos login password 'clave-solo-prueba' noinherit")
    con.execute('grant svc_eventos to prueba_eventos')
    con.close()
    yield make_conninfo(**dict(params, user='prueba_eventos', password='clave-solo-prueba'))
    admin.execute(f'drop database {base} with (force)')
    for r in ['prueba_eventos', 'svc_identidad', 'svc_catalogo', 'svc_comunidad', 'svc_eventos', 'svc_publicidad',
              'svc_recomendaciones', 'svc_asistente']:
        admin.execute(f'drop role if exists {r}')
    admin.close()


def test_postgres_guarda_actualiza_borra_y_sobrevive_al_reinicio(dsn_eventos):
    repo = RepositorioPostgres(dsn_eventos)
    assert {e.id for e in repo.listar()} == {e.id for e in EVENTOS_DEMO}       # siembra inicial
    cal = Calendario(repo, hoy=lambda: date(2027, 1, 1))
    nuevo = cal.crear(dict(titulo='Fiesta nueva', descripcion='d', lugar_texto='Quinua', lugar_slug=None,
                           inicio=date(2027, 9, 1), fin=date(2027, 9, 3), historia='Su origen.',
                           programa=[DiaPrograma(date(2027, 9, 2), 'Danzas', 'En la plaza')]))
    cal.editar(nuevo.id, dict(foto_url=FOTO, programa=[DiaPrograma(date(2027, 9, 1), 'Apertura', ''),
                                                       DiaPrograma(date(2027, 9, 3), 'Cierre', 'Misa')]))
    reinicio = RepositorioPostgres(dsn_eventos)                                # repositorio nuevo = servidor reiniciado
    guardado = next(e for e in reinicio.listar() if e.id == nuevo.id)
    assert guardado.foto_url == FOTO and guardado.historia == 'Su origen.'
    assert [(d.dia, d.titulo, d.detalle) for d in guardado.programa] == [
        (date(2027, 9, 1), 'Apertura', ''), (date(2027, 9, 3), 'Cierre', 'Misa')]
    Calendario(reinicio).eliminar(nuevo.id)
    assert nuevo.id not in {e.id for e in RepositorioPostgres(dsn_eventos).listar()}


def test_postgres_no_resiembra_eventos_borrados_y_guarda_suscripciones(dsn_eventos):
    repo = RepositorioPostgres(dsn_eventos)
    borrado = EVENTOS_DEMO[0].id
    repo.listar()
    repo.eliminar(borrado)
    otro = RepositorioPostgres(dsn_eventos)
    assert borrado not in {e.id for e in otro.listar()}
    u1, u2 = str(uuid.uuid4()), str(uuid.uuid4())
    eid = EVENTOS_DEMO[1].id
    otro.suscribir(u1, eid, True)
    otro.suscribir(u1, eid, True)                                              # idempotente
    assert otro.suscripciones(u1) == {eid} and otro.suscripciones(u2) == set()  # RLS por usuario
    otro.suscribir(u1, eid, False)
    assert RepositorioPostgres(dsn_eventos).suscripciones(u1) == set()


def test_postgres_sin_admin_no_puede_escribir(dsn_eventos):
    import psycopg
    with psycopg.connect(dsn_eventos) as c:
        c.execute('set local role svc_eventos')
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("insert into eventos.calendario(id, titulo, inicio, fin, estado) values (gen_random_uuid(),'x','2027-01-01','2027-01-01','confirmado')")
