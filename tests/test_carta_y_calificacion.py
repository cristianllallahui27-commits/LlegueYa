"""Carta en archivo según el rubro (Plus y Premium) y calificación con estrellas de los negocios (Plus y Premium)."""
from datetime import datetime, timedelta, timezone
import pytest
from fastapi.testclient import TestClient
from services.asistente.aplicacion import WillaqUma
from services.catalogo.datos_demo import LUGARES
from services.gateway.composicion import crear_app
from services.identidad.aplicacion import Acceso
from services.publicidad import aplicacion as publicidad
from services.publicidad.aplicacion import CARTA_MAX_BYTES, Publicidad, formato_carta, promedio_estrellas
from services.publicidad.dominio import ROTULO_CARTA, RUBROS, ArchivoGrande, NoEncontrada, PermisoDenegado, ReglaPublicidad
from services.publicidad.infraestructura import AlmacenMemoria, AlmacenNegocios, RepositorioMemoria
from services.publicidad.presentacion import anuncio_json, negocio_json, solicitud_json
from tests.datos_negocio import RUCS, ubic
from tests.servidor_e2e import GoogleDoble

ORIGIN = 'http://127.0.0.1:8000'
H = {'Origin': ORIGIN}
PDF = b'%PDF-1.4\n' + b'0' * 200
JPG = b'\xff\xd8\xff' + b'1' * 50
PNG = b'\x89PNG\r\n\x1a\n' + b'2' * 50
WEBP = b'RIFF' + b'\x00\x00\x00\x00' + b'WEBP' + b'3' * 30
INICIO = datetime(2026, 12, 11, 15, 0, tzinfo=timezone.utc)


class Mundo:
    def __init__(self):
        self.t = [INICIO]
        self.pub = Publicidad(RepositorioMemoria(), reloj=lambda: self.t[0], almacen=AlmacenMemoria())

    def plan(self, nivel):
        return next(p for p in self.pub.planes() if p.nivel == nivel)

    def negocio(self, dueno, nivel='plus', nombre='Picantería', i=0, rubro='restaurante', **extra):
        s = self.pub.solicitar(dueno, 'Rosa', nombre, rubro, 'Comida ayacuchana', '966', self.plan(nivel).id, **ubic(i), **extra)
        for r in s.requisitos:
            self.pub.marcar_requisito(s.id, r, True)
        if s.pago == 'pendiente':
            self.pub.registrar_pago(s.id, f'YAPE-{s.id}')
        return self.pub.decidir(s.id, True)


@pytest.fixture
def m():
    return Mundo()


# ------------------------------------------------------------------ carta en archivo
def test_firmas_de_archivo_y_rotulos_por_rubro():
    assert formato_carta(PDF) == 'pdf' and formato_carta(JPG) == 'jpg' and formato_carta(PNG) == 'png' and formato_carta(WEBP) == 'webp'
    assert formato_carta(b'GIF89a') is None and formato_carta(b'<html>%PDF-</html>') is None
    assert set(ROTULO_CARTA) == set(RUBROS) and all(set(r) == {'es', 'en', 'pt', 'qu', 'zh'} for r in ROTULO_CARTA.values())
    assert [ROTULO_CARTA[k]['es'] for k in ('restaurante', 'hospedaje', 'operador', 'transporte', 'artesania', 'otro')] == [
        'Carta', 'Tarifas y habitaciones', 'Itinerarios y paquetes', 'Rutas y tarifas', 'Catálogo de productos', 'Lista de precios']
    assert not any("'" in t or '’' in t for r in ROTULO_CARTA.values() for t in [r['qu']])      # quechua chanka sin apóstrofos


def test_subir_carta_valida_la_firma_y_el_tamano(m):
    r = m.pub.subir_carta('u1', PDF)
    assert r['tipo'] == 'application/pdf' and r['bytes'] == len(PDF) and r['url'].startswith('/api/v1/publicidad/cartas/carta-')
    assert m.pub.carta(r['url'].rsplit('/', 1)[1], 'u1') == (PDF, 'application/pdf', False)
    assert m.pub.subir_carta('u1', JPG)['tipo'] == 'image/jpeg' and m.pub.subir_carta('u1', PNG)['tipo'] == 'image/png'
    assert m.pub.subir_carta('u1', WEBP)['tipo'] == 'image/webp'
    for malo in (b'GIF89a', b'MZ' + b'0' * 50, b'<script>alert(1)</script>', b''):
        with pytest.raises(ReglaPublicidad, match='PDF o una imagen') as ex:
            m.pub.subir_carta('u1', malo)
        assert not isinstance(ex.value, ArchivoGrande)
    with pytest.raises(ArchivoGrande, match='8 MB'):
        m.pub.subir_carta('u1', PDF + b'0' * CARTA_MAX_BYTES)
    assert m.pub.carta('../x.pdf') is None and m.pub.carta('carta-' + 'a' * 32 + '.pdf') is None


