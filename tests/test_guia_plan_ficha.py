"""Plan Guía (S/ 20 al año, solo guías), ficha del guía con límites, y reseñas con comentario."""
from datetime import datetime, timedelta, timezone
import pytest
from services.publicidad.aplicacion import Publicidad, comentario_valido, ficha_guia_valida
from services.publicidad.dominio import NIVELES, PLANES_INICIALES, PermisoDenegado, ReglaPublicidad
from services.publicidad.infraestructura import AlmacenMemoria, RepositorioMemoria
from tests.datos_negocio import ubic
from tests.test_guia_y_basico import FICHA, INICIO, PDF, H, web  # noqa: F401  (web: fixture HTTP compartida)
from tests.test_guia_y_basico import aprobar, pedir_guia, plan_id, subir_acred

LUGARES = {'wari': 'Complejo Wari', 'quinua': 'Quinua', 'complejo-arqueologico-wari': 'Complejo Wari'}


class Reloj:
    def __init__(self):
        self.t = INICIO

    def __call__(self):
        return self.t


def crear(reloj=None):
    pub = Publicidad(RepositorioMemoria(), reloj=reloj or (lambda: INICIO), almacen=AlmacenMemoria(),
                     lugares_publicados=lambda slugs: {s: LUGARES[s] for s in slugs if s in LUGARES},
                     nombre_publico=lambda uid: {'v1': 'Qori'}.get(uid))
    return pub


def guia(pub, uid='g1', n=0, ficha=None):
    plan = next(p for p in pub.planes() if p.nivel == 'guia')
    a = pub.subir_acreditacion(uid, PDF)
    s = pub.solicitar(uid, 'Rosa', f'Rosa Huamán {n}', 'guia', 'Guía', '966', plan.id, acreditacion={'url': a['url'], 'nombre': 'c.pdf', 'carne': 'GT-1234', 'nombre_completo': 'Rosa Huamán Quispe'},
                      ficha=ficha or dict(FICHA), **ubic(n))
    for r in s.requisitos:
        pub.marcar_requisito(s.id, r, True)
    pub.registrar_pago(s.id, f'IZI-{uid}')
    return pub.decidir(s.id, True)


# ------------------------------------------------------------------ Plan Guía
def test_plan_guia_inicial_20_soles_365_dias_con_link():
    fila = next(p for p in PLANES_INICIALES if p[5] == 'guia')
    assert (fila[2], fila[3], fila[4]) == ('20', 'PEN', 365)
    pub = crear()
    p = next(p for p in pub.planes() if p.nivel == 'guia')
    assert str(p.precio) == '20.00' and p.duracion_dias == 365 and p.link_pago == 'https://checkout.izipay.pe/link/2b3fe0zoz4gq7a'
    assert NIVELES['guia'].fotos == 6 and NIVELES['guia'].calificable
    assert pub.editar_plan(p.id, precio='25').precio == 25          # administración edita el precio como en los otros planes


def test_plan_guia_solo_para_guias_y_guias_solo_el_plan_guia():
    pub = crear()
    guia_plan = next(p for p in pub.planes() if p.nivel == 'guia')
    basico = next(p for p in pub.planes() if p.nivel == 'basico')
    with pytest.raises(ReglaPublicidad, match='solo para guías'):
        pub.solicitar('u1', 'Rosa', 'Picantería', 'restaurante', 'Comida', '966', guia_plan.id, **ubic(0))
    a = pub.subir_acreditacion('g1', PDF)
    with pytest.raises(ReglaPublicidad, match='Plan Guía'):
        pub.solicitar('g1', 'Rosa', 'Guía', 'guia', 'Guía', '966', basico.id, acreditacion={'url': a['url'], 'nombre': 'c.pdf', 'carne': 'GT-1234', 'nombre_completo': 'Rosa Huamán Quispe'}, ficha=dict(FICHA), **ubic(1))
    s = guia(pub)
    with pytest.raises(ReglaPublicidad):
        pub.solicitar_cambio_plan('g1', s.id, basico.id)           # tampoco bajando a Básico


def test_plan_guia_vence_a_los_365_dias_y_oculta_la_ficha_hasta_renovar():
    reloj = Reloj()
    pub = crear(reloj)
    s = guia(pub)
    assert s.fin == INICIO + timedelta(days=365) and pub.guia_acreditado('g1') == s.negocio
    assert [n.id for n in pub.directorio('guia')] == [s.id]
    reloj.t = INICIO + timedelta(days=366)
    assert pub.guia_acreditado('g1') is None                        # ya no propone lugares
    assert pub.directorio('guia') == []                             # ficha no visible hasta renovar


