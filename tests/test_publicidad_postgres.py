"""Publicidad sobre PostgreSQL real: todo sobrevive a «reiniciar» el servidor (repositorios nuevos sobre la misma base).

Se ejecuta si existe TEST_DATABASE_URL (superusuario de una instancia DESECHABLE, p. ej. el servicio postgres del CI).
Crea una base nueva con todas las migraciones y la borra al terminar. Nunca apuntar a Supabase de producción.
"""
import os
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
import pytest
from services.notificaciones.aplicacion import Notificaciones
from services.notificaciones.infraestructura import RepositorioPostgres as NotificacionesPostgres
from services.publicidad.aplicacion import Publicidad
from services.publicidad.dominio import PlanVigente, ReglaPublicidad
from services.publicidad.infraestructura import AlmacenMemoria, RepositorioPostgres
from tests.datos_negocio import HUAMANGA

URL = os.getenv('TEST_DATABASE_URL')
pytestmark = pytest.mark.skipif(not URL, reason='TEST_DATABASE_URL no configurada')
ROOT = Path(__file__).resolve().parents[1]
INICIO = datetime(2026, 12, 1, 15, 0, tzinfo=timezone.utc)
ROLES = ['svc_identidad', 'svc_catalogo', 'svc_comunidad', 'svc_eventos', 'svc_publicidad', 'svc_recomendaciones',
         'svc_asistente', 'svc_notificaciones']
_contador = [0]


def ub():
    """RUC válido y distinto cada vez (la base de prueba se comparte entre pruebas y un RUC no puede repetirse entre cuentas)."""
    _contador[0] += 1
    cuerpo = '20' + f'{70000000 + _contador[0]:08d}'[:8]
    resto = sum(int(d) * p for d, p in zip(cuerpo, (5, 4, 3, 2, 7, 6, 5, 4, 3, 2))) % 11
    return {'ruc': cuerpo + str((11 - resto) % 10), **HUAMANGA}


JPG = b'\xff\xd8\xff' + b'0' * 100


@pytest.fixture(scope='module')
def dsn():
    import psycopg
    from psycopg.conninfo import make_conninfo, conninfo_to_dict
    base = 'llegueya_prueba_pub_' + uuid.uuid4().hex[:8]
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
    con.execute((ROOT / 'supabase/migrations/20261203000200_publicidad_notificaciones.sql').read_text(encoding='utf-8'))  # idempotente
    for svc in ('publicidad', 'notificaciones'):
        con.execute(f"create role prueba_pub_{svc} login password 'clave-solo-prueba' noinherit")
        con.execute(f'grant svc_{svc} to prueba_pub_{svc}')
    con.close()
    dsns = {s: make_conninfo(**dict(params, user=f'prueba_pub_{s}', password='clave-solo-prueba'))
            for s in ('publicidad', 'notificaciones')}
    yield dsns
    admin.execute(f'drop database {base} with (force)')
    # Los roles son del servidor, no de la base: se borran para que otros módulos de prueba puedan volver a migrar.
    for r in [f'prueba_pub_{s}' for s in ('publicidad', 'notificaciones')] + ROLES:
        admin.execute(f'drop role if exists {r}')
    admin.close()


class Servidor:
    """Un «arranque» del servidor: repositorios nuevos sobre la misma base. Crear otro simula reiniciar Render."""

    def __init__(self, dsn, t=None):
        self.t = t or [INICIO]
        self.avisos = Notificaciones(NotificacionesPostgres(dsn['notificaciones']), reloj=lambda: self.t[0])
        self.repo = RepositorioPostgres(dsn['publicidad'])
        self.pub = Publicidad(self.repo, reloj=lambda: self.t[0], almacen=AlmacenMemoria(), notificador=self.avisos)

    def reiniciar(self, dsn):
        return Servidor(dsn, self.t)

    def plan(self, nivel):
        return next(p for p in self.pub.planes() if p.nivel == nivel)

    def negocio(self, usuario, nivel='premium', i=0, nombre=None, fotos=None, carta_archivo=None):
        p = self.plan(nivel)
        # Lo extra solo existe desde Premium; Plus admite WhatsApp y un video.
        extras = dict(horario='8 a 18', servicios=['Wifi'], habitaciones=3, capacidad=40,
                      carta=[{'nombre': 'Qapchi', 'precio_desde': '8.50', 'detalle': 'Con papa'}]) if nivel == 'premium' else {}
        s = self.pub.solicitar(usuario, 'Dueño', nombre or f'Negocio {usuario}', 'restaurante', 'Comida ayacuchana ' * (30 if nivel == 'premium' else 3), '066 312 000', p.id,
                               whatsapp='987654321' if nivel != 'basico' else '', fotos=fotos, ofertas=[{'nombre': 'Menú', 'precio_desde': '12'}], carta_archivo=carta_archivo,
                               **extras, **ub())
        for r in s.requisitos:
            self.pub.marcar_requisito(s.id, r, True)
        if s.pago == 'pendiente':
            self.pub.registrar_pago(s.id, f'YAPE-{usuario}')
        return self.pub.decidir(s.id, True)


