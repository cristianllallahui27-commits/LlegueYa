import json
import uuid
from datetime import date
from .dominio import DiaPrograma, Evento

GUIA = 'https://cdn.www.gob.pe/uploads/document/file/5534841/4924195-guia-del-viajero-ayacucho-espanol.pdf'

# Fechas tradicionales publicadas en la Guía del viajero (PROMPERÚ). Se marcan
# como referenciales hasta que un organizador o administrador las confirme.
CARNAVAL_HISTORIA = ('El Carnaval Ayacuchano es una de las fiestas populares más importantes de la región, celebrada en febrero '
                     'con comparsas, coplas, el contrapunteo y la participación de los barrios de Huamanga. Fue declarado '
                     'Patrimonio Cultural de la Nación. Sus fechas exactas se confirman cada año.')
EVENTOS_DEMO = (
    Evento('e0000001-0000-4000-8000-000000000001', 'Aniversario de la Batalla de Ayacucho',
           'Ceremonias y actividades por la batalla del 9 de diciembre de 1824.', 'Pampa de Ayacucho, Quinua',
           'santuario-pampa-de-ayacucho', date(2026, 12, 9), date(2026, 12, 9), 'confirmado', True,
           'Guía del viajero Ayacucho · PROMPERÚ', GUIA, repeticion='anual'),
    Evento('e0000001-0000-4000-8000-000000000002', 'Semana Santa en Ayacucho',
           'Procesiones, música y la ciudad llena de visitantes. Del Domingo de Ramos al Domingo de Pascua.',
           'Centro histórico de Huamanga', 'plaza-mayor-huamanga', date(2027, 3, 21), date(2027, 3, 28),
           'confirmado', True, 'Calendario litúrgico 2027 · Guía del viajero Ayacucho', GUIA, repeticion='pascua'),
    Evento('e0000001-0000-4000-8000-000000000003', 'Aniversario de la fundación de Huamanga',
           'Recuerda la fundación española de San Juan de la Frontera de Huamanga en 1540.',
           'Huamanga', 'plaza-mayor-huamanga', date(2027, 4, 25), date(2027, 4, 25), 'confirmado', True,
           'Wikipedia · Ayacucho', 'https://es.wikipedia.org/wiki/Ayacucho', repeticion='anual'),
    Evento('e0000001-0000-4000-8000-000000000004', 'Vilcas Raymi',
           'Escenificación y fiesta en el complejo inca de Vilcashuamán.', 'Vilcashuamán', 'vilcashuaman',
           date(2027, 7, 28), date(2027, 7, 29), 'confirmado', True, 'Guía del viajero Ayacucho · PROMPERÚ', GUIA,
           repeticion='anual'),
    Evento('e0000001-0000-4000-8000-000000000005', 'Yaku Raymi',
           'Fiesta del agua en la provincia de Lucanas.', 'Lucanas', None,
           date(2027, 8, 20), date(2027, 8, 26), 'confirmado', True, 'Guía del viajero Ayacucho · PROMPERÚ', GUIA,
           repeticion='anual'),
    Evento('e0000001-0000-4000-8000-000000000006', 'Carnaval Ayacuchano',
           'Fiesta popular de febrero con comparsas, coplas y contrapunteo en las calles de Huamanga. Su fecha cambia cada año según la Pascua.',
           'Huamanga', 'plaza-mayor-huamanga', date(2027, 2, 6), date(2027, 2, 9), 'confirmado', True,
           'Guía del viajero Ayacucho · PROMPERÚ', GUIA, None, CARNAVAL_HISTORIA, (), 'pascua'),
)


class RepositorioMemoria:
    def __init__(self, eventos=EVENTOS_DEMO):
        self.eventos = list(eventos)
        self.subs = {}

    def listar(self):
        return list(self.eventos)

    def suscripciones(self, usuario):
        return set(self.subs.get(usuario, set()))

    def suscribir(self, usuario, evento_id, activa):
        s = self.subs.setdefault(usuario, set())
        (s.add if activa else s.discard)(evento_id)

    def guardar(self, evento):
        for i, e in enumerate(self.eventos):
            if e.id == evento.id:
                self.eventos[i] = evento
                return
        self.eventos.append(evento)

    def eliminar(self, evento_id):
        self.eventos = [e for e in self.eventos if e.id != evento_id]


COLUMNAS = ('id, titulo, descripcion, lugar_texto, lugar_slug, inicio, fin, estado, fecha_referencial, '
            'fuente, fuente_url, foto_url, historia, programa, repeticion')


