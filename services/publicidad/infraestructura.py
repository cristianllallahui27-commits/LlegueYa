"""Adaptadores de Publicidad: memoria (local y pruebas), PostgreSQL/Supabase y almacén de fotos de negocios.

Con `DB_PUBLICIDAD_DSN` el gateway usa `RepositorioPostgres` (esquema `publicidad`, migración 20261203000200):
negocios, planes, fotos y referencias de pago sobreviven a un reinicio del servidor.
"""
import json
from dataclasses import fields, replace
from datetime import datetime, timezone
from decimal import Decimal
from services.compartido.almacen import mime_de_clave
from .dominio import PREFIJO_ACRED, PREFIJO_CARTA, ConflictoVersion, OrdenPago, Plan, REQUISITOS, ReglaPublicidad, Solicitud


class RepositorioMemoria:
    def __init__(self):
        self._planes, self._solicitudes, self._fotos, self._referencias, self._ordenes = {}, {}, {}, {}, {}
        self._calificaciones = {}          # (negocio_id, usuario_id) -> estrellas
        self._fotos_en = {}                # nombre -> cuándo se subió
        self._resenas = {}                 # (negocio_id, usuario_id) -> (comentario, cuándo)

    def guardar_plan(self, plan):
        self._planes[plan.id] = plan

    def sembrar_planes(self, planes):
        for plan in planes:
            self._planes.setdefault(plan.id, plan)

    def plan(self, plan_id):
        return self._planes.get(plan_id)

    def planes(self):
        return list(self._planes.values())

    def guardar_solicitud(self, solicitud):
        self._solicitudes[solicitud.id] = solicitud

    def solicitud(self, solicitud_id):
        return self._solicitudes.get(solicitud_id)

    def solicitudes(self):
        return list(self._solicitudes.values())

    # Calificación con estrellas (una por usuario y negocio).
    def calificar(self, negocio_id, usuario_id, estrellas, comentario=None, cuando=None, autor_nombre=None):
        self._calificaciones[(negocio_id, usuario_id)] = estrellas
        self._resenas[(negocio_id, usuario_id)] = (comentario, cuando or datetime.now(timezone.utc), autor_nombre)

    def quitar_calificacion(self, negocio_id, usuario_id):
        self._calificaciones.pop((negocio_id, usuario_id), None)
        self._resenas.pop((negocio_id, usuario_id), None)

    def renombrar_autor(self, usuario_id, nombre):
        for k, (c, f, a) in list(self._resenas.items()):
            if k[1] == usuario_id:
                self._resenas[k] = (c, f, nombre)

    def resenas_recientes(self, negocio_id, limite=5):
        """[(usuario_id, estrellas, comentario, cuándo, nombre público guardado)] de las más recientes."""
        filas = [(u, self._calificaciones[(n, u)], c, f, a) for (n, u), (c, f, a) in self._resenas.items() if n == negocio_id]
        return sorted(filas, key=lambda x: x[3], reverse=True)[:limite]

    def calificacion_negocio(self, negocio_id, usuario_id=None):
        """(suma de estrellas, total, la de `usuario_id` o None) de un negocio."""
        votos = [(u, e) for (n, u), e in self._calificaciones.items() if n == negocio_id]
        return sum(e for _, e in votos), len(votos), next((e for u, e in votos if u == usuario_id), None)

    def solicitudes_con_calificaciones(self, usuario_id=None):
        """(solicitudes, {negocio_id: (suma, total)}, {negocio_id: estrellas de `usuario_id`}) en una sola lectura."""
        resumen, mias = {}, {}
        for (n, u), e in self._calificaciones.items():
            suma, total = resumen.get(n, (0, 0))
            resumen[n] = (suma + e, total + 1)
            if u == usuario_id:
                mias[n] = e
        return list(self._solicitudes.values()), resumen, mias

    # Referencias de pago ya aplicadas (voucher, operación de Izipay…): referencia -> (solicitud_id, cambio).
    def referencia_pago(self, referencia):
        return self._referencias.get(referencia)

    def guardar_referencia(self, referencia, solicitud_id, cambio):
        self._referencias[referencia] = (solicitud_id, cambio)

    def guardar_pago(self, referencia, solicitud, cambio):
        previo = self._referencias.get(referencia)
        if previo is not None and previo != (solicitud.id, cambio):
            raise ReglaPublicidad('Esa referencia de pago ya se usó en otro pago. Revisa el comprobante.')
        self._referencias[referencia] = (solicitud.id, cambio)
        self._solicitudes[solicitud.id] = solicitud

    # Órdenes de pago en línea (Izipay o simulador). trans_id es único por día UTC: crear_orden devuelve False si ya existe.
    def crear_orden(self, orden) -> bool:
        if any(o.trans_id == orden.trans_id and o.trans_fecha.date() == orden.trans_fecha.date() for o in self._ordenes.values()):
            return False
        self._ordenes[orden.id] = replace(orden)
        return True

    def orden(self, orden_id):
        o = self._ordenes.get(orden_id)
        return replace(o) if o else None

    def guardar_orden(self, orden, estado_previo) -> bool:
        """Escritura condicional (dos IPN a la vez no se pisan): solo si la orden sigue en `estado_previo`; pasar a «pagada» se
        permite desde cualquier estado menos «pagada», y una orden pagada nunca se toca. False si no se escribió."""
        actual = self._ordenes.get(orden.id)
        if actual is None or (actual.estado == 'pagada') or (orden.estado != 'pagada' and actual.estado != estado_previo):
            return False
        self._ordenes[orden.id] = replace(orden)
        return True

    def ordenes_de(self, solicitud_id):
        mias = sorted((o for o in self._ordenes.values() if o.solicitud_id == solicitud_id), key=lambda o: o.creada_en, reverse=True)
        return [replace(o) for o in mias[:100]]

    # Fotos subidas: nombre de archivo -> id del usuario que la subió.
    def guardar_foto(self, nombre, usuario_id, creada=None):
        self._fotos[nombre] = usuario_id
        self._fotos_en[nombre] = creada or datetime.now(timezone.utc)

    def dueno_foto(self, nombre):
        return self._fotos.get(nombre)

    def fotos_de(self, usuario_id):
        return sum(1 for n, u in self._fotos.items() if u == usuario_id and not n.startswith((PREFIJO_CARTA, PREFIJO_ACRED)))

    def cartas_de(self, usuario_id):
        return sum(1 for n, u in self._fotos.items() if u == usuario_id and n.startswith(PREFIJO_CARTA))

    def cartas_recientes(self, usuario_id, desde, prefijo=PREFIJO_CARTA):
        """Nombres de los archivos con ese prefijo (cartas o acreditaciones) que subió `usuario_id` desde `desde`."""
        return [n for n, u in self._fotos.items() if u == usuario_id and n.startswith(prefijo) and self._fotos_en[n] >= desde]

    def quitar_foto(self, nombre):
        self._fotos.pop(nombre, None)
        self._fotos_en.pop(nombre, None)