def test_tope_de_cartas_por_usuario_no_gasta_el_de_fotos(m, monkeypatch):
    monkeypatch.setattr(publicidad, 'CARTAS_POR_USUARIO', 2)
    m.pub.subir_carta('u1', PDF)
    m.pub.subir_carta('u1', PDF)
    with pytest.raises(ReglaPublicidad, match='máximo de archivos'):
        m.pub.subir_carta('u1', PDF)
    m.pub.subir_foto('u1', JPG)                                              # las fotos tienen su propio tope
    assert m.pub.repo.fotos_de('u1') == 1 and m.pub.repo.cartas_de('u1') == 2


def test_negocio_plus_y_premium_guardan_su_carta_y_basico_no(m):
    for nivel, i in (('plus', 0), ('premium', 1)):
        c = m.pub.subir_carta(f'u-{nivel}', PDF)
        s = m.negocio(f'u-{nivel}', nivel, nombre=f'Negocio {nivel}', i=i, carta_archivo={'url': c['url'], 'nombre': 'Mi carta.pdf'})
        assert s.carta_archivo == {'url': c['url'], 'nombre': 'Mi carta.pdf', 'tipo': 'application/pdf', 'bytes': len(PDF)}
        ficha = negocio_json(s, m.pub, True)
        assert ficha['carta_archivo']['url'] == c['url'] and solicitud_json(s, m.pub)['carta_archivo']['tipo'] == 'application/pdf'
    c = m.pub.subir_carta('u-b', PDF)
    with pytest.raises(ReglaPublicidad, match='disponible desde el plan Plus'):
        m.negocio('u-b', 'basico', i=2, carta_archivo={'url': c['url'], 'nombre': 'x.pdf'})


def test_carta_ajena_o_inventada_se_rechaza(m):
    c = m.pub.subir_carta('u1', PDF)
    for url in (c['url'], '/api/v1/publicidad/cartas/carta-' + 'b' * 32 + '.pdf', '/api/v1/publicidad/fotos/x.jpg', 'https://malo.com/x.pdf'):
        with pytest.raises(ReglaPublicidad, match='no es válido'):
            m.negocio('u2', 'plus', carta_archivo={'url': url, 'nombre': 'x'})
    with pytest.raises(ReglaPublicidad, match='no es válido'):
        m.negocio('u2', 'plus', carta_archivo='texto')
    # el nombre que muestra el negocio se limpia de rutas y etiquetas
    s = m.negocio('u1', 'plus', carta_archivo={'url': c['url'], 'nombre': '<b>../../carta</b>.pdf'})
    assert not set('<>/\\') & set(s.carta_archivo['nombre']) and s.carta_archivo['nombre'].endswith('.pdf')


def test_el_dueno_cambia_y_quita_su_carta_sin_nueva_aprobacion(m):
    c1, c2 = m.pub.subir_carta('u1', PDF), m.pub.subir_carta('u1', JPG)
    s = m.negocio('u1', 'plus', carta_archivo={'url': c1['url'], 'nombre': 'a.pdf'})
    n1 = c1['url'].rsplit('/', 1)[1]
    s2 = m.pub.cambiar_carta('u1', s.id, {'url': c2['url'], 'nombre': 'b.jpg'})
    assert s2.estado == 'aprobada' and s2.carta_archivo['tipo'] == 'image/jpeg' and s2.carta_archivo['nombre'] == 'b.jpg'
    assert m.pub.carta(n1) is None                                   # el archivo anterior se borró
    with pytest.raises(NoEncontrada):                                # otra persona no puede cambiarla
        m.pub.cambiar_carta('u2', s.id, None)
    otra = m.pub.subir_carta('u2', PDF)
    with pytest.raises(ReglaPublicidad):                             # ni usar el archivo de otra persona
        m.pub.cambiar_carta('u1', s.id, {'url': otra['url'], 'nombre': 'x.pdf'})
    assert m.pub.cambiar_carta('u1', s.id, None).carta_archivo is None
    assert m.pub.carta(c2['url'].rsplit('/', 1)[1]) is None
    assert 'carta_archivo' not in negocio_json(m.pub.repo.solicitud(s.id), m.pub, True)


def test_cambiar_carta_exige_un_plan_que_la_incluya(m):
    s = m.negocio('u1', 'basico')
    c = m.pub.subir_carta('u1', PDF)
    with pytest.raises(ReglaPublicidad, match='disponible desde el plan Plus'):
        m.pub.cambiar_carta('u1', s.id, {'url': c['url'], 'nombre': 'a.pdf'})
    assert m.pub.cambiar_carta('u1', s.id, None).carta_archivo is None       # quitar siempre se puede


def test_carta_se_oculta_al_bajar_a_basico_y_vuelve_al_renovar(m):
    c = m.pub.subir_carta('u1', PDF)
    s = m.negocio('u1', 'plus', carta_archivo={'url': c['url'], 'nombre': 'a.pdf'})
    m.t[0] += timedelta(days=31)
    assert 'carta_archivo' not in negocio_json(m.pub.directorio()[0], m.pub, True)
    assert m.pub.repo.solicitud(s.id).carta_archivo['url'] == c['url']       # sigue guardada


# ------------------------------------------------------------------ calificación con estrellas
def test_promedio_con_un_decimal_mitad_hacia_arriba():
    assert promedio_estrellas(0, 0) is None and promedio_estrellas(23, 5) == 4.6 and promedio_estrellas(9, 2) == 4.5
    assert promedio_estrellas(1, 3) == 0.3 and promedio_estrellas(55, 12) == 4.6


