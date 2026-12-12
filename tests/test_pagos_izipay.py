"""Cobro en línea con Izipay (protocolo «vads») y su simulador: firma, IPN, idempotencia, planes y rutas HTTP."""
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import pytest
from fastapi.testclient import TestClient
from services.gateway.composicion import crear_app
from services.identidad.aplicacion import Acceso
from services.publicidad.aplicacion import Publicidad
from services.publicidad.dominio import NoEncontrada, NotificacionInvalida, ReglaPublicidad
from services.publicidad.infraestructura import AlmacenMemoria, RepositorioMemoria
from services.publicidad.pasarela import ConfiguracionPagos, PasarelaVads, crear_pasarela, firmar
from tests.datos_negocio import ubic
from tests.servidor_e2e import GoogleDoble

ORIGIN = 'http://127.0.0.1:8000'
H = {'Origin': ORIGIN}
INICIO = datetime(2026, 12, 7, 15, 0, tzinfo=timezone.utc)
CLAVE = 'clave-de-prueba'


# ------------------------------------------------------------------ firma y traducción de estados
def test_firma_vector_conocido():
    """Vector calculado aparte con openssl: HMAC-SHA256 de «1+x y+3+secreto» con la clave «secreto», en base64.
    Solo cuentan las claves vads_ (ordenadas); `other` y `signature` no entran."""
    campos = {'vads_c': '3', 'other': 'no', 'vads_a': '1', 'vads_b': 'x y', 'signature': 'lo-que-sea'}
    assert firmar(campos, 'secreto') == 'v4IAgWR03lWRIN5lgWlfWy+nljugf4RiQ02bdY78+JI='


def test_estados_de_la_transaccion_y_firma_invalida():
    p = PasarelaVads('T1', CLAVE, 'TEST', 'https://x/', 'izipay')
    for estado in ('AUTHORISED', 'CAPTURED', 'ACCEPTED'):
        assert p.resultado({'vads_trans_status': estado}) == 'pagada'
    for estado in ('AUTHORISED_TO_VALIDATE', 'WAITING_AUTHORISATION', 'UNDER_VERIFICATION'):
        assert p.resultado({'vads_trans_status': estado}) == 'en_proceso'
    for estado in ('REFUSED', 'CANCELLED', 'ABANDONED', 'EXPIRED', 'ERROR'):
        assert p.resultado({'vads_trans_status': estado}) == 'rechazada'
    assert p.resultado({'vads_trans_status': 'RARO'}) is None and p.resultado({}) is None
    campos = {'vads_a': '1'}
    assert not p.firma_valida(campos) and not p.firma_valida({**campos, 'signature': ''}) and not p.firma_valida({**campos, 'signature': 5})
    assert p.firma_valida({**campos, 'signature': p.firmar(campos)})


def test_configuracion_de_pagos():
    assert crear_pasarela({}).simulada and crear_pasarela({'PAGOS_PROVEEDOR': 'simulador'}).modo == 'TEST'
    p = crear_pasarela({'PAGOS_PROVEEDOR': 'Izipay', 'IZIPAY_SITE_ID': '123', 'IZIPAY_CLAVE': 'k', 'IZIPAY_MODO': 'production'})
    assert (p.proveedor, p.site_id, p.modo, p.url_pago) == ('izipay', '123', 'PRODUCTION', 'https://secure.micuentaweb.pe/vads-payment/')
    for malo in ({'PAGOS_PROVEEDOR': 'izipay'}, {'PAGOS_PROVEEDOR': 'izipay', 'IZIPAY_SITE_ID': '1'},
                 {'PAGOS_PROVEEDOR': 'izipay', 'IZIPAY_CLAVE': 'k'}, {'PAGOS_PROVEEDOR': 'paypal'},
                 {'PAGOS_PROVEEDOR': 'izipay', 'IZIPAY_SITE_ID': '1', 'IZIPAY_CLAVE': 'k', 'IZIPAY_MODO': 'PRUEBA'},
                 {'PAGOS_PROVEEDOR': 'izipay', 'IZIPAY_SITE_ID': '1', 'IZIPAY_CLAVE': 'k', 'IZIPAY_URL_PAGO': 'http://x'}):
        with pytest.raises(ConfiguracionPagos):
            crear_pasarela(malo)


def test_izipay_incompleto_impide_arrancar(monkeypatch, tmp_path):
    monkeypatch.setenv('PAGOS_PROVEEDOR', 'izipay')
    monkeypatch.delenv('IZIPAY_SITE_ID', raising=False)
    monkeypatch.delenv('IZIPAY_CLAVE', raising=False)
    monkeypatch.setenv('COMUNIDAD_FOTOS_DIR', str(tmp_path))
    with pytest.raises(ConfiguracionPagos, match='IZIPAY_SITE_ID'):
        crear_app((ORIGIN, Acceso(GoogleDoble())))


