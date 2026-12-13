"""Plan Básico sin fecha límite, rubro «Guía de turismo» con acreditación privada y lugares propuestos por guías acreditados."""
from datetime import datetime, timedelta, timezone
import pytest
from fastapi.testclient import TestClient
from services.catalogo.aplicacion import Catalogo
from services.catalogo.datos_demo import LUGARES
from services.catalogo.dominio import DatosLugarInvalidos, GuiaNoAcreditado, LimiteAportes, LugarNoEncontrado
from services.catalogo.infraestructura import FavoritosMemoria, RepositorioEnCache, RepositorioMemoria as LugaresMemoria
from services.gateway.composicion import crear_app
from services.identidad.aplicacion import Acceso
from services.publicidad.aplicacion import Publicidad
from services.publicidad.dominio import PLANES_INICIALES, REQUISITOS, RUBROS, Plan, ReglaPublicidad, activar_periodo
from services.publicidad.infraestructura import AlmacenMemoria, RepositorioMemoria
from tests.datos_negocio import RUCS, ubic
from tests.servidor_e2e import GoogleDoble

ORIGIN = 'http://127.0.0.1:8000'
H = {'Origin': ORIGIN}
PDF = b'%PDF-1.4\n' + b'0' * 200
JPG = b'\xff\xd8\xff' + b'1' * 50
INICIO = datetime(2026, 12, 13, 15, 0, tzinfo=timezone.utc)
PROPUESTA = {'nombre': 'Mirador de Pampa Galeras', 'tipo': 'natural', 'destino': 'Lucanas', 'descripcion': 'Llanura alta con vicuñas y vistas amplias.',
             'lat': -14.6, 'lon': -74.9, 'fotos': []}


# ------------------------------------------------------------------ Básico sin fecha límite
def test_el_basico_no_tiene_duracion_y_los_demas_si():
    basico = next(p for p in PLANES_INICIALES if p[5] == 'basico')
    assert basico[4] == 0
    p = Plan('b', 'Básico', '', 0, 30, nivel='basico')
    assert p.duracion_dias == 0 and p.sin_fecha_limite                          # aunque llegue un valor, el Básico queda sin fecha
    with pytest.raises(ReglaPublicidad, match='1 a 365'):
        Plan('x', 'Plus', '', 25, 0, nivel='plus')
    with pytest.raises(ReglaPublicidad, match='1 a 365'):
        Plan('x', 'Plus', '', 25, 400, nivel='plus')
    assert not Plan('x', 'Plus', '', 25, 30, nivel='plus').sin_fecha_limite


def test_basico_nunca_recibe_fin_ni_al_activar_periodo_ni_al_aprobar():
    pub = Publicidad(RepositorioMemoria(), reloj=lambda: INICIO, almacen=AlmacenMemoria(), lugares_publicados=lambda slugs: {x: x for x in slugs if x == 'complejo-arqueologico-wari'})
    basico = next(p for p in pub.planes() if p.nivel == 'basico')
    assert basico.duracion_dias == 0
    s = pub.solicitar('u1', 'Rosa', 'Picantería', 'restaurante', 'Comida', '966', basico.id, **ubic(0))
    for r in s.requisitos:
        pub.marcar_requisito(s.id, r, True)
    s = pub.decidir(s.id, True)
    assert s.estado == 'aprobada' and s.fin is None and pub.suscripcion(s)['sin_vencimiento']
    activar_periodo(s, basico, INICIO, basico.precio, '')
    assert s.fin is None
    plus = pub.crear_plan('Plus 2', '', '25', 30, nivel='plus')
    assert pub.editar_plan(basico.id, duracion_dias=90).duracion_dias == 0     # el editor no puede ponerle días
    assert pub.crear_plan('Otro básico', '', '0', 30, nivel='basico').duracion_dias == 0
    assert plus.duracion_dias == 30