@pytest.mark.parametrize('nivel', ['plus', 'premium'])
def test_plus_y_premium_se_pueden_calificar_con_voto_unico(m, nivel):
    s = m.negocio('dueno', nivel)
    assert m.pub.calificar('a', s.id, 5) == {'promedio': 5.0, 'total': 1, 'mi_calificacion': 5}
    assert m.pub.calificar('b', s.id, 4)['promedio'] == 4.5
    cambio = m.pub.calificar('a', s.id, 2)                                   # votar otra vez cambia el voto, no lo suma
    assert cambio == {'promedio': 3.0, 'total': 2, 'mi_calificacion': 2}
    assert m.pub.quitar_calificacion('a', s.id) == {'promedio': 4.0, 'total': 1, 'mi_calificacion': None}
    assert m.pub.quitar_calificacion('a', s.id)['total'] == 1                # quitar sin voto no falla
    for malo in (0, 6, -1, 2.5, '3', None, True):
        with pytest.raises(ReglaPublicidad, match='1 a 5'):
            m.pub.calificar('a', s.id, malo)


def test_basico_el_dueno_y_lo_inexistente_no_se_califican(m):
    basico, plus = m.negocio('d1', 'basico'), m.negocio('d2', 'plus', nombre='Otro', i=1)
    with pytest.raises(ReglaPublicidad, match='todavía no recibe'):
        m.pub.calificar('a', basico.id, 5)
    with pytest.raises(PermisoDenegado, match='propio negocio'):
        m.pub.calificar('d2', plus.id, 5)
    with pytest.raises(NoEncontrada):
        m.pub.calificar('a', 'no-existe', 5)
    pendiente = m.pub.solicitar('d3', 'Rosa', 'Nuevo', 'restaurante', 'Comida', '966', m.plan('plus').id, **ubic(2))
    with pytest.raises(NoEncontrada):
        m.pub.calificar('a', pendiente.id, 5)                                # solo negocios aprobados


def test_directorio_anuncios_y_mis_negocios_traen_calificacion_y_mi_voto(m):
    plus, basico = m.negocio('d1', 'plus', nombre='Plus'), m.negocio('d2', 'basico', nombre='Basico', i=1)
    m.pub.calificar('a', plus.id, 5)
    m.pub.calificar('b', plus.id, 4)
    por = {d.negocio: d for d in m.pub.directorio(usuario_id='a')}
    ficha = negocio_json(por['Plus'], m.pub, True)
    assert ficha['calificacion'] == {'promedio': 4.5, 'total': 2} and ficha['mi_calificacion'] == 5
    anonima = negocio_json({d.negocio: d for d in m.pub.directorio()}['Plus'], m.pub, False)
    assert anonima['calificacion'] == {'promedio': 4.5, 'total': 2} and 'mi_calificacion' not in anonima
    assert negocio_json(por['Basico'], m.pub, True)['calificacion'] is None and 'mi_calificacion' not in negocio_json(por['Basico'], m.pub, True)
    assert anuncio_json(m.pub.anuncios()[0], m.pub)['calificacion'] == {'promedio': 4.5, 'total': 2}
    assert solicitud_json(m.pub.mis_solicitudes('d1')[0], m.pub)['calificacion'] == {'promedio': 4.5, 'total': 2}
    sin_votos = m.negocio('d3', 'premium', nombre='Sin votos', i=2)
    assert negocio_json({d.negocio: d for d in m.pub.directorio()}['Sin votos'], m.pub, True)['calificacion'] == {'promedio': None, 'total': 0}
    assert sin_votos.id


def test_plan_vencido_oculta_el_promedio_pero_conserva_las_calificaciones(m):
    s = m.negocio('d1', 'plus')
    m.pub.calificar('a', s.id, 5)
    m.t[0] += timedelta(days=31)                                             # el plan Plus terminó: hoy es Básico
    d = m.pub.directorio(usuario_id='a')[0]
    ficha = negocio_json(d, m.pub, True)
    assert ficha['nivel'] == 'basico' and ficha['calificacion'] is None and 'mi_calificacion' not in ficha
    with pytest.raises(ReglaPublicidad, match='todavía no recibe'):
        m.pub.calificar('b', s.id, 3)
    assert m.pub.quitar_calificacion('a', s.id)['total'] == 0                # quitar el propio voto sí se puede
    m.pub.repo.calificar(s.id, 'a', 5)
    assert m.pub.repo.calificacion_negocio(s.id, 'a') == (5, 1, 5)           # se conservó en la base