# ------------------------------------------------------------------ casos de uso
class Mundo:
    def __init__(self, proveedor='izipay'):
        self.t = [INICIO]
        self.pas = PasarelaVads('TIENDA1', CLAVE, 'TEST', 'https://pago.test/' if proveedor == 'izipay' else '/sim', proveedor)
        self.pub = Publicidad(RepositorioMemoria(), reloj=lambda: self.t[0], almacen=AlmacenMemoria(), pasarela=self.pas, origen='https://llegueya.test/')

    def plan(self, nivel):
        return next(p for p in self.pub.planes() if p.nivel == nivel)

    def solicitud(self, nivel='plus', usuario='u1', i=0):
        p = self.plan(nivel)
        return self.pub.solicitar(usuario, 'Dueño', 'Hotel Plaza', 'restaurante', 'Comida ayacuchana ' * 3, '066 312 000', p.id,
                                  whatsapp='987654321' if nivel != 'basico' else '', **ubic(i))

    def aprobada(self, nivel='plus', usuario='u1', i=0):
        s = self.solicitud(nivel, usuario, i)
        for r in s.requisitos:
            self.pub.marcar_requisito(s.id, r, True)
        if s.pago == 'pendiente':
            self.pub.registrar_pago(s.id, f'YAPE-{usuario}')
        return self.pub.decidir(s.id, True)

    def ipn(self, ini, estado='AUTHORISED', uuid_='uuid-0001', **cambios):
        c = ini['campos']
        campos = {k: c[k] for k in ('vads_order_id', 'vads_amount', 'vads_currency', 'vads_ctx_mode', 'vads_site_id', 'vads_trans_id')}
        campos.update(vads_trans_status=estado, vads_trans_uuid=uuid_)
        campos.update(cambios)
        campos['signature'] = self.pas.firmar(campos)
        return campos


@pytest.fixture
def m():
    return Mundo()


def test_iniciar_pago_arma_el_formulario_firmado_con_el_precio_del_plan(m):
    s = m.solicitud('plus')
    r = m.pub.iniciar_pago('u1', s.id)
    c = r['campos']
    assert r['accion'] == 'https://pago.test/' and r['simulado'] is False and (r['monto'], r['moneda']) == ('25.00', 'PEN')
    assert c['vads_amount'] == '2500' and c['vads_currency'] == '604' and c['vads_site_id'] == 'TIENDA1' and c['vads_ctx_mode'] == 'TEST'
    assert c['vads_trans_date'] == '20261207150000' and re.fullmatch(r'[0-8]\d{5}', c['vads_trans_id'])
    assert c['vads_order_id'] == r['orden_id'] and c['vads_return_mode'] == 'GET' and c['vads_page_action'] == 'PAYMENT'
    assert c['vads_url_return'] == 'https://llegueya.test/api/v1/pagos/retorno' and c['vads_url_check'] == 'https://llegueya.test/api/v1/pagos/izipay/ipn'
    assert c['signature'] == firmar(c, CLAVE) and m.pas.firma_valida(c)
    assert m.pub.estado_orden('u1', r['orden_id']).estado == 'creada'


def test_solo_el_dueno_inicia_y_consulta_y_solo_si_hay_pago_pendiente(m):
    s = m.solicitud('plus')
    with pytest.raises(NoEncontrada):
        m.pub.iniciar_pago('otro', s.id)
    with pytest.raises(NoEncontrada):
        m.pub.iniciar_pago('u1', 'no-existe')
    r = m.pub.iniciar_pago('u1', s.id)
    with pytest.raises(NoEncontrada):
        m.pub.estado_orden('otro', r['orden_id'])
    for malo in ('', 'no-es-uuid', None, '00000000-0000-4000-8000-000000000000'):
        with pytest.raises(NoEncontrada):
            m.pub.estado_orden('u1', malo)
    gratis = m.solicitud('basico', 'u2', 1)
    with pytest.raises(ReglaPublicidad, match='no tiene un pago pendiente'):
        m.pub.iniciar_pago('u2', gratis.id)
    sin = Publicidad(RepositorioMemoria(), almacen=AlmacenMemoria())
    with pytest.raises(ReglaPublicidad, match='Pagos no disponibles'):
        sin.iniciar_pago('u1', 'x')


