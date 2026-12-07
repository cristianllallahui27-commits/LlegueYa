"""Sin PostgreSQL: el carácter NUL se rechaza con un mensaje (PostgreSQL daría error 500) y el vencimiento reintenta ante un conflicto."""
import copy
from datetime import date, datetime, timedelta, timezone
import pytest
from services.eventos.dominio import Evento
from services.notificaciones.aplicacion import Notificaciones
from services.notificaciones.dominio import ReglaNotificacion
from services.notificaciones.infraestructura import RepositorioMemoria as NotifMemoria
from services.publicidad.aplicacion import Publicidad
from services.publicidad.dominio import ConflictoVersion, ReglaPublicidad
from services.publicidad.infraestructura import AlmacenMemoria, RepositorioMemoria
from tests.datos_negocio import ubic

INICIO = datetime(2026, 12, 1, 15, 0, tzinfo=timezone.utc)


def test_nul_se_rechaza_en_eventos_notificaciones_y_publicidad():
    base = dict(id='1', titulo='Fiesta', descripcion='d', lugar_texto='Plaza', lugar_slug=None, inicio=date(2027, 1, 1), fin=date(2027, 1, 2),
                estado='confirmado', fecha_referencial=False, fuente='f', fuente_url='')
    Evento(**base)
    for campo in ('titulo', 'descripcion', 'lugar_texto', 'fuente'):
        with pytest.raises(ValueError, match='no permitidos'):
            Evento(**{**base, campo: 'a\x00b'})
    with pytest.raises(ValueError, match='no permitidos'):
        Evento(**{**base, 'historia': 'a\x00b'})
    with pytest.raises(ReglaNotificacion):
        Notificaciones(NotifMemoria()).crear('u1', 'x', 'Titulo\x00', 'texto')
    pub = Publicidad(RepositorioMemoria(), almacen=AlmacenMemoria())
    plan = pub.planes()[0]
    with pytest.raises(ReglaPublicidad, match='no es válido'):
        pub.solicitar('u1', 'Dueño', 'Negocio', 'restaurante', 'Hola\x00', '066', plan.id, **ubic(0))


def test_vencer_relee_y_reintenta_si_otro_proceso_cambio_el_negocio():
    class Conflictiva(RepositorioMemoria):
        def __init__(self):
            super().__init__()
            self.fallos = 1

        def solicitud(self, solicitud_id):               # como PostgreSQL: devuelve copias
            return copy.deepcopy(super().solicitud(solicitud_id))

        def guardar_solicitud(self, s):
            if self.fallos and s.fin is None and s.estado == 'aprobada' and s.plan_vencido_id:
                self.fallos -= 1
                # «otro proceso» renovó el negocio justo antes: el vencimiento viejo no debe pisarlo
                actual = self._solicitudes[s.id]
                actual.fin = INICIO + timedelta(days=500)
                raise ConflictoVersion()
            super().guardar_solicitud(s)

    t = [INICIO]
    pub = Publicidad(Conflictiva(), reloj=lambda: t[0], almacen=AlmacenMemoria())
    plus = next(p for p in pub.planes() if p.nivel == 'plus')
    s = pub.solicitar('u1', 'Dueño', 'Negocio', 'restaurante', 'Comida', '066', plus.id, **ubic(0))
    for r in s.requisitos:
        pub.marcar_requisito(s.id, r, True)
    pub.registrar_pago(s.id, 'REF-1')
    s = pub.decidir(s.id, True)
    t[0] = s.fin + timedelta(days=1)
    copia = pub.repo.solicitud(s.id)                               # lo que leyó el cron: vencido
    eventos, _ = pub._vencer(copia)
    assert eventos == [] and copia.fin == INICIO + timedelta(days=500) and pub.repo.solicitud(s.id).plan_vencido_id is None
    # Si el conflicto no se resuelve nunca, se rinde con un mensaje claro en vez de repetir sin fin.
    siempre = Conflictiva()
    siempre.fallos = 99
    pub2 = Publicidad(siempre, reloj=lambda: t[0], almacen=AlmacenMemoria())
    plus2 = next(p for p in pub2.planes() if p.nivel == 'plus')
    s2 = pub2.solicitar('u2', 'Dueño', 'Otro', 'restaurante', 'Comida', '066', plus2.id, **ubic(1))
    for r in s2.requisitos:
        pub2.marcar_requisito(s2.id, r, True)
    pub2.registrar_pago(s2.id, 'REF-2')
    s2 = pub2.decidir(s2.id, True)
    t[0] = s2.fin + timedelta(days=1)

    class SiempreConflicto(Conflictiva):
        def guardar_solicitud(self, s):
            if s.plan_vencido_id:
                raise ConflictoVersion()
            super().guardar_solicitud(s)
    pub2.repo.__class__ = SiempreConflicto
    with pytest.raises(ConflictoVersion):
        pub2._vencer(pub2.repo.solicitud(s2.id))


def test_memoria_guardar_pago_rechaza_referencia_de_otro_pago():
    repo = RepositorioMemoria()
    pub = Publicidad(repo, almacen=AlmacenMemoria())
    plus = next(p for p in pub.planes() if p.nivel == 'plus')
    a = pub.solicitar('u1', 'D', 'Uno', 'restaurante', 'Comida', '066', plus.id, **ubic(0))
    b = pub.solicitar('u2', 'D', 'Dos', 'restaurante', 'Comida', '066', plus.id, **ubic(1))
    repo.guardar_pago('R1', a, 'inicial')
    repo.guardar_pago('R1', a, 'inicial')
    with pytest.raises(ReglaPublicidad, match='ya se usó'):
        repo.guardar_pago('R1', b, 'inicial')
    assert repo.referencia_pago('R1') == (a.id, 'inicial')


def test_planes_en_cache_se_descartan_al_crear_o_editar_un_plan():
    class Contador(RepositorioMemoria):
        lecturas = 0

        def planes(self):
            Contador.lecturas += 1
            return super().planes()
    pub = Publicidad(Contador(), almacen=AlmacenMemoria(), ttl_planes=60)
    assert len(pub.planes()) == 3
    pub.planes(), pub.planes(solo_activos=False)
    assert Contador.lecturas == 1                                  # una sola lectura mientras la caché vale
    nuevo = pub.crear_plan('Extra', '', '5', 10, nivel='plus')
    assert len(pub.planes()) == 4 and Contador.lecturas == 2
    pub.editar_plan(nuevo.id, activo=False)
    assert len(pub.planes()) == 3


def test_plan_creado_por_otro_proceso_se_lee_de_la_base_aunque_no_este_en_cache():
    repo = RepositorioMemoria()
    pub = Publicidad(repo, almacen=AlmacenMemoria(), ttl_planes=60)
    assert len(pub.planes()) == 3                                  # la caché ya está llena
    from services.publicidad.dominio import Plan
    from decimal import Decimal
    repo.guardar_plan(Plan('otro-proceso', 'Nuevo', '', Decimal('9'), 30, nivel='plus'))   # lo creó OTRO proceso
    assert pub._pl('otro-proceso').nombre == 'Nuevo'              # se relee en vez de decir que no existe
    assert pub._pl('otro-proceso') is pub._pl('otro-proceso') and pub._pl('no-existe') is None