def test_negocio_con_fotos_plan_y_planes_editados_sobreviven_al_reinicio(dsn):
    a = Servidor(dsn)
    n_planes = len(a.pub.planes(solo_activos=False))
    assert n_planes == 5
    premium = a.plan('premium')
    a.pub.editar_plan(premium.id, precio='65', moneda='usd', duracion_dias=300, nombre='Premium editado', activo=True)
    f1, f2 = a.pub.subir_foto('u1', JPG), a.pub.subir_foto('u1', JPG)
    s = a.negocio('u1', fotos=[f1, f2])
    assert s.estado == 'aprobada' and s.fin == INICIO + timedelta(days=300)

    b = a.reiniciar(dsn)                                          # «Render se reinició»
    assert len(b.pub.planes(solo_activos=False)) == n_planes      # no se vuelven a sembrar
    p = b.plan('premium')
    assert (p.nombre, p.precio, p.moneda, p.duracion_dias) == ('Premium editado', Decimal('65.00'), 'USD', 300)
    [v] = b.pub.mis_solicitudes('u1')
    assert v.id == s.id and v.fotos == [f1, f2] and v.nivel == 'premium' and v.estado == 'aprobada'
    assert (v.ruc, v.direccion, v.lat, v.lon) == (s.ruc, s.direccion, s.lat, s.lon)
    assert v.fin == s.fin and v.inicio == s.inicio and v.plan_id == premium.id
    assert v.carta[0]['precio_desde'] == Decimal('8.50') and v.ofertas[0]['precio_desde'] == Decimal('12.00')
    assert (v.servicios, v.habitaciones, v.capacidad, v.whatsapp, v.horario) == (['Wifi'], 3, 40, '51987654321', '8 a 18')
    assert v.requisitos == s.requisitos and v.requisitos_completos and v.pago == 'registrado'
    assert [d.id for d in b.pub.directorio()] == [s.id]
    # La foto sigue teniendo dueño (antes daba 404) y cuenta para el tope por usuario.
    nombre = f1.rsplit('/', 1)[1]
    assert b.repo.dueno_foto(nombre) == 'u1' and b.repo.dueno_foto('no-existe.jpg') is None
    assert b.repo.fotos_de('u1') == 2 and b.repo.fotos_de('u2') == 0
    assert b.repo.plan('no-existe') is None and b.repo.solicitud('no-existe') is None
    b.repo.guardar_foto(nombre, 'u9')                              # reasignar es idempotente
    assert b.repo.dueno_foto(nombre) == 'u9'
    b.pub.editar_plan(premium.id, precio='59', moneda='PEN', duracion_dias=365, nombre='Premium')   # deja la base como estaba


def test_referencia_de_pago_rechazada_al_reutilizarla_tras_reiniciar(dsn):
    a = Servidor(dsn)
    s1 = a.negocio('r1', i=1, nombre='Uno')
    ref = f'YAPE-{s1.usuario_id}'
    b = a.reiniciar(dsn)
    assert b.repo.referencia_pago(ref.upper()) == (s1.id, 'inicial')
    p = b.plan('plus')
    s2 = b.pub.solicitar('r2', 'Otro', 'Dos', 'restaurante', 'Descripción corta', '066 000', p.id, **ub())
    with pytest.raises(ReglaPublicidad, match='ya se usó'):
        b.pub.registrar_pago(s2.id, ref.lower())                   # el mismo comprobante en otro negocio
    # Reintento del mismo pago en el mismo negocio: sin error y sin cambios.
    assert b.pub.activar_pago(s1.id, ref).referencia_pago == ref
    assert b.repo.solicitud(s1.id).referencia_pago == ref
    # La unicidad la impone la base: guardar la misma referencia para otro pago falla; para el mismo, no hace nada.
    b.repo.guardar_referencia(ref.upper(), s1.id, 'inicial')
    with pytest.raises(ReglaPublicidad):
        b.repo.guardar_referencia(ref.upper(), s2.id, 'inicial')
    with pytest.raises(ReglaPublicidad):
        b.repo.guardar_referencia(ref.upper(), s1.id, 'otro-cambio')


