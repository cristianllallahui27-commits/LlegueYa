"""El autor edita y elimina sus publicaciones; el dueño edita su negocio y lo da de baja solo cuando no hay plan vigente."""
from datetime import datetime, timedelta, timezone
import pytest
from fastapi.testclient import TestClient
from services.comunidad.aplicacion import Comunidad
from services.comunidad.dominio import Autor, NoEncontrado, ReglaVulnerada, SinPermiso
from services.comunidad.infraestructura import AlmacenLocal, RepositorioMemoria
from services.gateway.composicion import crear_app
from services.identidad.aplicacion import Acceso
from services.publicidad.aplicacion import Publicidad
from services.publicidad.dominio import NoEncontrada, PlanVigente, ReglaPublicidad
from services.publicidad.infraestructura import AlmacenMemoria, RepositorioMemoria as RepoPub
from tests.datos_negocio import ubic
from tests.servidor_e2e import GoogleDoble

ORIGIN = 'http://127.0.0.1:8000'
H = {'Origin': ORIGIN}
ANA, BETO = Autor('a', 'Ana'), Autor('b', 'Beto')
INICIO = datetime(2026, 12, 14, 15, 0, tzinfo=timezone.utc)


# ------------------------------------------------------------------ Comunidad (memoria)
@pytest.fixture
def com(tmp_path):
    t = [INICIO]
    c = Comunidad(RepositorioMemoria(), AlmacenLocal(tmp_path), reloj=lambda: t[0])
    c.t = t
    return c


def test_autor_edita_texto_y_lugar_sin_cambiar_estado_ni_otras_publicaciones(com):
    p = com.publicar(ANA, 'Quinua', 'quinua').publicacion
    otra = com.publicar(ANA, 'Otra').publicacion
    com.t[0] = INICIO + timedelta(hours=1)
    v = com.editar_publicacion(ANA.id, p.id, '  Quinua al amanecer  ')
    assert v.publicacion.texto == 'Quinua al amanecer' and v.publicacion.lugar_slug == 'quinua'      # sin tocar el lugar
    assert v.publicacion.estado == 'publicado' and v.publicacion.editado_en == INICIO + timedelta(hours=1)
    assert v.publicacion.creado_en == INICIO and com.repo.pubs[otra.id].texto == 'Otra' and com.repo.pubs[otra.id].editado_en is None
    assert com.editar_publicacion(ANA.id, p.id, 'Con otro lugar', 'wari').publicacion.lugar_slug == 'wari'
    assert com.editar_publicacion(ANA.id, p.id, 'Sin lugar', None).publicacion.lugar_slug is None
    with pytest.raises(ReglaVulnerada):
        com.editar_publicacion(ANA.id, p.id, 'x' * 2001)
    with pytest.raises(ReglaVulnerada):
        com.editar_publicacion(ANA.id, p.id, '   ')                                                  # sin foto, el texto es obligatorio
    with pytest.raises(ReglaVulnerada):
        com.editar_publicacion(ANA.id, p.id, 'Bien', 'lugar raro!')
    assert com.repo.pubs[p.id].texto == 'Sin lugar'                                                   # lo inválido no se guardó


def test_otro_usuario_no_edita_ni_elimina_y_lo_inexistente_es_404(com):
    p = com.publicar(ANA, 'Mío').publicacion
    with pytest.raises(SinPermiso):
        com.editar_publicacion(BETO.id, p.id, 'Hackeado')
    with pytest.raises(SinPermiso):
        com.eliminar_publicacion(BETO.id, p.id)
    with pytest.raises(NoEncontrado):
        com.editar_publicacion(ANA.id, 'no-existe', 'x')
    assert com.repo.pubs[p.id].texto == 'Mío' and com.repo.pubs[p.id].estado == 'publicado'


