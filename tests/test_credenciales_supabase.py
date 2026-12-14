"""scripts/preparar-credenciales-supabase.py: simulacro, SQL idempotente y secretos fuera de la pantalla y del SQL (sin red)."""
import importlib.util
import re
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('credenciales', ROOT / 'scripts' / 'preparar-credenciales-supabase.py')
cred = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cred)

ENV = {'SUPABASE_PROJECT_URL': 'https://abcdefghij.supabase.co', 'PGHOST': 'db.abcdefghij.supabase.co', 'PGUSER': 'postgres',
       'PGPASSWORD': 'clave-de-migracion', 'SUPABASE_POOLER_HOST': 'aws-0-sa-east-1.pooler.supabase.com'}
MIG = '20261203000200_publicidad_notificaciones.sql'


class Resultado:
    def __init__(self, filas):
        self.filas = filas

    def fetchall(self):
        return self.filas


class PgConnFalsa:
    @staticmethod
    def encrypt_password(clave, rol, algoritmo):
        assert algoritmo == b'scram-sha-256'
        return b'SCRAM-SHA-256$4096:c2FsdA==$' + clave[::-1].hex().encode()[:20] + b'=:' + rol.hex().encode()[:10] + b'='


class ConexionFalsa:
    pgconn = PgConnFalsa()

    def __init__(self, falla_en=None, malos=(), lugares=()):
        self.sql, self.estado, self.falla_en, self.malos, self.cerrada = [], [], falla_en, list(malos), False
        self.lugares = list(lugares)

    def execute(self, texto):
        if self.falla_en and self.falla_en in texto:
            e = RuntimeError('boom con clave-de-migracion')
            e.sqlstate = '42P01'
            e.diag = type('D', (), {'message_primary': 'la relación «x» no existe'})()
            raise e
        self.sql.append(texto)
        if texto.startswith('select rolname'):
            return Resultado(self.malos)
        if texto.startswith('select slug'):
            return Resultado([(s,) for s in self.lugares])
        return Resultado([])

    def commit(self):
        self.estado.append('commit')

    def rollback(self):
        self.estado.append('rollback')

    def close(self):
        self.cerrada = True


def test_claves_fuertes_y_sql_idempotente_con_verificador_scram():
    a, b = cred.generar_clave(), cred.generar_clave()
    assert a != b and len(a) == 40 and re.fullmatch(r'[A-Za-z0-9]+', a)
    con = ConexionFalsa()
    v = cred.verificador(con, 'llegueya_eventos', a)
    sql = cred.sql_login('eventos', v)
    assert 'create role llegueya_eventos login noinherit' in sql and 'alter role llegueya_eventos login noinherit' in sql
    assert 'grant svc_eventos to llegueya_eventos' in sql and 'superuser' not in sql.lower() and sql.count(v) == 2
    assert a not in sql                                             # la contraseña en claro nunca viaja en el SQL
    for malo in ('corta', "x'; drop table x; --", 'SCRAM-SHA-256$4096:c2FsdA==$abc'):
        with pytest.raises(ValueError):
            cred.sql_login('eventos', malo)
    with pytest.raises(ValueError):
        cred.sql_login('identidad', v)

    class Rota:
        class pgconn:
            encrypt_password = staticmethod(lambda *a: b'texto-plano')
    with pytest.raises(ValueError):
        cred.verificador(Rota, 'llegueya_eventos', a)


def test_ref_host_y_dsn():
    assert cred.ref_proyecto(ENV) == 'abcdefghij'
    assert cred.ref_proyecto({'PGUSER': 'postgres.zzzz9'}) == 'zzzz9'
    with pytest.raises(SystemExit):
        cred.ref_proyecto({})
    assert cred.host_pooler(ENV) == ('aws-0-sa-east-1.pooler.supabase.com', None)
    assert cred.host_pooler({'PGHOST': 'aws-0-x.pooler.supabase.com'})[0] == 'aws-0-x.pooler.supabase.com'
    host, aviso = cred.host_pooler({'PGHOST': 'db.x.supabase.co'})
    assert host == cred.POOLER_POR_DEFECTO and aviso
    assert cred.host_pooler(ENV, 'otro.pooler.supabase.com')[0] == 'otro.pooler.supabase.com'
    assert cred.armar_dsn('publicidad', 'CLAVE', 'ref1', 'h.example') == \
        'postgresql://llegueya_publicidad.ref1:CLAVE@h.example:5432/postgres?sslmode=require'


