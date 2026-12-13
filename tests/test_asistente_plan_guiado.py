"""Plan de viaje guiado: `dias` e `intereses` en POST /api/v1/asistente/mensajes (validación y uso en _armar_viaje)."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.asistente.aplicacion import WillaqUma
from services.asistente.dominio import INTERESES
from services.asistente.presentacion import crear_router
from services.catalogo.datos_demo import LUGARES
from services.compartido.sesion import UsuarioSesion


def willaq():
    return WillaqUma(lambda: LUGARES, lambda: [])


def cliente():
    async def verificar(request):
        return UsuarioSesion('u1', 'Ana Gómez')
    app = FastAPI()
    app.include_router(crear_router(willaq(), verificar))
    return TestClient(app)


def post(c, **extra):
    return c.post('/api/v1/asistente/mensajes', json={'texto': 'Arma mi viaje', **extra})


@pytest.mark.parametrize('dias', [1, 2, 3, 4, 5])
def test_dias_del_cuerpo_define_el_plan(dias):
    r = post(cliente(), dias=dias)
    assert r.status_code == 200
    assert len(r.json()['plan']['dias']) == dias


def test_los_campos_mandan_sobre_el_texto():
    c = cliente()
    r = c.post('/api/v1/asistente/mensajes', json={'texto': 'arma mi viaje de 4 días', 'dias': 2})
    assert len(r.json()['plan']['dias']) == 2


@pytest.mark.parametrize('dias', [0, 6, -1, 'x', 2.5])
def test_dias_fuera_de_rango_se_rechaza(dias):
    assert post(cliente(), dias=dias).status_code == 422


def test_intereses_validos_orientan_el_plan():
    r = post(cliente(), dias=2, intereses=['naturaleza', 'fiestas'])
    assert r.status_code == 200
    assert r.json()['plan'] is not None
    assert any('natur' in p.lower() for p in r.json()['parrafos'])


@pytest.mark.parametrize('intereses', [['hackear'], ['naturaleza', '<script>'], 'naturaleza', [1],
                                       ['naturaleza'] * 8])
def test_intereses_invalidos_o_de_mas_se_rechazan(intereses):
    assert post(cliente(), dias=2, intereses=intereses).status_code == 422


def test_hasta_siete_intereses_y_repetidos_se_aceptan():
    claves = list(INTERESES)[:7]
    assert post(cliente(), intereses=claves).status_code == 200


def test_solo_intereses_arma_plan_con_dias_por_defecto():
    r = post(cliente(), intereses=['historia'])
    assert len(r.json()['plan']['dias']) == 2


def test_sin_campos_se_sigue_el_texto():
    c = cliente()
    r = c.post('/api/v1/asistente/mensajes', json={'texto': 'arma mi viaje de 3 días con naturaleza'})
    assert len(r.json()['plan']['dias']) == 3


def test_motor_con_intereses_y_sin_lugares_no_inventa():
    r = WillaqUma(lambda: [], lambda: []).responder('x', True, dias=3, intereses=['naturaleza'])
    assert r.plan is None


def test_el_plan_guiado_solo_usa_lugares_publicados():
    r = willaq().responder('x', True, dias=3, intereses=['arqueologia', 'gastronomia'])
    publicados = {l.slug for l in LUGARES}
    assert all(l['slug'] in publicados for d in r.plan['dias'] for l in d['lugares'])


@pytest.mark.parametrize('idioma', ['en', 'zh', 'pt', 'qu'])
def test_plan_guiado_en_otros_idiomas(idioma):
    r = willaq().responder('x', True, idioma=idioma, dias=2, intereses=['fiestas', 'gastronomia'])
    assert len(r.plan['dias']) == 2


@pytest.mark.parametrize('idioma', ['es', 'en', 'zh', 'pt', 'qu'])
def test_presentacion_marca_el_viaje_con_accion_plan(idioma):
    r = cliente().get('/api/v1/asistente/presentacion', params={'idioma': idioma}).json()
    assert len(r['acciones']) == len(r['sugerencias'])
    assert r['acciones'][0] == 'plan'
    assert all(a is None for a in r['acciones'][1:])


def test_fiestas_agrega_solo_eventos_publicados_proximos():
    from datetime import date, timedelta
    from services.eventos.dominio import Evento
    hoy = date.today()
    ev = [Evento('e1', 'Fiesta futura', 'x', 'Huamanga', None, hoy + timedelta(days=10), hoy + timedelta(days=11), 'confirmado', True, 'Muni', 'https://x.pe'),
          Evento('e2', 'Fiesta pasada', 'x', 'Huamanga', None, hoy - timedelta(days=30), hoy - timedelta(days=29), 'confirmado', True, 'Muni', 'https://x.pe')]
    r = WillaqUma(lambda: LUGARES, lambda: ev).responder('x', True, dias=2, intereses=['fiestas'])
    assert [e['id'] for e in r.eventos] == ['e1']
    assert any('Fiesta futura' in p for p in r.parrafos)
    sin = WillaqUma(lambda: LUGARES, lambda: ev).responder('x', True, dias=2, intereses=['naturaleza'])
    assert sin.eventos == []