def test_eliminar_es_baja_logica_y_ya_no_aparece_en_el_muro(com):
    p = com.publicar(ANA, 'Para borrar').publicacion
    quedan = com.publicar(ANA, 'Se queda').publicacion
    com.eliminar_publicacion(ANA.id, p.id)
    assert p.id in com.repo.pubs and com.repo.pubs[p.id].estado == 'retirado'                         # la fila sigue
    assert [v.publicacion.id for v in com.muro(None)] == [quedan.id]
    assert [v.publicacion.id for v in com.muro(ANA.id)] == [quedan.id]                               # ni para su autor
    assert [v.publicacion.id for v in com.muro(ANA.id, autor=ANA.id)] == [quedan.id]                  # ni en «Mi espacio»
    with pytest.raises(NoEncontrado):
        com.eliminar_publicacion(ANA.id, p.id)                                                        # ya retirada
    with pytest.raises(NoEncontrado):
        com.editar_publicacion(ANA.id, p.id, 'Resucitar')


def test_editar_una_publicacion_en_revision_la_deja_en_revision(tmp_path):
    c = Comunidad(RepositorioMemoria(), AlmacenLocal(tmp_path), autopublicar=False)
    p = c.publicar(ANA, 'Pendiente').publicacion
    assert c.editar_publicacion(ANA.id, p.id, 'Pendiente corregida').publicacion.estado == 'en_revision'
    assert c.muro(None) == [] and len(c.muro(ANA.id)) == 1


# ------------------------------------------------------------------ Comunidad (HTTP)
def cliente(app):
    c = TestClient(app, base_url=ORIGIN, follow_redirects=False)
    c.get(c.post('/api/v1/auth/google', headers=H).headers['location'])
    return c


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv('COMUNIDAD_FOTOS_DIR', str(tmp_path / 'c'))
    monkeypatch.setenv('PUBLICIDAD_FOTOS_DIR', str(tmp_path / 'n'))
    monkeypatch.delenv('COMUNIDAD_AUTOPUBLICAR', raising=False)
    return crear_app((ORIGIN, Acceso(GoogleDoble())))


def test_http_publicacion_editar_y_eliminar(app):
    admin, viajero = cliente(app), cliente(app)
    pid = viajero.post('/api/v1/comunidad/publicaciones', data={'texto': 'Mi viaje'}, headers=H).json()['id']
    url = f'/api/v1/comunidad/publicaciones/{pid}'
    assert TestClient(app, base_url=ORIGIN).put(url, json={'texto': 'x'}, headers=H).status_code == 401
    assert TestClient(app, base_url=ORIGIN).delete(url, headers=H).status_code == 401
    assert admin.put(url, json={'texto': 'Ajeno'}, headers=H).status_code == 403          # ni el admin usa este camino
    assert admin.delete(url, headers=H).status_code == 403
    assert viajero.put(url, json={'texto': ''}, headers=H).status_code == 422
    assert viajero.put(url, json={'texto': 'x' * 2001}, headers=H).status_code == 422
    assert viajero.put('/api/v1/comunidad/publicaciones/nada', json={'texto': 'x'}, headers=H).status_code == 404
    r = viajero.put(url, json={'texto': 'Mi viaje, corregido', 'lugar': 'quinua'}, headers=H)
    assert r.status_code == 200 and r.json()['texto'] == 'Mi viaje, corregido' and r.json()['editado_en'] and r.json()['estado'] == 'publicado'
    assert r.json()['lugar_slug'] == 'quinua'
    r = viajero.put(url, json={'texto': 'Solo texto'}, headers=H)                                   # sin «lugar»: se conserva
    assert r.json()['lugar_slug'] == 'quinua'
    muro = admin.get('/api/v1/comunidad/muro').json()['items']
    assert muro[0]['texto'] == 'Solo texto' and muro[0]['editado_en'] and muro[0]['es_mia'] is False
    assert viajero.delete(url, headers=H).status_code == 204
    assert admin.get('/api/v1/comunidad/muro').json()['items'] == []
    assert viajero.get('/api/v1/comunidad/yo').json()['publicaciones'] == []
    assert viajero.delete(url, headers=H).status_code == 404 and viajero.put(url, json={'texto': 'x'}, headers=H).status_code == 404


