"""Estado de la persistencia para /api/v1/health: dónde vive cada servicio, sin revelar ningún secreto.

En producción (APP_ORIGIN https) un servicio en memoria o las fotos en disco significan que los datos se pierden al
reiniciar el servidor: se avisa en la respuesta y en el log al arrancar, pero el estado sigue siendo «ok».
"""
import json
import logging
from starlette.responses import Response
from services.compartido.almacen import AlmacenSupabase

registro = logging.getLogger('llegueya.salud')
SERVICIOS = {'catalogo': 'DB_CATALOGO_DSN', 'comunidad': 'DB_COMUNIDAD_DSN', 'eventos': 'DB_EVENTOS_DSN',
             'publicidad': 'DB_PUBLICIDAD_DSN', 'notificaciones': 'DB_NOTIFICACIONES_DSN'}


def calcular(entorno, almacen_fotos, origin: str) -> dict:
    """{'persistencia': {...}, 'advertencias': [...]}; 'advertencias' solo aparece en producción y si hay algo que avisar."""
    # «configurado» = hay una cadena de conexión a PostgreSQL (no se comprueba que la base responda en cada visita al health).
    estado = {s: 'configurado' if (entorno.get(v) or '').strip() else 'memoria' for s, v in SERVICIOS.items()}
    estado['fotos'] = 'supabase' if isinstance(almacen_fotos, AlmacenSupabase) else 'disco'
    simulador = (entorno.get('PAGOS_PROVEEDOR') or 'simulador').strip().lower() != 'izipay'
    salida = {'persistencia': estado, 'pagos': 'simulador' if simulador else 'izipay'}
    if origin.startswith('https://'):
        # La respuesta es pública: dice QUÉ está en memoria, sin nombrar variables de configuración (eso va solo al log).
        avisos = [f'{s.capitalize()} guarda en memoria: se pierde al reiniciar.' for s in SERVICIOS if estado[s] == 'memoria']
        if estado['fotos'] == 'disco':
            avisos.append('Las fotos se guardan en el disco del servidor: se pierden al reiniciar.')
        permitido = (entorno.get('PAGOS_SIMULADOR_PERMITIDO') or '').strip().lower() == 'true'
        if simulador and permitido:
            avisos.append('Pagos en modo simulador: no se cobra dinero.')
        elif simulador:
            avisos.append('Pagos no disponibles por ahora.')
        elif (entorno.get('IZIPAY_MODO') or 'TEST').strip().upper() != 'PRODUCTION':
            avisos.append('Pagos en modo de prueba de Izipay: no se cobra dinero real.')
        if avisos:
            salida['advertencias'] = avisos
            salida['_log'] = [f'{s}: configura {SERVICIOS[s]}' for s in SERVICIOS if estado[s] == 'memoria'] + (
                ['fotos: configura SUPABASE_PROJECT_URL y SUPABASE_SECRET_KEY'] if estado['fotos'] == 'disco' else []) + (
                ['pagos: configura PAGOS_PROVEEDOR=izipay, IZIPAY_SITE_ID e IZIPAY_CLAVE (o PAGOS_SIMULADOR_PERMITIDO=true solo para demostrar)'] if simulador else
                ['pagos: IZIPAY_MODO=TEST (cambia a PRODUCTION con la clave de producción)'] if (entorno.get('IZIPAY_MODO') or 'TEST').strip().upper() != 'PRODUCTION' else [])
    return salida


def instalar(app, datos: dict):
    """Agrega `persistencia` (y `advertencias`) a la respuesta de GET /api/v1/health y avisa en el log al arrancar."""
    detalle = datos.pop('_log', [])
    for aviso in detalle:
        registro.warning('Persistencia sin PostgreSQL ni Storage (se perderá al reiniciar): %s', aviso)

    @app.middleware('http')
    async def salud(request, call_next):
        respuesta = await call_next(request)
        if request.method != 'GET' or request.url.path != '/api/v1/health' or respuesta.status_code != 200:
            return respuesta
        cuerpo = b''.join([c async for c in respuesta.body_iterator])
        try:
            cuerpo = json.dumps({**json.loads(cuerpo), **datos}).encode()
        except ValueError:
            pass
        cabeceras = {k: v for k, v in respuesta.headers.items() if k.lower() != 'content-length'}
        return Response(cuerpo, status_code=200, headers=cabeceras, media_type='application/json')