def test_willaq_menciona_estrellas_solo_con_tres_o_mas_y_la_carta_en_la_ficha(m):
    c = m.pub.subir_carta('d1', PDF)
    s = m.negocio('d1', 'plus', nombre='Picantería Doña Rosa', carta_archivo={'url': c['url'], 'nombre': 'a.pdf'})
    w = WillaqUma(lambda: LUGARES, lambda: [], negocios=lambda: m.pub.directorio())

    def dice(idioma='es'):
        return ' '.join(w.responder('¿dónde comer?', True, idioma).parrafos) if idioma != 'es' else ' '.join(w.responder('¿dónde comer?', True).parrafos)

    for u in ('a', 'b'):
        m.pub.calificar(u, s.id, 5)
    assert 'opiniones' not in dice() and 'carta (o lista de precios) en la ficha' in dice()
    m.pub.calificar('c', s.id, 4)
    assert '★ 4,7 de 3 opiniones' in dice()
    sin_carta = m.negocio('d9', 'basico', nombre='Sin plan', i=3)
    assert sin_carta.id and 'carta (o lista de precios)' in dice()
    with pytest.raises(NoEncontrada):
        m.pub.cambiar_carta('x', s.id, None)


# ------------------------------------------------------------------ HTTP
@pytest.fixture
def web(tmp_path, monkeypatch):
    monkeypatch.setenv('COMUNIDAD_FOTOS_DIR', str(tmp_path / 'c'))
    monkeypatch.setenv('PUBLICIDAD_FOTOS_DIR', str(tmp_path / 'n'))
    app = crear_app((ORIGIN, Acceso(GoogleDoble())))
    admin = TestClient(app, base_url=ORIGIN)
    admin.get(admin.post('/api/v1/auth/google', headers=H, follow_redirects=False).headers['location'])
    viajero = TestClient(app, base_url=ORIGIN)
    viajero.get(viajero.post('/api/v1/auth/google', headers=H, follow_redirects=False).headers['location'])
    return admin, viajero, TestClient(app, base_url=ORIGIN)


def plan_id(c, nivel):
    return next(p['id'] for p in c.get('/api/v1/publicidad/planes').json()['planes'] if p['nivel'] == nivel)


def crear_negocio(admin, nivel, carta=None, **extra):
    cuerpo = {'negocio': f'Negocio {nivel}', 'rubro': 'restaurante', 'descripcion': 'Comida', 'contacto': '966 000 111',
              'plan_id': plan_id(admin, nivel), 'direccion': 'Jr. Lima 10, Huamanga', 'ruc': RUCS[0], 'lat': -13.16, 'lon': -74.22,
              **({'carta_archivo': carta} if carta else {}), **extra}
    r = admin.post('/api/v1/publicidad/solicitudes', headers=H, json=cuerpo)
    return r


def aprobar_http(admin, s):
    for req in s['requisitos']:
        admin.put(f"/api/v1/publicidad/admin/solicitudes/{s['id']}/requisitos", json={'requisito': req, 'cumple': True}, headers=H)
    if s['pago'] == 'pendiente':
        admin.post(f"/api/v1/publicidad/admin/solicitudes/{s['id']}/pago", json={'referencia': 'YAPE-1'}, headers=H)
    return admin.post(f"/api/v1/publicidad/admin/solicitudes/{s['id']}/decision", json={'aprobar': True}, headers=H)


def test_http_subir_servir_y_cambiar_la_carta(web):
    admin, viajero, anon = web
    sube = '/api/v1/publicidad/cartas'
    assert anon.post(sube, files={'archivo': ('c.pdf', PDF, 'application/pdf')}, headers=H).status_code == 401
    r = admin.post(sube, files={'archivo': ('Mi carta.pdf', PDF, 'application/pdf')}, headers=H)
    assert r.status_code == 201 and r.json()['tipo'] == 'application/pdf' and r.json()['nombre'] == 'Mi carta.pdf'
    url = r.json()['url']
    assert anon.get(url).status_code == 404 and viajero.get(url).status_code == 404       # suelta (sin negocio aprobado): no es pública
    g = admin.get(url)                                                       # quien la subió la ve para previsualizarla, sin caché
    assert g.status_code == 200 and g.content == PDF and g.headers['cache-control'] == 'private, no-store'
    assert anon.get('/api/v1/publicidad/cartas/carta-' + 'a' * 32 + '.pdf').status_code == 404 and anon.get('/api/v1/publicidad/cartas/x.pdf').status_code == 404
    # tipo inválido 422 (aunque diga ser PDF) y demasiado grande 413
    assert admin.post(sube, files={'archivo': ('c.pdf', b'GIF89a...', 'application/pdf')}, headers=H).status_code == 422
    grande = admin.post(sube, files={'archivo': ('c.pdf', PDF + b'0' * CARTA_MAX_BYTES, 'application/pdf')}, headers=H)
    assert grande.status_code == 413 and '8 MB' in grande.json()['detail']
    # Básico rechazado; Plus guarda la carta
    assert crear_negocio(admin, 'basico', {'url': url, 'nombre': 'Mi carta.pdf'}).status_code == 422
    s = crear_negocio(admin, 'plus', {'url': url, 'nombre': 'Mi carta.pdf'})
    assert s.status_code == 201 and s.json()['carta_archivo']['bytes'] == len(PDF)
    s = s.json()
    assert aprobar_http(admin, s).status_code == 200
    g = anon.get(url)                                                        # con el negocio aprobado es pública, con cabeceras de archivo en línea
    assert g.status_code == 200 and g.content == PDF and g.headers['content-type'] == 'application/pdf'
    assert g.headers['content-disposition'] == 'inline' and g.headers['x-content-type-options'] == 'nosniff'
    assert 'max-age=86400' in g.headers['cache-control'] and 'public' in g.headers['cache-control']
    ficha = viajero.get('/api/v1/publicidad/directorio').json()['items'][0]
    assert ficha['carta_archivo']['url'] == url and ficha['carta_archivo']['nombre'] == 'Mi carta.pdf'
    # el admin ve el archivo en la lista de solicitudes
    assert admin.get('/api/v1/publicidad/admin/solicitudes').json()['items'][0]['carta_archivo']['url'] == url
    # solo el dueño reemplaza o quita la carta; no pide nueva aprobación
    nueva = admin.post(sube, files={'archivo': ('t.png', PNG, 'image/png')}, headers=H).json()
    ruta = f"/api/v1/publicidad/mis-solicitudes/{s['id']}/carta"
    assert viajero.put(ruta, json={'carta_archivo': None}, headers=H).status_code == 404
    assert anon.put(ruta, json={'carta_archivo': None}, headers=H).status_code == 401
    ok = admin.put(ruta, json={'carta_archivo': {'url': nueva['url'], 'nombre': 't.png'}}, headers=H)
    assert ok.status_code == 200 and ok.json()['estado'] == 'aprobada' and ok.json()['carta_archivo']['tipo'] == 'image/png'
    assert anon.get(url).status_code == 404 and anon.get(nueva['url']).headers['content-type'] == 'image/png'
    assert admin.put(ruta, json={'carta_archivo': None}, headers=H).json()['carta_archivo'] is None
    assert 'carta_archivo' not in viajero.get('/api/v1/publicidad/directorio').json()['items'][0]
    assert admin.get('/api/v1/publicidad/rubros').json()['rubros'][0]['rotulo_carta']['es']