# ------------------------------------------------------------------ Publicidad (memoria)
class Mundo:
    def __init__(self):
        self.t = [INICIO]
        self.pub = Publicidad(RepoPub(), reloj=lambda: self.t[0], almacen=AlmacenMemoria())

    def plan(self, nivel):
        return next(p for p in self.pub.planes() if p.nivel == nivel)

    def negocio(self, dueno, nivel='plus', nombre='Picantería', i=0, rubro='restaurante'):
        s = self.pub.solicitar(dueno, 'Rosa', nombre, rubro, 'Comida ayacuchana', '966', self.plan(nivel).id, **ubic(i))
        for r in s.requisitos:
            self.pub.marcar_requisito(s.id, r, True)
        if s.pago == 'pendiente':
            self.pub.registrar_pago(s.id, f'YAPE-{s.id}')
        return self.pub.decidir(s.id, True)


@pytest.fixture
def m():
    return Mundo()


def test_baja_bloqueada_con_plan_vigente_y_permitida_en_basico(m):
    plus = m.negocio('u1', 'plus')
    assert plus.fin is not None
    with pytest.raises(PlanVigente, match=r'Podrás darlo de baja cuando termine tu plan \(\d{2}/\d{2}/\d{4}\)') as ex:
        m.pub.dar_de_baja('u1', plus.id)
    assert (plus.fin.astimezone(timezone(timedelta(hours=-5))).strftime('%d/%m/%Y')) in str(ex.value)
    assert m.pub.repo.solicitud(plus.id).estado == 'aprobada'
    assert m.pub.baja_info(plus)['permitida'] is False
    basico = m.negocio('u2', 'basico', 'Taller', i=1, rubro='artesania')
    assert basico.fin is None and m.pub.baja_info(basico)['permitida']
    with pytest.raises(NoEncontrada):
        m.pub.dar_de_baja('u1', basico.id)                                # el de otra persona
    s = m.pub.dar_de_baja('u2', basico.id)
    assert s.estado == 'retirada' and m.pub.repo.solicitud(basico.id) is not None                     # baja lógica: la fila sigue
    assert basico.id not in [n.id for n in m.pub.directorio()] and m.pub.mis_solicitudes('u2') == []
    with pytest.raises(NoEncontrada):
        m.pub.dar_de_baja('u2', basico.id)


def test_baja_permitida_cuando_el_plan_ya_vencio_y_pendiente(m):
    plus = m.negocio('u1', 'plus')
    m.t[0] = plus.fin + timedelta(days=1)                                 # vencido: la vista ya es Básico, sin fecha de fin
    assert m.pub.baja_info(plus)['permitida']
    assert m.pub.dar_de_baja('u1', plus.id).estado == 'retirada'
    pendiente = m.pub.solicitar('u3', 'Luis', 'Hostal', 'hospedaje', 'Camas', '966', m.plan('premium').id, **ubic(2))
    assert m.pub.dar_de_baja('u3', pendiente.id).estado == 'retirada'      # nunca se activó: se puede cancelar


def test_baja_guia_bloqueada_con_plan_guia_pero_no_con_la_prueba_gratis():
    from tests.test_guia_plan_ficha import crear, guia
    from tests.test_guia_y_basico import FICHA, PDF
    pub = crear()
    s = guia(pub)
    assert s.fin is not None and pub.baja_info(s)['motivo'] == 'plan'
    with pytest.raises(PlanVigente):
        pub.dar_de_baja('g1', s.id)                                       # Plan Guía (S/ 20) vigente
    prueba = next(p for p in pub.planes() if p.nivel == 'guia_prueba')
    a = pub.subir_acreditacion('g2', PDF)
    g2 = pub.solicitar('g2', 'Luis', 'Luis Quispe 2', 'guia', 'Guía', '966', prueba.id, ficha=dict(FICHA), **ubic(1),
                       acreditacion={'url': a['url'], 'nombre': 'c.pdf', 'carne': 'GT-5678', 'nombre_completo': 'Luis Quispe Ramos'})
    assert g2.fin is None or prueba.precio == 0
    for r in g2.requisitos:
        pub.marcar_requisito(g2.id, r, True)
    g2 = pub.decidir(g2.id, True)
    assert g2.fin is not None and pub.baja_info(g2)['permitida']          # la Prueba Guía es gratis: no bloquea
    assert pub.dar_de_baja('g2', g2.id).estado == 'retirada'


