"""Guías: identificación obligatoria desde el inicio (nombre completo, carné, RUC, certificado, número), todo privado,
ficha oculta si queda incompleta, y los ajustes de la revisión (enlace del Plan Guía, reseñas solo de guías, planes sin rubro)."""
from datetime import timedelta
import pytest
from services.publicidad.aplicacion import carne_valido, faltantes_guia
from services.publicidad.dominio import NIVELES_GUIA, NoEncontrada, PermisoDenegado, ReglaPublicidad, ruc_valido
from services.publicidad.presentacion import negocio_json, solicitud_json
from tests.datos_negocio import RUCS, ubic
from tests.test_guia_plan_ficha import Bandeja, Reloj, aprobar_unit, crear, guia, pedir_prueba
from tests.test_guia_plan_ficha import web  # noqa: F401
from tests.test_guia_y_basico import FICHA, H, PDF, aprobar, pedir_guia, plan_id, subir_acred

ACRED = {'carne': 'GT-1234', 'nombre_completo': 'Rosa Huamán Quispe'}


def ruc_con_digito(base10):
    pesos = [5, 4, 3, 2, 7, 6, 5, 4, 3, 2]
    return base10 + str((11 - sum(int(d) * p for d, p in zip(base10, pesos)) % 11) % 10)


def test_carne_se_normaliza_y_valida():
    assert carne_valido(' gt-12 34 ') == 'GT-1234' and carne_valido('ABCD') == 'ABCD'
    for malo in ('', 'ab', 'x' * 21, 'GT_1234', 'GT 12#4', None, 123):
        assert carne_valido(malo) is None


def test_ruc_de_guia_solo_10_o_20_con_digito_verificador():
    pub = crear()
    plan = next(p for p in pub.planes() if p.nivel == 'guia')

    def pedir(ruc, uid, **acred):
        a = pub.subir_acreditacion(uid, PDF)
        return pub.solicitar(uid, 'Rosa', f'Guía {uid}', 'guia', 'Guía', '966', plan.id, acreditacion={'url': a['url'], 'nombre': 'c.pdf', **ACRED, **acred},
                             ficha=dict(FICHA, lugares=['wari']), **{**ubic(1), 'ruc': ruc})
    natural = ruc_con_digito('1012345678')
    assert ruc_valido(natural) and pedir(natural, 'u1').ruc == natural                      # persona natural (10)
    malo = natural[:-1] + str((int(natural[-1]) + 1) % 10)
    with pytest.raises(ReglaPublicidad, match='RUC'):
        pedir(malo, 'u2')                                                                  # dígito verificador malo
    quince = ruc_con_digito('1512345678')
    assert ruc_valido(quince)
    with pytest.raises(ReglaPublicidad, match='10 .*20'):
        pedir(quince, 'u3')                                                                # prefijo 15: válido en general, no para un guía
    with pytest.raises(ReglaPublicidad, match='RUC'):
        pedir('123', 'u4')


def test_identificacion_obligatoria_al_solicitar_lista_lo_que_falta():
    pub = crear()
    plan = next(p for p in pub.planes() if p.nivel == 'guia_prueba')
    a = pub.subir_acreditacion('g1', PDF)
    base = {'url': a['url'], 'nombre': 'c.pdf'}
    with pytest.raises(ReglaPublicidad) as e:
        pub.solicitar('g1', 'Rosa', 'Guía', 'guia', 'Guía', '966', plan.id, acreditacion=base, ficha={'apodo': 'X', 'servicios': ['arqueologia']}, **{**ubic(0), 'ruc': ''})
    for dato in ('nombre completo', 'carné', 'RUC', 'experiencia', '«Mi plus»', 'lugar', 'celular', 'años'):
        assert dato in str(e.value)                                                        # la lista completa de lo que falta
    with pytest.raises(ReglaPublicidad, match='certificado'):
        pub.solicitar('g1', 'Rosa', 'Guía', 'guia', 'Guía', '966', plan.id, ficha=dict(FICHA, lugares=['wari']), **ubic(0))
    for malo in ({'carne': 'a#'}, {'nombre_completo': 'Ro'}):
        with pytest.raises(ReglaPublicidad):
            pub.solicitar('g1', 'Rosa', 'Guía', 'guia', 'Guía', '966', plan.id, acreditacion={**base, **ACRED, **malo}, ficha=dict(FICHA, lugares=['wari']), **ubic(0))
    assert pub.mis_solicitudes('g1') == []                                                 # nada se guardó ni se activó