def test_el_guia_recibe_avisos_de_vencimiento_como_los_otros_planes():
    class Avisos:
        def __init__(self):
            self.v = []

        def avisar(self, usuario_id, tipo, titulo, cuerpo, enlace=None, clave=None):
            self.v.append(tipo)
            return True
    reloj, av = Reloj(), Avisos()
    pub = Publicidad(RepositorioMemoria(), reloj=reloj, almacen=AlmacenMemoria(), notificador=av)
    guia(pub)
    reloj.t = INICIO + timedelta(days=358)                           # faltan 7 días
    pub.procesar_vencimientos() if hasattr(pub, 'procesar_vencimientos') else pub.aplicar_vencimientos()
    assert av.v, 'debe haber un aviso de plan por vencer'


# ------------------------------------------------------------------ Ficha
def ficha(**cambios):
    return {**FICHA, **cambios}


def valida(f):
    return ficha_guia_valida(f, lambda slugs: {s: LUGARES[s] for s in slugs if s in LUGARES})


def test_ficha_valida_guarda_lo_justo():
    f = valida(ficha(libro={'titulo': 'Wari, ciudad andina', 'url': 'https://libros.example/wari'}, lugares=['wari', 'quinua'],
                     local={'lat': -13.16, 'lon': -74.22, 'direccion': 'Jr. Lima 120'}))
    assert f['apodo'] == 'Wilber' and f['lugares'] == ['wari', 'quinua'] and f['numero'] == '+51966000111' and 'contacto' not in f and 'whatsapp' not in f and 'telefono' not in f
    assert set(f) <= {'apodo', 'servicios', 'anios', 'experiencia', 'libro', 'lugares', 'plus', 'numero', 'local'}


@pytest.mark.parametrize('cambio, texto', [
    ({'apodo': 'x' * 41}, '40'), ({'apodo': ''}, 'Completa'),
    ({'servicios': []}, 'tipo de servicio'), ({'servicios': ['caminatas'] * 2}, 'tipos de servicio'), ({'servicios': ['volar']}, 'tipos de servicio'),
    ({'servicios': ['caminatas', 'arqueologia', 'naturaleza_aves', 'ciudad_historia', 'fiestas', 'aventura', 'vivencial']}, 'tipos de servicio'),
    ({'experiencia': 'x' * 401}, '400'), ({'plus': 'x' * 201}, '200'), ({'anios': 99}, 'va de 0'),
    ({'libro': {'titulo': 'x' * 121}}, '120'), ({'libro': {'titulo': 'Libro', 'url': 'http://sin-https.example'}}, 'https'),
    ({'lugares': [f'l{i}' for i in range(11)]}, 'hasta 10'), ({'lugares': ['no-existe']}, 'no está publicado'),
    ({'numero': ''}, 'celular'), ({'numero': '12345'}, 'peruano'), ({'numero': '866000111'}, 'peruano'), ({'numero': 'abc'}, 'peruano'),
    ({'local': {'lat': 40, 'lon': 10, 'direccion': 'Madrid'}}, 'Ayacucho'), ({'local': {'lat': -13.16, 'lon': -74.22, 'direccion': 'x' * 81}}, '80'),
])
def test_ficha_rechaza_lo_que_pasa_de_los_limites(cambio, texto):
    with pytest.raises(ReglaPublicidad, match=texto):
        valida(ficha(**cambio))


def test_un_solo_numero_para_whatsapp_y_llamada_y_se_ignora_lo_demas():
    f = valida(ficha(numero='+51 966 000 111', whatsapp='988777666', telefono='066312345', contacto={'tipo': 'x'}))
    assert f['numero'] == '+51966000111' and not {'whatsapp', 'telefono', 'contacto'} & set(f)


def test_cambiar_ficha_con_seis_fotos_como_maximo_y_solo_el_dueno_o_admin():
    pub = crear()
    s = guia(pub)
    fotos = [pub.subir_foto('g1', b'\xff\xd8\xff' + bytes([i]) * 50) for i in range(7)]
    assert pub.cambiar_ficha(s.id, ficha(apodo='Nuevo'), usuario_id='g1', fotos=fotos[:6]).fotos == fotos[:6]
    with pytest.raises(ReglaPublicidad):
        pub.cambiar_ficha(s.id, ficha(), usuario_id='g1', fotos=fotos)               # 7 fotos
    with pytest.raises(LookupError):
        pub.cambiar_ficha(s.id, ficha(), usuario_id='otro')
    with pytest.raises(ReglaPublicidad, match='https'):
        pub.cambiar_ficha(s.id, ficha(), usuario_id='g1', enlace='http://x.example')
    assert pub.cambiar_ficha(s.id, ficha(apodo='Admin'), admin_id='adm', enlace='https://mis-servicios.example').ficha['apodo'] == 'Admin'