def test_baja_bloqueada_con_pago_en_curso(m):
    pendiente = m.pub.solicitar('u1', 'Rosa', 'Picantería', 'restaurante', 'Comida', '966', m.plan('plus').id, **ubic(0))
    assert pendiente.pago == 'pendiente' and m.pub.baja_info(pendiente)['permitida']       # nunca pagó: se puede cancelar
    m.pub.registrar_pago(pendiente.id, 'YAPE-1')                                           # pagó y espera la aprobación
    with pytest.raises(PlanVigente, match='pago en curso'):
        m.pub.dar_de_baja('u1', pendiente.id)
    assert m.pub.baja_info(pendiente)['motivo'] == 'pago'
    basico = m.negocio('u2', 'basico', 'Taller', i=1, rubro='artesania')
    s = m.pub.repo.solicitud(basico.id)
    s.cambio_pago = 'pendiente'                                                            # cambio pedido y sin pagar: no bloquea
    m.pub.repo.guardar_solicitud(s)
    assert m.pub.baja_info(s)['permitida']
    s.cambio_pago = 'registrado'                                                           # pago del cambio ya registrado: bloquea
    m.pub.repo.guardar_solicitud(s)
    with pytest.raises(PlanVigente, match='pago en curso'):
        m.pub.dar_de_baja('u2', basico.id)
    s.cambio_pago, s.pago_reportado = '', {'operacion': 'X1', 'monto': '25', 'moneda': 'PEN', 'fecha': None, 'cambio': '', 'plan_id': s.plan_id}
    m.pub.repo.guardar_solicitud(s)
    with pytest.raises(PlanVigente, match='pago en curso'):
        m.pub.dar_de_baja('u2', basico.id)


def test_editar_datos_valida_por_nivel_y_no_pisa_lo_demas(m):
    basico = m.negocio('u1', 'basico', 'Taller', rubro='artesania')
    s = m.pub.cambiar_datos('u1', basico.id, {'negocio': 'Taller Sulca', 'descripcion': 'Retablos', 'direccion': 'Jr. Lima 200, Huamanga'})
    assert (s.negocio, s.descripcion, s.direccion, s.estado) == ('Taller Sulca', 'Retablos', 'Jr. Lima 200, Huamanga', 'aprobada')
    assert s.contacto == basico.contacto and s.ruc == basico.ruc and s.plan_id == basico.plan_id and s.lat == basico.lat
    for campo, valor, texto in (('whatsapp', '51966123456', 'Plus'), ('horario', 'Lun a sáb', 'Premium'), ('servicios', ['Wifi'], 'Premium'),
                                ('carta', [{'nombre': 'x', 'precio_desde': '1'}], 'Premium'), ('enlace', 'https://x.pe', 'Premium'),
                                ('capacidad', 5, 'Premium'), ('videos', ['https://youtu.be/abc'], 'Plus')):
        with pytest.raises(ReglaPublicidad, match=texto):
            m.pub.cambiar_datos('u1', basico.id, {campo: valor})
    with pytest.raises(ReglaPublicidad, match='300'):
        m.pub.cambiar_datos('u1', basico.id, {'descripcion': 'x' * 301})
    with pytest.raises(ReglaPublicidad):
        m.pub.cambiar_datos('u1', basico.id, {'direccion': 'corta'})
    with pytest.raises(ReglaPublicidad):
        m.pub.cambiar_datos('u1', basico.id, {'ruc': '20100113610'})        # el RUC no se cambia aquí
    with pytest.raises(ReglaPublicidad):
        m.pub.cambiar_datos('u1', basico.id, {})
    with pytest.raises(NoEncontrada):
        m.pub.cambiar_datos('otra', basico.id, {'negocio': 'Mío'})
    assert m.pub.repo.solicitud(basico.id).negocio == 'Taller Sulca'          # lo inválido no se guardó
    plus = m.negocio('u2', 'plus', 'Picantería', i=1)
    s = m.pub.cambiar_datos('u2', plus.id, {'whatsapp': '51966123456', 'videos': ['https://youtu.be/abc']})
    assert s.whatsapp == '51966123456' and s.videos == ['https://youtu.be/abc'] and s.estado == 'aprobada'
    with pytest.raises(ReglaPublicidad, match='Premium'):
        m.pub.cambiar_datos('u2', plus.id, {'horario': 'Todo el día'})
    premium = m.negocio('u3', 'premium', 'Hostal', i=2, rubro='hospedaje')
    s = m.pub.cambiar_datos('u3', premium.id, {'horario': '24 h', 'servicios': ['Wifi', 'Desayuno'], 'habitaciones': 8, 'capacidad': 20,
                                              'enlace': 'https://hostal.pe'})
    assert (s.horario, s.servicios, s.habitaciones, s.capacidad, s.enlace) == ('24 h', ['Wifi', 'Desayuno'], 8, 20, 'https://hostal.pe')


