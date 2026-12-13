"""Básico sin fecha límite y guías acreditados sobre PostgreSQL real (migraciones 20261213000100 y 20261213000200).

Se ejecuta si existe TEST_DATABASE_URL (instancia DESECHABLE). Crea una base nueva con todas las migraciones y la borra al terminar.
"""
import os
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
import pytest
from services.catalogo.aplicacion import Catalogo
from services.catalogo.dominio import DatosLugarInvalidos, GuiaNoAcreditado, LimiteAportes
from services.catalogo.infraestructura import FavoritosPostgres, RepositorioPostgres as LugaresPostgres
from services.publicidad.aplicacion import Publicidad
from services.publicidad.dominio import ReglaPublicidad
from services.publicidad.infraestructura import AlmacenMemoria, RepositorioPostgres
from tests.datos_negocio import HUAMANGA

URL = os.getenv('TEST_DATABASE_URL')
pytestmark = pytest.mark.skipif(not URL, reason='TEST_DATABASE_URL no configurada')
ROOT = Path(__file__).resolve().parents[1]
INICIO = datetime(2026, 12, 13, 15, 0, tzinfo=timezone.utc)
ROLES = ['svc_identidad', 'svc_catalogo', 'svc_comunidad', 'svc_eventos', 'svc_publicidad', 'svc_recomendaciones',
         'svc_asistente', 'svc_notificaciones']
PDF = b'%PDF-1.4\n' + b'0' * 200
FICHA = {'apodo': 'Rosa', 'servicios': ['arqueologia'], 'anios': 5, 'experiencia': 'Guío en Wari.', 'plus': 'Hablo quechua', 'lugares': ['wari'],
         'numero': '966000111'}
RUC_GUIA = '10123456781'


@pytest.fixture(scope='module')
def base():
    import psycopg
    from psycopg.conninfo import make_conninfo, conninfo_to_dict
    nombre = 'llegueya_prueba_guia_' + uuid.uuid4().hex[:8]
    admin = psycopg.connect(URL, autocommit=True)
    admin.execute(f'create database {nombre}')
    params = conninfo_to_dict(URL)
    params['dbname'] = nombre
    con = psycopg.connect(make_conninfo(**params), autocommit=True)
    for r in ['anon', 'authenticated', 'service_role']:
        if not con.execute('select 1 from pg_roles where rolname=%s', (r,)).fetchone():
            con.execute(f'create role {r} nologin')
    for f in sorted((ROOT / 'supabase/migrations').glob('*.sql')):
        con.execute(f.read_text(encoding='utf-8'))
    for svc in ('publicidad', 'catalogo'):
        con.execute(f"create role prueba_guia_{svc} login password 'clave-solo-prueba' noinherit")
        con.execute(f'grant svc_{svc} to prueba_guia_{svc}')
    yield con, {s: make_conninfo(**dict(params, user=f'prueba_guia_{s}', password='clave-solo-prueba')) for s in ('publicidad', 'catalogo')}
    con.close()
    admin.execute(f'drop database {nombre} with (force)')
    for r in ['prueba_guia_publicidad', 'prueba_guia_catalogo'] + ROLES:
        admin.execute(f'drop role if exists {r}')
    admin.close()


ALMACEN = AlmacenMemoria()   # el almacén de archivos sobrevive al «reinicio» (en producción es disco o Supabase Storage)


def servidor(dsn, t):
    """Un «arranque»: repositorios nuevos sobre la misma base."""
    pub = Publicidad(RepositorioPostgres(dsn['publicidad']), reloj=lambda: t[0], almacen=ALMACEN, lugares_publicados=lambda slugs: {s: s.title() for s in slugs if s == 'wari'},
                     nombre_publico=lambda uid: {'viajero-1': 'Qori'}.get(uid))
    cat = Catalogo(LugaresPostgres(dsn['catalogo']), FavoritosPostgres(dsn['catalogo']), guia_acreditado=pub.guia_acreditado, reloj=lambda: t[0])
    return pub, cat