def test_pago_inicial_se_registra_y_la_ipn_repetida_no_duplica(m):
    s = m.solicitud('plus')
    ini = m.pub.iniciar_pago('u1', s.id)
    o = m.pub.confirmar_notificacion(m.ipn(ini, 'AUTHORISED', 'uuid-0001'))
    s2 = m.pub.repo.solicitud(s.id)
    assert o.estado == 'pagada' and o.trans_uuid == 'uuid-0001' and s2.pago == 'registrado' and s2.referencia_pago == 'IZP-uuid-0001'
    assert s2.version == s.version and m.pub.repo.referencia_pago('IZP-UUID-0001') == (s.id, 'inicial')
    # Reintentos de Izipay (misma o distinta transacción): nada cambia, sigue pagada.
    m.pub.confirmar_notificacion(m.ipn(ini, 'AUTHORISED', 'uuid-0001'))
    assert m.pub.confirmar_notificacion(m.ipn(ini, 'REFUSED', 'uuid-0002')).estado == 'pagada'
    assert m.pub.repo.solicitud(s.id).referencia_pago == 'IZP-uuid-0001' and m.pub.estado_orden('u1', ini['orden_id']).estado == 'pagada'


def test_firma_invalida_o_cuerpo_alterado_no_cambia_nada(m):
    s = m.solicitud('plus')
    ini = m.pub.iniciar_pago('u1', s.id)
    bueno = m.ipn(ini)
    for malo in ({**bueno, 'signature': 'AAAA'}, {k: v for k, v in bueno.items() if k != 'signature'},
                 {**bueno, 'vads_amount': '1'}, {**bueno, 'vads_trans_status': 'REFUSED'}, {**bueno, 'vads_order_id': 'otra'}):
        with pytest.raises(NotificacionInvalida):
            m.pub.confirmar_notificacion(malo)
    assert m.pub.repo.solicitud(s.id).pago == 'pendiente' and m.pub.estado_orden('u1', ini['orden_id']).estado == 'creada'


def test_monto_moneda_modo_tienda_u_orden_distintos_se_rechazan_aunque_vengan_firmados(m):
    s = m.solicitud('plus')
    ini = m.pub.iniciar_pago('u1', s.id)
    for cambio in ({'vads_amount': '100'}, {'vads_amount': '2001'}, {'vads_currency': '840'}, {'vads_ctx_mode': 'PRODUCTION'},
                   {'vads_site_id': 'OTRA'}, {'vads_order_id': '00000000-0000-4000-8000-000000000000'}):
        with pytest.raises(NotificacionInvalida):
            m.pub.confirmar_notificacion(m.ipn(ini, **cambio))
    with pytest.raises(NotificacionInvalida):
        m.pub.confirmar_notificacion(m.ipn(ini, vads_trans_uuid=''))            # pagada sin identificador de transacción
    assert m.pub.repo.solicitud(s.id).pago == 'pendiente' and m.pub.estado_orden('u1', ini['orden_id']).estado == 'creada'


def test_rechazo_deja_pendiente_y_un_nuevo_intento_aprobado_si_activa(m):
    s = m.solicitud('plus')
    ini = m.pub.iniciar_pago('u1', s.id)
    assert m.pub.confirmar_notificacion(m.ipn(ini, 'REFUSED', 'u-1')).estado == 'rechazada'
    assert m.pub.repo.solicitud(s.id).pago == 'pendiente'
    assert m.pub.confirmar_notificacion(m.ipn(ini, 'RARO', 'u-x')).estado == 'rechazada'            # estado desconocido: se ignora
    assert m.pub.confirmar_notificacion(m.ipn(ini, 'AUTHORISED_TO_VALIDATE', 'u-2')).estado == 'en_proceso'
    assert m.pub.confirmar_notificacion(m.ipn(ini, 'REFUSED', 'u-3')).estado == 'rechazada'
    assert m.pub.confirmar_notificacion(m.ipn(ini, 'CAPTURED', 'u-4')).estado == 'pagada'          # misma orden, otra tarjeta
    assert m.pub.repo.solicitud(s.id).pago == 'registrado'


def test_cambio_de_plan_pagado_activa_el_plan_y_renueva_desde_el_fin(m):
    s = m.aprobada('plus')
    fin = s.fin
    m.pub.solicitar_cambio_plan('u1', s.id, m.plan('premium').id)
    ini = m.pub.iniciar_pago('u1', s.id)
    assert (ini['monto'], ini['campos']['vads_amount']) == ('59.00', '5900')
    o = m.pub.confirmar_notificacion(m.ipn(ini, 'AUTHORISED', 'cam-1'))
    s = m.pub.repo.solicitud(s.id)
    assert o.estado == 'pagada' and o.tipo == 'cambio' and s.nivel == 'premium' and s.cambio_pago == '' and s.referencia_pago == 'IZP-cam-1'
    assert s.fin == m.t[0] + timedelta(days=365) and s.fin != fin
    m.pub.solicitar_cambio_plan('u1', s.id, m.plan('premium').id)           # renovación
    ini = m.pub.iniciar_pago('u1', s.id)
    m.pub.confirmar_notificacion(m.ipn(ini, 'AUTHORISED', 'cam-2'))
    assert m.pub.repo.solicitud(s.id).fin == m.t[0] + timedelta(days=730)