_CAMPOS_PLAN = tuple(f.name for f in fields(Plan))
# La versión se maneja aparte y la calificación se arma al leer el directorio: ninguna es una columna de la solicitud.
_CAMPOS_SOLICITUD = tuple(f.name for f in fields(Solicitud) if f.name not in ('version', 'calificacion', 'mi_calificacion'))
_JSON = frozenset({'requisitos', 'ofertas', 'fotos', 'videos', 'carta', 'servicios', 'carta_archivo', 'acreditacion', 'ficha', 'pago_reportado'})


def _decimal_a_json(o):
    if isinstance(o, Decimal):
        return {'__decimal__': str(o)}
    raise TypeError(f'No se puede guardar {type(o).__name__}')


def _a_json(valor) -> str:
    """JSON de un campo estructurado; los Decimal (precios de la carta) viajan como {"__decimal__": "12.50"}."""
    return json.dumps(valor, ensure_ascii=False, default=_decimal_a_json)


def _de_json(valor):
    if isinstance(valor, dict):
        if set(valor) == {'__decimal__'}:
            return Decimal(valor['__decimal__'])
        return {k: _de_json(v) for k, v in valor.items()}
    if isinstance(valor, list):
        return [_de_json(v) for v in valor]
    return valor


class RepositorioPostgres:
    """Publicidad sobre el esquema `publicidad` con el rol svc_publicidad y RLS.

    Misma interfaz que `RepositorioMemoria`. Cada operación abre su transacción, adopta el rol del servicio y confirma
    al salir. A diferencia de la memoria, devuelve copias: todo cambio debe guardarse con guardar_solicitud/guardar_plan.
    La unicidad de una referencia de pago la garantiza la clave primaria de `publicidad.referencia_pago`.
    """

    def __init__(self, dsn, conectar=None):
        self.dsn = dsn
        if conectar is None:
            import psycopg
            conectar = psycopg.connect
        self.conectar = conectar

    def _con(self, fn):
        with self.conectar(self.dsn) as conn, conn.cursor() as cur:
            cur.execute('set local role svc_publicidad')
            return fn(cur)

    # --- planes --------------------------------------------------------
    def guardar_plan(self, plan):
        cols = ', '.join(_CAMPOS_PLAN)
        marcas = ', '.join(['%s'] * len(_CAMPOS_PLAN))
        cambia = ', '.join(f'{c} = excluded.{c}' for c in _CAMPOS_PLAN if c != 'id')
        valores = tuple(getattr(plan, c) for c in _CAMPOS_PLAN)
        self._con(lambda c: c.execute(
            f'insert into publicidad.plan_negocio({cols}) values ({marcas}) '
            f'on conflict (id) do update set {cambia}, actualizado_en = now()', valores))

    def sembrar_planes(self, planes):
        """Inserta solo los planes cuyo id no existe, en una transacción (ids fijos: dos procesos arrancando a la vez no duplican)."""
        cols = ', '.join(_CAMPOS_PLAN)
        marcas = ', '.join(['%s'] * len(_CAMPOS_PLAN))

        def q(c):
            for plan in planes:
                c.execute(f'insert into publicidad.plan_negocio({cols}) values ({marcas}) on conflict (id) do nothing',
                          tuple(getattr(plan, k) for k in _CAMPOS_PLAN))
        self._con(q)

    @staticmethod
    def _plan(fila):
        return Plan(**dict(zip(_CAMPOS_PLAN, fila)))

    def plan(self, plan_id):
        def q(c):
            c.execute(f'select {", ".join(_CAMPOS_PLAN)} from publicidad.plan_negocio where id = %s', (plan_id,))
            f = c.fetchone()
            return self._plan(f) if f else None
        return self._con(q)

    def planes(self):
        def q(c):
            c.execute(f'select {", ".join(_CAMPOS_PLAN)} from publicidad.plan_negocio order by orden')
            return [self._plan(f) for f in c.fetchall()]
        return self._con(q)

    # --- solicitudes ---------------------------------------------------
    _SELECT = f'select {", ".join(_CAMPOS_SOLICITUD)}, version from publicidad.solicitud_negocio'

    @staticmethod
    def _guardar(c, s):
        """Control optimista: una solicitud ya guardada solo se actualiza si nadie la cambió desde que se leyó (versión).
        Si cambió, lanza ConflictoVersion y no escribe nada. Una nueva (versión 0) se inserta."""
        cols = ', '.join(_CAMPOS_SOLICITUD)
        valores = tuple(_a_json(getattr(s, k)) if k in _JSON and getattr(s, k) is not None else getattr(s, k) for k in _CAMPOS_SOLICITUD)
        if s.version == 0:
            marcas = ', '.join('%s::jsonb' if k in _JSON else '%s' for k in _CAMPOS_SOLICITUD)
            c.execute(f'insert into publicidad.solicitud_negocio({cols}) values ({marcas}) on conflict (id) do nothing returning version', valores)
        else:
            cambia = ', '.join(f'{k} = %s::jsonb' if k in _JSON else f'{k} = %s' for k in _CAMPOS_SOLICITUD if k != 'id')
            c.execute(f'update publicidad.solicitud_negocio set {cambia}, version = version + 1, actualizado_en = now() '
                      f'where id = %s and version = %s returning version',
                      tuple(v for k, v in zip(_CAMPOS_SOLICITUD, valores) if k != 'id') + (s.id, s.version))
        fila = c.fetchone()
        if fila is None:
            raise ConflictoVersion()
        s.version = fila[0]

    def guardar_solicitud(self, s):
        antes = s.version
        try:
            self._con(lambda c: self._guardar(c, s))
        except Exception:
            s.version = antes
            raise

    @staticmethod
    def _solicitud(fila):
        d = dict(zip(_CAMPOS_SOLICITUD, fila[:-1]))
        for k in _JSON:
            d[k] = _de_json(d[k])
        orden = list(REQUISITOS.get(d['rubro'], ()))           # jsonb no conserva el orden de las claves
        d['requisitos'] = {**{r: d['requisitos'][r] for r in orden if r in d['requisitos']},
                           **{r: v for r, v in d['requisitos'].items() if r not in orden}}
        return Solicitud(**d, version=fila[-1])

    def solicitud(self, solicitud_id):
        def q(c):
            c.execute(self._SELECT + ' where id = %s', (solicitud_id,))
            f = c.fetchone()
            return self._solicitud(f) if f else None
        return self._con(q)

    def solicitudes(self):
        def q(c):
            c.execute(self._SELECT + ' order by orden')
            return [self._solicitud(f) for f in c.fetchall()]
        return self._con(q)

    # --- calificación con estrellas (publicidad.calificacion_negocio) -----------------------------
    def calificar(self, negocio_id, usuario_id, estrellas, comentario=None, cuando=None, autor_nombre=None):
        self._con(lambda c: c.execute(
            """insert into publicidad.calificacion_negocio(negocio_id, usuario_id, estrellas, comentario, autor_nombre) values (%s,%s,%s,%s,%s)
               on conflict (negocio_id, usuario_id) do update set estrellas = excluded.estrellas, comentario = excluded.comentario,
                                                                  autor_nombre = excluded.autor_nombre, actualizado_en = now()""",
            (negocio_id, usuario_id, estrellas, comentario, autor_nombre)))

    def renombrar_autor(self, usuario_id, nombre):
        self._con(lambda c: c.execute('update publicidad.calificacion_negocio set autor_nombre = %s where usuario_id = %s', (nombre, usuario_id)))

    def resenas_recientes(self, negocio_id, limite=5):
        def q(c):
            c.execute('select usuario_id, estrellas, comentario, actualizado_en, autor_nombre from publicidad.calificacion_negocio '
                      'where negocio_id = %s order by actualizado_en desc limit %s', (negocio_id, limite))
            return [tuple(f) for f in c.fetchall()]
        return self._con(q)

    def quitar_calificacion(self, negocio_id, usuario_id):
        self._con(lambda c: c.execute('delete from publicidad.calificacion_negocio where negocio_id = %s and usuario_id = %s',
                                      (negocio_id, usuario_id)))

    def calificacion_negocio(self, negocio_id, usuario_id=None):
        def q(c):
            c.execute('select coalesce(sum(estrellas), 0), count(*), max(estrellas) filter (where usuario_id = %s) '
                      'from publicidad.calificacion_negocio where negocio_id = %s', (usuario_id, negocio_id))
            suma, total, mia = c.fetchone()
            return int(suma), int(total), mia
        return self._con(q)

    def solicitudes_con_calificaciones(self, usuario_id=None):
        """Solicitudes, resumen de estrellas por negocio (UNA consulta agregada) y los votos de `usuario_id`, en UNA conexión:
        el directorio no abre una por negocio."""
        def q(c):
            c.execute(self._SELECT + ' order by orden')
            solicitudes = [self._solicitud(f) for f in c.fetchall()]
            c.execute('select negocio_id, sum(estrellas), count(*) from publicidad.calificacion_negocio group by negocio_id')
            resumen = {n: (int(s), int(t)) for n, s, t in c.fetchall()}
            mias = {}
            if usuario_id:
                c.execute('select negocio_id, estrellas from publicidad.calificacion_negocio where usuario_id = %s', (usuario_id,))
                mias = {n: e for n, e in c.fetchall()}
            return solicitudes, resumen, mias
        return self._con(q)

    # --- referencias de pago -------------------------------------------
    def referencia_pago(self, referencia):
        def q(c):
            c.execute('select solicitud_id, cambio from publicidad.referencia_pago where referencia = %s', (referencia,))
            f = c.fetchone()
            return (f[0], f[1]) if f else None
        return self._con(q)

    def guardar_referencia(self, referencia, solicitud_id, cambio):
        """Atómico: si otra operación ya guardó esa referencia para otro pago, la base la rechaza (clave primaria)."""
        def q(c):
            c.execute("""insert into publicidad.referencia_pago(referencia, solicitud_id, cambio) values (%s,%s,%s)
                         on conflict (referencia) do nothing""", (referencia, solicitud_id, cambio))
            if c.rowcount == 0:
                c.execute('select solicitud_id, cambio from publicidad.referencia_pago where referencia = %s', (referencia,))
                if tuple(c.fetchone()) != (solicitud_id, cambio):
                    raise ReglaPublicidad('Esa referencia de pago ya se usó en otro pago. Revisa el comprobante.')
        self._con(q)

    def guardar_pago(self, referencia, solicitud, cambio):
        """Referencia de pago y solicitud en UNA transacción: o quedan las dos o ninguna (no hay pago «perdido»)."""
        antes = solicitud.version

        def q(c):
            c.execute("""insert into publicidad.referencia_pago(referencia, solicitud_id, cambio) values (%s,%s,%s)
                         on conflict (referencia) do nothing""", (referencia, solicitud.id, cambio))
            if c.rowcount == 0:
                c.execute('select solicitud_id, cambio from publicidad.referencia_pago where referencia = %s', (referencia,))
                if tuple(c.fetchone()) != (solicitud.id, cambio):
                    raise ReglaPublicidad('Esa referencia de pago ya se usó en otro pago. Revisa el comprobante.')
            self._guardar(c, solicitud)
        try:
            self._con(q)
        except Exception:
            solicitud.version = antes
            raise

    # --- órdenes de pago en línea ----------------------------------------
    _COLS_ORDEN = ('id', 'solicitud_id', 'usuario_id', 'tipo', 'cambio_id', 'plan_id', 'monto', 'moneda', 'proveedor', 'trans_id',
                   'trans_fecha', 'creada_en', 'actualizada_en', 'estado', 'trans_uuid')

    def _orden(self, fila):
        d = dict(zip(self._COLS_ORDEN, fila))
        d['id'] = str(d['id'])
        return OrdenPago(**d)

    def crear_orden(self, orden) -> bool:
        """False si (día UTC, trans_id) ya existe: la base lo garantiza con un índice único."""
        cols = ', '.join(self._COLS_ORDEN)
        marcas = ', '.join(['%s::uuid'] + ['%s'] * (len(self._COLS_ORDEN) - 1))

        def q(c):
            c.execute(f'insert into publicidad.orden_pago({cols}) values ({marcas}) on conflict do nothing',
                      tuple(getattr(orden, k) for k in self._COLS_ORDEN))
            return c.rowcount == 1
        return self._con(q)

    def orden(self, orden_id):
        def q(c):
            c.execute(f'select {", ".join(self._COLS_ORDEN)} from publicidad.orden_pago where id = %s::uuid', (orden_id,))
            f = c.fetchone()
            return self._orden(f) if f else None
        return self._con(q)

    def guardar_orden(self, orden, estado_previo) -> bool:
        """Escritura condicional (dos IPN a la vez no se pisan): solo si la orden sigue en `estado_previo`; pasar a «pagada» se
        permite desde cualquier estado menos «pagada», y una orden pagada nunca se toca. False si no se escribió."""
        filtro = "estado <> 'pagada'" if orden.estado == 'pagada' else "estado = %s"
        extra = () if orden.estado == 'pagada' else (estado_previo,)

        def q(c):
            c.execute('update publicidad.orden_pago set estado = %s, trans_uuid = %s, actualizada_en = %s '
                      f"where id = %s::uuid and estado <> 'pagada' and {filtro}",
                      (orden.estado, orden.trans_uuid, orden.actualizada_en, orden.id) + extra)
            return c.rowcount == 1
        return self._con(q)

    def ordenes_de(self, solicitud_id):
        def q(c):
            c.execute(f'select {", ".join(self._COLS_ORDEN)} from publicidad.orden_pago where solicitud_id = %s '
                      'order by creada_en desc limit 100', (solicitud_id,))
            return [self._orden(f) for f in c.fetchall()]
        return self._con(q)

    # --- fotos ---------------------------------------------------------
    def guardar_foto(self, nombre, usuario_id, creada=None):
        self._con(lambda c: c.execute(
            """insert into publicidad.foto_negocio(nombre, usuario_id, creado_en) values (%s,%s,coalesce(%s, now()))
               on conflict (nombre) do update set usuario_id = excluded.usuario_id""", (nombre, usuario_id, creada)))

    def dueno_foto(self, nombre):
        def q(c):
            c.execute('select usuario_id from publicidad.foto_negocio where nombre = %s', (nombre,))
            f = c.fetchone()
            return f[0] if f else None
        return self._con(q)

    def fotos_de(self, usuario_id):
        def q(c):
            c.execute('select count(*) from publicidad.foto_negocio where usuario_id = %s and nombre not like %s and nombre not like %s',
                      (usuario_id, PREFIJO_CARTA + '%', PREFIJO_ACRED + '%'))
            return c.fetchone()[0]
        return self._con(q)

    def cartas_de(self, usuario_id):
        def q(c):
            c.execute('select count(*) from publicidad.foto_negocio where usuario_id = %s and nombre like %s',
                      (usuario_id, PREFIJO_CARTA + '%'))
            return c.fetchone()[0]
        return self._con(q)

    def cartas_recientes(self, usuario_id, desde, prefijo=PREFIJO_CARTA):
        def q(c):
            c.execute('select nombre from publicidad.foto_negocio where usuario_id = %s and nombre like %s and creado_en >= %s',
                      (usuario_id, prefijo + '%', desde))
            return [f[0] for f in c.fetchall()]
        return self._con(q)

    def quitar_foto(self, nombre):
        self._con(lambda c: c.execute('delete from publicidad.foto_negocio where nombre = %s', (nombre,)))


class AlmacenNegocios:
    """Adapta el almacén común (disco, memoria o Supabase Storage) al puerto de Publicidad."""

    def __init__(self, almacen):
        self.almacen = almacen

    def guardar(self, nombre, datos):
        self.almacen.guardar(nombre, datos, mime_de_clave(nombre))

    def leer(self, nombre):
        r = self.almacen.leer(nombre)
        return r[0] if r else None

    def eliminar(self, nombre):
        self.almacen.eliminar(nombre)


class AlmacenMemoria:
    def __init__(self):
        self._datos = {}

    def guardar(self, nombre, datos):
        self._datos[nombre] = datos

    def leer(self, nombre):
        return self._datos.get(nombre)

    def eliminar(self, nombre):
        self._datos.pop(nombre, None)
