"""Rutas y búsqueda desde países vecinos: origen fuera de Perú, rutas largas y fallos del proveedor (sin red)."""
import json
import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from services.catalogo import geo
from services.catalogo.geo import crear_router_geo
from services.compartido.limite import LimiteSimple

HUAMANGA = (-13.1588, -74.2239)
LA_PAZ = (-16.5, -68.15)
SANTA_CRUZ = (-17.7833, -63.1821)


def cliente(manejador, maximo=None):
    http = httpx.Client(transport=httpx.MockTransport(manejador), timeout=geo.ESPERA)
    app = FastAPI()
    app.include_router(crear_router_geo(http, LimiteSimple(maximo=maximo, ventana=60) if maximo else None))
    return TestClient(app)


def pedir(c, origen, modo='driving'):
    return c.get('/geo/ruta', params={'desde_lat': origen[0], 'desde_lon': origen[1], 'hasta_lat': HUAMANGA[0],
                                      'hasta_lon': HUAMANGA[1], 'modo': modo})


def osrm_largo(request):
    assert '-68.150000,-16.500000;-74.223900,-13.158800' in str(request.url)   # La Paz ya viene en 3 decimales
    return httpx.Response(200, json={'code': 'Ok', 'routes': [{'distance': 1237771.1, 'duration': 73941.8, 'geometry': {
        'coordinates': [[-68.15, -16.5], [-69.0, -16.55], [-74.2239, -13.1588]]}}]})


def test_origen_en_la_paz_y_ruta_larga_en_auto_es_aceptada():
    r = pedir(cliente(osrm_largo), LA_PAZ)
    assert r.status_code == 200
    d = r.json()
    assert d['distancia_m'] == 1237771 and d['duracion_s'] == 73942 and not d['estimado']
    assert d['trazo'][0] == [-16.5, -68.15] and d['trazo'][-1] == [-13.1588, -74.2239]


def test_origen_en_santa_cruz_a_pie_se_calcula_con_el_perfil_peatonal():
    visitadas = []

    def manejador(request):
        visitadas.append(str(request.url))
        return httpx.Response(200, json={'routes': [{'distance': 2699111, 'duration': 2255428, 'geometry': {'coordinates': [[-63.18, -17.78], [-74.22, -13.15]]}}]})
    assert pedir(cliente(manejador), SANTA_CRUZ, 'foot').status_code == 200
    assert 'routed-foot' in visitadas[0]


def test_timeout_del_proveedor_usa_el_respaldo_y_si_tambien_falla_responde_503_con_mensaje():
    def respaldo(request):
        if 'routing.openstreetmap.de' in str(request.url):
            raise httpx.ReadTimeout('lento', request=request)
        return osrm_largo(request)
    assert pedir(cliente(respaldo), LA_PAZ).json()['distancia_m'] == 1237771

    def todo_cae(request):
        raise httpx.ReadTimeout('lento', request=request)
    r = pedir(cliente(todo_cae), LA_PAZ)
    assert r.status_code == 503 and 'no respondi' in r.json()['detail']


def test_sin_camino_por_carretera_responde_404_claro():
    def sin_ruta(request):
        return httpx.Response(200, json={'code': 'NoRoute', 'routes': []})
    r = pedir(cliente(sin_ruta), (-34.6, -58.4))
    assert r.status_code == 404 and 'ruta por carretera' in r.json()['detail']


def test_el_limite_por_ip_sigue_activo_con_rutas_largas():
    c = cliente(osrm_largo, maximo=2)
    assert [pedir(c, LA_PAZ).status_code for _ in range(3)] == [200, 200, 429]


def test_limite_propio_de_rutas_10_por_minuto_y_la_busqueda_conserva_el_suyo():
    c = cliente(lambda req: httpx.Response(200, json={'routes': [{'distance': 1, 'duration': 1, 'geometry': {'coordinates': [[-68, -16], [-74, -13]]}}]}))
    # orígenes distintos para no salir de la caché
    codigos = [pedir(c, (-16.5 - i * 0.01, -68.15)).status_code for i in range(11)]
    assert codigos == [200] * 10 + [429]
    assert c.get('/geo/buscar', params={'q': 'plaza'}).status_code != 429


