"""Adaptadores de Notificaciones: memoria (local y pruebas) y PostgreSQL/Supabase.

Con `DB_NOTIFICACIONES_DSN` el gateway usa `RepositorioPostgres` (esquema `notificaciones`, migración 20261203000200):
los avisos de la campana, su estado leído y la deduplicación por hito sobreviven a un reinicio. Ambos cumplen el puerto
`RepositorioNotificaciones` de aplicacion.py.
"""
from .dominio import Notificacion


class RepositorioMemoria:
    def __init__(self):
        self._por_id = {}

    def guardar(self, notificacion) -> bool:
        self._por_id[notificacion.id] = notificacion
        return True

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


_COLUMNAS = 'id, usuario_id, tipo, titulo, texto, creada, enlace, leida, clave'


class RepositorioPostgres:
    """Avisos en `notificaciones.aviso` con el rol svc_notificaciones y RLS por `app.usuario_id`.

    Cada operación fija el usuario dueño del aviso, así la base nunca entrega avisos de otra persona. La clave única
    parcial (usuario_id, clave) evita avisos repetidos aun con dos procesos a la vez.
    """

    def __init__(self, dsn, conectar=None):
        self.dsn = dsn
        if conectar is None:
            import psycopg
            conectar = psycopg.connect
        self.conectar = conectar

    def _con(self, usuario_id, fn):
        with self.conectar(self.dsn) as conn, conn.cursor() as cur:
            cur.execute('set local role svc_notificaciones')
            cur.execute("select set_config('app.usuario_id', %s, true)", (usuario_id,))
            return fn(cur)

    @staticmethod
    def _aviso(f):
        return Notificacion(f[0], f[1], f[2], f[3], f[4], f[5], f[6], f[7], f[8])

    def guardar(self, n) -> bool:
        """True si el aviso quedó guardado (actualizado o creado); False si era un duplicado (misma clave) y se descartó."""
        def q(c):
            c.execute("""update notificaciones.aviso set tipo=%s, titulo=%s, texto=%s, creada=%s, enlace=%s, leida=%s, clave=%s
                         where id=%s""", (n.tipo, n.titulo, n.texto, n.creada, n.enlace, n.leida, n.clave, n.id))
            if c.rowcount:
                return True
            # on conflict do nothing: si otro proceso creó el mismo hito justo antes, el duplicado se descarta.
            c.execute(f"""insert into notificaciones.aviso({_COLUMNAS}) values (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                          on conflict do nothing returning id""",
                      (n.id, n.usuario_id, n.tipo, n.titulo, n.texto, n.creada, n.enlace, n.leida, n.clave))
            return c.fetchone() is not None
        return self._con(n.usuario_id, q)

    def por_clave(self, usuario_id, clave):
        def q(c):
            c.execute(f"select {_COLUMNAS} from notificaciones.aviso where usuario_id=%s and clave=%s", (usuario_id, clave))
            f = c.fetchone()
            return self._aviso(f) if f else None
        return self._con(usuario_id, q)

    def de_usuario(self, usuario_id):
        def q(c):
            c.execute(f"select {_COLUMNAS} from notificaciones.aviso where usuario_id=%s order by creada desc", (usuario_id,))
            return [self._aviso(f) for f in c.fetchall()]
        return self._con(usuario_id, q)

    def obtener(self, usuario_id, notificacion_id):
        def q(c):
            c.execute(f"select {_COLUMNAS} from notificaciones.aviso where usuario_id=%s and id=%s", (usuario_id, notificacion_id))
            f = c.fetchone()
            return self._aviso(f) if f else None
        return self._con(usuario_id, q)

    def podar(self, usuario_id, maximo):
        self._con(usuario_id, lambda c: c.execute(
            """delete from notificaciones.aviso where usuario_id=%s and id in
               (select id from notificaciones.aviso where usuario_id=%s order by creada desc, id offset %s)""",
            (usuario_id, usuario_id, maximo)))
