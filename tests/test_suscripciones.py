"""Suscripción de negocios: Básico sin vencimiento, cambio de plan, pago, vencimiento y avisos (reloj inyectado)."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import pytest
from fastapi.testclient import TestClient
from services.gateway.composicion import crear_app
from services.identidad.aplicacion import Acceso
from services.notificaciones.aplicacion import Notificaciones
from services.notificaciones.dominio import NoEncontrada as AvisoNoEncontrado, ReglaNotificacion
from services.notificaciones.infraestructura import RepositorioMemoria as NotifMemoria
from services.publicidad.aplicacion import Publicidad
from services.publicidad.dominio import NoEncontrada, ReglaPublicidad, dias_restantes, fecha_es, hito_aviso
from services.publicidad.infraestructura import AlmacenMemoria, RepositorioMemoria
from services.publicidad.presentacion import anuncio_json, negocio_json
from tests.datos_negocio import ubic
from tests.servidor_e2e import GoogleDoble

ORIGIN = 'http://127.0.0.1:8000'
H = {'Origin': ORIGIN}
INICIO = datetime(2026, 12, 1, 15, 0, tzinfo=timezone.utc)   # 10:00 en Lima


class Mundo:
    def __init__(self, notificar=True):
        self.t = [INICIO]
        self.avisos = Notificaciones(NotifMemoria(), reloj=lambda: self.t[0])
        self.pub = Publicidad(RepositorioMemoria(), reloj=lambda: self.t[0], almacen=AlmacenMemoria(),
                              notificador=self.avisos if notificar else None)

    def avanzar(self, dias=0, horas=0):
        self.t[0] += timedelta(days=dias, hours=horas)

    def plan(self, nivel):
        return next(p for p in self.pub.planes() if p.nivel == nivel)

    def negocio(self, nivel='premium', usuario='u1', i=0):
        p = self.plan(nivel)
        s = self.pub.solicitar(usuario, 'Dueño', f'Negocio {nivel}', 'restaurante', 'Comida ayacuchana ' * (30 if nivel == 'premium' else 3), '066 312 000', p.id,
                               whatsapp='987654321' if nivel != 'basico' else '', horario='8 a 18' if nivel == 'premium' else '',
                               carta=[{'nombre': 'Qapchi', 'precio_desde': '8'}] if nivel == 'premium' else None,
                               fotos=None, **ubic(i))
        for r in s.requisitos:
            self.pub.marcar_requisito(s.id, r, True)
        if s.pago == 'pendiente':
            self.pub.registrar_pago(s.id, f'YAPE-{usuario}-{nivel}')
        return self.pub.decidir(s.id, True)

    def avisos_de(self, usuario='u1'):
        return sorted(n.clave for n in self.avisos.listar(usuario))


@pytest.fixture
def m():
    return Mundo()


# ------------------------------------------------------------------ funciones puras
def test_dias_restantes_y_hitos_en_hora_de_lima():
    fin = datetime(2026, 12, 31, 3, 0, tzinfo=timezone.utc)      # 30 dic 22:00 en Lima
    assert dias_restantes(None, INICIO) is None and hito_aviso(None, INICIO) is None
    assert dias_restantes(fin, datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)) == 0      # el día de Lima es el 30
    assert dias_restantes(fin, datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc)) == 1
    assert dias_restantes(fin, datetime(2027, 1, 2, 12, 0, tzinfo=timezone.utc)) == -3
    d = lambda dia: datetime(2026, 12, dia, 12, 0, tzinfo=timezone.utc)
    assert [hito_aviso(fin, d(x)) for x in (22, 23, 26, 27, 30)] == [None, 7, 7, 3, 'hoy']
    assert hito_aviso(fin, fin) == 0 and hito_aviso(fin, fin + timedelta(days=5)) == 0
    assert fecha_es(fin) == '30 de diciembre de 2026'


# ------------------------------------------------------------------ Básico y vigencia
def test_basico_no_vence_nunca(m):
    s = m.negocio('basico')
    assert s.fin is None and m.pub.nivel(s) == 'basico'
    m.avanzar(dias=1000)
    assert m.pub.procesar_vencimientos() == {'revisados': 0, 'vencidos': 0, 'cambiados': 0, 'avisos': 0}
    assert m.pub.nivel(s) == 'basico' and s.vigente(m.t[0]) and not m.pub.patrocinado(s)
    sus = m.pub.suscripcion(s)
    assert sus['sin_vencimiento'] and sus['dias_restantes'] is None and not sus['por_vencer'] and sus['cambio'] is None
    with pytest.raises(ReglaPublicidad, match='ya está en el plan Básico'):
        m.pub.solicitar_cambio_plan('u1', s.id, m.plan('basico').id)


# ------------------------------------------------------------------ subir, bajar, renovar
def test_subir_de_plan_solo_se_activa_al_registrar_el_pago(m):
    s = m.negocio('plus')
    plus_fin = s.fin
    s = m.pub.solicitar_cambio_plan('u1', s.id, m.plan('premium').id)
    assert (s.cambio_tipo, s.cambio_pago) == ('subida', 'pendiente') and m.pub.nivel(s) == 'plus' and s.fin == plus_fin
    sus = m.pub.suscripcion(s)
    assert sus['cambio']['plan'].nivel == 'premium' and sus['cambio']['pago'] == 'pendiente'
    with pytest.raises(ReglaPublicidad, match='no cubre'):
        m.pub.activar_pago(s.id, 'MP-1', '10')
    with pytest.raises(ReglaPublicidad, match='no es válido'):
        m.pub.activar_pago(s.id, 'MP-1', 'abc')
    m.avanzar(dias=5)
    s = m.pub.activar_pago(s.id, 'MP-1', '59')
    assert m.pub.nivel(s) == 'premium' and s.fin == m.t[0] + timedelta(days=365) and s.cambio_tipo == '' and s.monto == Decimal('59.00')
    assert s.referencia_pago == 'MP-1' and m.pub.patrocinado(s)
    assert m.avisos.listar('u1')[0].tipo == 'plan_activado'
    assert m.pub.activar_pago(s.id, 'MP-1') is s          # reintento del mismo pago (webhook): no cambia nada
    assert len(m.avisos.listar('u1')) == 1
    with pytest.raises(ReglaPublicidad, match='no tiene un pago pendiente'):
        m.pub.activar_pago(s.id, 'OTRO')


def test_basico_sube_a_plus_y_un_plan_sin_costo_se_aplica_de_inmediato(m):
    s = m.negocio('basico')
    s = m.pub.solicitar_cambio_plan('u1', s.id, m.plan('plus').id)
    assert m.pub.nivel(s) == 'basico' and s.cambio_tipo == 'subida'
    s = m.pub.activar_pago(s.id, 'YAPE-9')
    assert m.pub.nivel(s) == 'plus' and s.fin == m.t[0] + timedelta(days=30)
    gratis = m.pub.crear_plan('Premium regalo', '', '0', 10, nivel='premium')
    s = m.pub.solicitar_cambio_plan('u1', s.id, gratis.id)
    assert m.pub.nivel(s) == 'premium' and s.pago == 'no_requerido' and s.fin == m.t[0] + timedelta(days=10)


def test_bajar_a_basico_se_aplica_al_terminar_el_periodo_pagado(m):
    s = m.negocio('premium')
    fin = s.fin
    s = m.pub.solicitar_cambio_plan('u1', s.id, m.plan('basico').id)
    assert (s.cambio_tipo, s.cambio_pago, s.aplica_desde) == ('bajada', 'no_requerido', fin)
    m.avanzar(dias=300)
    assert m.pub.nivel(s) == 'premium'                       # lo pagado no se pierde
    m.avanzar(dias=66)
    assert m.pub.nivel(s) == 'basico'                        # evaluación al leer, sin proceso diario
    assert m.pub.procesar_vencimientos()['cambiados'] == 1
    s = m.pub.mis_solicitudes('u1')[0]
    assert s.fin is None and s.inicio == fin and s.cambio_tipo == ''
    assert m.avisos.listar('u1')[0].titulo == 'Tu plan Premium terminó'


def test_bajar_a_plan_de_pago_exige_pagarlo_antes_del_fin(m):
    pagado, impago = m.negocio('premium', 'u1', 0), m.negocio('premium', 'u2', 1)
    for s in (pagado, impago):
        m.pub.solicitar_cambio_plan(s.usuario_id, s.id, m.plan('plus').id)
    m.pub.activar_pago(pagado.id, 'MP-A')
    assert m.pub.activar_pago(pagado.id, 'MP-A') is pagado           # reintento sin efecto
    fin = pagado.fin
    m.avanzar(dias=365)
    assert m.pub.nivel(pagado) == 'plus' and m.pub.nivel(impago) == 'basico'
    m.pub.procesar_vencimientos()
    assert pagado.fin == fin + timedelta(days=30) and pagado.referencia_pago == 'MP-A' and pagado.plan_vencido_id is None
    assert impago.cambio_tipo == '' and impago.plan_vencido_id and m.pub.suscripcion(impago)['vencio']['plan'].nombre == 'Premium'


def test_renovar_extiende_desde_el_fin_si_sigue_vigente(m):
    s = m.negocio('plus')
    fin = s.fin
    m.avanzar(dias=20)
    s = m.pub.solicitar_cambio_plan('u1', s.id, m.plan('plus').id)
    assert s.cambio_tipo == 'renovacion' and s.fin == fin
    s = m.pub.activar_pago(s.id, 'MP-R')
    assert s.fin == fin + timedelta(days=30)
    # Renovación pedida y pagada después de vencer: empieza hoy (ya estaba en Básico).
    m.avanzar(dias=100)
    s = m.pub.solicitar_cambio_plan('u1', s.id, m.plan('plus').id)
    assert s.cambio_tipo == 'subida'
    s = m.pub.activar_pago(s.id, 'MP-R2')
    assert s.fin == m.t[0] + timedelta(days=30)


def test_renovacion_pendiente_que_vence_sin_pago_cae_a_basico_y_se_paga_despues(m):
    s = m.negocio('plus')
    m.pub.solicitar_cambio_plan('u1', s.id, m.plan('plus').id)
    m.avanzar(dias=31)
    m.pub.procesar_vencimientos()
    s = m.pub.mis_solicitudes('u1')[0]
    assert m.pub.nivel(s) == 'basico' and s.cambio_tipo == 'renovacion'
    s = m.pub.activar_pago(s.id, 'MP-T')
    assert m.pub.nivel(s) == 'plus' and s.fin == m.t[0] + timedelta(days=30)


def test_errores_de_cambio_y_pago(m):
    s = m.negocio('plus')
    with pytest.raises(NoEncontrada):
        m.pub.solicitar_cambio_plan('otro', s.id, m.plan('premium').id)
    with pytest.raises(NoEncontrada):
        m.pub.solicitar_cambio_plan('u1', 'nada', m.plan('premium').id)
    with pytest.raises(NoEncontrada):
        m.pub.solicitar_cambio_plan('u1', s.id, 'plan-que-no-existe')
    with pytest.raises(NoEncontrada):
        m.pub.activar_pago('nada', 'X')
    premium = m.plan('premium').id
    m.pub.activar_plan(premium, False)
    with pytest.raises(ReglaPublicidad, match='ya no está disponible'):
        m.pub.solicitar_cambio_plan('u1', s.id, premium)
    pendiente = m.pub.solicitar('u2', 'D', 'Nuevo', 'otro', 'Algo', 'c', m.plan('plus').id, **ubic(3))
    with pytest.raises(ReglaPublicidad, match='apruebe'):
        m.pub.solicitar_cambio_plan('u2', pendiente.id, m.plan('basico').id)
    assert m.pub.activar_pago(pendiente.id, 'YAPE-P').pago == 'registrado'      # aún sin aprobar: solo registra el pago
    rechazada = m.pub.solicitar('u3', 'D', 'Malo', 'otro', 'Algo', 'c', m.plan('plus').id, **ubic(4))
    m.pub.decidir(rechazada.id, False, 'No cumple')
    with pytest.raises(ReglaPublicidad, match='rechazada'):
        m.pub.activar_pago(rechazada.id, 'X')


def test_plan_basico_se_recrea_si_falta():
    m = Mundo()
    s = m.negocio('premium')
    m.pub.repo._planes = {k: v for k, v in m.pub.repo._planes.items() if v.nivel != 'basico'}
    m.avanzar(dias=400)
    assert m.pub.nivel(s) == 'basico'
    assert [p.nivel for p in m.pub.repo.planes()].count('basico') == 1


# ------------------------------------------------------------------ avisos 7 / 3 / 0
def test_avisos_siete_tres_y_cero_una_sola_vez(m):
    s = m.negocio('plus')                                  # fin = 31 dic 15:00 UTC
    m.avanzar(dias=22)
    assert m.pub.procesar_vencimientos()['avisos'] == 0     # faltan 9 días
    m.avanzar(dias=2)                                        # faltan 7
    assert m.pub.procesar_vencimientos()['avisos'] == 1
    assert m.pub.procesar_vencimientos()['avisos'] == 0      # repetir el proceso no duplica
    m.avanzar(dias=1)
    assert m.pub.procesar_vencimientos()['avisos'] == 0      # faltan 6
    m.avanzar(dias=3)                                        # faltan 3
    assert m.pub.procesar_vencimientos()['avisos'] == 1
    assert m.pub.procesar_vencimientos()['avisos'] == 0
    m.avanzar(dias=1, horas=23)                              # el día del vencimiento, una hora antes
    assert m.pub.procesar_vencimientos()['avisos'] == 1      # «vence hoy»
    assert m.pub.procesar_vencimientos()['avisos'] == 0
    m.avanzar(horas=1)
    r = m.pub.procesar_vencimientos()
    assert r['vencidos'] == 1 and r['avisos'] == 1
    assert m.pub.procesar_vencimientos()['avisos'] == 0 and m.pub.procesar_vencimientos()['vencidos'] == 0
    m.avanzar(dias=60)
    assert m.pub.procesar_vencimientos()['avisos'] == 0
    claves = [c.rsplit(':', 1)[1] for c in m.avisos_de()]
    assert sorted(claves) == ['0', '3', '7', 'hoy']
    titulos = [n.titulo for n in m.avisos.listar('u1')]
    assert titulos[0] == 'Tu plan Plus venció' and titulos[1] == 'Tu plan Plus vence hoy' and 'vence en 6 días' in titulos[-1] and 'vence en 2 días' in titulos[2]
    assert all(n.enlace == '#/mi-espacio?pestana=negocio' for n in m.avisos.listar('u1'))
    assert m.pub.mis_solicitudes('u1')[0].id == s.id


def test_si_un_dia_no_corre_el_proceso_no_se_pierde_el_aviso_de_vencimiento(m):
    m.negocio('plus')
    m.avanzar(dias=26)                                       # faltan 4: toca el de 7 (más urgente alcanzado)
    assert m.pub.procesar_vencimientos()['avisos'] == 1
    m.avanzar(dias=10)                                       # se saltaron el de 3 y el día de vencimiento
    r = m.pub.procesar_vencimientos()
    assert (r['vencidos'], r['avisos']) == (1, 1)
    assert sorted(c.rsplit(':', 1)[1] for c in m.avisos_de()) == ['0', '7']
    assert m.pub.procesar_vencimientos()['avisos'] == 0


def test_vencer_al_leer_o_cambiar_plan_tambien_deja_el_aviso(m):
    s = m.negocio('plus')
    m.avanzar(dias=40)
    m.pub.solicitar_cambio_plan('u1', s.id, m.plan('plus').id)    # _vencer corre aquí antes que el proceso diario
    assert m.pub.procesar_vencimientos()['avisos'] == 0
    assert [n.tipo for n in m.avisos.listar('u1')] == ['plan_vencido']


def test_sin_notificador_el_vencimiento_funciona():
    m = Mundo(notificar=False)
    m.negocio('plus')
    m.avanzar(dias=26)
    assert m.pub.procesar_vencimientos()['avisos'] == 0
    m.avanzar(dias=10)
    assert m.pub.procesar_vencimientos()['vencidos'] == 1


# ------------------------------------------------------------------ nivel efectivo al leer
def test_vencido_se_muestra_basico_sin_proceso_y_los_datos_vuelven_al_renovar(m):
    s = m.negocio('premium')
    assert negocio_json(m.pub.directorio()[0], m.pub, True)['horario'] == '8 a 18'
    m.avanzar(dias=366)                                      # nadie corrió procesar_vencimientos
    d = m.pub.directorio()[0]
    ficha = negocio_json(d, m.pub, True)
    assert ficha['nivel'] == 'basico' and not ficha['patrocinado'] and ficha['contacto'] is None
    for oculto in ('horario', 'carta', 'carta_archivo', 'whatsapp', 'servicios'):
        assert oculto not in ficha
    assert len(ficha['descripcion']) <= 300 and anuncio_json(d, m.pub)['nivel'] == 'basico' and m.pub.anuncios() == []
    assert anuncio_json(d, m.pub)['whatsapp'] is None
    assert s.nivel == 'premium'                              # lo guardado no se tocó: solo se oculta
    from services.asistente.aplicacion import WillaqUma
    from services.catalogo.datos_demo import LUGARES
    w = WillaqUma(lambda: LUGARES, lambda: [], negocios=lambda: m.pub.directorio())
    texto = ' '.join(w.responder('¿dónde comer?', True).parrafos)
    assert 'Negocio premium' in texto and 'Horario' not in texto and 'Qapchi' not in texto and '+51987654321' not in texto
    # Renovar: vuelve todo.
    s = m.pub.solicitar_cambio_plan('u1', s.id, m.plan('premium').id)
    m.pub.activar_pago(s.id, 'MP-V')
    ficha = negocio_json(m.pub.directorio()[0], m.pub, True)
    assert ficha['nivel'] == 'premium' and ficha['horario'] == '8 a 18' and ficha['carta'][0]['nombre'] == 'Qapchi'
    assert ficha['whatsapp'] == '51987654321'


# ------------------------------------------------------------------ Notificaciones (servicio)
def test_notificaciones_crear_sin_duplicar_listar_y_marcar():
    t = [INICIO]
    n = Notificaciones(NotifMemoria(), reloj=lambda: t[0])
    a = n.crear('u1', 'plan_vencido', 'Hola', 'Texto', '#/mi-espacio', clave='k1')
    assert a is not None and n.crear('u1', 'x', 'Otra', 'Texto', clave='k1') is None
    assert n.avisar('u2', 'x', 'Otra', 'Texto', clave='k1') is True and n.avisar('u2', 'x', 'Otra', 'Texto', clave='k1') is False
    t[0] += timedelta(minutes=1)
    b = n.crear('u1', 'x', 'Segunda', 'Texto')
    assert [x.id for x in n.listar('u1')] == [b.id, a.id] and len(n.listar('u2')) == 1 and n.sin_leer('u1') == 2
    with pytest.raises(AvisoNoEncontrado):
        n.marcar_leida('u2', a.id)                          # el aviso es de otro usuario
    assert n.marcar_leida('u1', a.id).leida and n.marcar_leida('u1', a.id).leida and n.sin_leer('u1') == 1
    assert n.marcar_todas('u1') == 1 and n.marcar_todas('u1') == 0 and n.sin_leer('u2') == 1
    for malo in ({'enlace': 'https://malo.com'}, {'titulo': ' '}, {'texto': None}, {'tipo': ''}):
        with pytest.raises(ReglaNotificacion):
            n.crear('u1', **{'tipo': 't', 'titulo': 'T', 'texto': 'x', **malo})


def test_notificaciones_podan_las_mas_antiguas(monkeypatch):
    import services.notificaciones.aplicacion as ap
    monkeypatch.setattr(ap, 'MAX_POR_USUARIO', 3)
    t = [INICIO]
    n = Notificaciones(NotifMemoria(), reloj=lambda: t[0])
    for i in range(5):
        t[0] += timedelta(minutes=1)
        n.crear('u1', 't', f'T{i}', 'x')
    assert [x.titulo for x in n.listar('u1')] == ['T4', 'T3', 'T2']


# ------------------------------------------------------------------ HTTP
@pytest.fixture
def mundo_http(tmp_path, monkeypatch):
    monkeypatch.setenv('COMUNIDAD_FOTOS_DIR', str(tmp_path / 'c'))
    monkeypatch.setenv('PUBLICIDAD_FOTOS_DIR', str(tmp_path / 'n'))
    monkeypatch.setenv('ADMIN_CORREOS', 'admin@llegueya.test')
    monkeypatch.setenv('TAREAS_CLAVE', 'clave-de-prueba')
    t = [datetime.now(timezone.utc)]
    app = crear_app((ORIGIN, Acceso(GoogleDoble())), reloj=lambda: t[0])

    def cliente():
        c = TestClient(app, base_url=ORIGIN, follow_redirects=False)
        c.get(c.post('/api/v1/auth/google', headers=H).headers['location'])
        return c
    admin, dueno = cliente(), cliente()
    return app, admin, dueno, t


def crear_negocio(admin, dueno, nivel):
    planes = dueno.get('/api/v1/publicidad/planes').json()['planes']
    plan = next(p['id'] for p in planes if p['nivel'] == nivel)
    s = dueno.post('/api/v1/publicidad/solicitudes', headers=H, json={
        'negocio': 'Hotel Plaza', 'rubro': 'hospedaje', 'descripcion': 'Frente a la plaza', 'contacto': '966 111 222', 'plan_id': plan,
        'ruc': ubic(0)['ruc'], 'direccion': 'Jr. Lima 10, Huamanga', 'lat': -13.16, 'lon': -74.22}).json()
    for req in s['requisitos']:
        admin.put(f"/api/v1/publicidad/admin/solicitudes/{s['id']}/requisitos", json={'requisito': req, 'cumple': True}, headers=H)
    if nivel != 'basico':
        admin.post(f"/api/v1/publicidad/admin/solicitudes/{s['id']}/pago", json={'referencia': 'YAPE-1'}, headers=H)
    return admin.post(f"/api/v1/publicidad/admin/solicitudes/{s['id']}/decision", json={'aprobar': True}, headers=H).json()


def test_http_cambio_de_plan_pago_y_vencimiento(mundo_http):
    app, admin, dueno, t = mundo_http
    anon = TestClient(app, base_url=ORIGIN)
    s = crear_negocio(admin, dueno, 'plus')
    planes = {p['nivel']: p['id'] for p in anon.get('/api/v1/publicidad/planes').json()['planes']}
    url = f"/api/v1/publicidad/mis-solicitudes/{s['id']}/cambio-plan"
    assert anon.post(url, json={'plan_id': planes['premium']}, headers=H).status_code == 401
    assert admin.post(url, json={'plan_id': planes['premium']}, headers=H).status_code == 404       # no es su negocio
    assert dueno.post(url, json={'plan_id': 'nada'}, headers=H).status_code == 404
    assert dueno.post(url, json={'plan_id': planes['premium']}, headers={}).status_code == 403      # sin Origin (CSRF)
    r = dueno.post(url, json={'plan_id': planes['premium']}, headers=H).json()
    assert r['nivel'] == 'plus' and r['suscripcion']['cambio']['tipo'] == 'subida' and r['suscripcion']['cambio']['pago'] == 'pendiente'
    assert r['suscripcion']['dias_restantes'] == 30 and not r['suscripcion']['por_vencer'] and not r['suscripcion']['sin_vencimiento']
    pago = f"/api/v1/publicidad/admin/solicitudes/{s['id']}/pago"
    assert dueno.post(pago, json={'referencia': 'MP-1'}, headers=H).status_code == 403
    assert admin.post(pago, json={'referencia': 'MP-1', 'monto': '1'}, headers=H).status_code == 422
    r = admin.post(pago, json={'referencia': 'MP-1', 'monto': '59'}, headers=H).json()
    assert r['nivel'] == 'premium' and r['suscripcion']['cambio'] is None and r['suscripcion']['dias_restantes'] == 365
    mias = dueno.get('/api/v1/publicidad/mis-solicitudes').json()['items'][0]
    assert mias['suscripcion']['plan']['nivel'] == 'premium'
    avisos = dueno.get('/api/v1/notificaciones').json()
    assert avisos['sin_leer'] == 1 and avisos['items'][0]['tipo'] == 'plan_activado' and avisos['items'][0]['enlace'] == '#/mi-espacio?pestana=negocio'
    assert admin.get('/api/v1/notificaciones').json() == {'items': [], 'sin_leer': 0}
    # Vencimiento: pasa el tiempo y administración revisa a mano.
    t[0] += timedelta(days=400)
    assert dueno.post('/api/v1/publicidad/admin/vencimientos', headers=H).status_code == 403
    assert anon.post('/api/v1/publicidad/admin/vencimientos', headers=H).status_code == 401
    assert admin.post('/api/v1/publicidad/admin/vencimientos', headers=H).json() == {'revisados': 1, 'vencidos': 1, 'cambiados': 0, 'avisos': 1}
    assert admin.post('/api/v1/publicidad/admin/vencimientos', headers=H).json()['avisos'] == 0
    mias = dueno.get('/api/v1/publicidad/mis-solicitudes').json()['items'][0]
    assert mias['nivel'] == 'basico' and mias['suscripcion']['sin_vencimiento'] and mias['suscripcion']['vencio']['plan'] == 'Premium'
    assert dueno.get('/api/v1/notificaciones').json()['items'][0]['titulo'] == 'Tu plan Premium venció'


def test_http_notificaciones_solo_las_propias_y_marcar_leidas(mundo_http):
    app, admin, dueno, _ = mundo_http
    anon = TestClient(app, base_url=ORIGIN)
    s = crear_negocio(admin, dueno, 'plus')
    planes = {p['nivel']: p['id'] for p in anon.get('/api/v1/publicidad/planes').json()['planes']}
    for ref in ('P-1', 'P-2'):                               # subir a Premium y luego renovarlo
        dueno.post(f"/api/v1/publicidad/mis-solicitudes/{s['id']}/cambio-plan", json={'plan_id': planes['premium']}, headers=H)
        admin.post(f"/api/v1/publicidad/admin/solicitudes/{s['id']}/pago", json={'referencia': ref}, headers=H)
    assert anon.get('/api/v1/notificaciones').status_code == 401
    assert anon.put('/api/v1/notificaciones/leidas', headers=H).status_code == 401
    assert anon.put('/api/v1/notificaciones/x/leida', headers=H).status_code == 401
    items = dueno.get('/api/v1/notificaciones?limite=5').json()['items']
    assert len(items) == 2 and dueno.get('/api/v1/notificaciones?limite=0').status_code == 422
    assert admin.put(f"/api/v1/notificaciones/{items[0]['id']}/leida", headers=H).status_code == 404
    assert dueno.put(f"/api/v1/notificaciones/{items[0]['id']}/leida", headers=H).json()['leida'] is True
    assert dueno.get('/api/v1/notificaciones').json()['sin_leer'] == 1
    assert dueno.put('/api/v1/notificaciones/leidas', headers=H).json() == {'marcadas': 1}
    assert dueno.get('/api/v1/notificaciones').json()['sin_leer'] == 0


def test_http_tarea_diaria_protegida_por_clave(mundo_http, monkeypatch):
    app, admin, dueno, t = mundo_http
    anon = TestClient(app, base_url=ORIGIN)
    ruta = '/api/v1/tareas/vencimientos'
    crear_negocio(admin, dueno, 'plus')
    t[0] += timedelta(days=31)
    assert anon.post(ruta, headers=H).status_code == 401                                   # con Origin, sin clave
    assert anon.post(ruta).status_code == 403                                              # sin Origin ni clave: CSRF
    assert anon.post(ruta, headers={**H, 'X-LlegueYa-Tareas': 'mala'}).status_code == 403
    assert anon.post(ruta, headers={'X-LlegueYa-Tareas': 'mala'}).status_code == 403       # sin Origin y clave mala
    assert admin.post(ruta, headers=H).status_code == 401                                  # una sesión admin no sustituye la clave
    # El cron no es un navegador: sin Origin, con clave correcta, pasa.
    r = anon.post(ruta, headers={'X-LlegueYa-Tareas': 'clave-de-prueba'})
    assert r.status_code == 200 and r.json() == {'revisados': 1, 'vencidos': 1, 'cambiados': 0, 'avisos': 1}
    assert anon.post(ruta, headers={'X-LlegueYa-Tareas': 'clave-de-prueba'}).json() == {'revisados': 0, 'vencidos': 0, 'cambiados': 0, 'avisos': 0}
    assert ruta not in anon.get('/api/openapi.json').json()['paths']
    monkeypatch.setenv('TAREAS_CLAVE', '')
    assert anon.post(ruta, headers=H).status_code == 503                                   # sin TAREAS_CLAVE la ruta está cerrada


# ------------------------------------------------------------------ Referencias de pago (idempotencia y un solo uso)
def test_referencia_de_pago_idempotente_y_de_un_solo_uso(m):
    s = m.negocio('plus', 'u1', 0)
    otro = m.negocio('plus', 'u2', 1)
    s = m.pub.solicitar_cambio_plan('u1', s.id, m.plan('premium').id)
    m.pub.activar_pago(s.id, 'mp-1')
    fin = s.fin
    assert m.pub.activar_pago(s.id, ' MP-1 ') is s and s.fin == fin             # reintento del webhook: no extiende nada
    assert m.pub.activar_pago(s.id, 'MP-1', '59', 'pen') is s
    assert len(m.avisos.listar('u1')) == 1
    # MP-1 en OTRO negocio
    otro = m.pub.solicitar_cambio_plan('u2', otro.id, m.plan('premium').id)
    with pytest.raises(ReglaPublicidad, match='ya se usó'):
        m.pub.activar_pago(otro.id, 'MP-1')
    assert otro.cambio_pago == 'pendiente'
    # MP-1 reutilizada para OTRO cambio del mismo negocio (renovación pedida después)
    s = m.pub.solicitar_cambio_plan('u1', s.id, m.plan('premium').id)
    with pytest.raises(ReglaPublicidad, match='ya se usó'):
        m.pub.activar_pago(s.id, 'MP-1')
    assert s.fin == fin
    m.pub.activar_pago(s.id, 'MP-2')
    assert s.fin == fin + timedelta(days=365)


def test_referencia_del_pago_inicial_y_validacion_de_monto_y_moneda(m):
    p = m.plan('plus')
    a = m.pub.solicitar('u1', 'D', 'Uno', 'otro', 'Algo', 'c', p.id, **ubic(0))
    b = m.pub.solicitar('u2', 'D', 'Dos', 'otro', 'Algo', 'c', p.id, **ubic(1))
    with pytest.raises(ReglaPublicidad, match='no cubre'):
        m.pub.activar_pago(a.id, 'YP-1', '5')
    with pytest.raises(ReglaPublicidad, match='moneda'):
        m.pub.activar_pago(a.id, 'YP-1', '25', 'USD')
    assert m.pub.activar_pago(a.id, 'YP-1', '25', 'PEN').pago == 'registrado'
    assert m.pub.activar_pago(a.id, 'YP-1').referencia_pago == 'YP-1'          # reintento
    with pytest.raises(ReglaPublicidad, match='ya se usó'):
        m.pub.activar_pago(b.id, 'yp-1')
    with pytest.raises(ReglaPublicidad, match='ya se usó'):
        m.pub.registrar_pago(b.id, 'YP-1')
    gratis = m.pub.solicitar('u3', 'D', 'Tres', 'otro', 'Algo', 'c', m.plan('basico').id, **ubic(2))
    with pytest.raises(ReglaPublicidad, match='no requiere pago'):
        m.pub.activar_pago(gratis.id, 'YP-9')


def test_no_se_borra_un_cambio_ya_pagado(m):
    s = m.negocio('premium')
    m.pub.solicitar_cambio_plan('u1', s.id, m.plan('plus').id)
    m.pub.activar_pago(s.id, 'MP-B')                                           # bajada pagada, aún sin aplicar
    with pytest.raises(ReglaPublicidad, match='cambio pagado pendiente'):
        m.pub.solicitar_cambio_plan('u1', s.id, m.plan('basico').id)
    assert s.cambio_pago == 'registrado' and s.plan_siguiente_id == m.plan('plus').id


# ------------------------------------------------------------------ Aviso «vence hoy» y textos de bajada
def test_aviso_vence_hoy_a_las_seis_de_lima_y_textos_de_bajada(m):
    s = m.negocio('premium')                                                   # fin = 1 dic 2027 15:00 UTC (10:00 Lima)
    m.pub.solicitar_cambio_plan('u1', s.id, m.plan('plus').id)                 # bajada a plan de pago, sin pagar
    m.t[0] = s.fin.replace(hour=11)                                            # 6:00 Lima del día del fin
    r = m.pub.procesar_vencimientos()
    assert (r['avisos'], r['vencidos']) == (1, 0)
    aviso = m.avisos.listar('u1')[0]
    assert aviso.titulo == 'Tu plan Premium vence hoy' and 'Paga el plan Plus antes del' in aviso.texto and 'pasarás a Básico' in aviso.texto
    assert m.pub.procesar_vencimientos()['avisos'] == 0
    m.pub.activar_pago(s.id, 'MP-H')
    m2 = Mundo()
    s2 = m2.negocio('premium')
    m2.pub.solicitar_cambio_plan('u1', s2.id, m2.plan('plus').id)
    m2.pub.activar_pago(s2.id, 'MP-H2')
    m2.t[0] = s2.fin.replace(hour=11)
    m2.pub.procesar_vencimientos()
    assert 'Después pasará al plan Plus' in m2.avisos.listar('u1')[0].texto
    m.t[0] = s.fin + timedelta(hours=6)
    r = m.pub.procesar_vencimientos()
    assert r['vencidos'] == 0 and r['cambiados'] == 1 and m.avisos.listar('u1')[0].titulo == 'Tu plan Premium terminó'


# ------------------------------------------------------------------ Anuncios, ofertas y Willaq según nivel vigente
def test_anuncios_solo_con_plan_de_pago_vigente(m):
    m.negocio('basico', 'u0', 0)
    s = m.negocio('plus', 'u1', 1)
    assert [a.negocio for a in m.pub.anuncios()] == ['Negocio plus']
    m.avanzar(dias=31)
    assert m.pub.anuncios() == [] and len(m.pub.directorio()) == 2


def test_anuncio_recorta_ofertas_y_willaq_cuenta_fotos_del_nivel(m):
    from services.asistente.aplicacion import TOPE_FOTOS, TOPE_VIDEOS, WillaqUma
    from services.catalogo.datos_demo import LUGARES
    from services.publicidad.dominio import NIVELES
    assert TOPE_FOTOS == {k: v.fotos for k, v in NIVELES.items() if not k.startswith('guia')} and TOPE_VIDEOS == {k: v.videos for k, v in NIVELES.items() if not k.startswith('guia')}   # Willaq no recomienda guías
    s = m.negocio('plus')
    s.ofertas = [{'nombre': f'Oferta {i}', 'precio_desde': None, 'detalle': ''} for i in range(12)]
    s.fotos = [f'/f{i}.jpg' for i in range(9)]
    s.videos = ['https://youtu.be/a', 'https://youtu.be/b', 'https://youtu.be/c']
    assert len(anuncio_json(s, m.pub)['ofertas']) == NIVELES['plus'].ofertas == 8
    w = WillaqUma(lambda: LUGARES, lambda: [], negocios=lambda: m.pub.directorio())
    assert 'En su ficha hay 4 fotos y 1 video.' in ' '.join(w.responder('¿dónde comer?', True).parrafos)   # no 9 fotos ni 3 videos
    m.avanzar(dias=31)                                                        # vence: ahora es Básico (sin ofertas en el anuncio ni fotos extra)
    d = m.pub.directorio()[0]
    assert 'ofertas' not in anuncio_json(d, m.pub)
    assert 'En su ficha hay' not in ' '.join(w.responder('¿dónde comer?', True).parrafos)
