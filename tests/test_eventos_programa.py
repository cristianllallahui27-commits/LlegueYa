"""Calendario: breve historia y programa por día de las fiestas de varios días."""
from datetime import date
import pytest
from fastapi.testclient import TestClient
from services.eventos.dominio import DiaPrograma, Evento
from tests.test_administracion import H, ORIGIN, app, cliente  # noqa: F401  (fixture app)


def evento(**extra):
    base = dict(id='x', titulo='Fiesta', descripcion='Resumen', lugar_texto='Huamanga', lugar_slug=None,
                inicio=date(2027, 4, 12), fin=date(2027, 4, 15), estado='confirmado', fecha_referencial=False, fuente='f', fuente_url='')
    return Evento(**{**base, **extra})


def test_dominio_sin_historia_ni_programa_es_compatible():
    e = evento()
    assert e.historia == '' and e.programa == ()


def test_dominio_programa_valido_se_ordena_y_limpia():
    e = evento(historia='  Origen de la fiesta. ', programa=[
        {'dia': date(2027, 4, 14), 'titulo': ' Procesión ', 'detalle': ' Sale del templo. '},
        DiaPrograma(date(2027, 4, 12), 'Víspera')])
    assert e.historia == 'Origen de la fiesta.'
    assert [d.dia.day for d in e.programa] == [12, 14]
    assert e.programa[1].titulo == 'Procesión' and e.programa[1].detalle == 'Sale del templo.'


@pytest.mark.parametrize('programa, texto', [
    ([{'dia': date(2027, 4, 16), 'titulo': 'Fuera'}], 'fuera de las fechas'),
    ([{'dia': date(2027, 4, 11), 'titulo': 'Antes'}], 'fuera de las fechas'),
    ([{'dia': date(2027, 4, 12), 'titulo': 'A'}, {'dia': date(2027, 4, 12), 'titulo': 'B'}], 'repetido'),
    ([{'dia': date(2027, 4, 12), 'titulo': ''}], 'necesita un título'),
    ([{'dia': date(2027, 4, 12), 'titulo': 'x' * 81}], 'título'),
    ([{'dia': date(2027, 4, 12), 'titulo': 'A', 'detalle': 'x' * 401}], 'hasta 400'),
])
def test_dominio_programa_invalido(programa, texto):
    with pytest.raises(ValueError, match=texto):
        evento(programa=programa)


def test_dominio_historia_y_dias_maximos():
    with pytest.raises(ValueError, match='1200'):
        evento(historia='x' * 1201)
    largo = [{'dia': date.fromordinal(date(2027, 5, 1).toordinal() + i), 'titulo': f'Día {i + 1}'} for i in range(32)]
    with pytest.raises(ValueError, match='31'):
        evento(inicio=date(2027, 5, 1), fin=date(2027, 6, 5), programa=largo)
    assert len(evento(inicio=date(2027, 5, 1), fin=date(2027, 6, 5), programa=largo[:31]).programa) == 31


def test_http_programa_crear_editar_y_compatibilidad(app):
    admin, anon = cliente(app), TestClient(app, base_url=ORIGIN)
    nuevo = {'titulo': 'Fiesta de prueba', 'descripcion': 'Se baila y se come.', 'lugar_texto': 'Huamanga',
             'inicio': '2027-04-12', 'fin': '2027-04-15', 'historia': 'Nació en la colonia.',
             'programa': [{'dia': '2027-04-13', 'titulo': 'Procesión', 'detalle': 'Calles del centro.'},
                          {'dia': '2027-04-12', 'titulo': 'Víspera', 'detalle': ''}]}
    r = admin.post('/api/v1/eventos/admin', json=nuevo, headers=H)
    assert r.status_code == 201
    j = r.json()
    eid = j['id']
    assert j['historia'] == 'Nació en la colonia.'
    assert [d['dia'] for d in j['programa']] == ['2027-04-12', '2027-04-13']
    assert j['programa'][1] == {'dia': '2027-04-13', 'titulo': 'Procesión', 'detalle': 'Calles del centro.'}
    publico = next(e for e in anon.get('/api/v1/eventos').json()['items'] if e['id'] == eid)
    assert publico['programa'] == j['programa']
    # Editar sin enviar historia/programa (cliente anterior): se conservan.
    sin = {k: v for k, v in nuevo.items() if k not in ('historia', 'programa')}
    r = admin.put(f'/api/v1/eventos/admin/{eid}', json={**sin, 'descripcion': 'Otro resumen'}, headers=H)
    assert r.status_code == 200 and r.json()['historia'] == 'Nació en la colonia.' and len(r.json()['programa']) == 2
    # Acortar las fechas deja el día 13 fuera: se rechaza con mensaje claro.
    r = admin.put(f'/api/v1/eventos/admin/{eid}', json={**nuevo, 'fin': '2027-04-12'}, headers=H)
    assert r.status_code == 422 and 'fuera de las fechas' in r.json()['detail']
    # Programa repetido o con texto demasiado largo.
    rep = [{'dia': '2027-04-12', 'titulo': 'A'}, {'dia': '2027-04-12', 'titulo': 'B'}]
    assert admin.put(f'/api/v1/eventos/admin/{eid}', json={**nuevo, 'programa': rep}, headers=H).status_code == 422
    assert admin.put(f'/api/v1/eventos/admin/{eid}', json={**nuevo, 'historia': 'x' * 1201}, headers=H).status_code == 422
    # Vaciar el programa enviando una lista vacía.
    r = admin.put(f'/api/v1/eventos/admin/{eid}', json={**nuevo, 'historia': '', 'programa': []}, headers=H)
    assert r.status_code == 200 and r.json()['programa'] == [] and r.json()['historia'] == ''
    # Evento nuevo sin programa: compatible.
    r = admin.post('/api/v1/eventos/admin', json=sin, headers=H)
    assert r.status_code == 201 and r.json()['programa'] == [] and r.json()['historia'] == ''