def test_http_calificar_con_estrellas(web):
    admin, viajero, anon = web
    plus = crear_negocio(admin, 'plus').json()
    aprobar_http(admin, plus)
    ruta = f"/api/v1/publicidad/negocios/{plus['id']}/calificacion"
    assert anon.put(ruta, json={'estrellas': 5}, headers=H).status_code == 401 and anon.delete(ruta, headers=H).status_code == 401
    assert admin.put(ruta, json={'estrellas': 5}, headers=H).status_code == 403            # el dueño no califica lo suyo
    assert viajero.put(ruta, json={'estrellas': 0}, headers=H).status_code == 422
    assert viajero.put(ruta, json={'estrellas': 6}, headers=H).status_code == 422
    assert viajero.put(ruta, json={'estrellas': 'x'}, headers=H).status_code == 422
    assert viajero.put('/api/v1/publicidad/negocios/no-existe/calificacion', json={'estrellas': 4}, headers=H).status_code == 404
    r = viajero.put(ruta, json={'estrellas': 4}, headers=H)
    assert r.status_code == 200 and r.json() == {'promedio': 4.0, 'total': 1, 'mi_calificacion': 4}
    assert viajero.put(ruta, json={'estrellas': 5}, headers=H).json()['total'] == 1         # cambia, no suma
    ficha = viajero.get('/api/v1/publicidad/directorio').json()['items'][0]
    assert ficha['calificacion'] == {'promedio': 5.0, 'total': 1} and ficha['mi_calificacion'] == 5
    publica = anon.get('/api/v1/publicidad/directorio').json()['items'][0]
    assert publica['calificacion'] == {'promedio': 5.0, 'total': 1} and 'mi_calificacion' not in publica
    assert anon.get('/api/v1/publicidad/anuncios').json()['anuncios'][0]['calificacion'] == {'promedio': 5.0, 'total': 1}
    quitada = viajero.delete(ruta, headers=H)
    assert quitada.status_code == 200 and quitada.json() == {'promedio': None, 'total': 0, 'mi_calificacion': None}
    # Básico: no se califica y no muestra estrellas
    otro = crear_negocio(admin, 'basico', ruc='20100047218').json()
    assert otro['calificacion'] is None


# ------------------------------------------------------------------ cobro con el Link de Pago de Izipay
LINK = 'https://checkout.izipay.pe/link/2b3fe0rw4wqium'


class Espia:
    def __init__(self):
        self.admins, self.duenos = [], []

    def avisar_admins(self, tipo, titulo, texto, enlace='', clave=''):
        self.admins.append((tipo, clave))
        return True

    def avisar(self, usuario_id, tipo, titulo, texto, enlace='', clave=''):
        self.duenos.append((usuario_id, tipo, texto))
        return True


def test_validacion_del_link_de_pago():
    from services.publicidad.dominio import Plan
    from decimal import Decimal
    hacer = lambda link: Plan('p', 'P', '', Decimal('25'), 30, nivel='plus', link_pago=link)
    assert hacer(LINK).link_pago == LINK and hacer('').link_pago is None and hacer(None).link_pago is None and hacer('  ').link_pago is None
    for malo in ('http://checkout.izipay.pe/link/abc', 'https://checkout.izipay.pe/link/', 'https://checkout.izipay.pe/link/a/b',
                 'https://checkout.izipay.pe.malo.com/link/abc', 'https://malo.com/https://checkout.izipay.pe/link/abc',
                 'https://checkout.izipay.pe/link/abc?x=1', 'javascript:alert(1)', 'https://checkout.izipay.pe/link/a b'):
        with pytest.raises(ReglaPublicidad, match='link de pago'):
            hacer(malo)