def test_editar_datos_con_plan_vencido_valida_con_el_nivel_de_hoy_y_conserva_lo_oculto(m):
    premium = m.negocio('u1', 'premium', 'Hostal', rubro='hospedaje')
    m.pub.cambiar_datos('u1', premium.id, {'horario': '24 h', 'servicios': ['Wifi']})
    m.t[0] = premium.fin + timedelta(days=1)
    s = m.pub.cambiar_datos('u1', premium.id, {'negocio': 'Hostal Wari'})   # ahora es Básico, pero lo no enviado queda igual
    assert s.negocio == 'Hostal Wari' and s.horario == '24 h' and s.servicios == ['Wifi']
    with pytest.raises(ReglaPublicidad, match='Premium'):
        m.pub.cambiar_datos('u1', premium.id, {'horario': 'Otro'})


def test_los_guias_editan_su_ficha_no_los_datos():
    from tests.test_guia_plan_ficha import crear, guia
    pub = crear()
    s = guia(pub)
    with pytest.raises(ReglaPublicidad, match='ficha'):
        pub.cambiar_datos('g1', s.id, {'negocio': 'Otro'})


def test_baja_libera_el_ruc_y_no_permite_mas_cambios(m):
    basico = m.negocio('u1', 'basico', 'Taller', rubro='artesania')
    m.pub.dar_de_baja('u1', basico.id)
    otro = m.pub.solicitar('u9', 'Ana', 'Otro taller', 'artesania', 'Retablos', '966', m.plan('basico').id, **ubic(0))   # mismo RUC
    assert otro.estado == 'pendiente'
    with pytest.raises(ReglaPublicidad):
        m.pub.cambiar_carta('u1', basico.id, None)


# ------------------------------------------------------------------ Publicidad (HTTP)
def test_http_editar_datos_y_baja(app):
    admin, dueno = cliente(app), cliente(app)
    planes = {p['nivel']: p['id'] for p in dueno.get('/api/v1/publicidad/planes').json()['planes']}
    base = {'negocio': 'Taller Sulca', 'rubro': 'artesania', 'descripcion': 'Retablos', 'contacto': '966 000 111',
            'direccion': 'Jr. Lima 10, Huamanga', 'lat': -13.16, 'lon': -74.22}

    def crear(plan, ruc, **extra):
        s = dueno.post('/api/v1/publicidad/solicitudes', headers=H, json={**base, 'plan_id': planes[plan], 'ruc': ruc, **extra}).json()
        for req in s['requisitos']:
            admin.put(f"/api/v1/publicidad/admin/solicitudes/{s['id']}/requisitos", json={'requisito': req, 'cumple': True}, headers=H)
        if s['pago'] == 'pendiente':
            admin.post(f"/api/v1/publicidad/admin/solicitudes/{s['id']}/pago", json={'referencia': 'YAPE-' + s['id']}, headers=H)
        admin.post(f"/api/v1/publicidad/admin/solicitudes/{s['id']}/decision", json={'aprobar': True}, headers=H)
        return s['id']

    from tests.datos_negocio import RUCS
    b, p = crear('basico', RUCS[0]), crear('plus', RUCS[1], negocio='Taller Plus')
    ruta = '/api/v1/publicidad/mis-solicitudes/'
    anon = TestClient(app, base_url=ORIGIN)
    assert anon.put(ruta + b + '/datos', json={'negocio': 'x'}, headers=H).status_code == 401 and anon.delete(ruta + b, headers=H).status_code == 401
    assert admin.put(ruta + b + '/datos', json={'negocio': 'x'}, headers=H).status_code == 404       # no es suyo
    assert admin.delete(ruta + b, headers=H).status_code == 404
    r = dueno.put(ruta + b + '/datos', json={'negocio': 'Taller Sulca 2', 'descripcion': 'Más retablos'}, headers=H)
    assert r.status_code == 200 and r.json()['negocio'] == 'Taller Sulca 2' and r.json()['estado'] == 'aprobada'
    assert dueno.put(ruta + b + '/datos', json={'horario': 'Todo el día'}, headers=H).status_code == 422     # Premium
    assert dueno.put(ruta + b + '/datos', json={}, headers=H).status_code == 422
    assert dueno.put(ruta + p + '/datos', json={'whatsapp': '51966123456'}, headers=H).json()['whatsapp'] == '51966123456'
    items = {i['id']: i for i in dueno.get(ruta[:-1]).json()['items']}
    assert items[b]['baja']['permitida'] is True and items[p]['baja']['permitida'] is False and items[p]['baja']['desde']
    r = dueno.delete(ruta + p, headers=H)
    assert r.status_code == 409 and r.json()['detail'].startswith('Podrás darlo de baja cuando termine tu plan (')
    assert dueno.delete(ruta + b, headers=H).status_code == 200
    ids = [i['id'] for i in dueno.get(ruta[:-1]).json()['items']]
    assert b not in ids and p in ids
    assert b not in [i['id'] for i in admin.get('/api/v1/publicidad/directorio').json()['items']]
    assert dueno.delete(ruta + b, headers=H).status_code == 404
    assert b in [i['id'] for i in admin.get('/api/v1/publicidad/admin/solicitudes').json()['items']]            # administración conserva el registro