def test_cambio_pendiente_y_pago_sobreviven_al_reinicio(dsn):
    a = Servidor(dsn)
    s = a.negocio('c1', 'plus', i=3, nombre='Cambio')
    s = a.pub.solicitar_cambio_plan('c1', s.id, a.plan('premium').id)
    assert (s.cambio_tipo, s.cambio_pago) == ('subida', 'pendiente')
    cambio_id = s.cambio_id
    b = a.reiniciar(dsn)
    v = b.repo.solicitud(s.id)
    assert (v.plan_siguiente_id, v.cambio_tipo, v.cambio_pago, v.cambio_id) == (a.plan('premium').id, 'subida', 'pendiente', cambio_id)
    b.t[0] += timedelta(days=5)
    v = b.pub.activar_pago(s.id, 'MP-CAMBIO', '59')
    assert v.nivel == 'premium' and v.cambio_tipo == '' and v.plan_siguiente_id is None
    c = b.reiniciar(dsn)
    v = c.repo.solicitud(s.id)
    assert v.nivel == 'premium' and v.referencia_pago == 'MP-CAMBIO' and v.monto == Decimal('59.00')
    assert v.fin == b.t[0] + timedelta(days=365) and v.plan_siguiente_id is None and v.cambio_id == ''
    assert c.repo.referencia_pago('MP-CAMBIO') == (s.id, cambio_id)
    assert c.pub.activar_pago(s.id, 'MP-CAMBIO').nivel == 'premium'    # reintento del webhook tras reiniciar: sin efecto
    assert [n.tipo for n in c.avisos.listar('c1')] == ['plan_activado']


def test_bajada_programada_vencimiento_y_avisos_sin_duplicar_tras_reiniciar(dsn):
    a = Servidor(dsn)
    s = a.negocio('v1', 'premium', i=4, nombre='Vence')
    fin = s.fin
    s = a.pub.solicitar_cambio_plan('v1', s.id, a.plan('plus').id)
    assert s.aplica_desde == fin and s.cambio_tipo == 'bajada'
    a.pub.activar_pago(s.id, 'MP-BAJADA')
    b = a.reiniciar(dsn)
    assert b.repo.solicitud(s.id).aplica_desde == fin
    b.t[0] = fin - timedelta(days=3)
    b.pub.procesar_vencimientos()
    assert [n.tipo for n in b.avisos.listar('v1')] == ['plan_por_vencer']
    c = b.reiniciar(dsn)
    c.t[0] = fin - timedelta(days=3)
    c.pub.procesar_vencimientos()
    assert len(c.avisos.listar('v1')) == 1                            # el hito ya se avisó: no se repite
    c.t[0] = fin + timedelta(days=1)
    assert c.pub.procesar_vencimientos()['cambiados'] == 1
    d = c.reiniciar(dsn)
    v = d.repo.solicitud(s.id)
    assert v.nivel == 'plus' and v.plan_id == a.plan('plus').id and v.cambio_tipo == '' and v.inicio == fin

    # Sin renovar: pasa a Básico y recuerda el plan vencido.
    w = d.negocio('v2', 'plus', i=5, nombre='Sin renovar')
    d.t[0] = w.fin + timedelta(days=2)
    d.pub.procesar_vencimientos()
    e = d.reiniciar(dsn)
    v = e.repo.solicitud(w.id)
    assert v.nivel == 'basico' and v.fin is None and v.plan_vencido_id == a.plan('plus').id and v.vencido_en == w.fin
    assert e.pub.suscripcion(v)['vencio']['plan'].nivel == 'plus'
    antes = len(e.avisos.listar('v2'))
    e.pub.procesar_vencimientos()
    assert len(e.avisos.listar('v2')) == antes == 1                    # el aviso de «venció» no se repite