def test_basico_sin_fecha_limite_en_la_base(base):
    con, dsn = base
    pub, _ = servidor(dsn, [INICIO])
    planes = {p.nivel: p for p in pub.planes(solo_activos=False)}
    assert planes['basico'].duracion_dias == 0 and planes['basico'].sin_fecha_limite
    assert planes['plus'].duracion_dias == 30 and planes['premium'].duracion_dias == 365
    import psycopg
    with pytest.raises(psycopg.errors.CheckViolation):                 # el Básico no admite días
        con.execute("update publicidad.plan_negocio set duracion_dias = 30 where id = 'basico'")
    with pytest.raises(psycopg.errors.CheckViolation):                 # un plan de pago sí los exige
        con.execute("update publicidad.plan_negocio set duracion_dias = 0 where id = 'plus'")
    with pytest.raises(psycopg.errors.CheckViolation):
        con.execute("update publicidad.plan_negocio set duracion_dias = 366 where id = 'premium'")
    # Una base anterior (Básico con 30 días y la regla vieja) se corrige al aplicar la migración, y repetirla no cambia nada.
    con.execute('alter table publicidad.plan_negocio drop constraint plan_negocio_duracion_por_nivel')
    con.execute("update publicidad.plan_negocio set duracion_dias = 30 where id = 'basico'")
    migracion = (ROOT / 'supabase/migrations/20261213000100_plan_basico_sin_fecha_limite.sql').read_text(encoding='utf-8')
    con.execute(migracion)
    con.execute(migracion)
    assert con.execute("select duracion_dias from publicidad.plan_negocio where id = 'basico'").fetchone()[0] == 0
    assert con.execute("select duracion_dias from publicidad.plan_negocio where id = 'plus'").fetchone()[0] == 30


def test_basico_aprobado_no_recibe_fin_y_el_editor_no_le_pone_dias(base):
    _, dsn = base
    pub, _ = servidor(dsn, [INICIO])
    basico = next(p for p in pub.planes() if p.nivel == 'basico')
    s = pub.solicitar('u-basico', 'Rosa', 'Picantería', 'restaurante', 'Comida', '966', basico.id, ruc='20131312955', **HUAMANGA)
    for r in s.requisitos:
        pub.marcar_requisito(s.id, r, True)
    s = pub.decidir(s.id, True)
    v = servidor(dsn, [INICIO])[0].repo.solicitud(s.id)
    assert v.fin is None and v.estado == 'aprobada'
    assert pub.editar_plan(basico.id, duracion_dias=45).duracion_dias == 0
    assert servidor(dsn, [INICIO])[0].repo.plan(basico.id).duracion_dias == 0


