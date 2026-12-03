"""Repositorio de Publicidad en memoria (un proceso) y almacén de fotos de negocios.

El esquema `publicidad` de Supabase ya tiene tablas de campañas y planes; el
adaptador PostgreSQL queda pendiente para la siguiente etapa (ver docs/06).
"""
from services.compartido.almacen import mime_de_clave


class RepositorioMemoria:
    def __init__(self):
        self._planes, self._solicitudes, self._fotos, self._referencias = {}, {}, {}, {}

    def guardar_plan(self, plan):
        self._planes[plan.id] = plan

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

    # Referencias de pago ya aplicadas (voucher, operación de Mercado Pago…): referencia -> (solicitud_id, cambio).
    def referencia_pago(self, referencia):
        return self._referencias.get(referencia)

    def guardar_referencia(self, referencia, solicitud_id, cambio):
        self._referencias[referencia] = (solicitud_id, cambio)

    # Fotos subidas: nombre de archivo -> id del usuario que la subió.
    def guardar_foto(self, nombre, usuario_id):
        self._fotos[nombre] = usuario_id

    def dueno_foto(self, nombre):
        return self._fotos.get(nombre)

    def fotos_de(self, usuario_id):
        return sum(1 for u in self._fotos.values() if u == usuario_id)


class AlmacenNegocios:
    """Adapta el almacén común (disco, memoria o Supabase Storage) al puerto de Publicidad."""

    def __init__(self, almacen):
        self.almacen = almacen

    def guardar(self, nombre, datos):
        self.almacen.guardar(nombre, datos, mime_de_clave(nombre))

    def leer(self, nombre):
        r = self.almacen.leer(nombre)
        return r[0] if r else None


class AlmacenMemoria:
    def __init__(self):
        self._datos = {}

    def guardar(self, nombre, datos):
        self._datos[nombre] = datos

    def leer(self, nombre):
        return self._datos.get(nombre)
