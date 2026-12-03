"""Repositorio de Notificaciones en memoria (un proceso).

La persistencia en Supabase llega en otra fase: bastará un adaptador PostgreSQL que cumpla el mismo puerto
(`RepositorioNotificaciones` en aplicacion.py).
"""


class RepositorioMemoria:
    def __init__(self):
        self._por_id = {}

    def guardar(self, notificacion):
        self._por_id[notificacion.id] = notificacion

    def por_clave(self, usuario_id, clave):
        return next((n for n in self._por_id.values() if n.usuario_id == usuario_id and n.clave == clave), None)

    def de_usuario(self, usuario_id):
        return [n for n in self._por_id.values() if n.usuario_id == usuario_id]

    def obtener(self, usuario_id, notificacion_id):
        n = self._por_id.get(notificacion_id)
        return n if n is not None and n.usuario_id == usuario_id else None

    def podar(self, usuario_id, maximo):
        propias = sorted(self.de_usuario(usuario_id), key=lambda n: n.creada)
        for n in propias[:max(0, len(propias) - maximo)]:
            del self._por_id[n.id]