# ------------------------------------------------------------------ HTTP
@pytest.fixture
def web(tmp_path, monkeypatch):
    monkeypatch.setenv('COMUNIDAD_FOTOS_DIR', str(tmp_path / 'c'))
    monkeypatch.setenv('PUBLICIDAD_FOTOS_DIR', str(tmp_path / 'n'))
    monkeypatch.setenv('CATALOGO_FOTOS_DIR', str(tmp_path / 'k'))
    app = crear_app((ORIGIN, Acceso(GoogleDoble())))
    admin = TestClient(app, base_url=ORIGIN)
    admin.get(admin.post('/api/v1/auth/google', headers=H, follow_redirects=False).headers['location'])
    viajero = TestClient(app, base_url=ORIGIN)
    viajero.get(viajero.post('/api/v1/auth/google', headers=H, follow_redirects=False).headers['location'])
    return admin, viajero, TestClient(app, base_url=ORIGIN)


FICHA = {'apodo': 'Wilber', 'servicios': ['arqueologia', 'ciudad_historia'], 'anios': 8, 'experiencia': 'Guío en Wari y Quinua.',
         'plus': 'Hablo quechua y español', 'numero': '966000111', 'lugares': ['complejo-arqueologico-wari']}


def plan_id(c, nivel='basico'):
    q = '?rubro=guia' if nivel == 'guia' else ''
    return next(p['id'] for p in c.get('/api/v1/publicidad/planes' + q).json()['planes'] if p['nivel'] == nivel)


def pedir_guia(c, acreditacion, **extra):
    cuerpo = {'negocio': 'Wilber Quispe, guía oficial', 'rubro': 'guia', 'descripcion': 'Guía en Huamanga y Wari', 'contacto': '966 000 111',
              'plan_id': plan_id(c, 'guia'), 'direccion': 'Jr. Lima 10, Huamanga', 'ruc': RUCS[0], 'lat': -13.16, 'lon': -74.22, 'ficha': dict(FICHA),
              **({'acreditacion': acreditacion} if acreditacion else {}), **extra}
    return c.post('/api/v1/publicidad/solicitudes', headers=H, json=cuerpo)


def aprobar(admin, s):
    for req in s['requisitos']:
        admin.put(f"/api/v1/publicidad/admin/solicitudes/{s['id']}/requisitos", json={'requisito': req, 'cumple': True}, headers=H)
    if s['pago'] == 'pendiente':       # el Plan Guía es de pago (S/ 20): administración confirma el pago antes de aprobar
        admin.post(f"/api/v1/publicidad/admin/solicitudes/{s['id']}/pago", json={'referencia': 'IZI-' + s['id'][:8], 'monto': '20', 'moneda': 'PEN'}, headers=H)
    return admin.post(f"/api/v1/publicidad/admin/solicitudes/{s['id']}/decision", json={'aprobar': True}, headers=H)


def subir_acred(c, datos=PDF, nombre='credencial.pdf'):
    return c.post('/api/v1/publicidad/acreditaciones', files={'archivo': (nombre, datos, 'application/pdf')}, headers=H)


def test_http_planes_basico_sin_dias_y_de_pago_con_dias(web):
    admin, viajero, anon = web
    planes = {p['nivel']: p for p in anon.get('/api/v1/publicidad/planes').json()['planes']}
    assert planes['basico']['duracion_dias'] == 0 and planes['plus']['duracion_dias'] == 30 and planes['premium']['duracion_dias'] == 365
    nuevo = admin.post('/api/v1/publicidad/admin/planes', headers=H, json={'nombre': 'Gratis 2', 'precio': '0', 'nivel': 'basico'})
    assert nuevo.status_code == 201 and nuevo.json()['duracion_dias'] == 0
    assert admin.post('/api/v1/publicidad/admin/planes', headers=H, json={'nombre': 'Plus sin días', 'precio': '10', 'nivel': 'plus'}).status_code == 422
    ed = admin.put(f"/api/v1/publicidad/admin/planes/{planes['basico']['id']}", headers=H, json={'duracion_dias': 0})
    assert ed.status_code == 200 and ed.json()['duracion_dias'] == 0
    assert admin.put(f"/api/v1/publicidad/admin/planes/{planes['plus']['id']}", headers=H, json={'duracion_dias': 0}).status_code == 422


def test_rubro_guia_con_requisitos_y_rotulo(web):
    _, _, anon = web
    g = next(r for r in anon.get('/api/v1/publicidad/rubros').json()['rubros'] if r['id'] == 'guia')
    assert g['nombre'] == 'Guía de turismo' and g['requisitos'] == list(REQUISITOS['guia'])
    assert 'MINCETUR' in g['requisitos'][0] and g['requisitos'][1] == 'DNI' and set(g['rotulo_carta']) == {'es', 'en', 'pt', 'qu', 'zh'}
    assert 'guia' in RUBROS