def test_planes_iniciales_traen_su_link_y_el_precio_de_produccion(m):
    por = {p.nivel: p for p in m.pub.planes()}
    assert por['basico'].link_pago is None
    assert por['plus'].link_pago == LINK and str(por['plus'].precio) == '25.00' and por['plus'].duracion_dias == 30
    assert por['premium'].link_pago == 'https://checkout.izipay.pe/link/2b3fe0e9xjbdt2' and str(por['premium'].precio) == '59.00'
    from services.publicidad.dominio import codigo_solicitud
    c = codigo_solicitud('3f1c0e52-aaaa-4bbb-8ccc-123456789abc')
    assert c == codigo_solicitud('3f1c0e52-aaaa-4bbb-8ccc-123456789abc') and len(c) == 9 and c.startswith('LY-') and c[3:].isalnum() and c == c.upper()
    assert not set('01ILO') & set(c[3:]) and c != codigo_solicitud('otro')


def test_dueno_reporta_el_pago_y_administracion_lo_confirma(m):
    espia = Espia()
    m.pub.avisar_admins, m.pub.notificador = espia.avisar_admins, espia
    s = m.pub.solicitar('dueno', 'Rosa', 'Picantería', 'restaurante', 'Comida', '966', m.plan('plus').id, **ubic(0))
    assert s.pago == 'pendiente' and s.pago_reportado is None
    for malo in ('', 'abc', 'a b c d', 'x' * 31, 'ab-1234', None):
        with pytest.raises(ReglaPublicidad, match='número de operación'):
            m.pub.reportar_pago('dueno', s.id, malo)
    with pytest.raises(PermisoDenegado):
        m.pub.reportar_pago('otro', s.id, 'ABC12345')
    with pytest.raises(NoEncontrada):
        m.pub.reportar_pago('dueno', 'no-existe', 'ABC12345')
    r = m.pub.reportar_pago('dueno', s.id, 'abc12345')
    assert r.pago_reportado['operacion'] == 'ABC12345' and r.pago_reportado['monto'] == '25.00' and r.pago == 'pendiente'
    assert solicitud_json(r, m.pub)['pago_reportado']['estado'] == 'por_verificar'
    assert solicitud_json(r, m.pub)['pago_reportado']['codigo'] == solicitud_json(r, m.pub)['codigo_pago']
    m.pub.reportar_pago('dueno', s.id, 'ZZZ99999')                                  # reemplaza el número y avisa de nuevo
    assert m.pub.repo.solicitud(s.id).pago_reportado['operacion'] == 'ZZZ99999' and len(espia.admins) == 2
    assert espia.admins[0][0] == 'pago_reportado' and espia.admins[0][1].startswith('pago:')
    assert espia.admins[0][1] != espia.admins[1][1]                                  # cada número tiene su clave: no se pierde el segundo aviso
    m.pub.reportar_pago('dueno', s.id, 'ZZZ99999')                                  # el mismo número otra vez no vuelve a avisar
    assert len(espia.admins) == 2
    # administración confirma con el flujo del pago manual: se activa y el reporte desaparece
    confirmado = m.pub.activar_pago(s.id, 'LINK-ZZZ99999', '25.00', 'PEN')
    assert confirmado.pago == 'registrado' and confirmado.pago_reportado is None and confirmado.referencia_pago == 'LINK-ZZZ99999'
    for q in confirmado.requisitos:
        m.pub.marcar_requisito(s.id, q, True)
    assert m.pub.decidir(s.id, True).estado == 'aprobada'
    with pytest.raises(ReglaPublicidad, match='no tiene un pago pendiente'):
        m.pub.reportar_pago('dueno', s.id, 'OTRA1234')


def test_reporte_de_pago_en_un_cambio_de_plan_y_plan_sin_link(m):
    s = m.negocio('dueno', 'basico')
    s = m.pub.solicitar_cambio_plan('dueno', s.id, m.plan('premium').id)
    m.pub.reportar_pago('dueno', s.id, 'PREM1234')
    assert m.pub.repo.solicitud(s.id).pago_reportado['monto'] == '59.00'
    m.pub.activar_pago(s.id, 'LINK-PREM1234', '59.00')
    v = m.pub.repo.solicitud(s.id)
    assert v.nivel == 'premium' and v.pago_reportado is None
    sin_link = m.pub.crear_plan('Plus sin link', '', '30', 30, nivel='plus')
    t = m.pub.solicitar('d2', 'Rosa', 'Otro', 'restaurante', 'Comida', '966', sin_link.id, **ubic(1))
    with pytest.raises(ReglaPublicidad, match='no tiene pago con link'):
        m.pub.reportar_pago('d2', t.id, 'ABC12345')