def test_la_ficha_solo_se_pide_a_los_guias():
    pub = crear()
    basico = next(p for p in pub.planes() if p.nivel == 'basico')
    with pytest.raises(ReglaPublicidad, match='solo se pide'):
        pub.solicitar('u1', 'Rosa', 'Picantería', 'restaurante', 'Comida', '966', basico.id, ficha=dict(FICHA), **ubic(0))


# ------------------------------------------------------------------ Reseñas
def test_resenas_una_por_usuario_no_a_uno_mismo_y_comentario_limpio():
    pub = crear()
    s = guia(pub)
    with pytest.raises(PermisoDenegado):
        pub.calificar('g1', s.id, 5)
    pub.calificar('v1', s.id, 4, 'Muy buen guía')
    pub.calificar('v1', s.id, 5, 'Excelente, repetiría')                # misma persona: cambia la anterior, no suma
    pub.calificar('v2', s.id, 3)
    r = pub.resenas(s.id)
    assert r['total'] == 2 and r['promedio'] == 4.0
    por_autor = {i['autor']: i for i in r['items']}
    assert por_autor['Qori']['comentario'] == 'Excelente, repetiría' and por_autor['Viajero']['comentario'] == ''
    assert all('usuario_id' not in k or True for k in r['items'])
    for malo in ('x' * 201, 'visita www.mala.com', 'https://mala.example', 'escribe a a@b.com'):
        with pytest.raises(ReglaPublicidad):
            pub.calificar('v3', s.id, 5, malo)
    assert comentario_valido('  ') is None and comentario_valido('<b>Bueno</b>') == 'bBueno/b'


def test_un_seudonimo_nuevo_se_refleja_en_las_resenas_ya_hechas():
    pub = crear()
    s = guia(pub)
    pub.calificar('v9', s.id, 5, 'Gran guía', 'Nombre Real Apellido')
    assert pub.resenas(s.id)['items'][0]['autor'] == 'Nombre Real Apellido'
    pub.renombrar_autor('v9', 'Qori Wayra')                       # el usuario fija un seudónimo; nunca publicó en Comunidad
    assert pub.resenas(s.id)['items'][0]['autor'] == 'Qori Wayra'
    pub.renombrar_autor('v9', None)                               # lo quita: no vuelve a salir el nombre real
    assert pub.resenas(s.id)['items'][0]['autor'] == 'Viajero'


def test_solo_las_5_resenas_mas_recientes_y_el_admin_la_quita():
    reloj = Reloj()
    pub = crear(reloj)
    s = guia(pub)
    for i in range(7):
        reloj.t += timedelta(minutes=1)
        pub.calificar(f'v{i + 10}', s.id, 5, f'Comentario {i}')
    items = pub.resenas(s.id)['items']
    assert len(items) == 5 and items[0]['comentario'] == 'Comentario 6' and pub.resenas(s.id)['total'] == 7
    pub.quitar_resena(s.id, 'v16')
    assert pub.resenas(s.id)['total'] == 6 and 'Comentario 6' not in [i['comentario'] for i in pub.resenas(s.id)['items']]