def test_acreditacion_obligatoria_y_privada(web):
    admin, viajero, anon = web
    assert pedir_guia(viajero, None).status_code == 422                                   # sin acreditación no se puede solicitar
    assert pedir_guia(viajero, {'url': '/api/v1/publicidad/acreditaciones/acred-' + 'a' * 32 + '.pdf', 'nombre': 'x'}).status_code == 422
    assert anon.post('/api/v1/publicidad/acreditaciones', files={'archivo': ('c.pdf', PDF, 'application/pdf')}, headers=H).status_code == 401
    assert subir_acred(viajero, b'GIF89a...').status_code == 422
    a = subir_acred(viajero)
    assert a.status_code == 201 and a.json()['url'].startswith('/api/v1/publicidad/acreditaciones/acred-') and a.json()['tipo'] == 'application/pdf'
    url = a.json()['url']
    # Un restaurante no lleva acreditación
    otro = viajero.post('/api/v1/publicidad/solicitudes', headers=H, json={
        'negocio': 'Resto', 'rubro': 'restaurante', 'descripcion': 'Comida', 'contacto': '966', 'plan_id': plan_id(viajero),
        'direccion': 'Jr. Lima 10, Huamanga', 'ruc': RUCS[1], 'lat': -13.16, 'lon': -74.22, 'acreditacion': {'url': url, 'nombre': 'c.pdf', 'carne': 'GT-1234', 'nombre_completo': 'Rosa Huamán Quispe'}})
    assert otro.status_code == 422
    # El administrador no puede usar un archivo subido por otra persona
    assert pedir_guia(admin, {'url': url, 'nombre': 'c.pdf', 'carne': 'GT-1234', 'nombre_completo': 'Rosa Huamán Quispe'}).status_code == 422
    s = pedir_guia(viajero, {'url': url, 'nombre': 'Mi credencial.pdf', 'carne': 'GT-1234', 'nombre_completo': 'Rosa Huamán Quispe'})
    assert s.status_code == 201 and s.json()['acreditacion']['nombre'] == 'Mi credencial.pdf' and s.json()['guia_acreditado'] is False
    s = s.json()
    assert pedir_guia(viajero, {'url': url, 'nombre': 'otra vez', 'carne': 'GT-1234', 'nombre_completo': 'Rosa Huamán Quispe'}, ruc=RUCS[2]).status_code == 422   # el archivo ya está en otra solicitud
    # Pendiente: solo el dueño y el admin
    for cliente, esperado in ((anon, 401), (viajero, 200), (admin, 200)):
        assert cliente.get(url).status_code == esperado
    assert admin.get(f"/api/v1/publicidad/admin/solicitudes").json()['items'][0]['acreditacion']['url'] == url
    assert aprobar(admin, s).status_code == 200
    # Aprobada: sigue sin ser pública
    assert anon.get(url).status_code == 401
    g = viajero.get(url)
    assert g.status_code == 200 and g.content == PDF and g.headers['cache-control'] == 'private, no-store'
    assert admin.get(url).status_code == 200
    assert viajero.get('/api/v1/publicidad/mis-solicitudes').json()['items'][0]['guia_acreditado'] is True
    for ficha in anon.get('/api/v1/publicidad/directorio').json()['items'] + viajero.get('/api/v1/publicidad/directorio').json()['items']:
        assert 'acreditacion' not in ficha and 'acred-' not in str(ficha)
    assert anon.get('/api/v1/publicidad/cartas/' + url.rsplit('/', 1)[1]).status_code == 404   # tampoco por la ruta de las cartas
    assert viajero.get('/api/v1/publicidad/acreditaciones/x.pdf').status_code == 404