def test_login_de_publicidad_no_lee_otros_esquemas_ni_sin_rol(dsn):
    import psycopg
    with psycopg.connect(dsn['publicidad']) as c:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute('select * from publicidad.solicitud_negocio')    # sin set role no hay permisos
    with psycopg.connect(dsn['publicidad']) as c:
        c.execute('set local role svc_publicidad')
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute('select * from notificaciones.aviso')


def test_siembra_perezosa_con_ids_fijos_no_duplica_y_no_conecta_al_arrancar(dsn):
    # Arrancar no toca la base: aunque Supabase no responda, la aplicación no se cae.
    Publicidad(RepositorioPostgres('postgresql://nadie@127.0.0.1:1/no_existe?connect_timeout=1'), almacen=AlmacenMemoria())
    a, b = Servidor(dsn), Servidor(dsn)
    a.pub.planes(), b.pub.planes(), a.pub.planes(solo_activos=False)
    assert sorted(p.id for p in a.repo.planes()) == ['basico', 'guia', 'guia_prueba', 'plus', 'premium']
    a.repo.sembrar_planes([a.plan('plus')])                            # sembrar otra vez no duplica ni pisa
    assert len(b.repo.planes()) == 5


def test_referencia_y_solicitud_se_guardan_juntas_o_ninguna(dsn):
    a = Servidor(dsn)
    s1 = a.negocio('p1', 'basico', i=6, nombre='Pago uno')
    p = a.plan('plus')
    s2 = a.pub.solicitar('p2', 'Dueño', 'Pago dos', 'restaurante', 'Algo', '066 000', p.id, **ub())
    a.pub.registrar_pago(s2.id, 'UNICA-1')
    s3 = a.pub.solicitar('p3', 'Dueño', 'Pago tres', 'restaurante', 'Algo', '066 000', p.id, **ub())
    s3.pago, s3.referencia_pago = 'registrado', 'UNICA-1'
    with pytest.raises(ReglaPublicidad, match='ya se usó'):
        a.repo.guardar_pago('UNICA-1', s3, 'inicial')              # la referencia ya es de otro negocio
    otra = a.repo.solicitud(s3.id)
    assert otra.pago == 'pendiente' and otra.referencia_pago == ''   # la solicitud NO se guardó a medias
    assert a.repo.referencia_pago('UNICA-1') == (s2.id, 'inicial') and s1.id != s2.id


def test_control_de_versiones_impide_pisar_un_cambio_mas_reciente(dsn):
    from services.publicidad.dominio import ConflictoVersion
    a = Servidor(dsn)
    s = a.negocio('k1', 'basico', i=9, nombre='Versión')
    uno, dos = a.repo.solicitud(s.id), a.repo.solicitud(s.id)
    assert uno.version == dos.version >= 1
    uno.motivo = 'cambio de uno'
    a.repo.guardar_solicitud(uno)
    assert uno.version == dos.version + 1
    dos.motivo = 'cambio de dos, con datos viejos'
    with pytest.raises(ConflictoVersion, match='mismo tiempo'):
        a.repo.guardar_solicitud(dos)
    assert dos.version == uno.version - 1                          # el objeto fallido queda como estaba
    assert a.repo.solicitud(s.id).motivo == 'cambio de uno'
    uno.motivo = 'otro más'
    a.repo.guardar_solicitud(uno)                                  # el mismo objeto puede seguir guardando


def test_el_cron_de_vencimientos_no_pisa_una_renovacion_pagada_al_mismo_tiempo(dsn):
    a = Servidor(dsn)
    s = a.negocio('x1', 'plus', i=0, nombre='Carrera')
    fin = s.fin
    a.pub.solicitar_cambio_plan('x1', s.id, a.plan('plus').id)      # renovación pendiente de pago
    a.t[0] = fin + timedelta(hours=1)
    foto_del_cron = a.repo.solicitud(s.id)                           # el cron lee el negocio ya vencido...
    b = a.reiniciar(dsn)
    renovada = b.pub.activar_pago(s.id, 'RENOVACION-X1')             # ...y justo entra el pago de la renovación
    assert renovada.nivel == 'plus' and renovada.fin == a.t[0] + timedelta(days=30)
    eventos, _ = a.pub._vencer(foto_del_cron, a.t[0])                # el cron intenta guardar su vencimiento viejo
    final = a.repo.solicitud(s.id)
    assert final.nivel == 'plus' and final.fin == renovada.fin and final.referencia_pago == 'RENOVACION-X1'
    assert eventos == [] and foto_del_cron.fin == renovada.fin       # releyó y no hizo nada