def test_pago_de_un_cambio_que_ya_no_esta_pendiente_queda_para_revisar_sin_activar(m):
    s = m.aprobada('plus')
    m.pub.solicitar_cambio_plan('u1', s.id, m.plan('premium').id)
    ini = m.pub.iniciar_pago('u1', s.id)
    # La persona pide otro cambio (Plus renovado): el pago de Premium ya no corresponde a lo pendiente.
    m.pub.solicitar_cambio_plan('u1', s.id, m.plan('plus').id)
    o = m.pub.confirmar_notificacion(m.ipn(ini, 'AUTHORISED', 'raro-1'))
    s2 = m.pub.repo.solicitud(s.id)
    assert o.estado == 'revisar' and s2.nivel == 'plus' and s2.cambio_pago == 'pendiente' and m.pub.repo.referencia_pago('IZP-RARO-1') is None


def test_pago_manual_previo_deja_la_orden_en_revisar(m):
    s = m.solicitud('plus')
    ini = m.pub.iniciar_pago('u1', s.id)
    m.pub.registrar_pago(s.id, 'YAPE-1')                                     # el admin ya lo registró a mano
    assert m.pub.confirmar_notificacion(m.ipn(ini, 'AUTHORISED', 'dup-1')).estado == 'revisar'
    assert m.pub.repo.solicitud(s.id).referencia_pago == 'YAPE-1'


def test_ordenes_se_reutilizan_en_dos_minutos_y_hay_tope_de_abiertas(m, monkeypatch):
    s = m.solicitud('plus')
    a = m.pub.iniciar_pago('u1', s.id)
    assert m.pub.iniciar_pago('u1', s.id)['orden_id'] == a['orden_id']       # segundo clic
    m.t[0] += timedelta(minutes=3)
    b = m.pub.iniciar_pago('u1', s.id)
    assert b['orden_id'] != a['orden_id']
    import services.publicidad.aplicacion as ap
    monkeypatch.setattr(ap, 'MAX_ORDENES_ABIERTAS', 2)
    m.t[0] += timedelta(minutes=3)
    with pytest.raises(ReglaPublicidad, match='demasiados intentos'):
        m.pub.iniciar_pago('u1', s.id)


def test_choque_de_trans_id_sortea_otro_y_agotarlos_falla(m, monkeypatch):
    s = m.solicitud('plus')
    llamadas = iter(['000001', '000001', '000002'] + ['000002'] * 20)
    import services.publicidad.aplicacion as ap
    monkeypatch.setattr(ap.secrets, 'randbelow', lambda n: int(next(llamadas)))
    a = m.pub.iniciar_pago('u1', s.id)
    assert a['campos']['vads_trans_id'] == '000001'
    m.t[0] += timedelta(minutes=3)
    b = m.pub.iniciar_pago('u1', s.id)                                       # 000001 está usado: sortea 000001 de nuevo y luego 000002
    assert b['campos']['vads_trans_id'] == '000002'
    m.t[0] += timedelta(minutes=3)
    with pytest.raises(ReglaPublicidad, match='No pudimos preparar'):
        m.pub.iniciar_pago('u1', s.id)


def test_simulador_usa_la_misma_firma_y_prefijo_de_referencia():
    w = Mundo('simulador')
    s = w.solicitud('plus')
    ini = w.pub.iniciar_pago('u1', s.id)
    assert ini['simulado'] and ini['accion'] == '/sim'
    orden, plan = w.pub.datos_simulador('u1', ini['campos'])
    assert orden.id == ini['orden_id'] and plan.nivel == 'plus'
    with pytest.raises(NotificacionInvalida):
        w.pub.datos_simulador('u1', {**ini['campos'], 'vads_amount': '1'})
    with pytest.raises(NotificacionInvalida):
        w.pub.datos_simulador('otro', ini['campos'])                    # solo el dueño ve la página
    with pytest.raises(NotificacionInvalida):
        w.pub.decidir_simulador('u1', 'no-uuid', True)
    with pytest.raises(NotificacionInvalida):
        w.pub.decidir_simulador('otro', ini['orden_id'], True)          # y solo el dueño decide
    assert w.pub.repo.solicitud(s.id).pago == 'pendiente'
    assert w.pub.decidir_simulador('u1', ini['orden_id'], False).estado == 'rechazada'
    assert w.pub.decidir_simulador('u1', ini['orden_id'], True).estado == 'pagada'
    assert w.pub.repo.solicitud(s.id).referencia_pago.startswith('SIM-')
    # Con Izipay real no existe el simulador.
    real = Mundo('izipay')
    with pytest.raises(NotificacionInvalida):
        real.pub.datos_simulador('u1', real.pub.iniciar_pago('u1', real.solicitud().id)['campos'])