class RepositorioPostgres:
    """Eventos del calendario en eventos.calendario (Supabase) con el rol svc_eventos y RLS forzado.

    Se conecta con DB_EVENTOS_DSN (login propio, miembro de svc_eventos). Leer es público; escribir
    exige app.es_admin y las suscripciones app.usuario_id. Los eventos iniciales se siembran una sola
    vez (marca en eventos.calendario_siembra), así no reaparecen si la administración los borra.
    """

    def __init__(self, dsn, conectar=None, iniciales=EVENTOS_DEMO):
        self.dsn, self.iniciales, self._sembrado = dsn, tuple(iniciales), False
        if conectar is None:
            import psycopg
            conectar = psycopg.connect
        self.conectar = conectar

    def _con(self, fn, admin=False, usuario=None):
        with self.conectar(self.dsn) as conn, conn.cursor() as cur:
            cur.execute('set local role svc_eventos')
            if admin:
                cur.execute("select set_config('app.es_admin', 'true', true)")
            if usuario is not None:
                cur.execute("select set_config('app.usuario_id', %s, true)", (usuario,))
            return fn(cur)

    @staticmethod
    def _valores(e):
        programa = [{'dia': d.dia.isoformat(), 'titulo': d.titulo, 'detalle': d.detalle} for d in e.programa]
        return (e.id, e.titulo, e.descripcion, e.lugar_texto, e.lugar_slug, e.inicio, e.fin, e.estado,
                e.fecha_referencial, e.fuente, e.fuente_url, e.foto_url, e.historia, json.dumps(programa, ensure_ascii=False), e.repeticion)

    @staticmethod
    def _a_evento(f):
        (id_, titulo, descripcion, lugar_texto, lugar_slug, inicio, fin, estado, referencial, fuente, fuente_url,
         foto_url, historia, programa, repeticion) = f
        dias = tuple(DiaPrograma(date.fromisoformat(d['dia']), d['titulo'], d.get('detalle', '')) for d in programa or ())
        return Evento(str(id_), titulo, descripcion, lugar_texto, lugar_slug, inicio, fin, estado, referencial,
                      fuente, fuente_url, foto_url, historia, dias, repeticion)

    def _upsert(self, cur, e):
        cur.execute(f"""insert into eventos.calendario({COLUMNAS}) values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s)
                        on conflict (id) do update set titulo = excluded.titulo, descripcion = excluded.descripcion,
                          lugar_texto = excluded.lugar_texto, lugar_slug = excluded.lugar_slug, inicio = excluded.inicio,
                          fin = excluded.fin, estado = excluded.estado, fecha_referencial = excluded.fecha_referencial,
                          fuente = excluded.fuente, fuente_url = excluded.fuente_url, foto_url = excluded.foto_url,
                          historia = excluded.historia, programa = excluded.programa, repeticion = excluded.repeticion, actualizado_en = now()""",
                    self._valores(e))

    def _sembrar(self):
        if self._sembrado:
            return

        def q(cur):
            cur.execute("insert into eventos.calendario_siembra(clave) values ('iniciales') on conflict do nothing returning clave")
            if cur.fetchone():
                for e in self.iniciales:
                    self._upsert(cur, e)
        self._con(q, admin=True)
        self._sembrado = True

    def listar(self):
        self._sembrar()

        def q(cur):
            cur.execute(f'select {COLUMNAS} from eventos.calendario order by inicio, titulo')
            return [self._a_evento(f) for f in cur.fetchall()]
        return self._con(q)

    def guardar(self, evento):
        self._con(lambda cur: self._upsert(cur, evento), admin=True)

    def eliminar(self, evento_id):
        self._con(lambda cur: cur.execute('delete from eventos.calendario where id = %s', (evento_id,)), admin=True)

    @staticmethod
    def _uuid(valor) -> bool:
        try:
            uuid.UUID(str(valor))
            return True
        except ValueError:
            return False

    def suscripciones(self, usuario):
        if not self._uuid(usuario):
            return set()          # un identificador que no es UUID no puede tener suscripciones (evita un error 500)

        def q(cur):
            cur.execute('select evento_id::text from eventos.calendario_suscripcion where usuario_id = %s', (usuario,))
            return {f[0] for f in cur.fetchall()}
        return self._con(q, usuario=usuario)

    def suscribir(self, usuario, evento_id, activa):
        if not (self._uuid(usuario) and self._uuid(evento_id)):
            return
        sql = ('insert into eventos.calendario_suscripcion(usuario_id, evento_id) values (%s, %s) on conflict do nothing' if activa else
               'delete from eventos.calendario_suscripcion where usuario_id = %s and evento_id = %s')
        self._con(lambda cur: cur.execute(sql, (usuario, evento_id)), usuario=usuario)