def test_directorio_usa_un_numero_constante_de_conexiones(dsn):
    import psycopg
    conexiones = []

    def contar(d):
        conexiones.append(1)
        return psycopg.connect(d)
    a = Servidor(dsn)
    for i, u in enumerate(('d1', 'd2', 'd3')):
        a.negocio(u, 'plus', i=i, nombre=f'Directorio {u}')
    repo = RepositorioPostgres(dsn['publicidad'], conectar=contar)
    pub = Publicidad(repo, reloj=lambda: a.t[0], almacen=AlmacenMemoria(), ttl_planes=30)
    resultados = []
    for _ in range(2):
        conexiones.clear()
        resultados.append(len(pub.directorio()))
        assert len(conexiones) <= 3                                 # planes (una vez) + solicitudes; no una por negocio
    assert resultados[0] >= 3 and len(conexiones) == 1              # con los planes en caché, una sola conexión
    pub.editar_plan('plus', precio='20')                            # editar un plan descarta la caché
    conexiones.clear()
    pub.directorio()
    assert len(conexiones) == 2


def test_requisitos_conservan_el_orden_y_el_nul_se_rechaza(dsn):
    from services.publicidad.dominio import REQUISITOS
    a = Servidor(dsn)
    s = a.negocio('o1', 'basico', i=1, nombre='Orden')
    assert list(a.repo.solicitud(s.id).requisitos) == list(REQUISITOS['restaurante'])
    for campo in ('descripcion', 'negocio'):
        datos = dict(negocio='Con NUL', descripcion='Texto')
        datos[campo] = 'Hola\x00mundo'
        with pytest.raises(ReglaPublicidad, match='no es válido'):
            a.pub.solicitar('o2', 'Dueño', datos['negocio'], 'restaurante', datos['descripcion'], '066 000', a.plan('basico').id, **ub())


def test_ordenes_de_pago_izipay_persisten_y_trans_id_es_unico_por_dia(dsn):
    from dataclasses import replace
    from services.publicidad.dominio import NotificacionInvalida
    from services.publicidad.pasarela import PasarelaVads
    pas = PasarelaVads('T1', 'clave-de-prueba', 'TEST', 'https://pago.test/', 'izipay')
    a = Servidor(dsn)
    a.pub.pasarela, a.pub.origen = pas, 'https://llegueya.test'
    plus = a.plan('plus')
    s = a.pub.solicitar('p1', 'Dueño', 'Cobro en línea', 'restaurante', 'Comida ayacuchana ' * 3, '066 312 000', plus.id,
                        whatsapp='987654321', **ub())
    ini = a.pub.iniciar_pago('p1', s.id)
    orden = a.repo.orden(ini['orden_id'])
    assert orden.estado == 'creada' and orden.monto == plus.precio and orden.trans_id == ini['campos']['vads_trans_id']
    # El mismo trans_id el mismo día (UTC) lo rechaza la base; otro día sí se admite.
    assert a.repo.crear_orden(replace(orden, id=str(uuid.uuid4()))) is False
    assert a.repo.crear_orden(replace(orden, id=str(uuid.uuid4()), trans_fecha=orden.trans_fecha + timedelta(days=1))) is True

    b = a.reiniciar(dsn)                                           # «Render se reinició» entre el formulario y la IPN
    b.pub.pasarela, b.pub.origen = pas, 'https://llegueya.test'
    assert b.pub.estado_orden('p1', orden.id).estado == 'creada' and len(b.repo.ordenes_de(s.id)) == 2
    campos = {k: ini['campos'][k] for k in ('vads_order_id', 'vads_amount', 'vads_currency', 'vads_ctx_mode', 'vads_site_id', 'vads_trans_id')}
    campos.update(vads_trans_status='CAPTURED', vads_trans_uuid='pg-0001')
    with pytest.raises(NotificacionInvalida):
        b.pub.confirmar_notificacion({**campos, 'signature': 'mala'})
    campos['signature'] = pas.firmar(campos)
    assert b.pub.confirmar_notificacion(campos).estado == 'pagada'
    assert b.pub.confirmar_notificacion(campos).estado == 'pagada'  # IPN repetida: idempotente
    s2 = b.repo.solicitud(s.id)
    assert s2.pago == 'registrado' and s2.referencia_pago == 'IZP-pg-0001'
    assert b.repo.referencia_pago('IZP-PG-0001') == (s.id, 'inicial')
    assert b.pub.estado_orden('p1', orden.id).trans_uuid == 'pg-0001'