def test_http_propuesta_de_lugar_solo_guia_acreditado(web):
    admin, viajero, anon = web
    ruta = '/api/v1/catalogo/lugares/propuestos'
    foto = viajero.post(ruta + '/fotos', files={'foto': ('f.jpg', JPG, 'image/jpeg')}, headers=H)
    assert foto.status_code == 403                                                        # aún no es guía acreditado
    cuerpo = {**PROPUESTA}
    assert anon.post(ruta, json=cuerpo, headers=H).status_code == 401
    assert viajero.post(ruta, json=cuerpo, headers=H).status_code == 403
    assert admin.post(ruta, json=cuerpo, headers=H).status_code == 403                    # ser administrador no basta: se pide acreditación
    a = subir_acred(viajero).json()
    s = pedir_guia(viajero, {'url': a['url'], 'nombre': 'c.pdf', 'carne': 'GT-1234', 'nombre_completo': 'Rosa Huamán Quispe'}).json()
    assert viajero.post(ruta, json=cuerpo, headers=H).status_code == 403                  # solicitud pendiente: todavía no
    assert aprobar(admin, s).status_code == 200
    assert anon.post(ruta + '/fotos', files={'foto': ('f.jpg', JPG, 'image/jpeg')}, headers=H).status_code == 401
    assert viajero.post(ruta + '/fotos', files={'foto': ('f.jpg', b'GIF89a', 'image/jpeg')}, headers=H).status_code == 422
    foto = viajero.post(ruta + '/fotos', files={'foto': ('f.jpg', JPG, 'image/jpeg')}, headers=H)
    assert foto.status_code == 201
    cuerpo['fotos'] = [{'url': foto.json()['url']}]
    for malo in ({'tipo': 'cultural'}, {'tipo': 'gastronomia'}, {'tipo': 'camping'}, {'tipo': 'otro'}, {'tipo': 'x'}):
        assert viajero.post(ruta, json={**cuerpo, **malo}, headers=H).status_code == 422
    assert viajero.post(ruta, json={**cuerpo, 'lat': None, 'lon': None}, headers=H).status_code == 422       # sin punto en el mapa
    assert viajero.post(ruta, json={**cuerpo, 'fotos': []}, headers=H).status_code == 422                      # sin fotos
    assert viajero.post(ruta, json={**cuerpo, 'fotos': [{'url': 'https://otra.web/f.jpg', 'autor': 'x', 'licencia': 'y'}]}, headers=H).status_code == 422
    assert viajero.post(ruta, json={**cuerpo, 'fuente_url': 'http://sin-https'}, headers=H).status_code == 422
    ok = viajero.post(ruta, json={**cuerpo, 'tipo': 'arqueologico', 'fuente_url': 'https://www.gob.pe/cultura'}, headers=H)
    assert ok.status_code == 201
    lugar = ok.json()
    assert lugar['aportado_por_guia'] == 'Wilber Quispe, guía oficial' and lugar['estado'] == 'en_revision' and lugar['tipo'] == 'arqueologico'
    assert lugar['resumen'] and 'Aportado por guía acreditado' in lugar['fuente']
    # NO se publica solo: invisible en el catálogo, el listado, el mapa y el sitemap hasta que administración lo publique
    assert anon.get('/api/v1/catalogo/lugares/' + lugar['slug']).status_code == 404
    assert viajero.get('/api/v1/catalogo/lugares/' + lugar['slug']).status_code == 404
    assert not any(i['slug'] == lugar['slug'] for i in anon.get('/api/v1/catalogo/lugares?q=Pampa').json()['items'])
    assert lugar['slug'] not in anon.get('/sitemap.xml').text
    # El guía ve su propuesta en revisión; el estado no se puede cambiar desde sus rutas
    mias = viajero.get('/api/v1/catalogo/mis-propuestas').json()['items']
    assert [(m['slug'], m['estado']) for m in mias] == [(lugar['slug'], 'en_revision')]
    assert viajero.post(f"/api/v1/catalogo/admin/lugares/{lugar['slug']}/estado", json={'publicado': True}, headers=H).status_code == 403
    assert viajero.post(f"/api/v1/catalogo/admin/lugares/{lugar['slug']}/rechazar", json={'motivo': 'x' * 5}, headers=H).status_code == 403
    assert viajero.put('/api/v1/catalogo/admin/lugares/' + lugar['slug'], headers=H, json={'nombre': 'Hack lugar', 'tipo': 'natural', 'destino': 'Lucanas', 'resumen': 'Resumen de prueba largo.', 'descripcion': 'Descripción de prueba suficientemente larga.', 'lat': -14.6, 'lon': -74.9}).status_code == 403
    assert anon.get('/api/v1/catalogo/mis-propuestas').status_code == 401
    # Administración la ve con su estado y el guía, la edita (sigue en revisión) y la publica
    items = admin.get('/api/v1/catalogo/admin/lugares').json()['items']
    assert [(i['slug'], i['estado']) for i in items if i['aportado_por_guia']] == [(lugar['slug'], 'en_revision')]
    edit = admin.put('/api/v1/catalogo/admin/lugares/' + lugar['slug'], headers=H, json={
        'nombre': 'Mirador de Pampa Galeras', 'tipo': 'natural', 'destino': 'Lucanas', 'resumen': 'Resumen corregido por administración.',
        'descripcion': 'Llanura alta con vicuñas, corregida por administración.', 'lat': -14.6, 'lon': -74.9})
    assert edit.status_code == 200 and edit.json()['aportado_por_guia'] == 'Wilber Quispe, guía oficial' and edit.json()['estado'] == 'en_revision'
    assert anon.get('/api/v1/catalogo/lugares/' + lugar['slug']).status_code == 404         # editar no publica
    assert admin.post(f"/api/v1/catalogo/admin/lugares/{lugar['slug']}/estado", json={'publicado': True}, headers=H).status_code == 200
    pub = anon.get('/api/v1/catalogo/lugares/' + lugar['slug'])
    assert pub.status_code == 200 and pub.json()['aportado_por_guia'] == 'Wilber Quispe, guía oficial'
    assert 'aportado_por' not in pub.json() and '00000000-0000' not in pub.text
    assert any(i['slug'] == lugar['slug'] for i in anon.get('/api/v1/catalogo/lugares?q=Pampa').json()['items'])
    assert any('ya está publicado' in n['titulo'] for n in viajero.get('/api/v1/notificaciones').json()['items'])     # la campana avisa
    assert viajero.get('/api/v1/catalogo/mis-propuestas').json()['items'][0]['estado'] == 'publicado'
    # Una segunda propuesta que se rechaza con motivo: avisa al guía, nunca se publica
    otra = viajero.post(ruta, json={**cuerpo, 'nombre': 'Cueva sin permiso', 'tipo': 'natural'}, headers=H).json()
    assert admin.post(f"/api/v1/catalogo/admin/lugares/{otra['slug']}/rechazar", json={'motivo': 'x'}, headers=H).status_code == 422   # motivo corto
    assert admin.post(f"/api/v1/catalogo/admin/lugares/{otra['slug']}/rechazar", json={'motivo': 'La foto no es del lugar'}, headers=H).status_code == 200
    assert anon.get('/api/v1/catalogo/lugares/' + otra['slug']).status_code == 404
    rech = [m for m in viajero.get('/api/v1/catalogo/mis-propuestas').json()['items'] if m['slug'] == otra['slug']][0]
    assert rech['estado'] == 'rechazado' and rech['motivo_rechazo'] == 'La foto no es del lugar'
    assert any('no fue publicado' in n['titulo'] and 'La foto no es del lugar' in n['texto'] for n in viajero.get('/api/v1/notificaciones').json()['items'])
    assert admin.post(f"/api/v1/catalogo/admin/lugares/{lugar['slug']}/rechazar", json={'motivo': 'ya publicado'}, headers=H).status_code == 422
    # Retirar lo publicado
    assert admin.post(f"/api/v1/catalogo/admin/lugares/{lugar['slug']}/estado", json={'publicado': False}, headers=H).status_code == 200
    assert anon.get('/api/v1/catalogo/lugares/' + lugar['slug']).status_code == 404