def test_identificacion_es_privada_y_el_admin_la_edita():
    reloj = Reloj()
    pub = crear(reloj)
    s = aprobar_unit(pub, pedir_prueba(pub))
    publico = negocio_json(s, pub, True)
    texto = str(publico)
    assert 'ruc' not in publico and s.ruc not in texto and 'GT-1234' not in texto and 'Huamán Quispe' not in texto and 'acred-' not in texto
    assert 'acreditacion' not in publico
    dueno = solicitud_json(s, pub)
    assert dueno['acreditacion']['carne'] == 'GT-1234' and dueno['acreditacion']['nombre_completo'] == 'Rosa Huamán Quispe' and dueno['ruc'] == s.ruc
    with pytest.raises(PermisoDenegado):
        pub.cambiar_ficha(s.id, dict(s.ficha), usuario_id='g1', carne='ZZ-9999')           # el dueño no se cambia su identificación
    nuevo_ruc = ruc_con_digito('1012345678')
    t = pub.cambiar_ficha(s.id, dict(s.ficha), admin_id='adm', carne='zz-9999', ruc=nuevo_ruc, nombre_completo='Rosa Huamán Quispe de Pérez')
    assert (t.acreditacion['carne'], t.ruc, t.acreditacion['nombre_completo']) == ('ZZ-9999', nuevo_ruc, 'Rosa Huamán Quispe de Pérez')
    with pytest.raises(ReglaPublicidad):
        pub.cambiar_ficha(s.id, dict(s.ficha), admin_id='adm', carne='#')
    with pytest.raises(ReglaPublicidad):
        pub.cambiar_ficha(s.id, dict(s.ficha), admin_id='adm', ruc=RUCS[3][:-1] + '0')
    assert pub.repo.solicitud(s.id).acreditacion['carne'] == 'ZZ-9999'                      # lo inválido no cambió nada


def test_http_identificacion_privada_y_visible_para_el_admin(web):  # noqa: F811
    admin, viajero, anon = web
    a = subir_acred(viajero).json()
    base = {'url': a['url'], 'nombre': 'c.pdf'}
    r = pedir_guia(viajero, {**base, **ACRED, 'carne': 'a'})
    assert r.status_code == 422
    r = pedir_guia(viajero, {**base, 'carne': 'GT-1234'})
    assert r.status_code == 422 and 'nombre completo' in r.json()['detail']
    r = pedir_guia(viajero, {**base, 'nombre_completo': 'Rosa Huamán Quispe'})
    assert r.status_code == 422 and 'carné' in r.json()['detail']
    malo = RUCS[0][:-1] + str((int(RUCS[0][-1]) + 1) % 10)
    assert pedir_guia(viajero, {**base, **ACRED}, ruc=malo).status_code == 422
    s = pedir_guia(viajero, {**base, **ACRED})
    assert s.status_code == 201 and s.json()['acreditacion']['carne'] == 'GT-1234'
    s = s.json()
    assert aprobar(admin, s).status_code == 200
    fila = [x for x in admin.get('/api/v1/publicidad/admin/solicitudes').json()['items'] if x['id'] == s['id']][0]
    assert fila['ruc'] == RUCS[0] and fila['acreditacion']['carne'] == 'GT-1234' and fila['acreditacion']['nombre_completo'] == 'Rosa Huamán Quispe'
    publico = anon.get('/api/v1/publicidad/directorio?rubro=guia').text
    for secreto in (RUCS[0], 'GT-1234', 'Huamán Quispe', 'acred-', 'nombre_completo', 'carne'):
        assert secreto not in publico
    editado = admin.put(f"/api/v1/publicidad/admin/solicitudes/{s['id']}/ficha", json={'ficha': FICHA, 'carne': 'ab-555', 'nombre_completo': 'Otro Nombre Completo'}, headers=H)
    assert editado.status_code == 200 and editado.json()['acreditacion']['carne'] == 'AB-555'
    assert viajero.put(f"/api/v1/publicidad/mis-solicitudes/{s['id']}/ficha", json={'ficha': FICHA, 'carne': 'ZZ-0000'}, headers=H).status_code == 403