def test_administracion_rechaza_el_reporte_y_avisa_al_dueno(m):
    espia = Espia()
    m.pub.avisar_admins, m.pub.notificador = espia.avisar_admins, espia
    s = m.pub.solicitar('dueno', 'Rosa', 'Picantería', 'restaurante', 'Comida', '966', m.plan('plus').id, **ubic(0))
    with pytest.raises(ReglaPublicidad, match='no tiene un pago reportado'):
        m.pub.rechazar_reporte(s.id)
    m.pub.reportar_pago('dueno', s.id, 'MALO1234')
    r = m.pub.rechazar_reporte(s.id, 'No aparece en Izipay.')
    assert r.pago_reportado is None and r.pago == 'pendiente'
    assert espia.duenos[-1][0] == 'dueno' and espia.duenos[-1][1] == 'pago_rechazado' and 'MALO1234' in espia.duenos[-1][2]
    assert len(espia.admins) == 1
    m.pub.reportar_pago('dueno', s.id, 'BUENO123')                                  # puede volver a reportar y los admins reciben un segundo aviso
    assert m.pub.repo.solicitud(s.id).pago_reportado['operacion'] == 'BUENO123' and len(espia.admins) == 2
    assert espia.admins[0][1] != espia.admins[1][1]


def test_http_pago_reportado_y_edicion_del_link(web):
    admin, dueno, anon = web                         # el primero en entrar es administrador; el segundo es el dueño del negocio
    planes = admin.get('/api/v1/publicidad/planes').json()['planes']
    plus = next(p for p in planes if p['nivel'] == 'plus')
    assert plus['link_pago'] == LINK and next(p for p in planes if p['nivel'] == 'basico')['link_pago'] is None
    ruta = f"/api/v1/publicidad/admin/planes/{plus['id']}"
    nuevo = 'https://checkout.izipay.pe/link/abc123XYZ'
    assert dueno.put(ruta, json={'link_pago': nuevo}, headers=H).status_code == 403
    assert admin.put(ruta, json={'link_pago': 'https://malo.com/x'}, headers=H).status_code == 422
    assert admin.put(ruta, json={'link_pago': nuevo}, headers=H).json()['link_pago'] == nuevo
    assert admin.put(ruta, json={'precio': '26'}, headers=H).json()['link_pago'] == nuevo                  # sin tocar el link, se conserva
    assert admin.put(ruta, json={'link_pago': ''}, headers=H).json()['link_pago'] is None
    assert admin.put(ruta, json={'link_pago': LINK, 'precio': '25'}, headers=H).json()['link_pago'] == LINK
    s = crear_negocio(dueno, 'plus').json()
    assert s['codigo_pago'].startswith('LY-') and s['pago_reportado'] is None
    rep = f"/api/v1/publicidad/mis-solicitudes/{s['id']}/pago-reportado"
    assert anon.post(rep, json={'operacion': 'ABC12345'}, headers=H).status_code == 401
    assert admin.post(rep, json={'operacion': 'ABC12345'}, headers=H).status_code == 403              # no es su negocio
    assert dueno.post(rep, json={'operacion': 'a b'}, headers=H).status_code == 422
    assert dueno.post(rep, json={'operacion': 'abc'}, headers=H).status_code == 422
    r = dueno.post(rep, json={'operacion': 'ABC12345'}, headers=H)
    assert r.status_code == 200 and r.json()['pago_reportado']['estado'] == 'por_verificar' and r.json()['pago'] == 'pendiente'
    visto = admin.get('/api/v1/publicidad/admin/solicitudes').json()['items'][0]
    assert visto['pago_reportado']['operacion'] == 'ABC12345' and visto['pago_reportado']['codigo'] == s['codigo_pago']
    # rechazar: solo administración
    rechazo = f"/api/v1/publicidad/admin/solicitudes/{s['id']}/pago-reportado/rechazo"
    assert dueno.post(rechazo, json={}, headers=H).status_code == 403
    assert admin.post(rechazo, json={'motivo': 'No aparece'}, headers=H).json()['pago_reportado'] is None
    assert admin.post(rechazo, json={}, headers=H).status_code == 422                                  # ya no hay reporte
    avisos = dueno.get('/api/v1/notificaciones').json()
    assert any(n['tipo'] == 'pago_rechazado' for n in avisos['items'])
    # volver a reportar y confirmar con el flujo del pago manual: el plan queda activo
    dueno.post(rep, json={'operacion': 'ABC99999'}, headers=H)
    ok = admin.post(f"/api/v1/publicidad/admin/solicitudes/{s['id']}/pago", json={'referencia': 'LINK-ABC99999', 'monto': '25.00'}, headers=H)
    assert ok.status_code == 200 and ok.json()['pago'] == 'registrado' and ok.json()['pago_reportado'] is None
    assert aprobar_http(admin, ok.json()).json()['estado'] == 'aprobada'
    mia = dueno.get('/api/v1/publicidad/mis-solicitudes').json()['items'][0]
    assert mia['estado'] == 'aprobada' and mia['nivel'] == 'plus' and mia['suscripcion']['plan']['nivel'] == 'plus'


