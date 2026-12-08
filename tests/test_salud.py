"""/api/v1/health informa dónde vive cada servicio (sin secretos) y avisa en producción si algo está en memoria."""
import logging
import pytest
from fastapi.testclient import TestClient
from services.compartido.almacen import AlmacenDisco, AlmacenSupabase
from services.gateway.composicion import crear_app
from services.gateway.salud import SERVICIOS, calcular
from services.identidad.aplicacion import Acceso
from services.publicidad.infraestructura import RepositorioMemoria
from tests.servidor_e2e import GoogleDoble

DSN_SECRETA = 'postgresql://llegueya_x.ref:CLAVE-ULTRA-SECRETA@host:5432/postgres'


def test_calcular_local_y_produccion(tmp_path):
    disco = AlmacenDisco(tmp_path)
    local = calcular({}, disco, 'http://127.0.0.1:8000')
    assert local['persistencia'] == {**{s: 'memoria' for s in SERVICIOS}, 'fotos': 'disco'} and 'advertencias' not in local
    env = {**{v: DSN_SECRETA for v in SERVICIOS.values()}, 'PAGOS_PROVEEDOR': 'izipay', 'IZIPAY_MODO': 'PRODUCTION'}
    nube = AlmacenSupabase('https://x.supabase.co', 'sb_secret_x')
    completo = calcular(env, nube, 'https://llegueya.example')
    assert set(completo['persistencia'].values()) == {'configurado', 'supabase'} and 'advertencias' not in completo
    assert completo['pagos'] == 'izipay' and local['pagos'] == 'simulador'
    parcial = calcular({'DB_CATALOGO_DSN': DSN_SECRETA}, disco, 'https://llegueya.example')
    assert parcial['persistencia']['catalogo'] == 'configurado' and parcial['persistencia']['eventos'] == 'memoria'
    texto = ' '.join(parcial['advertencias'])
    assert 'Eventos guarda en memoria' in texto and 'Catalogo' not in texto and 'fotos' in texto
    assert 'DB_' not in texto and 'SUPABASE' not in texto           # la respuesta pública no nombra variables
    assert len(parcial['advertencias']) == 6            # eventos, comunidad, publicidad, notificaciones, fotos y pagos
    assert 'Pagos no disponibles por ahora.' in parcial['advertencias'] and parcial['pagos'] == 'simulador'
    demo = calcular({'PAGOS_SIMULADOR_PERMITIDO': 'true'}, disco, 'https://llegueya.example')
    assert 'Pagos en modo simulador: no se cobra dinero.' in demo['advertencias']
    prueba = calcular({'PAGOS_PROVEEDOR': 'izipay'}, disco, 'https://llegueya.example')
    assert 'Pagos en modo de prueba de Izipay: no se cobra dinero real.' in prueba['advertencias'] and any('IZIPAY_MODO=TEST' in x for x in prueba['_log'])
    real = calcular({'PAGOS_PROVEEDOR': 'izipay', 'IZIPAY_MODO': 'PRODUCTION'}, disco, 'https://llegueya.example')
    assert not any('Pagos' in x for x in real['advertencias']) and not any('IZIPAY' in x for x in real['_log'])
    assert any('IZIPAY_CLAVE' in x for x in parcial['_log']) and 'IZIPAY' not in texto
    assert any('DB_EVENTOS_DSN' in x for x in parcial['_log'])       # los nombres van solo al log
    assert 'CLAVE-ULTRA-SECRETA' not in str(parcial)


def cliente(origin, monkeypatch, tmp_path, **env):
    for v in list(SERVICIOS.values()) + ['SUPABASE_PROJECT_URL', 'SUPABASE_SECRET_KEY']:
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv('COMUNIDAD_FOTOS_DIR', str(tmp_path))
    monkeypatch.setenv('CATALOGO_FOTOS_DIR', str(tmp_path))
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    return TestClient(crear_app((origin, Acceso(GoogleDoble()))), base_url=origin, follow_redirects=False)


def test_health_local_muestra_persistencia_sin_advertencias(monkeypatch, tmp_path):
    r = cliente('http://127.0.0.1:8000', monkeypatch, tmp_path).get('/api/v1/health')
    d = r.json()
    assert r.status_code == 200 and d['status'] == 'ok' and d['metodos']['correo'] is True      # lo de Identidad se conserva
    assert d['persistencia']['publicidad'] == 'memoria' and d['persistencia']['fotos'] == 'disco' and 'advertencias' not in d


def test_health_en_produccion_advierte_y_registra_el_aviso(monkeypatch, tmp_path, caplog):
    # La DSN solo declara el modo; el repositorio real se cambia por uno en memoria para no conectar a ninguna base.
    monkeypatch.setattr('services.gateway.composicion.crear_repositorio_publicidad', RepositorioMemoria)
    with caplog.at_level(logging.WARNING, logger='llegueya.salud'):
        c = cliente('https://llegueya.example', monkeypatch, tmp_path, DB_PUBLICIDAD_DSN=DSN_SECRETA)
    d = c.get('/api/v1/health').json()
    assert d['status'] == 'ok' and d['persistencia']['publicidad'] == 'configurado' and d['persistencia']['catalogo'] == 'memoria'
    assert any('Catalogo' in a for a in d['advertencias']) and not any('Publicidad' in a for a in d['advertencias'])
    assert 'DB_' not in str(d['advertencias']) and '_log' not in d
    assert 'CLAVE-ULTRA-SECRETA' not in c.get('/api/v1/health').text
    assert 'DB_CATALOGO_DSN' in caplog.text


@pytest.mark.parametrize('ruta', ['/api/v1/lugares', '/api/v1/negocios'])
def test_otras_rutas_no_cambian(monkeypatch, tmp_path, ruta):
    r = cliente('http://127.0.0.1:8000', monkeypatch, tmp_path).get(ruta)
    assert 'persistencia' not in r.text