def test_origen_se_redondea_a_3_decimales_antes_de_consultar_y_cachear():
    vistas = []

    def manejador(request):
        vistas.append(str(request.url))
        return httpx.Response(200, json={'routes': [{'distance': 10, 'duration': 5, 'geometry': {'coordinates': [[-68.15, -16.5], [-74.2, -13.1]]}}]})
    c = cliente(manejador)
    assert pedir(c, (-16.50049, -68.15049)).status_code == 200
    assert pedir(c, (-16.50031, -68.15012)).status_code == 200      # mismo punto redondeado: sale de la caché
    assert len(vistas) == 1 and '-68.150000,-16.500000;' in vistas[0]


def test_osrm_400_noroute_o_nosegment_es_404_aunque_el_http_sea_error():
    for codigo in ('NoRoute', 'NoSegment'):
        r = pedir(cliente(lambda req, c=codigo: httpx.Response(400, json={'code': c, 'message': 'x'})), (-40.0, -100.0))
        assert r.status_code == 404 and 'ruta por carretera' in r.json()['detail']
    # un 400 sin esos códigos (o sin JSON) sigue siendo fallo del servicio
    assert pedir(cliente(lambda req: httpx.Response(400, json={'code': 'InvalidQuery'})), LA_PAZ).status_code == 503
    assert pedir(cliente(lambda req: httpx.Response(502, text='<html>')), LA_PAZ).status_code == 503


def test_tope_de_tiempo_total_primero_10_s_y_respaldo_con_lo_que_quede_minimo_4(monkeypatch):
    esperas = []

    def manejador(request):
        esperas.append(request.extensions['timeout']['read'])
        raise httpx.ReadTimeout('lento', request=request)
    for gastado, esperado in ((10.0, 5.0), (14.0, 4.0)):          # el primer intento tardó 10 s o 14 s
        esperas.clear()
        lecturas = iter([0.0, gastado])
        monkeypatch.setattr(geo, 'reloj', lambda: next(lecturas))
        assert pedir(cliente(manejador), (-16.5 - gastado / 100, -68.15)).status_code == 503
        assert esperas == [10.0, esperado]


def test_la_busqueda_muestra_el_pais_para_distinguir_homonimos_y_pide_bbox_sudamericano():
    consultas = []

    def photon(request):
        consultas.append(dict(request.url.params))
        return httpx.Response(200, json={'features': [
            {'geometry': {'coordinates': [-68.15, -16.5]}, 'properties': {'name': 'La Paz', 'state': 'La Paz', 'country': 'Bolivia'}}]})
    items = cliente(photon).get('/geo/buscar', params={'q': 'la paz'}).json()['items']
    assert items[0]['detalle'] == 'La Paz, Bolivia' and consultas[0]['bbox'] == '-82,-56,-34,13'

    def nominatim(request):
        if 'photon' in str(request.url):
            raise httpx.ConnectError('sin red', request=request)
        return httpx.Response(200, json=[{'name': 'La Paz', 'display_name': 'La Paz, Municipio La Paz, Departamento de La Paz, Bolivia', 'lat': '-16.5', 'lon': '-68.15'}])
    item = cliente(nominatim).get('/geo/buscar', params={'q': 'la paz'}).json()['items'][0]
    assert item['detalle'].endswith('Bolivia')


def test_buscar_ciudad_vecina_funciona_y_descarta_lo_de_otros_continentes():
    def photon(request):
        return httpx.Response(200, json={'features': [
            {'geometry': {'coordinates': [-68.15, -16.5]}, 'properties': {'name': 'La Paz', 'state': 'La Paz'}},
            {'geometry': {'coordinates': [-74.22, -13.16]}, 'properties': {'name': 'Plaza de Armas', 'city': 'Huamanga'}},
            {'geometry': {'coordinates': [2.35, 48.85]}, 'properties': {'name': 'Paris'}}]})
    items = cliente(photon).get('/geo/buscar', params={'q': 'la paz'}).json()['items']
    assert [i['nombre'] for i in items] == ['Plaza de Armas', 'La Paz']       # Ayacucho primero, Paris fuera


def test_la_ruta_no_bloquea_el_event_loop():
    # El endpoint es síncrono (def): FastAPI lo ejecuta en un hilo aparte, así el httpx síncrono no frena el loop.
    import inspect
    rutas = [r for r in crear_router_geo(httpx.Client(transport=httpx.MockTransport(osrm_largo))).routes if r.path == '/geo/ruta']
    assert rutas and not inspect.iscoroutinefunction(rutas[0].endpoint)