def test_http_limite_de_diez_propuestas_por_dia(web):
    admin, viajero, _ = web
    a = subir_acred(viajero).json()
    aprobar(admin, pedir_guia(viajero, {'url': a['url'], 'nombre': 'c.pdf', 'carne': 'GT-1234', 'nombre_completo': 'Rosa Huamán Quispe'}).json())
    foto = viajero.post('/api/v1/catalogo/lugares/propuestos/fotos', files={'foto': ('f.jpg', JPG, 'image/jpeg')}, headers=H).json()['url']
    ruta = '/api/v1/catalogo/lugares/propuestos'
    for i in range(10):
        r = viajero.post(ruta, json={**PROPUESTA, 'nombre': f'Laguna número {i}', 'fotos': [{'url': foto}]}, headers=H)
        assert r.status_code == 201, r.text
    r = viajero.post(ruta, json={**PROPUESTA, 'nombre': 'Laguna número 11', 'fotos': [{'url': foto}]}, headers=H)
    assert r.status_code == 429 and '10' in r.json()['detail']


# ------------------------------------------------------------------ Catálogo: reglas con reloj controlado
class Reloj:
    def __init__(self):
        self.t = INICIO

    def __call__(self):
        return self.t


def catalogo(guias, reloj=None):
    return Catalogo(RepositorioEnCache(LugaresMemoria(LUGARES), 0), FavoritosMemoria(), guia_acreditado=lambda u: guias.get(u), reloj=reloj or Reloj())