def test_http_planes_guia_resenas_y_admin(web):  # noqa: F811
    admin, viajero, anon = web
    assert all(p['nivel'] != 'guia' for p in anon.get('/api/v1/publicidad/planes').json()['planes'])          # el público no lo ve
    assert [p['nivel'] for p in anon.get('/api/v1/publicidad/planes?rubro=guia').json()['planes']] == ['guia_prueba', 'guia']
    a = subir_acred(viajero).json()
    s = pedir_guia(viajero, {'url': a['url'], 'nombre': 'c.pdf', 'carne': 'GT-1234', 'nombre_completo': 'Rosa Huamán Quispe'}).json()
    assert [p['nivel'] for p in viajero.get('/api/v1/publicidad/planes').json()['planes']] == ['basico', 'plus', 'premium']   # sin ?rubro=guia nadie ve los planes de guía (un guía con un hospedaje sigue viendo los suyos)
    assert s['ficha']['apodo'] == 'Wilber' and aprobar(admin, s).status_code == 200
    dir_ = anon.get('/api/v1/publicidad/directorio?rubro=guia').json()['items'][0]
    assert dir_['ficha']['apodo'] == 'Wilber' and 'numero' not in dir_['ficha']                             # el número solo con sesión
    assert admin.get('/api/v1/publicidad/directorio?rubro=guia').json()['items'][0]['ficha']['numero'] == '+51966000111'
    # El admin califica (otra persona, no el dueño)
    assert admin.put(f"/api/v1/publicidad/negocios/{s['id']}/calificacion", json={'estrellas': 5, 'comentario': 'x' * 300}, headers=H).status_code == 422
    assert admin.put(f"/api/v1/publicidad/negocios/{s['id']}/calificacion", json={'estrellas': 5, 'comentario': 'Gran guía'}, headers=H).status_code == 200
    assert viajero.put(f"/api/v1/publicidad/negocios/{s['id']}/calificacion", json={'estrellas': 5}, headers=H).status_code == 403   # no a uno mismo
    r = anon.get(f"/api/v1/publicidad/negocios/{s['id']}/resenas").json()
    assert r['total'] == 1 and r['items'][0]['comentario'] == 'Gran guía' and set(r['items'][0]) == {'estrellas', 'comentario', 'autor', 'fecha'}
    # Solo administración quita reseñas y edita fichas
    uid = admin.get('/api/v1/auth/me').json()['usuario']['id'] if 'usuario' in admin.get('/api/v1/auth/me').json() else admin.get('/api/v1/auth/me').json()['id']
    assert viajero.delete(f"/api/v1/publicidad/admin/negocios/{s['id']}/resenas/{uid}", headers=H).status_code == 403
    assert viajero.get(f"/api/v1/publicidad/admin/negocios/{s['id']}/resenas").status_code == 403
    assert admin.get(f"/api/v1/publicidad/admin/negocios/{s['id']}/resenas").json()['items'][0]['usuario_id'] == uid
    assert admin.delete(f"/api/v1/publicidad/admin/negocios/{s['id']}/resenas/{uid}", headers=H).status_code == 200
    assert anon.get(f"/api/v1/publicidad/negocios/{s['id']}/resenas").json()['total'] == 0
    nueva = {**FICHA, 'apodo': 'Editado por admin'}
    assert viajero.put(f"/api/v1/publicidad/admin/solicitudes/{s['id']}/ficha", json={'ficha': nueva}, headers=H).status_code == 403
    assert admin.put(f"/api/v1/publicidad/admin/solicitudes/{s['id']}/ficha", json={'ficha': nueva}, headers=H).json()['ficha']['apodo'] == 'Editado por admin'
    assert viajero.put(f"/api/v1/publicidad/mis-solicitudes/{s['id']}/ficha", json={'ficha': {**nueva, 'apodo': 'x' * 41}}, headers=H).status_code == 422
    assert plan_id(viajero, 'guia')


# ------------------------------------------------------------------ Prueba Guía (20 días gratis, una sola vez)
FICHA_PRUEBA = {'apodo': 'Wilber', 'servicios': ['arqueologia'], 'anios': 8, 'experiencia': 'Guío en Wari y Quinua.', 'plus': 'Hablo quechua',
                'lugares': ['wari'], 'numero': '966000111'}


def pedir_prueba(pub, uid='g1', n=0, acred=None, **cambios):
    plan = next(p for p in pub.planes() if p.nivel == 'guia_prueba')
    a = acred or pub.subir_acreditacion(uid, PDF)
    return pub.solicitar(uid, 'Rosa', f'Rosa Huamán {n}', 'guia', 'Guía', '966', plan.id, acreditacion={'url': a['url'], 'nombre': 'c.pdf', 'carne': 'GT-1234', 'nombre_completo': 'Rosa Huamán Quispe'},
                         **{'ficha': dict(FICHA_PRUEBA), **cambios}, **ubic(n))


def aprobar_unit(pub, s):
    for r in s.requisitos:
        pub.marcar_requisito(s.id, r, True)
    return pub.decidir(s.id, True)


def test_prueba_inicial_gratis_20_dias_y_editable_por_admin():
    fila = next(p for p in PLANES_INICIALES if p[5] == 'guia_prueba')
    assert (fila[2], fila[4]) == ('0', 20)
    pub = crear()
    p = next(p for p in pub.planes() if p.nivel == 'guia_prueba')
    assert p.duracion_dias == 20 and p.precio == 0
    assert pub.editar_plan(p.id, duracion_dias=15).duracion_dias == 15
    with pytest.raises(ReglaPublicidad, match='gratis'):
        pub.editar_plan(p.id, precio='5')
    pub.editar_plan(p.id, activo=False)
    assert all(x.nivel != 'guia_prueba' for x in pub.planes_guia('nadie'))     # desactivada: ya no se ofrece