def test_carta_calificacion_y_pago_reportado_sobreviven_al_reinicio(dsn):
    a = Servidor(dsn)
    pdf = b'%PDF-1.4' + b'0' * 50
    c = a.pub.subir_carta('uc1', pdf)
    s = a.negocio('uc1', 'plus', nombre='Con carta', carta_archivo={'url': c['url'], 'nombre': 'Carta.pdf'})
    assert a.repo.cartas_de('uc1') == 1 and a.repo.fotos_de('uc1') == 0
    a.pub.calificar('v1', s.id, 5)
    a.pub.calificar('v2', s.id, 4)
    a.pub.calificar('v1', s.id, 3)                                  # cambia el voto (upsert), no suma otro
    assert a.repo.calificacion_negocio(s.id, 'v1') == (7, 2, 3)
    b = a.reiniciar(dsn)
    [d] = [x for x in b.pub.directorio(usuario_id='v1') if x.id == s.id]
    assert d.carta_archivo == {'url': c['url'], 'nombre': 'Carta.pdf', 'tipo': 'application/pdf', 'bytes': len(pdf)}
    assert d.calificacion == (3.5, 2) and d.mi_calificacion == 3
    assert b.pub.quitar_calificacion('v1', s.id)['total'] == 1
    assert b.pub.cambiar_carta('uc1', s.id, None).carta_archivo is None and b.repo.solicitud(s.id).carta_archivo is None
    # pago reportado con el link de Izipay
    plus = b.plan('plus')
    assert plus.link_pago
    t = b.pub.solicitar('up1', 'Dueño', 'Con link', 'restaurante', 'Comida', '066', plus.id, **ub())
    b.pub.reportar_pago('up1', t.id, 'OP123456')
    assert b.reiniciar(dsn).repo.solicitud(t.id).pago_reportado['operacion'] == 'OP123456'
    b.pub.activar_pago(t.id, 'LINK-OP123456', None)
    assert b.repo.solicitud(t.id).pago_reportado is None and b.repo.solicitud(t.id).pago == 'registrado'
    # el negocio borrado se lleva sus calificaciones (on delete cascade)
    import psycopg
    with psycopg.connect(dsn['publicidad']) as con, con.cursor() as cur:
        cur.execute('set local role svc_publicidad')
        cur.execute('delete from publicidad.solicitud_negocio where id = %s', (s.id,))
        cur.execute('select count(*) from publicidad.calificacion_negocio where negocio_id = %s', (s.id,))
        assert cur.fetchone()[0] == 0


def test_baja_del_dueno_y_edicion_de_datos_sobreviven_al_reinicio(dsn):
    a = Servidor(dsn)
    plus = a.negocio('u-baja-1', 'plus')
    with pytest.raises(PlanVigente):
        a.pub.dar_de_baja('u-baja-1', plus.id)
    b = a.reiniciar(dsn)
    s = b.pub.cambiar_datos('u-baja-1', plus.id, {'negocio': 'Nombre editado', 'whatsapp': '51966123456'})
    assert (s.negocio, s.whatsapp, s.estado) == ('Nombre editado', '51966123456', 'aprobada')
    basico = b.negocio('u-baja-2', 'basico')
    b.pub.dar_de_baja('u-baja-2', basico.id)                           # el CHECK de estado admite «retirada»
    c = b.reiniciar(dsn)
    assert c.repo.solicitud(basico.id).estado == 'retirada' and basico.id not in [x.id for x in c.pub.directorio()]
    assert [x.id for x in c.pub.mis_solicitudes('u-baja-2')] == []
    c.t[0] = plus.fin + timedelta(days=1)                              # plan vencido: ya se puede dar de baja
    assert c.pub.dar_de_baja('u-baja-1', plus.id).estado == 'retirada'
