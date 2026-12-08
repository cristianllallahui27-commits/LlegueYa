"""Calendario: fiestas que se repiten solas (anual y según la Pascua)."""
from datetime import date
import pytest
from fastapi.testclient import TestClient
from services.eventos.aplicacion import Calendario
from services.eventos.dominio import DiaPrograma, Evento, pascua
from services.eventos.infraestructura import EVENTOS_DEMO, RepositorioMemoria
from tests.test_administracion import H, ORIGIN, app, cliente  # noqa: F401  (fixture app)


def evento(**extra):
    base = dict(id='x', titulo='Fiesta', descripcion='d', lugar_texto='Huamanga', lugar_slug=None,
                inicio=date(2026, 12, 9), fin=date(2026, 12, 9), estado='confirmado', fecha_referencial=False,
                fuente='f', fuente_url='', repeticion='anual')
    return Evento(**{**base, **extra})


def calendario(hoy, eventos=None):
    return Calendario(RepositorioMemoria(EVENTOS_DEMO if eventos is None else eventos), hoy=lambda: hoy)


@pytest.mark.parametrize('anio, esperado', [(2025, date(2025, 4, 20)), (2026, date(2026, 4, 5)),
                                            (2027, date(2027, 3, 28)), (2028, date(2028, 4, 16))])
def test_pascua_de_anios_conocidos(anio, esperado):
    assert pascua(anio) == esperado


def test_repeticion_invalida_en_dominio():
    with pytest.raises(ValueError, match='repetición'):
        evento(repeticion='mensual')


def test_batalla_pasa_al_anio_siguiente_despues_del_9_de_diciembre():
    batalla = next(e for e in EVENTOS_DEMO if e.titulo.startswith('Aniversario de la Batalla'))
    assert calendario(date(2026, 12, 9)).proximos()[0].inicio == date(2026, 12, 9)     # el mismo día sigue vigente
    despues = [e for e in calendario(date(2026, 12, 10)).proximos() if e.id == batalla.id][0]
    assert despues.inicio == date(2027, 12, 9) and despues.fin == date(2027, 12, 9)
    assert [e for e in calendario(date(2030, 1, 1)).proximos() if e.id == batalla.id][0].inicio == date(2030, 12, 9)


def test_evento_en_curso_devuelve_la_ocurrencia_actual_con_programa_desplazado():
    e = evento(inicio=date(2026, 7, 28), fin=date(2026, 7, 30), programa=[DiaPrograma(date(2026, 7, 29), 'Gran día')])
    o = calendario(date(2027, 7, 29), [e]).proximos()[0]
    assert (o.inicio, o.fin) == (date(2027, 7, 28), date(2027, 7, 30))
    assert o.programa[0].dia == date(2027, 7, 29)


def test_29_de_febrero_cae_en_28_en_anios_no_bisiestos():
    e = evento(inicio=date(2028, 2, 29), fin=date(2028, 2, 29))
    assert calendario(date(2028, 3, 1), [e]).proximos()[0].inicio == date(2029, 2, 28)
    assert calendario(date(2031, 3, 1), [e]).proximos()[0].inicio == date(2032, 2, 29)


def test_carnaval_y_semana_santa_se_mueven_con_la_pascua():
    por_titulo = {e.titulo: e for e in EVENTOS_DEMO}
    carnaval, semana = por_titulo['Carnaval Ayacuchano'], por_titulo['Semana Santa en Ayacucho']
    assert carnaval.repeticion == 'pascua' and (carnaval.inicio, carnaval.fin) == (date(2027, 2, 6), date(2027, 2, 9))
    cal = calendario(date(2027, 12, 1))          # ya pasaron las de 2027: toca 2028 (Pascua 16 de abril)
    items = {e.titulo: e for e in cal.proximos()}
    assert (items['Carnaval Ayacuchano'].inicio, items['Carnaval Ayacuchano'].fin) == (date(2028, 2, 26), date(2028, 2, 29))
    assert (items['Semana Santa en Ayacucho'].inicio, items['Semana Santa en Ayacucho'].fin) == (date(2028, 4, 9), date(2028, 4, 16))
    assert semana.inicio == pascua(2027) - (pascua(2027) - semana.inicio)