def test_guia_acreditacion_privada_y_lugares_propuestos_persisten(base):
    con, dsn = base
    t = [INICIO]
    pub, cat = servidor(dsn, t)
    plan = next(p for p in pub.planes() if p.nivel == 'guia')
    a = pub.subir_acreditacion('guia-1', PDF)
    s = pub.solicitar('guia-1', 'Rosa', 'Rosa Huamán, guía oficial', 'guia', 'Guía en Huamanga', '966', plan.id,
                      acreditacion={'url': a['url'], 'nombre': 'carné.pdf', 'carne': 'GT-1234', 'nombre_completo': 'Rosa Huamán Quispe'}, ruc=RUC_GUIA, ficha=dict(FICHA), **HUAMANGA)
    with pytest.raises(GuiaNoAcreditado):
        cat.proponer_lugar('guia-1', datos())                          # pendiente: aún no
    for r in s.requisitos:
        pub.marcar_requisito(s.id, r, True)
    pub.registrar_pago(s.id, 'IZI-PG-1')
    pub.decidir(s.id, True)

    pub2, cat2 = servidor(dsn, t)                                      # «reinicio»: todo viene de la base
    [v] = pub2.mis_solicitudes('guia-1')
    assert v.rubro == 'guia' and v.acreditacion == {'url': a['url'], 'nombre': 'carné.pdf', 'tipo': 'application/pdf', 'bytes': len(PDF),
                             'carne': 'GT-1234', 'nombre_completo': 'Rosa Huamán Quispe'}
    assert pub2.guia_acreditado('guia-1') == 'Rosa Huamán, guía oficial' and pub2.guia_acreditado('otro') is None
    assert list(v.requisitos) == list(__import__('services.publicidad.dominio', fromlist=['REQUISITOS']).REQUISITOS['guia'])
    nombre_archivo = a['url'].rsplit('/', 1)[1]
    assert pub2.acreditacion(nombre_archivo, 'guia-1') == (PDF, 'application/pdf') and pub2.acreditacion(nombre_archivo, 'otro') is None
    assert pub2.repo.fotos_de('guia-1') == 0                           # no gasta el tope de fotos
    with pytest.raises(ReglaPublicidad, match='demasiados'):
        for _ in range(6):
            pub2.subir_acreditacion('guia-2', PDF)

    l = cat2.proponer_lugar('guia-1', datos())
    # Queda EN REVISIÓN en la base: invisible para el público hasta que administración lo publique
    assert servidor(dsn, t)[1].repositorio.obtener(l.slug) is None and l.slug not in {x.slug for x in cat2.repositorio.listar()}
    assert [(x.slug, e) for x, e in cat2.mis_propuestas('guia-1')] == [(l.slug, 'en_revision')]
    avisos = []
    cat2.notificador = lambda uid, tipo, titulo, texto, enlace, clave: avisos.append((uid, tipo, texto))
    cat2.cambiar_estado_lugar(l.slug, True)
    assert avisos == [('guia-1', 'lugar_publicado', '«Mirador de Pampa Galeras» ya se ve en LlegueYa. Gracias por aportar.')]
    leido = servidor(dsn, t)[1].repositorio.obtener(l.slug)
    assert (leido.aportado_por, leido.aportado_nombre, leido.tipo) == ('guia-1', 'Rosa Huamán, guía oficial', 'natural')
    assert leido.aportado_en == INICIO and leido.fuente == 'Aportado por guía acreditado: Rosa Huamán, guía oficial'
    assert leido.fotos[0].url.endswith('.jpg') and leido.lat == -14.6
    assert [x.slug for x, e in cat2.lugares_admin() if x.aportado_por] == [l.slug]
    # Los lugares de siempre no tienen autoría
    assert all(x.aportado_por is None and x.aportado_nombre == '' for x in cat2.repositorio.listar() if x.slug != l.slug)
    # Editar por administración conserva la autoría; retirar y volver a publicar también
    cat2.guardar_lugar({**datos(), 'resumen': 'Resumen que escribe administración.'}, l.slug)
    cat2.cambiar_estado_lugar(l.slug, False)
    cat2.cambiar_estado_lugar(l.slug, True)
    assert servidor(dsn, t)[1].repositorio.obtener(l.slug).aportado_nombre == 'Rosa Huamán, guía oficial'
    for tipo in ('cultural', 'gastronomia', 'camping'):
        with pytest.raises(DatosLugarInvalidos):
            cat2.proponer_lugar('guia-1', datos(tipo=tipo))
    # Límite de 10 por día, también después de reiniciar, y se renueva a las 24 horas
    for i in range(Catalogo.PROPUESTAS_POR_DIA - 1):
        cat2.proponer_lugar('guia-1', datos(f'Laguna {i}'))
    with pytest.raises(LimiteAportes):
        servidor(dsn, t)[1].proponer_lugar('guia-1', datos('Laguna de más'))
    t[0] += timedelta(hours=25)
    assert servidor(dsn, t)[1].proponer_lugar('guia-1', datos('Laguna de mañana')).aportado_en == t[0]
    # Columnas y permisos de la migración
    cols = {f[0] for f in con.execute("select column_name from information_schema.columns where table_schema = 'catalogo' and table_name = 'lugar'")}
    assert {'aportado_por', 'aportado_nombre', 'aportado_en'} <= cols
    migracion = (ROOT / 'supabase/migrations/20261213000200_guia_acreditado.sql').read_text(encoding='utf-8')
    con.execute(migracion)                                              # idempotente


def datos(nombre='Mirador de Pampa Galeras', **extra):
    return {'nombre': nombre, 'tipo': 'natural', 'destino': 'Lucanas', 'descripcion': 'Llanura alta con vicuñas y vistas amplias.',
            'lat': -14.6, 'lon': -74.9, 'fotos': [{'url': '/api/v1/catalogo/fotos/' + 'a' * 32 + '.jpg'}], **extra}