def test_reporte_de_un_cambio_de_plan_se_limpia_con_el_cambio(m):
    s = m.negocio('dueno', 'basico')
    s = m.pub.solicitar_cambio_plan('dueno', s.id, m.plan('premium').id)
    m.pub.reportar_pago('dueno', s.id, 'PREM1234')
    assert solicitud_json(m.pub.repo.solicitud(s.id), m.pub)['pago_reportado']['operacion'] == 'PREM1234'
    s = m.pub.solicitar_cambio_plan('dueno', s.id, m.plan('plus').id)                # otro cambio: el reporte anterior ya no vale
    assert s.pago_reportado is None and solicitud_json(s, m.pub)['pago_reportado'] is None
    s.pago_reportado = {'operacion': 'VIEJO123', 'monto': '59.00', 'moneda': 'PEN', 'plan_id': 'x', 'cambio': 'otro-cambio', 'fecha': ''}
    assert solicitud_json(s, m.pub)['pago_reportado'] is None                        # un reporte de otro cambio nunca se muestra


def test_admin_confirma_el_pago_con_moneda(m):
    s = m.pub.solicitar('dueno', 'Rosa', 'Picantería', 'restaurante', 'Comida', '966', m.plan('plus').id, **ubic(0))
    with pytest.raises(ReglaPublicidad, match='moneda'):
        m.pub.activar_pago(s.id, 'LINK-ABC12345', '25.00', 'USD')
    assert m.pub.activar_pago(s.id, 'LINK-ABC12345', '25.00', 'pen').pago == 'registrado'


def test_una_carta_no_se_comparte_entre_negocios(m):
    c = m.pub.subir_carta('u1', PDF)
    a = m.negocio('u1', 'plus', carta_archivo={'url': c['url'], 'nombre': 'a.pdf'})
    with pytest.raises(ReglaPublicidad, match='ya lo usa otro negocio'):
        m.negocio('u1', 'plus', nombre='Otro', i=1, carta_archivo={'url': c['url'], 'nombre': 'a.pdf'})
    assert m.pub.cambiar_carta('u1', a.id, {'url': c['url'], 'nombre': 'misma.pdf'}).carta_archivo['nombre'] == 'misma.pdf'   # la suya sí
    b = m.negocio('u1', 'plus', nombre='Otro', i=1)
    with pytest.raises(ReglaPublicidad, match='ya lo usa otro negocio'):
        m.pub.cambiar_carta('u1', b.id, {'url': c['url'], 'nombre': 'a.pdf'})
    m.pub.cambiar_carta('u1', a.id, None)                                           # quitar la carta de uno no deja sin archivo al otro
    assert m.pub.carta(c['url'].rsplit('/', 1)[1], 'u1') is None


def test_la_carta_solo_es_publica_con_el_negocio_aprobado(m):
    c = m.pub.subir_carta('u1', PDF)
    n = c['url'].rsplit('/', 1)[1]
    assert m.pub.carta(n) is None and m.pub.carta(n, 'u2') is None                    # suelta: solo su dueña o administración
    assert m.pub.carta(n, 'u1')[2] is False and m.pub.carta(n, 'otro', es_admin=True)[2] is False
    s = m.pub.solicitar('u1', 'Rosa', 'Picantería', 'restaurante', 'Comida', '966', m.plan('plus').id, **ubic(0),
                        carta_archivo={'url': c['url'], 'nombre': 'a.pdf'})
    assert m.pub.carta(n) is None                                                     # pendiente: aún no es pública
    for r in s.requisitos:
        m.pub.marcar_requisito(s.id, r, True)
    m.pub.registrar_pago(s.id, 'YAPE-1')
    assert m.pub.carta(n, 'u2') is None
    m.pub.decidir(s.id, True)
    assert m.pub.carta(n) == (PDF, 'application/pdf', True)
    m2 = Mundo()
    c2 = m2.pub.subir_carta('u1', PDF)
    s2 = m2.pub.solicitar('u1', 'Rosa', 'Picantería', 'restaurante', 'Comida', '966', m2.plan('plus').id, **ubic(0),
                          carta_archivo={'url': c2['url'], 'nombre': 'a.pdf'})
    m2.pub.decidir(s2.id, False, 'No cumple')
    assert m2.pub.carta(c2['url'].rsplit('/', 1)[1]) is None                          # rechazada: tampoco es pública


def test_el_tope_de_cartas_solo_cuenta_las_sueltas_de_las_ultimas_24_horas(m, monkeypatch):
    monkeypatch.setattr(publicidad, 'CARTAS_POR_USUARIO', 2)
    a, b = m.pub.subir_carta('u1', PDF), m.pub.subir_carta('u1', PDF)
    with pytest.raises(ReglaPublicidad, match='máximo de archivos'):
        m.pub.subir_carta('u1', PDF)
    m.negocio('u1', 'plus', carta_archivo={'url': a['url'], 'nombre': 'a.pdf'})       # una ya está en un negocio: deja de contar
    c = m.pub.subir_carta('u1', PDF)
    with pytest.raises(ReglaPublicidad, match='máximo de archivos'):
        m.pub.subir_carta('u1', PDF)
    m.t[0] += timedelta(hours=25)                                                      # las huérfanas viejas dejan de bloquear
    assert m.pub.subir_carta('u1', PDF)['url'] and c and b
