"""Puntos de referencia y rutas con servicios gratuitos y sin clave (datos de OpenStreetMap).

- Búsqueda de sitios: Photon (komoot), sesgada a Ayacucho pero válida en toda Sudamérica (turistas vecinos).
- Rutas a pie / en auto: OSRM de FOSSGIS (perfil propio por modo), con respaldo al OSRM público.
El navegador solo habla con nuestra API (CSP `connect-src 'self'`); aquí se guarda una caché
en memoria para no repetir consultas y se limitan las solicitudes por IP. Si el proveedor falla,
se responde 503 y la pantalla sigue funcionando (distancia en línea recta).
"""
from time import monotonic as reloj

import httpx
from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse
from services.compartido.cache import CacheTTL
from services.compartido.limite import LimiteSimple
from services.compartido.seguridad import ip_cliente

PHOTON = 'https://photon.komoot.io/api/'
NOMINATIM = 'https://nominatim.openstreetmap.org/search'
OSRM = 'https://router.project-osrm.org/route/v1'   # solo calcula en auto: ignora el perfil «foot»
# Servidor de la comunidad OSM (FOSSGIS) con un perfil real para cada modo; el nombre del perfil en la ruta siempre es «driving».
OSRM_MODOS = {'driving': 'https://routing.openstreetmap.de/routed-car/route/v1/driving',
              'foot': 'https://routing.openstreetmap.de/routed-foot/route/v1/driving'}
VELOCIDAD_A_PIE = 1.33  # m/s ≈ 4,8 km/h, solo para el cálculo de respaldo
AYACUCHO = (-13.1588, -74.2239)
# Los visitantes llegan también de países vecinos: los puntos de partida pueden estar en toda Sudamérica.
SUDAMERICA = (-56.0, 13.0, -82.0, -34.0)   # lat mín, lat máx, lon mín, lon máx
PAISES_VECINOS = 'pe,bo,cl,ec,co,br,ar,py,uy,ve'
ESPERA = httpx.Timeout(6.0, connect=4.0)   # búsqueda de sitios
# Una ruta de miles de km tarda más que una urbana, pero cada petición ocupa un hilo: el tiempo total
# entre FOSSGIS y el respaldo tiene tope (10 s el primero y lo que quede, mínimo 4 s, el respaldo).
ESPERA_RUTA, TOPE_RUTA, MINIMO_RESPALDO = 10.0, 15.0, 4.0
SIN_CAMINO = {'NoRoute', 'NoSegment'}   # OSRM responde HTTP 400 con estos códigos si no hay carretera
BBOX_SUDAMERICA = '-82,-56,-34,13'      # Photon: lonmin,latmin,lonmax,latmax
CABECERAS = {'User-Agent': 'LlegueYa-UNSCH/1.0 (proyecto academico)'}


def detalle_nominatim(display_name):
    partes = [x.strip() for x in display_name.split(',')]
    medio = partes[1:3]
    if len(partes) > 3 and partes[-1] not in medio:
        medio.append(partes[-1])   # el país, para distinguir homónimos
    return ', '.join(medio)


class SinCamino(Exception):
    """El proveedor respondió, pero no hay carretera entre los dos puntos."""