def test_ficha_incompleta_se_oculta_y_avisa_sin_borrar_nada():
    reloj, bandeja = Reloj(), Bandeja()
    pub = crear(reloj)
    pub.notificador = bandeja
    s = guia(pub)
    assert [x.id for x in pub.directorio('guia')] == [s.id] and pub.guia_acreditado('g1')
    viejo = pub.repo.solicitud(s.id)                                                      # un guía anterior a la regla: sin carné ni nombre
    viejo.acreditacion = {k: v for k, v in viejo.acreditacion.items() if k not in ('carne', 'nombre_completo')}
    pub.repo.guardar_solicitud(viejo)
    assert pub.directorio('guia') == [] and pub.guia_acreditado('g1') is None
    with pytest.raises(NoEncontrada):
        pub.resenas(s.id)
    assert pub.repo.solicitud(s.id).ficha['apodo'] == FICHA['apodo']                       # nada se borró
    pub.procesar_vencimientos()
    pub.procesar_vencimientos()                                                           # idempotente
    avisos = [e for e in bandeja.enviados if e[1] == 'ficha_incompleta']
    assert len(avisos) == 1 and 'carné' in avisos[0][3] and 'nombre completo' in avisos[0][3]
    pub.cambiar_ficha(s.id, dict(viejo.ficha), admin_id='adm', carne='GT-1234', nombre_completo='Rosa Huamán Quispe')
    assert [x.id for x in pub.directorio('guia')] == [s.id] and pub.guia_acreditado('g1')
    assert faltantes_guia(pub.repo.solicitud(s.id)) == []


def test_no_se_aprueba_un_guia_sin_identificacion_completa():
    pub = crear()
    s = pedir_prueba(pub)
    s.acreditacion = {k: v for k, v in s.acreditacion.items() if k != 'carne'}
    pub.repo.guardar_solicitud(s)
    with pytest.raises(ReglaPublicidad, match='carné'):
        aprobar_unit(pub, s)
    assert pub.repo.solicitud(s.id).estado == 'pendiente'


def test_ficha_completa_es_obligatoria_tambien_en_el_plan_guia():
    pub = crear()
    s = guia(pub)
    for quitar, texto in (('plus', 'Mi plus'), ('experiencia', 'experiencia'), ('anios', 'años'), ('lugares', 'lugar'), ('apodo', 'apodo'), ('numero', 'celular')):
        mala = {k: v for k, v in s.ficha.items() if k != quitar}
        with pytest.raises(ReglaPublicidad, match=texto):
            pub.cambiar_ficha(s.id, mala, usuario_id='g1')
    t = pub.cambiar_ficha(s.id, {**s.ficha, 'libro': {'titulo': 'Mi libro'}}, usuario_id='g1')   # lo extra sigue siendo opcional
    assert t.ficha['libro']['titulo'] == 'Mi libro'