def test_plan_guia_prueba_ficha_y_resenas_en_la_base(base):
    con, dsn = base
    t = [INICIO]
    pub, _ = servidor(dsn, t)
    planes = {p.nivel: p for p in pub.planes(solo_activos=False)}
    assert planes['guia'].duracion_dias == 365 and planes['guia'].precio == 20 and planes['guia'].link_pago.endswith('2b3fe0zoz4gq7a')
    assert planes['guia_prueba'].duracion_dias == 20 and planes['guia_prueba'].precio == 0
    a = pub.subir_acreditacion('prueba-1', PDF)
    ficha = {'apodo': 'Wilber', 'servicios': ['caminatas'], 'anios': 3, 'experiencia': 'Guío en Wari.', 'plus': 'Hablo quechua', 'lugares': ['wari'],
             'numero': '966000111'}
    foto = pub.subir_foto('prueba-1', b'\xff\xd8\xff' + b'1' * 50)
    with pytest.raises(ReglaPublicidad, match='Plan Guía'):
        pub.solicitar('prueba-1', 'Wil', 'Wilber, guía', 'guia', 'Guía', '966', planes['guia_prueba'].id, acreditacion={'url': a['url'], 'nombre': 'c.pdf', 'carne': 'GT-1234', 'nombre_completo': 'Rosa Huamán Quispe'},
                      ruc='10123456799', ficha=ficha, fotos=[foto], **HUAMANGA)             # la prueba no admite fotos
    with pytest.raises(ReglaPublicidad):
        pub.solicitar('prueba-1', 'Wil', 'Wilber, guía', 'guia', 'Guía', '966', planes['guia_prueba'].id, acreditacion={'url': a['url'], 'nombre': 'c.pdf', 'carne': 'GT-1234', 'nombre_completo': 'Rosa Huamán Quispe'},
                      ruc='10123456799', ficha={**ficha, 'plus': ''}, **HUAMANGA)           # todos los campos básicos son obligatorios
    s = pub.solicitar('prueba-1', 'Wil', 'Wilber, guía', 'guia', 'Guía', '966', planes['guia_prueba'].id, acreditacion={'url': a['url'], 'nombre': 'c.pdf', 'carne': 'GT-1234', 'nombre_completo': 'Rosa Huamán Quispe'},
                      ruc='10123456799', ficha=ficha, **HUAMANGA)
    for r in s.requisitos:
        pub.marcar_requisito(s.id, r, True)
    s = pub.decidir(s.id, True)
    assert s.fin == INICIO + timedelta(days=20)
    # Persistencia: la ficha (jsonb), la marca de prueba usada y el vencimiento sobreviven a un reinicio
    pub2, _ = servidor(dsn, t)
    v = pub2.repo.solicitud(s.id)
    assert v.ficha['numero'] == '+51966000111' and v.ficha['prueba_en'] and v.ficha['lugares'] == ['wari'] and pub2.prueba_usada('prueba-1')
    with pytest.raises(ReglaPublicidad, match='una sola vez'):
        pub2.solicitar('prueba-1', 'Wil', 'Otro', 'guia', 'Guía', '966', planes['guia_prueba'].id, acreditacion={'url': a['url'], 'nombre': 'c.pdf', 'carne': 'GT-1234', 'nombre_completo': 'Rosa Huamán Quispe'},
                       ruc='10123456799', ficha=ficha, **HUAMANGA)
    # Reseñas: una por persona, con comentario y nombre público guardado; el admin la quita
    pub2.calificar('viajero-1', s.id, 4, 'Muy buen guía', 'Nombre guardado')
    pub2.calificar('viajero-1', s.id, 5, 'Excelente')
    pub2.calificar('viajero-2', s.id, 3, None, 'Otra persona')
    r = servidor(dsn, t)[0].resenas(s.id)
    assert r['total'] == 2 and r['promedio'] == 4.0 and {i['autor'] for i in r['items']} == {'Qori', 'Otra persona'}
    assert {i['comentario'] for i in r['items']} == {'Excelente', ''}
    with pytest.raises(ReglaPublicidad):
        pub2.calificar('viajero-3', s.id, 5, 'x' * 201)
    import psycopg
    with pytest.raises(psycopg.errors.CheckViolation):                                    # la base también limita el comentario
        con.execute("update publicidad.calificacion_negocio set comentario = repeat('x', 201) where usuario_id = 'viajero-1'")
    pub2.calificar('viajero-4', s.id, 5, None, 'Nombre Real')
    pub2.renombrar_autor('viajero-4', 'Seudo')
    assert 'Seudo' in {i['autor'] for i in servidor(dsn, t)[0].resenas(s.id)['items']} and 'Nombre Real' not in {i['autor'] for i in servidor(dsn, t)[0].resenas(s.id)['items']}
    pub2.quitar_resena(s.id, 'viajero-4')
    pub2.quitar_resena(s.id, 'viajero-1')
    assert servidor(dsn, t)[0].resenas(s.id)['total'] == 1
    # Al terminar la prueba sin pagar: no se ve ni propone, pero no se borra nada; al pagar el Plan Guía vuelve
    t[0] = INICIO + timedelta(days=21)
    pub3, _ = servidor(dsn, t)
    pub3.procesar_vencimientos()
    assert pub3.guia_acreditado('prueba-1') is None and s.id not in [n.id for n in pub3.directorio('guia')] and pub3.repo.solicitud(s.id).ficha['apodo'] == 'Wilber'
    pub3.solicitar_cambio_plan('prueba-1', s.id, planes['guia'].id)
    pagada = pub3.activar_pago(s.id, 'IZI-GUIA-PG')
    assert pub3.nivel(pagada) == 'guia' and pagada.fin == t[0] + timedelta(days=365) and pub3.guia_acreditado('prueba-1')
    # Migración idempotente
    con.execute((ROOT / 'supabase/migrations/20261213000300_plan_guia_y_resenas.sql').read_text(encoding='utf-8'))
    assert con.execute("select count(*) from publicidad.plan_negocio where id in ('guia', 'guia_prueba')").fetchone()[0] == 2