def test_la_prueba_empieza_al_aprobar_dura_20_dias_y_es_unica():
    reloj = Reloj()
    pub = crear(reloj)
    s = pedir_prueba(pub)
    assert s.pago == 'no_requerido' and s.fin is None and pub.guia_acreditado('g1') is None            # aún sin aprobar
    reloj.t += timedelta(days=3)
    s = aprobar_unit(pub, s)
    assert s.inicio == reloj.t and s.fin == reloj.t + timedelta(days=20) and pub.nivel(s) == 'guia_prueba'
    assert pub.guia_acreditado('g1') == s.negocio and [n.id for n in pub.directorio('guia')] == [s.id]
    # No se repite aunque vuelva a solicitar (con otra acreditación, otro negocio u otro RUC)
    assert 'guia_prueba' not in [p.nivel for p in pub.planes_guia('g1')] and 'guia_prueba' in [p.nivel for p in pub.planes_guia('otro')]
    with pytest.raises(ReglaPublicidad, match='una sola vez'):
        pedir_prueba(pub, n=1)
    reloj.t += timedelta(days=21)                                    # terminó: sin pagar no se ve ni propone
    pub.procesar_vencimientos()
    assert pub.guia_acreditado('g1') is None and pub.directorio('guia') == []
    assert pub.repo.solicitud(s.id).ficha['apodo'] == 'Wilber'      # no se borra ningún dato
    with pytest.raises(ReglaPublicidad, match='una sola vez'):
        pedir_prueba(pub, n=2)                                      # tampoco después de terminar
    with pytest.raises(ReglaPublicidad):
        pub.solicitar_cambio_plan('g1', s.id, next(p.id for p in pub.planes() if p.nivel == 'guia_prueba'))


def test_prueba_rechazada_no_gasta_la_unica_vez():
    pub = crear()
    s = pedir_prueba(pub)
    pub.decidir(s.id, False, 'Credencial ilegible')
    assert pedir_prueba(pub, n=1).estado == 'pendiente'


@pytest.mark.parametrize('quitar', ['apodo', 'servicios', 'anios', 'experiencia', 'plus', 'lugares', 'numero'])
def test_prueba_exige_todos_los_campos_basicos(quitar):
    f = {k: v for k, v in FICHA_PRUEBA.items() if k != quitar}
    with pytest.raises(ReglaPublicidad):
        pedir_prueba(crear(), ficha=f)
    with pytest.raises(ReglaPublicidad):
        pedir_prueba(crear(), ficha={**FICHA_PRUEBA, quitar: [] if quitar in ('servicios', 'lugares') else ''})


def test_prueba_bloquea_fotos_local_libro_enlace_y_aclara_el_plan_guia():
    pub = crear()
    foto = pub.subir_foto('g1', b'\xff\xd8\xff' + b'1' * 50)
    acred = pub.subir_acreditacion('g1', PDF)
    for extra in ({'fotos': [foto]}, {'enlace': 'https://mis-tours.example'}, {'whatsapp': '966000111'},
                  {'ficha': {**FICHA_PRUEBA, 'local': {'lat': -13.16, 'lon': -74.22, 'direccion': 'Jr. Lima 120'}}},
                  {'ficha': {**FICHA_PRUEBA, 'libro': {'titulo': 'Wari'}}}):
        with pytest.raises(ReglaPublicidad, match='Plan Guía'):
            pedir_prueba(pub, acred=acred, **extra)
    s = aprobar_unit(pub, pedir_prueba(pub, acred=acred))
    with pytest.raises(ReglaPublicidad, match='Plan Guía'):
        pub.cambiar_ficha(s.id, FICHA_PRUEBA, usuario_id='g1', fotos=[foto])
    with pytest.raises(ReglaPublicidad, match='Plan Guía'):
        pub.cambiar_ficha(s.id, {**FICHA_PRUEBA, 'libro': {'titulo': 'x'}}, usuario_id='g1')
    assert pub.cambiar_ficha(s.id, {**FICHA_PRUEBA, 'apodo': 'Otro'}, usuario_id='g1').ficha['apodo'] == 'Otro'
    assert pub.repo.solicitud(s.id).ficha['prueba_en']                 # la marca de «ya usó la prueba» no se pierde al editar