def test_cambiar_ficha_valida_todo_antes_de_asignar_y_la_prueba_no_guarda_lo_bloqueado():
    pub = crear()
    s = aprobar_unit(pub, pedir_prueba(pub))
    antes = dict(pub.repo.solicitud(s.id).ficha)
    for ficha, kw in (({**FICHA, 'lugares': ['wari'], 'libro': {'titulo': 'L'}}, {}), ({**FICHA, 'lugares': ['wari']}, {'enlace': 'https://x.pe'}),
                      ({**FICHA, 'lugares': ['wari']}, {'fotos': ['/api/v1/publicidad/fotos/' + 'a' * 32 + '.jpg']}),
                      ({**FICHA, 'lugares': ['wari'], 'local': {'lat': -13.1, 'lon': -74.2, 'direccion': 'Jr. Lima'}}, {})):
        with pytest.raises(ReglaPublicidad):
            pub.cambiar_ficha(s.id, ficha, usuario_id='g1', **kw)
    # Atomicidad: una foto inválida no deja pasar el apodo nuevo
    with pytest.raises(ReglaPublicidad):
        pub.cambiar_ficha(s.id, {**antes, 'apodo': 'Otro'}, admin_id='adm', fotos=['mala'])
    assert pub.repo.solicitud(s.id).ficha['apodo'] == antes['apodo']
    t = pub.cambiar_ficha(s.id, {**antes, 'apodo': 'Nuevo apodo'}, usuario_id='g1', enlace='')   # sin cambios en lo bloqueado: se guarda
    assert t.ficha['apodo'] == 'Nuevo apodo' and t.ficha['prueba_en']


def test_direccion_del_local_minimo_3_caracteres():
    pub = crear()
    s = guia(pub)
    with pytest.raises(ReglaPublicidad, match='3 caracteres'):
        pub.cambiar_ficha(s.id, {**s.ficha, 'local': {'lat': -13.16, 'lon': -74.22, 'direccion': 'Jr'}}, usuario_id='g1')
    t = pub.cambiar_ficha(s.id, {**s.ficha, 'local': {'lat': -13.16, 'lon': -74.22, 'direccion': 'Jr.'}}, usuario_id='g1')
    assert t.ficha['local']['direccion'] == 'Jr.'


def test_resenas_solo_de_guias_y_el_nombre_se_guarda_solo_en_ellas():
    pub = crear()
    g = guia(pub)
    pub.calificar('v1', g.id, 5, 'Excelente guía')
    assert pub.resenas(g.id)['items'][0]['autor'] == 'Qori'                                # el nombre público de Comunidad
    plus = next(p for p in pub.planes() if p.nivel == 'plus')
    r = pub.solicitar('dueno', 'Ana', 'Hotel Plus', 'hospedaje', 'Hotel', '966', plus.id, **ubic(2))
    r.estado, r.inicio, r.fin, r.pago = 'aprobada', pub.reloj(), pub.reloj() + timedelta(days=30), 'registrado'
    pub.repo.guardar_solicitud(r)
    pub.calificar('v1', r.id, 4, 'se ignora', 'Nombre Real')
    with pytest.raises(NoEncontrada):
        pub.resenas(r.id)                                                                  # las reseñas con nombre son solo de guías
    assert [i[4] for i in pub.repo.resenas_recientes(r.id, 5)] == [None]                    # las estrellas de otros servicios siguen anónimas


def test_http_enlace_del_plan_guia_sale_en_la_ficha_publica_y_planes_sin_rubro(web):  # noqa: F811
    admin, viajero, anon = web
    a = subir_acred(viajero).json()
    s = pedir_guia(viajero, {'url': a['url'], 'nombre': 'c.pdf', **ACRED}, enlace='https://guia.example.pe/servicios').json()
    assert aprobar(admin, s).status_code == 200
    item = anon.get('/api/v1/publicidad/directorio?rubro=guia').json()['items'][0]
    assert item['nivel'] == 'guia' and item['enlace'] == 'https://guia.example.pe/servicios' and 'ruc' not in item
    assert [p['nivel'] for p in viajero.get('/api/v1/publicidad/planes').json()['planes']] == ['basico', 'plus', 'premium']
    assert all(p['nivel'] in NIVELES_GUIA for p in viajero.get('/api/v1/publicidad/planes?rubro=guia').json()['planes'])
    assert plan_id(viajero, 'guia')
    resto = anon.get(f"/api/v1/publicidad/negocios/{s['id']}/resenas")
    assert resto.status_code == 200
    assert anon.get('/api/v1/publicidad/negocios/no-existe/resenas').status_code == 404