# ------------------------------------------------------------------ PostgreSQL con SQL simulado: la base aún sin la migración
class _Cur:
    def __init__(self, con):
        self.con, self.rowcount, self.filas = con, 0, []

    def execute(self, sql, params=()):
        self.con.sqls.append(sql)
        if 'information_schema.columns' in sql:
            self.filas = [(1,)] if self.con.con_columna else []
        else:
            self.filas, self.rowcount = [], 0

    def fetchone(self):
        return self.filas[0] if self.filas else None

    def fetchall(self):
        return self.filas


class _Con:
    def __init__(self, con_columna):
        self.con_columna, self.sqls = con_columna, []

    def cursor(self):
        return _Cur(self)

    def commit(self): pass
    def rollback(self): pass
    def close(self): pass


def test_postgres_sin_la_migracion_el_muro_lee_y_editar_responde_503(tmp_path, monkeypatch):
    from services.comunidad.infraestructura import RepositorioPostgres
    from services.compartido.errores import FuncionEnPreparacion
    sin = _Con(False)
    repo = RepositorioPostgres('dsn', conectar=lambda dsn: sin)
    assert repo.publicaciones(None, 0, 10) == []
    consulta = next(q for q in sin.sqls if 'from comunidad.publicacion p' in q)
    assert 'null::timestamptz' in consulta and 'p.editado_en' not in consulta                 # el muro no pide la columna
    assert sum('information_schema' in q for q in sin.sqls) == 1
    repo.publicaciones(None, 0, 10)
    assert sum('information_schema' in q for q in sin.sqls) == 1                               # se recuerda, no se repite
    with pytest.raises(FuncionEnPreparacion):
        repo.editar_publicacion_propia('u', 'p', 'x', None, INICIO)
    with pytest.raises(FuncionEnPreparacion):
        repo.retirar_publicacion_propia('u', 'p')
    con = _Con(True)
    repo2 = RepositorioPostgres('dsn', conectar=lambda dsn: con)
    repo2.publicaciones(None, 0, 10)
    assert any('p.editado_en' in q for q in con.sqls)
    assert repo2.editar_publicacion_propia('u', 'p', 'x', None, INICIO) is False               # con columna: llega al UPDATE
    # Sin retiradas: publicacion() y foto() filtran por estado.
    repo2.publicacion('p', 'u')
    assert "p.estado in ('publicado','en_revision')" in con.sqls[-1]
    repo2.foto('f', 'u')
    assert "p.estado in ('publicado','en_revision')" in con.sqls[-1]