def test_sin_repeticion_se_comporta_como_antes():
    e = evento(repeticion='no', inicio=date(2026, 5, 1), fin=date(2026, 5, 2))
    assert calendario(date(2026, 5, 2), [e]).proximos() == [e]
    assert calendario(date(2026, 5, 3), [e]).proximos() == []


def test_cancelado_no_se_repite_y_finalizado_con_repeticion_sigue_vigente():
    c = evento(estado='cancelado', inicio=date(2026, 5, 1), fin=date(2026, 5, 2))
    assert calendario(date(2026, 6, 1), [c]).proximos() == []
    f = evento(estado='finalizado', inicio=date(2026, 5, 1), fin=date(2026, 5, 2))
    o = calendario(date(2026, 6, 1), [f]).proximos()[0]
    assert o.inicio == date(2027, 5, 1) and o.estado == 'confirmado'


def test_filtro_por_mes_usa_la_ocurrencia():
    cal = calendario(date(2026, 12, 10))
    assert any(e.titulo.startswith('Aniversario de la Batalla') for e in cal.proximos('2027-12'))
    assert not any(e.titulo.startswith('Aniversario de la Batalla') for e in cal.proximos('2027-11'))
    assert [e.titulo for e in cal.proximos('2028-02')] == ['Carnaval Ayacuchano']


def test_http_repeticion_en_lista_publica_y_admin(app):
    admin, anon = cliente(app), TestClient(app, base_url=ORIGIN)
    items = anon.get('/api/v1/eventos').json()['items']
    assert all('repeticion' in i for i in items)
    nuevo = {'titulo': 'Fiesta anual', 'descripcion': 'd', 'lugar_texto': 'Huamanga', 'inicio': '2027-04-12', 'fin': '2027-04-13',
             'repeticion': 'anual'}
    r = admin.post('/api/v1/eventos/admin', json=nuevo, headers=H)
    assert r.status_code == 201 and r.json()['repeticion'] == 'anual'
    eid = r.json()['id']
    # Editar sin enviar repeticion (cliente anterior) la conserva; con valor la cambia.
    sin = {k: v for k, v in nuevo.items() if k != 'repeticion'}
    assert admin.put(f'/api/v1/eventos/admin/{eid}', json=sin, headers=H).json()['repeticion'] == 'anual'
    assert admin.put(f'/api/v1/eventos/admin/{eid}', json={**nuevo, 'repeticion': 'pascua'}, headers=H).json()['repeticion'] == 'pascua'
    guardado = next(e for e in admin.get('/api/v1/eventos/admin').json()['items'] if e['id'] == eid)
    assert guardado['repeticion'] == 'pascua' and guardado['inicio'] == '2027-04-12'


def test_http_repeticion_invalida_da_422(app):
    admin = cliente(app)
    mal = {'titulo': 'Fiesta mala', 'descripcion': 'd', 'lugar_texto': 'Huamanga', 'inicio': '2027-04-12', 'fin': '2027-04-13',
           'repeticion': 'mensual'}
    assert admin.post('/api/v1/eventos/admin', json=mal, headers=H).status_code == 422


def test_evento_que_empieza_en_mas_de_un_anio_aparece():
    e = evento(inicio=date(2029, 6, 1), fin=date(2029, 6, 2))
    assert calendario(date(2026, 12, 10), [e]).proximos()[0].inicio == date(2029, 6, 1)
    p = evento(repeticion='pascua', inicio=date(2029, 2, 10), fin=date(2029, 2, 12))
    assert calendario(date(2026, 12, 10), [p]).proximos()[0].inicio == date(2029, 2, 10)


def test_hoy_por_defecto_es_la_fecha_de_lima(monkeypatch):
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo
    from services.eventos import aplicacion

    class Falso(datetime):
        @classmethod
        def now(cls, tz=None):      # 04:00 UTC del 10-dic = 23:00 del 9-dic en Lima
            return datetime(2026, 12, 10, 4, 0, tzinfo=timezone.utc).astimezone(tz)
    monkeypatch.setattr(aplicacion, 'datetime', Falso)
    assert aplicacion.hoy_lima() == date(2026, 12, 9)
    batalla = Calendario(RepositorioMemoria(EVENTOS_DEMO)).proximos()
    assert next(e for e in batalla if e.titulo.startswith('Aniversario de la Batalla')).inicio == date(2026, 12, 9)