def test_orden_de_otro_proveedor_no_se_acepta(m):
    s = m.solicitud('plus')
    ini = m.pub.iniciar_pago('u1', s.id)
    m.pub.repo._ordenes[ini['orden_id']].proveedor = 'simulador'
    with pytest.raises(NotificacionInvalida):
        m.pub.confirmar_notificacion(m.ipn(ini))


# ------------------------------------------------------------------ HTTP
def montar(monkeypatch, tmp_path, **env):
    monkeypatch.setenv('COMUNIDAD_FOTOS_DIR', str(tmp_path / 'c'))
    monkeypatch.setenv('PUBLICIDAD_FOTOS_DIR', str(tmp_path / 'n'))
    monkeypatch.setenv('ADMIN_CORREOS', 'admin@llegueya.test')
    monkeypatch.delenv('BORDE_CLAVE', raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    app = crear_app((ORIGIN, Acceso(GoogleDoble())))

    def cliente():
        c = TestClient(app, base_url=ORIGIN, follow_redirects=False)
        c.get(c.post('/api/v1/auth/google', headers=H).headers['location'])
        return c
    admin, dueno = cliente(), cliente()
    return app, admin, dueno, TestClient(app, base_url=ORIGIN, follow_redirects=False)


def solicitar(dueno, nivel='plus'):
    planes = dueno.get('/api/v1/publicidad/planes').json()['planes']
    plan = next(p['id'] for p in planes if p['nivel'] == nivel)
    return dueno.post('/api/v1/publicidad/solicitudes', headers=H, json={
        'negocio': 'Hotel Plaza', 'rubro': 'hospedaje', 'descripcion': 'Frente a la plaza', 'contacto': '966 111 222', 'plan_id': plan,
        'ruc': ubic(0)['ruc'], 'direccion': 'Jr. Lima 10, Huamanga', 'lat': -13.16, 'lon': -74.22}).json()


def test_http_simulador_de_punta_a_punta(monkeypatch, tmp_path):
    app, admin, dueno, anon = montar(monkeypatch, tmp_path)
    s = solicitar(dueno)
    url = f"/api/v1/publicidad/mis-solicitudes/{s['id']}/pago"
    assert anon.post(url, headers=H).status_code == 401
    assert dueno.post(url).status_code == 403                                   # sin Origin: CSRF
    assert admin.post(url, headers=H).status_code == 404                        # no es su negocio
    ini = dueno.post(url, headers=H).json()
    assert set(ini) == {'orden_id', 'accion', 'campos', 'simulado', 'monto', 'moneda'}
    assert ini['accion'] == '/api/v1/pagos/simulador' and ini['simulado'] is True and ini['campos']['vads_amount'] == '2500'
    assert ini['campos']['vads_url_check'] == ORIGIN + '/api/v1/pagos/izipay/ipn'
    # La página del simulador (la abre el navegador con el formulario firmado).
    pagina = dueno.post(ini['accion'], data=ini['campos'], headers=H)
    assert pagina.status_code == 200 and 'Izipay — modo simulador · no se cobra dinero' in pagina.text and 'S/ 25.00' in pagina.text
    assert 'Pagar (aprobar)' in pagina.text and 'Rechazar' in pagina.text and 'style=' not in pagina.text and '<script' not in pagina.text
    assert pagina.headers['content-security-policy'].count("style-src 'self'") == 1
    assert dueno.get('/css/pago-simulado.css').status_code == 200
    assert dueno.post(ini['accion'], data={**ini['campos'], 'vads_amount': '1'}, headers=H).status_code == 400
    assert anon.post(ini['accion'], data=ini['campos'], headers=H).status_code == 401          # el simulador exige sesión
    assert admin.post(ini['accion'], data=ini['campos'], headers=H).status_code == 400         # y ser el dueño de la orden
    decision = '/api/v1/pagos/simulador/decision'
    assert 'name="referrer"' not in pagina.text and pagina.headers['referrer-policy'] != 'no-referrer'   # sin esto Chrome enviaría Origin: null
    # Origin: null (lo que mandaba el meta no-referrer) se rechaza; el Origin real de la página sí pasa.
    assert dueno.post(decision, data={'orden': ini['orden_id'], 'decision': 'aprobar'}, headers={'Origin': 'null'}).status_code == 403
    assert anon.post(decision, data={'orden': ini['orden_id'], 'decision': 'aprobar'}, headers=H).status_code == 401
    assert admin.post(decision, data={'orden': ini['orden_id'], 'decision': 'aprobar'}, headers=H).status_code == 400
    assert dueno.get(f"/api/v1/publicidad/pagos/{ini['orden_id']}").json()['estado'] == 'creada'
    assert dueno.post(decision, data={'orden': ini['orden_id'], 'decision': 'quizas'}, headers=H).status_code == 400
    assert dueno.post(decision, data={'orden': ini['orden_id'], 'decision': 'rechazar'}, headers=H).status_code == 303
    assert dueno.get(f"/api/v1/publicidad/pagos/{ini['orden_id']}").json()['estado'] == 'rechazada'
    assert dueno.get('/api/v1/publicidad/mis-solicitudes').json()['items'][0]['pago'] == 'pendiente'
    r = dueno.post(decision, data={'orden': ini['orden_id'], 'decision': 'aprobar'}, headers=H)
    assert r.status_code == 303 and r.headers['location'] == '/api/v1/pagos/retorno?vads_order_id=' + ini['orden_id']
    ret = anon.get(r.headers['location'])
    assert ret.status_code == 303 and ret.headers['location'] == f"{ORIGIN}/#/mi-espacio?pestana=negocio&pago={ini['orden_id']}"
    est = dueno.get(f"/api/v1/publicidad/pagos/{ini['orden_id']}").json()
    assert est['estado'] == 'pagada' and est['tipo'] == 'inicial' and est['simulado'] is True and est['monto'] == '25.00'
    assert admin.get(f"/api/v1/publicidad/pagos/{ini['orden_id']}").status_code == 404     # solo el dueño
    assert anon.get(f"/api/v1/publicidad/pagos/{ini['orden_id']}").status_code == 401
    mia = dueno.get('/api/v1/publicidad/mis-solicitudes').json()['items'][0]
    assert mia['pago'] == 'registrado' and mia['monto'] == '25.00' and 'referencia_pago' not in mia   # la referencia solo la ve admin
    assert admin.get('/api/v1/publicidad/admin/solicitudes').json()['items'][0]['referencia_pago'].startswith('SIM-')
    assert dueno.post(url, headers=H).status_code == 422                        # ya no hay pago pendiente


def test_http_retorno_no_activa_nada_y_valida_el_uuid(monkeypatch, tmp_path):
    app, admin, dueno, anon = montar(monkeypatch, tmp_path)
    s = solicitar(dueno)
    ini = dueno.post(f"/api/v1/publicidad/mis-solicitudes/{s['id']}/pago", headers=H).json()
    r = anon.get('/api/v1/pagos/retorno', params={'vads_order_id': ini['orden_id'], 'vads_trans_status': 'AUTHORISED'})
    assert r.status_code == 303 and r.headers['location'] == f"{ORIGIN}/#/mi-espacio?pestana=negocio&pago={ini['orden_id']}"
    assert dueno.get(f"/api/v1/publicidad/pagos/{ini['orden_id']}").json()['estado'] == 'creada'
    assert dueno.get('/api/v1/publicidad/mis-solicitudes').json()['items'][0]['pago'] == 'pendiente'
    for malo in ('', 'x', '../../evil', 'https://malo.com', ini['orden_id'] + '&x=1'):
        assert anon.get('/api/v1/pagos/retorno', params={'vads_order_id': malo}).headers['location'] == f'{ORIGIN}/#/mi-espacio?pestana=negocio'
    assert anon.get('/api/v1/pagos/retorno').headers['location'] == f'{ORIGIN}/#/mi-espacio?pestana=negocio'


def test_http_ipn_con_izipay_firma_csrf_exento_solo_en_su_ruta(monkeypatch, tmp_path):
    app, admin, dueno, anon = montar(monkeypatch, tmp_path, PAGOS_PROVEEDOR='izipay', IZIPAY_SITE_ID='12345678', IZIPAY_CLAVE='clave-izipay')
    pas = PasarelaVads('12345678', 'clave-izipay', 'TEST', 'x', 'izipay')
    s = solicitar(dueno)
    ini = dueno.post(f"/api/v1/publicidad/mis-solicitudes/{s['id']}/pago", headers=H).json()
    assert ini['accion'] == 'https://secure.micuentaweb.pe/vads-payment/' and ini['simulado'] is False
    assert ini['campos']['signature'] == pas.firmar(ini['campos'])
    # Con Izipay real el simulador no existe.
    assert dueno.post('/api/v1/pagos/simulador', data=ini['campos'], headers=H).status_code == 404
    assert dueno.post('/api/v1/pagos/simulador/decision', data={'orden': ini['orden_id'], 'decision': 'aprobar'}, headers=H).status_code == 404
    ipn = {k: ini['campos'][k] for k in ('vads_order_id', 'vads_amount', 'vads_currency', 'vads_ctx_mode', 'vads_site_id', 'vads_trans_id')}
    ipn.update(vads_trans_status='CAPTURED', vads_trans_uuid='abc123def456')
    ruta = '/api/v1/pagos/izipay/ipn'
    # Firma inválida: 400 sin detalles y nada cambia (aunque la ruta no exija Origin).
    r = anon.post(ruta, data={**ipn, 'signature': 'mala'})
    assert r.status_code == 400 and r.json() == {'detail': 'Notificación no válida.'}
    assert anon.post(ruta, data={k: v for k, v in ipn.items()}).status_code == 400            # sin firma
    assert anon.post(ruta, content='a=1&a=2', headers={'content-type': 'application/x-www-form-urlencoded'}).status_code == 400   # clave repetida
    assert anon.post(ruta, json={'x': 1}).status_code == 400                                  # no es un formulario
    assert anon.post(ruta, content=b'\xff\xfe=1', headers={'content-type': 'application/x-www-form-urlencoded'}).status_code == 400
    assert anon.post(ruta, content='a=' + 'b' * 40000, headers={'content-type': 'application/x-www-form-urlencoded'}).status_code == 400
    assert dueno.get('/api/v1/publicidad/mis-solicitudes').json()['items'][0]['pago'] == 'pendiente'
    firmado = {**ipn, 'signature': pas.firmar(ipn)}
    r = anon.post(ruta, data=firmado)
    assert r.status_code == 200 and r.text == 'OK'
    assert anon.post(ruta, data=firmado).status_code == 200                                    # reintento de Izipay
    assert dueno.get('/api/v1/publicidad/mis-solicitudes').json()['items'][0]['pago'] == 'registrado'
    assert dueno.get(f"/api/v1/publicidad/pagos/{ini['orden_id']}").json()['estado'] == 'pagada'
    assert admin.get('/api/v1/publicidad/admin/solicitudes').json()['items'][0]['referencia_pago'] == 'IZP-abc123def456'
    # CSRF: solo la IPN (POST) queda exenta; cualquier otra escritura sin Origin se rechaza.
    assert anon.post('/api/v1/publicidad/fotos').status_code == 403
    assert anon.post('/api/v1/pagos/retorno').status_code == 403 and anon.post('/api/v1/pagos/izipay/ipn/x').status_code == 403
    assert anon.put(ruta, data=firmado).status_code == 403 and anon.get(ruta).status_code in (404, 405)


def test_http_limite_de_pagos_por_usuario(monkeypatch, tmp_path):
    app, admin, dueno, anon = montar(monkeypatch, tmp_path)
    s = solicitar(dueno)
    url = f"/api/v1/publicidad/mis-solicitudes/{s['id']}/pago"
    codigos = [dueno.post(url, headers=H).status_code for _ in range(12)]
    assert codigos[:10] == [200] * 10 and codigos[10:] == [429, 429]
    assert admin.post(url, headers=H).status_code == 404                                       # el límite es por usuario


def test_http_contrato_publico_y_simulador_fuera_del_esquema(monkeypatch, tmp_path):
    app, admin, dueno, anon = montar(monkeypatch, tmp_path)
    rutas = anon.get('/api/openapi.json').json()['paths']
    assert 'post' in rutas['/api/v1/pagos/izipay/ipn'] and 'get' in rutas['/api/v1/pagos/retorno']
    assert 'post' in rutas['/api/v1/publicidad/mis-solicitudes/{sid}/pago'] and 'get' in rutas['/api/v1/publicidad/pagos/{orden_id}']
    assert not any('simulador' in r for r in rutas)
    assert 'secure.micuentaweb.pe' in anon.get('/api/v1/health').headers['content-security-policy']
    assert Decimal('25.00') == Decimal(dueno.get('/api/v1/publicidad/planes').json()['planes'][1]['precio'])


# ------------------------------------------------------------------ carreras, https, claves
def test_dos_ipn_intercaladas_la_pagada_no_se_revierte(m):
    s = m.solicitud('plus')
    ini = m.pub.iniciar_pago('u1', s.id)
    repo = m.pub.repo
    viejo = repo.orden(ini['orden_id'])                                       # lo que B leyó antes de que A terminara
    m.pub.confirmar_notificacion(m.ipn(ini, 'CAPTURED', 'a-1'))              # IPN A: pagada
    leer = repo.orden
    repo.orden = lambda oid: replace_id(viejo, viejo.id)                      # IPN B ve la orden «creada» (lectura vieja)
    assert m.pub.confirmar_notificacion(m.ipn(ini, 'REFUSED', 'b-1')).estado == 'creada'    # su lectura es vieja; lo guardado no se toca
    m.pub.confirmar_notificacion(m.ipn(ini, 'CAPTURED', 'b-2'))           # B «pagada» con otra transacción: tampoco la pasa a «revisar»
    repo.orden = leer
    assert repo.orden(ini['orden_id']).estado == 'pagada' and repo.solicitud(s.id).referencia_pago == 'IZP-a-1'
    # A nivel de repo: escritura condicional.
    o = repo.orden(ini['orden_id'])
    o.estado = 'rechazada'
    assert repo.guardar_orden(o, 'creada') is False and repo.orden(ini['orden_id']).estado == 'pagada'
    assert repo.guardar_orden(o, 'pagada') is False


def test_escritura_condicional_de_orden_en_memoria(m):
    s = m.solicitud('plus')
    ini = m.pub.iniciar_pago('u1', s.id)
    repo = m.pub.repo
    o = repo.orden(ini['orden_id'])
    o.estado = 'rechazada'
    assert repo.guardar_orden(o, 'en_proceso') is False                       # estado previo ya no es ese
    assert repo.guardar_orden(o, 'creada') is True
    assert repo.guardar_orden(replace_id(o), 'creada') is False               # orden inexistente
    for i in range(3):
        m.t[0] += timedelta(minutes=3)
        m.pub.iniciar_pago('u1', s.id)
    lista = repo.ordenes_de(s.id)
    assert [x.creada_en for x in lista] == sorted((x.creada_en for x in lista), reverse=True) and len(lista) == 4


def replace_id(o, nuevo='no-existe'):
    from dataclasses import replace
    return replace(o, id=nuevo)


def test_simulador_en_https_exige_permiso_explicito():
    from services.publicidad.composicion import crear_pasarela_pagos, simulador_bloqueado
    https, http = 'https://llegueya.example', 'http://127.0.0.1:8000'
    assert crear_pasarela_pagos({}, https) is None and crear_pasarela_pagos({'PAGOS_SIMULADOR_PERMITIDO': 'false'}, https) is None
    assert crear_pasarela_pagos({'PAGOS_SIMULADOR_PERMITIDO': 'true'}, https).simulada
    assert crear_pasarela_pagos({}, http).simulada and not simulador_bloqueado({}, http)
    assert crear_pasarela_pagos({'PAGOS_PROVEEDOR': 'izipay', 'IZIPAY_SITE_ID': '1', 'IZIPAY_CLAVE': 'k'}, https).proveedor == 'izipay'
    with pytest.raises(ConfiguracionPagos):
        crear_pasarela_pagos({'PAGOS_PROVEEDOR': 'izipay'}, https)             # izipay incompleto sigue sin arrancar


def test_http_https_sin_permiso_deja_los_pagos_no_disponibles(monkeypatch, tmp_path):
    monkeypatch.setenv('COMUNIDAD_FOTOS_DIR', str(tmp_path / 'c'))
    monkeypatch.setenv('PUBLICIDAD_FOTOS_DIR', str(tmp_path / 'n'))
    monkeypatch.delenv('BORDE_CLAVE', raising=False)
    monkeypatch.delenv('PAGOS_SIMULADOR_PERMITIDO', raising=False)
    https = 'https://llegueya.example'
    app = crear_app((https, Acceso(GoogleDoble())))
    c = TestClient(app, base_url=https, follow_redirects=False)
    c.get(c.post('/api/v1/auth/google', headers={'Origin': https}).headers['location'])
    s = c.post('/api/v1/publicidad/solicitudes', headers={'Origin': https}, json={
        'negocio': 'Hotel Plaza', 'rubro': 'hospedaje', 'descripcion': 'Frente a la plaza', 'contacto': '966 111 222',
        'plan_id': next(p['id'] for p in c.get('/api/v1/publicidad/planes').json()['planes'] if p['nivel'] == 'plus'),
        'ruc': ubic(0)['ruc'], 'direccion': 'Jr. Lima 10, Huamanga', 'lat': -13.16, 'lon': -74.22}).json()
    r = c.post(f"/api/v1/publicidad/mis-solicitudes/{s['id']}/pago", headers={'Origin': https})
    assert r.status_code == 422 and r.json()['detail'] == 'Pagos no disponibles por ahora.'
    assert c.post('/api/v1/pagos/simulador', data={}, headers={'Origin': https}).status_code == 404
    assert 'Pagos no disponibles por ahora.' in c.get('/api/v1/health').json()['advertencias']


def test_clave_del_simulador_estable_si_hay_secreto_del_servidor():
    a = crear_pasarela({'BORDE_CLAVE': 'secreto-borde'})
    assert a.firmar({'vads_x': '1'}) == crear_pasarela({'BORDE_CLAVE': 'secreto-borde'}).firmar({'vads_x': '1'})
    assert a.firmar({'vads_x': '1'}) != crear_pasarela({'BORDE_CLAVE': 'otro'}).firmar({'vads_x': '1'})
    assert crear_pasarela({'SUPABASE_SECRET_KEY': 'sb'}).firmar({'vads_x': '1'}) == crear_pasarela({'SUPABASE_SECRET_KEY': 'sb'}).firmar({'vads_x': '1'})
    assert crear_pasarela({'PAGOS_SIMULADOR_CLAVE': 'fija'}).firmar({'vads_x': '1'}) == firmar({'vads_x': '1'}, 'fija')
    assert crear_pasarela({}).firmar({'vads_x': '1'}) != crear_pasarela({}).firmar({'vads_x': '1'})      # sin nada: aleatoria