def datos(nombre='Cueva de Toccto', **extra):
    return {**PROPUESTA, 'nombre': nombre, 'fotos': [{'url': '/api/v1/catalogo/fotos/' + 'a' * 32 + '.jpg'}], **extra}


def test_catalogo_propone_con_autoria_y_marca_de_guia():
    c = catalogo({'g1': 'Rosa Huamán'})
    with pytest.raises(GuiaNoAcreditado):
        c.proponer_lugar('otro', datos())
    l = c.proponer_lugar('g1', datos())
    assert (l.aportado_por, l.aportado_nombre, l.aportado_en) == ('g1', 'Rosa Huamán', INICIO)
    assert l.fuente == 'Aportado por guía acreditado: Rosa Huamán' and l.demostracion is False
    with pytest.raises(LugarNoEncontrado):
        c.ver(l.slug, True)                                                              # en revisión: invisible
    c.cambiar_estado_lugar(l.slug, True)
    assert c.ver(l.slug, True).lugar.aportado_nombre == 'Rosa Huamán'
    l2 = c.proponer_lugar('g1', datos())                                                  # mismo nombre: otro enlace
    assert l2.slug != l.slug
    for tipo in ('cultural', 'camping', 'artesania', 'otro'):
        with pytest.raises(DatosLugarInvalidos, match='Arqueología o de Naturaleza'):
            c.proponer_lugar('g1', datos(tipo=tipo))
    editado = c.guardar_lugar({**datos(), 'resumen': 'Resumen que escribe administración.'}, l.slug)
    assert editado.aportado_por == 'g1' and editado.aportado_nombre == 'Rosa Huamán' and editado.fuente == l.fuente
    propio = c.guardar_lugar({**datos('Lugar de administración'), 'resumen': 'Resumen que escribe administración.'})
    assert propio.aportado_por is None and propio.aportado_nombre == ''


def test_catalogo_limite_diario_se_renueva_a_las_24_horas():
    reloj = Reloj()
    c = catalogo({'g1': 'Rosa', 'g2': 'Luis'}, reloj)
    for i in range(Catalogo.PROPUESTAS_POR_DIA):
        c.proponer_lugar('g1', datos(f'Sitio {i}'))
    with pytest.raises(LimiteAportes):
        c.proponer_lugar('g1', datos('Sitio extra'))
    c.proponer_lugar('g2', datos('Sitio de otro guía'))                                   # el tope es por guía
    reloj.t += timedelta(hours=23)
    with pytest.raises(LimiteAportes):
        c.proponer_lugar('g1', datos('Sitio extra'))
    reloj.t += timedelta(hours=2)
    assert c.proponer_lugar('g1', datos('Sitio extra')).slug == 'sitio-extra'