def crear_router_geo(cliente=None, limite=None, limite_ruta=None) -> APIRouter:
    router = APIRouter()
    limite_dado = limite
    cache = CacheTTL()
    limite = limite or LimiteSimple(maximo=40, ventana=60)
    limite_ruta = limite_ruta or limite_dado or LimiteSimple(maximo=10, ventana=60)   # cada ruta ocupa un hilo hasta 15 s
    http = cliente or httpx.Client(timeout=ESPERA, headers=CABECERAS)

    def frenar(request, limitador=None):
        ip = ip_cliente(request)
        if not (limitador or limite).permitir(ip):
            return JSONResponse({'detail': 'Demasiadas consultas de mapa. Espera un momento.'}, status_code=429)

    @router.get('/geo/buscar')
    def buscar(request: Request, q: str = Query(..., min_length=2, max_length=80)):
        if (r := frenar(request)):
            return r
        clave = ('b', q.strip().lower())
        if (hit := cache.obtener(clave)) is not None:
            return hit
        items = []
        try:
            resp = http.get(PHOTON, params={'q': q, 'limit': 6, 'lang': 'es', 'lat': AYACUCHO[0], 'lon': AYACUCHO[1], 'bbox': BBOX_SUDAMERICA})
            resp.raise_for_status()
            for f in resp.json().get('features', []):
                lon, lat = f['geometry']['coordinates']
                p = f.get('properties', {})
                items.append({'nombre': p.get('name') or p.get('street') or q, 'detalle': ', '.join(
                    x for x in (p.get('city') or p.get('county'), p.get('state'), p.get('country')) if x), 'lat': lat, 'lon': lon})
        except Exception:
            try:  # respaldo gratuito: Nominatim (límite de uso: 1 consulta/s, por eso va detrás de la caché)
                # viewbox sin «bounded»: da prioridad a Ayacucho pero deja encontrar la ciudad de partida en otro país
                resp = http.get(NOMINATIM, params={'q': q, 'format': 'jsonv2', 'limit': 6, 'countrycodes': PAISES_VECINOS,
                                                   'viewbox': '-76,-11.5,-72.5,-15.5', 'bounded': 0, 'accept-language': 'es'})
                resp.raise_for_status()
                for f in resp.json():
                    items.append({'nombre': f.get('name') or f['display_name'].split(',')[0], 'detalle': detalle_nominatim(f['display_name']),
                                  'lat': float(f['lat']), 'lon': float(f['lon'])})
            except Exception:
                return JSONResponse({'detail': 'La búsqueda de sitios no está disponible ahora. Toca el mapa para marcar tu punto.'}, status_code=503)
        la0, la1, lo0, lo1 = SUDAMERICA
        items = [i for i in items if la0 <= i['lat'] <= la1 and lo0 <= i['lon'] <= lo1]  # Sudamérica; lo cercano a Ayacucho sale primero
        items.sort(key=lambda i: abs(i['lat'] - AYACUCHO[0]) + abs(i['lon'] - AYACUCHO[1]) > 4)   # los cercanos a Ayacucho (~4° de lat+lon) pasan adelante; el resto mantiene el orden del proveedor
        salida = {'items': items}
        cache.guardar(clave, salida)
        return salida

    @router.get('/geo/ruta')
    def ruta(request: Request, desde_lat: float = Query(..., ge=-90, le=90), desde_lon: float = Query(..., ge=-180, le=180),
             hasta_lat: float = Query(..., ge=-90, le=90), hasta_lon: float = Query(..., ge=-180, le=180),
             modo: str = Query('driving', pattern='^(driving|foot)$')):
        if (r := frenar(request, limite_ruta)):
            return r
        # Privacidad: el punto de partida del turista se redondea (~110 m) antes de consultar al proveedor y de cachear.
        desde_lat, desde_lon = round(desde_lat, 3), round(desde_lon, 3)
        clave = ('r', desde_lat, desde_lon, round(hasta_lat, 4), round(hasta_lon, 4), modo)
        if (hit := cache.obtener(clave)) is not None:
            return hit
        coords = f'{desde_lon:.6f},{desde_lat:.6f};{hasta_lon:.6f},{hasta_lat:.6f}'
        parametros = {'overview': 'simplified', 'geometries': 'geojson'}
        inicio = reloj()

        def consultar(url, espera):
            extra = {'timeout': httpx.Timeout(espera, connect=min(4.0, espera))} if isinstance(http, httpx.Client) else {}
            resp = http.get(url, params=parametros, **extra)
            try:
                datos = resp.json()
            except Exception:
                datos = None
            if isinstance(datos, dict) and datos.get('code') in SIN_CAMINO:
                raise SinCamino()
            resp.raise_for_status()
            return resp.json()['routes'][0]

        def trazo(r0):
            return [[p[1], p[0]] for p in r0['geometry']['coordinates']]

        sin_camino = False
        try:
            r0 = consultar(f'{OSRM_MODOS[modo]}/{coords}', ESPERA_RUTA)
            salida = {'distancia_m': round(r0['distance']), 'duracion_s': round(r0['duration']), 'modo': modo, 'estimado': False, 'trazo': trazo(r0)}
        except Exception as e:
            salida = None
            sin_camino = isinstance(e, (SinCamino, KeyError, IndexError))
        if salida is None:
            try:  # respaldo: el servidor público solo sabe de autos; a pie se estima el tiempo y se avisa
                resto = max(MINIMO_RESPALDO, TOPE_RUTA - (reloj() - inicio))
                r0 = consultar(f'{OSRM}/driving/{coords}', resto)
                dur = round(r0['distance'] / VELOCIDAD_A_PIE) if modo == 'foot' else round(r0['duration'])
                salida = {'distancia_m': round(r0['distance']), 'duracion_s': dur, 'modo': modo, 'estimado': modo == 'foot', 'trazo': trazo(r0)}
            except Exception as e:
                if sin_camino or isinstance(e, (SinCamino, KeyError, IndexError)):
                    return JSONResponse({'detail': 'No hay una ruta por carretera entre tu punto y este lugar.'}, status_code=404)
                return JSONResponse({'detail': 'El servicio de rutas no respondió a tiempo (la distancia es larga o está ocupado).'}, status_code=503)
        cache.guardar(clave, salida)
        return salida

    return router