def test_las_migraciones_por_defecto_existen_y_estan_en_orden():
    nombres = [p.name for p in cred.migraciones_validas(cred.MIGRACIONES_PENDIENTES)]
    assert nombres == list(cred.MIGRACIONES_PENDIENTES) == sorted(nombres)
    assert nombres[0] == '20261120000100_categorias_y_baja.sql' and nombres[-1] == '20261214000200_solicitud_baja_dueno.sql'


def test_simulacro_no_conecta_ni_escribe_ni_muestra_secretos(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(cred, 'conectar', lambda env: pytest.fail('el simulacro no debe conectarse'))
    salida = tmp_path / 'dsn.txt'
    assert cred.main(['--sincronizar-catalogo', '--salida', str(salida)], env=ENV) == 0
    texto = capsys.readouterr().out
    assert 'Simulacro' in texto and all(m in texto for m in cred.MIGRACIONES_PENDIENTES) and 'llegueya_notificaciones' in texto
    assert 'catálogo' in texto and 'clave-de-migracion' not in texto and not salida.exists()


def test_aplicar_corre_migraciones_logins_y_escribe_dsn_sin_imprimirlas(tmp_path, capsys):
    con, salida = ConexionFalsa(), tmp_path / 'tmp' / 'dsn.txt'
    assert cred.main(['--aplicar', '--migraciones', MIG, '--salida', str(salida)], env=ENV, conexion=con) == 0
    out = capsys.readouterr().out
    assert con.cerrada and con.estado == ['commit', 'commit']
    assert con.sql[0].startswith("set local lock_timeout = '10s';") and 'publicidad.solicitud_negocio' in con.sql[0]
    assert [re.search(r'grant svc_([a-z]+)', s).group(1) for s in con.sql[1:6]] == list(cred.SERVICIOS)
    contenido = salida.read_text(encoding='utf-8')
    dsns = dict(re.findall(r'^(DB_\w+_DSN)=(.+)$', contenido, re.M))
    assert set(dsns) == {f'DB_{s.upper()}_DSN' for s in cred.SERVICIOS}
    assert re.search(r'^TAREAS_CLAVE=\S{40,}$', contenido, re.M)
    for s in cred.SERVICIOS:
        d = dsns[f'DB_{s.upper()}_DSN']
        clave = re.search(rf'llegueya_{s}\.abcdefghij:([A-Za-z0-9]+)@aws-0-sa-east-1\.pooler\.supabase\.com:5432/postgres\?sslmode=require$', d).group(1)
        assert all(clave not in x for x in con.sql) and clave not in out        # ni en el SQL ni en pantalla
    assert 'clave-de-migracion' not in out and 'Listo' in out


def test_tareas_clave_se_conserva_y_sin_tareas_la_omite(tmp_path):
    salida = tmp_path / 'dsn.txt'
    for _ in range(2):
        cred.main(['--aplicar', '--sin-migraciones', '--salida', str(salida)], env=ENV, conexion=ConexionFalsa())
        if _ == 0:
            primera = re.search(r'^TAREAS_CLAVE=(\S+)$', salida.read_text(encoding='utf-8'), re.M).group(1)
    segunda = salida.read_text(encoding='utf-8')
    assert f'TAREAS_CLAVE={primera}' in segunda                      # no se regenera
    assert segunda.count('_DSN=') == 5 and cred.tareas_existente(tmp_path / 'no-existe.txt') is None
    otra = tmp_path / 'sin.txt'
    cred.main(['--aplicar', '--sin-migraciones', '--sin-tareas', '--salida', str(otra)], env=ENV, conexion=ConexionFalsa())
    assert 'TAREAS_CLAVE' not in otra.read_text(encoding='utf-8') and cred.tareas_existente(otra) is None


def test_si_una_migracion_falla_se_revierte_con_motivo_claro(tmp_path):
    con = ConexionFalsa(falla_en='plan_negocio')
    with pytest.raises(SystemExit) as e:
        cred.main(['--aplicar', '--migraciones', MIG, '--salida', str(tmp_path / 'd.txt')], env=ENV, conexion=con)
    msg = str(e.value)
    assert MIG in msg and 'la relación «x» no existe' in msg and '42P01' in msg and 'se revirtió' in msg
    assert 'clave-de-migracion' not in msg and con.estado == ['rollback'] and con.cerrada and not (tmp_path / 'd.txt').exists()


def test_login_con_privilegios_de_mas_revierte(tmp_path):
    con = ConexionFalsa(malos=[('llegueya_catalogo',)])
    with pytest.raises(SystemExit, match='revirtió'):
        cred.main(['--aplicar', '--sin-migraciones', '--salida', str(tmp_path / 'd.txt')], env=ENV, conexion=con)
    assert con.estado == ['rollback'] and not (tmp_path / 'd.txt').exists()


def test_catalogo_inserta_solo_lo_que_falta_y_nunca_pisa_ni_borra():
    todos = [l.slug for l in cred._seed().LUGARES]
    sentencias = cred.sql_catalogo(set(todos[:8]))
    texto = '\n'.join(sentencias)
    assert texto.count('insert into catalogo.lugar(') == 3                        # los 3 que faltan
    assert all(f"'{s}'" not in ''.join(x for x in sentencias if x.startswith('insert into catalogo.lugar(')) for s in todos[:8])
    assert texto.count('insert into catalogo.terminal(') == 3 and 'on conflict (id) do nothing' in texto
    assert texto.count("and entrada_costo = ''") == 11                            # entrada: solo donde esté vacía
    for s in sentencias:                                                           # nunca pisa ni borra
        assert not re.match(r'(delete|truncate|drop)', s, re.I)
        assert not s.startswith('update') or s.endswith("and entrada_costo = '';")
        assert not s.startswith('insert') or 'on conflict' in s
    # fotos solo de los lugares nuevos
    assert not any(s.startswith('insert into catalogo.foto_externa') and todos[0] in s for s in sentencias)


def test_sincronizar_catalogo_va_en_una_transaccion_y_se_revierte_si_falla(tmp_path, capsys):
    todos = [l.slug for l in cred._seed().LUGARES]
    con = ConexionFalsa(lugares=todos[:8])
    cred.main(['--aplicar', '--sin-migraciones', '--sincronizar-catalogo', '--salida', str(tmp_path / 'd.txt')], env=ENV, conexion=con)
    assert con.estado == ['commit', 'commit']                                     # catálogo y logins: una transacción cada uno
    assert sum(1 for s in con.sql if s.startswith('insert into catalogo.lugar(')) == 3
    assert '3 lugar(es) nuevo(s)' in capsys.readouterr().out
    roto = ConexionFalsa(falla_en='catalogo.terminal', lugares=todos[:8])
    with pytest.raises(SystemExit, match='catálogo falló y se revirtió'):
        cred.main(['--aplicar', '--sin-migraciones', '--sincronizar-catalogo', '--salida', str(tmp_path / 'e.txt')], env=ENV, conexion=roto)
    assert roto.estado == ['rollback'] and not (tmp_path / 'e.txt').exists()


def test_solo_migraciones_del_repositorio():
    assert cred.migraciones_validas([MIG])[0].name == MIG
    assert cred.migraciones_validas([str(ROOT / 'supabase' / 'migrations' / MIG)])[0].name == MIG
    for malo in ('no-existe.sql', 'README.md', str(ROOT / 'render.yaml')):
        with pytest.raises(SystemExit):
            cred.migraciones_validas([malo])