def test_propuesta_de_guia_rls_no_publica_rechazo_con_motivo_y_sin_permisos_de_admin(base):
    con, dsn = base
    import psycopg
    t = [INICIO]
    pub, cat = servidor(dsn, t)
    plan = next(p for p in pub.planes() if p.nivel == 'guia')
    a = pub.subir_acreditacion('guia-rls', PDF)
    s = pub.solicitar('guia-rls', 'Rosa', 'Rosa RLS, guía', 'guia', 'Guía', '966', plan.id, ruc='10123456802',
                      acreditacion={'url': a['url'], 'nombre': 'c.pdf', 'carne': 'GT-9999', 'nombre_completo': 'Rosa Huamán Quispe'}, ficha=dict(FICHA), **HUAMANGA)
    for r in s.requisitos:
        pub.marcar_requisito(s.id, r, True)
    pub.registrar_pago(s.id, 'IZI-RLS')
    pub.decidir(s.id, True)
    cat = servidor(dsn, t)[1]
    cat.guia_acreditado = pub.guia_acreditado
    l = cat.proponer_lugar('guia-rls', datos('Laguna en revisión RLS'))
    estados = {x.slug: e for x, e in cat.lugares_admin()}
    assert estados[l.slug] == 'en_revision' and l.slug not in {x.slug for x in cat.repositorio.listar()}
    # Con el login del servicio y SOLO app.guia_id (sin app.es_admin) el guía no puede publicar, editar ni borrar por ninguna ruta
    conn = psycopg.connect(dsn['catalogo'], autocommit=False)
    try:
        def intento(sql, params=()):
            with conn.cursor() as cur:
                cur.execute('set local role svc_catalogo')
                cur.execute("select set_config('app.guia_id', 'guia-rls', true)")
                try:
                    cur.execute('savepoint s')
                    cur.execute(sql, params)
                    n = cur.rowcount
                    cur.execute('release savepoint s')
                    return n
                except psycopg.errors.InsufficientPrivilege:
                    cur.execute('rollback to savepoint s')
                    return 'denegado'
        assert intento("update catalogo.lugar set estado = 'publicado' where slug = %s", (l.slug,)) in ('denegado', 0)
        assert intento("delete from catalogo.lugar where slug = %s", (l.slug,)) in ('denegado', 0)
        mal = "insert into catalogo.lugar(id, destino_id, tipo, nombre, descripcion, estado, slug, aportado_por, revisado_en) " \
              "select gen_random_uuid(), destino_id, %s, 'Intruso', 'x', %s, %s, %s, now() from catalogo.lugar limit 1"
        assert intento(mal, ('natural', 'publicado', 'intruso-1', 'guia-rls')) == 'denegado'      # no puede insertar publicado
        assert intento(mal, ('cultural', 'en_revision', 'intruso-2', 'guia-rls')) == 'denegado'   # solo arqueológico o natural
        assert intento(mal, ('natural', 'en_revision', 'intruso-3', 'otro-guia')) == 'denegado'   # solo a su propio nombre
        conn.rollback()
    finally:
        conn.close()
    cat.rechazar_lugar(l.slug, 'La ubicación no coincide con el lugar')
    assert {x.slug: (e, x.motivo_rechazo) for x, e in servidor(dsn, t)[1].lugares_admin()}[l.slug] == ('rechazado', 'La ubicación no coincide con el lugar')
    assert l.slug not in {x.slug for x in servidor(dsn, t)[1].repositorio.listar()}
    otro = cat.proponer_lugar('guia-rls', datos('Otra laguna RLS'))
    cat.guardar_lugar({**datos('Otra laguna RLS'), 'resumen': 'Resumen de administración.'}, otro.slug)   # editar no publica
    assert otro.slug not in {x.slug for x in servidor(dsn, t)[1].repositorio.listar()}
    cat.cambiar_estado_lugar(otro.slug, True)
    assert otro.slug in {x.slug for x in servidor(dsn, t)[1].repositorio.listar()}
    migracion = (ROOT / 'supabase/migrations/20261213000400_lugar_guia_rls.sql').read_text(encoding='utf-8')
    con.execute(migracion)                                              # idempotente