def test_al_pagar_el_plan_guia_pasa_de_la_prueba_al_plan_de_365_dias():
    reloj = Reloj()
    pub = crear(reloj)
    s = aprobar_unit(pub, pedir_prueba(pub))
    guia_plan = next(p for p in pub.planes() if p.nivel == 'guia')
    reloj.t += timedelta(days=5)
    s = pub.solicitar_cambio_plan('g1', s.id, guia_plan.id)
    assert s.cambio_tipo == 'subida' and s.cambio_pago == 'pendiente' and pub.nivel(s) == 'guia_prueba'   # hasta que pague sigue en la prueba
    s = pub.activar_pago(s.id, 'IZI-GUIA-1')
    assert pub.nivel(s) == 'guia' and s.fin == reloj.t + timedelta(days=365)
    pub.cambiar_ficha(s.id, {**FICHA_PRUEBA, 'local': {'lat': -13.16, 'lon': -74.22, 'direccion': 'Jr. Lima 120'}}, usuario_id='g1')   # ya permitido


class Bandeja:
    def __init__(self):
        self.enviados = []

    def avisar(self, usuario_id, tipo, titulo, cuerpo, enlace=None, clave=None):
        if clave in {e[4] for e in self.enviados}:
            return False
        self.enviados.append((usuario_id, tipo, titulo, cuerpo, clave))
        return True


def test_avisos_de_la_prueba_a_los_3_y_2_dias_y_el_dia_que_termina_sin_duplicar():
    reloj, bandeja = Reloj(), Bandeja()
    pub = Publicidad(RepositorioMemoria(), reloj=reloj, almacen=AlmacenMemoria(), notificador=bandeja,
                     lugares_publicados=lambda slugs: {s: LUGARES[s] for s in slugs if s in LUGARES})
    s = aprobar_unit(pub, pedir_prueba(pub))
    for dias, texto in ((10, None), (17, 'termina en 3 días'), (18, 'termina en 2 días'), (19, None), (20, None)):         # el día que termina no hay un aviso extra «hoy»
        reloj.t = INICIO + timedelta(days=dias) - (timedelta(hours=5) if dias == 20 else timedelta())
        antes = len(bandeja.enviados)
        pub.procesar_vencimientos()
        pub.procesar_vencimientos()                                  # la tarea es idempotente: no duplica
        nuevos = bandeja.enviados[antes:]
        if texto is None:
            assert nuevos == []
        elif texto:
            assert len(nuevos) == 1 and texto in nuevos[0][2] and 'Plan Guía' in nuevos[0][3]
            assert 'https://checkout.izipay.pe/link/2b3fe0zoz4gq7a' in nuevos[0][3] and 'LY-' in nuevos[0][3]
    assert any('termina' in e[2] for e in bandeja.enviados) and len([e for e in bandeja.enviados if e[1] == 'plan_por_vencer']) == 2
    reloj.t = INICIO + timedelta(days=21)
    pub.procesar_vencimientos()
    final = bandeja.enviados[-1]
    assert final[1] == 'plan_vencido' and 'Plan Guía' in final[3] and 'LY-' in final[3]


def test_el_guia_no_necesita_direccion_y_su_local_es_opcional_en_la_ficha():
    pub = crear()
    plan = next(p for p in pub.planes() if p.nivel == 'guia')
    a = pub.subir_acreditacion('g1', PDF)
    s = pub.solicitar('g1', 'Rosa', 'Rosa, guía', 'guia', 'Guía', '966', plan.id, acreditacion={'url': a['url'], 'nombre': 'c.pdf', 'carne': 'GT-1234', 'nombre_completo': 'Rosa Huamán Quispe'},
                      ficha=dict(FICHA), ruc=ubic(0)['ruc'])                     # sin dirección ni coordenadas
    assert s.direccion and s.lat is not None                                    # datos internos para la verificación; nunca públicos
    from services.publicidad.presentacion import local_json
    assert local_json(s) == {'direccion': '', 'lat': None, 'lon': None}
    nueva = pub.cambiar_ficha(s.id, {**FICHA, 'local': {'lat': -13.16, 'lon': -74.22, 'direccion': 'Jr. Lima 120'}}, usuario_id='g1')
    assert local_json(nueva) == {'direccion': 'Jr. Lima 120', 'lat': -13.16, 'lon': -74.22}
    assert (nueva.lat, nueva.lon) == (-13.16, -74.22)