def test_guia_acreditado_exige_solicitud_aprobada_y_vigente():
    pub = Publicidad(RepositorioMemoria(), reloj=lambda: INICIO, almacen=AlmacenMemoria(), lugares_publicados=lambda slugs: {x: x for x in slugs if x == 'complejo-arqueologico-wari'})
    plan = next(p for p in pub.planes() if p.nivel == 'guia')
    a = pub.subir_acreditacion('g1', PDF)
    s = pub.solicitar('g1', 'Rosa', 'Rosa Huamán, guía', 'guia', 'Guía', '966', plan.id, acreditacion={'url': a['url'], 'nombre': 'c.pdf', 'carne': 'GT-1234', 'nombre_completo': 'Rosa Huamán Quispe'}, ficha=dict(FICHA), **ubic(0))
    assert pub.guia_acreditado('g1') is None and pub.guia_acreditado(None) is None        # pendiente
    for r in s.requisitos:
        pub.marcar_requisito(s.id, r, True)
    pub.registrar_pago(s.id, 'IZI-1')
    pub.decidir(s.id, True)
    assert pub.guia_acreditado('g1') == 'Rosa Huamán, guía' and pub.guia_acreditado('g2') is None
    assert pub.acreditacion(a['url'].rsplit('/', 1)[1], 'g1') == (PDF, 'application/pdf')
    assert pub.acreditacion(a['url'].rsplit('/', 1)[1], 'g2') is None and pub.acreditacion(a['url'].rsplit('/', 1)[1]) is None
    assert pub.acreditacion(a['url'].rsplit('/', 1)[1], 'admin', es_admin=True) is not None
    a2 = pub.subir_acreditacion('g3', PDF)
    s3 = pub.solicitar('g3', 'Luis', 'Luis, guía', 'guia', 'Guía', '966', plan.id, acreditacion={'url': a2['url'], 'nombre': 'c.pdf', 'carne': 'GT-1234', 'nombre_completo': 'Rosa Huamán Quispe'}, ficha=dict(FICHA), **ubic(1))
    pub.decidir(s3.id, False, 'Credencial vencida')
    assert pub.guia_acreditado('g3') is None                                              # rechazada: no propone
    with pytest.raises(ReglaPublicidad, match='demasiados'):
        for _ in range(6):
            pub.subir_acreditacion('g4', PDF)


def test_catalogo_propuesta_en_revision_se_publica_o_se_rechaza_y_avisa_al_guia():
    avisos, admins = [], []
    c = catalogo({'g1': 'Rosa Huamán'})
    c.notificador = lambda uid, tipo, titulo, texto, enlace, clave: avisos.append((uid, tipo, titulo, texto))
    c.avisar_admins = lambda tipo, titulo, texto, enlace, clave: admins.append(tipo)
    a, b = c.proponer_lugar('g1', datos('Cueva uno')), c.proponer_lugar('g1', datos('Cueva dos'))
    assert admins == ['lugar_propuesto', 'lugar_propuesto']                              # administración se entera
    assert {x.slug for x in c.repositorio.listar()}.isdisjoint({a.slug, b.slug})         # invisibles en toda lista pública
    assert [(l.slug, e) for l, e in c.mis_propuestas('g1')] == [(b.slug, 'en_revision'), (a.slug, 'en_revision')] or len(c.mis_propuestas('g1')) == 2
    assert c.mis_propuestas('otro') == []
    with pytest.raises(DatosLugarInvalidos):
        c.rechazar_lugar(a.slug, '')                                                      # el motivo es obligatorio
    with pytest.raises(DatosLugarInvalidos):
        c.rechazar_lugar('plaza-mayor-huamanga', 'no es de un guía')                      # solo propuestas de guías
    c.rechazar_lugar(a.slug, 'No es de arqueología ni de naturaleza')
    assert avisos[-1][0] == 'g1' and avisos[-1][1] == 'lugar_rechazado' and 'No es de arqueología' in avisos[-1][3]
    assert dict((l.slug, e) for l, e in c.mis_propuestas('g1'))[a.slug] == 'rechazado'
    assert {x.slug for x in c.repositorio.listar()}.isdisjoint({a.slug})
    c.guardar_lugar({**datos('Cueva dos'), 'resumen': 'Resumen de administración.'}, b.slug)   # editar no publica
    assert b.slug not in {x.slug for x in c.repositorio.listar()}
    c.cambiar_estado_lugar(b.slug, True)
    assert avisos[-1][1] == 'lugar_publicado' and b.slug in {x.slug for x in c.repositorio.listar()}
    with pytest.raises(DatosLugarInvalidos):
        c.rechazar_lugar(b.slug, 'ya estaba publicado')                                   # lo publicado no se rechaza
