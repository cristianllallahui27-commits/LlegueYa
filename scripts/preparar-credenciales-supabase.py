"""Prepara los logins de base de datos de LlegueYa en Supabase y las DSN para Render.

Sin --aplicar solo muestra el plan (no se conecta ni escribe nada). Con --aplicar:
  1. aplica, en orden y cada una en su transacción, las migraciones pendientes (por defecto las de MIGRACIONES_PENDIENTES;
     otras con --migraciones a b c; ninguna con --sin-migraciones);
  2. con --sincronizar-catalogo, completa el catálogo con los datos del código: INSERTA solo los lugares y terminales que
     faltan y rellena la entrada (costo, dónde comprar) solo donde está vacía. Nunca sobrescribe ni borra nada;
  3. crea o actualiza (idempotente) llegueya_catalogo, _comunidad, _eventos, _publicidad y _notificaciones con una
     contraseña fuerte NUEVA: login, noinherit, sin superusuario, y `grant svc_x to llegueya_x`. La contraseña viaja al
     servidor ya convertida en verificador SCRAM-SHA-256: no queda en texto plano en el registro de la base;
  4. escribe las 5 DSN (Session pooler) y TAREAS_CLAVE en tmp/dsn-render.txt (carpeta ignorada por Git). Si el archivo ya
     existía conserva su TAREAS_CLAVE (con --sin-tareas no la escribe).
Las contraseñas nunca se imprimen. Ejecutarlo otra vez cambia las contraseñas de los logins: hay que volver a pegar las DSN.

Conexión: variables PGHOST, PGPORT, PGDATABASE, PGUSER, PGPASSWORD, PGSSLMODE, PGSSLROOTCERT del .env (usuario de
migración, nunca el del backend). La DSN de Render usa el host del Session pooler: SUPABASE_POOLER_HOST (o --host-pooler);
sin él se usa PGHOST si ya es un host *.pooler.supabase.com.
"""
import argparse
import importlib.util
import re
import secrets
import string
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
SERVICIOS = ('catalogo', 'comunidad', 'eventos', 'publicidad', 'notificaciones')
ALFABETO = string.ascii_letters + string.digits      # sin @ : / ' que romperían la DSN o el SQL
POOLER_POR_DEFECTO = 'aws-0-us-east-1.pooler.supabase.com'
# Migraciones que la base real aún no tiene, en orden de aplicación.
MIGRACIONES_PENDIENTES = (
    '20261120000100_categorias_y_baja.sql',
    '20261123000100_entrada_lugar.sql',
    '20261124000100_terminales.sql',
    '20261203000100_eventos_persistencia.sql',
    '20261203000200_publicidad_notificaciones.sql',
    '20261206000100_avatar_url_propio.sql',
    '20261207000100_orden_pago.sql',
    '20261208000100_comentarios_y_avisos_admin.sql',
    '20261208000200_eventos_repeticion.sql',
    '20261214000100_publicacion_editar_autor.sql',
    '20261214000200_solicitud_baja_dueno.sql',
)
VERIFICADOR = re.compile(r'^SCRAM-SHA-256\$\d+:[A-Za-z0-9+/=]+\$[A-Za-z0-9+/=]+:[A-Za-z0-9+/=]+$')


def generar_clave(largo=40) -> str:
    return ''.join(secrets.choice(ALFABETO) for _ in range(largo))


def verificador(con, rol: str, clave: str) -> str:
    """Verificador SCRAM-SHA-256 de la contraseña (calculado aquí con libpq): al servidor nunca llega la clave en claro."""
    v = con.pgconn.encrypt_password(clave.encode(), rol.encode(), b'scram-sha-256').decode()
    if not VERIFICADOR.match(v):
        raise ValueError('Verificador SCRAM no válido.')
    return v


def sql_login(servicio: str, verif: str) -> str:
    """SQL idempotente de un login con la contraseña ya convertida en verificador SCRAM."""
    if servicio not in SERVICIOS or not VERIFICADOR.match(verif):
        raise ValueError('Servicio o verificador no válidos.')
    rol, svc = f'llegueya_{servicio}', f'svc_{servicio}'
    return (f"do $$ begin if not exists (select 1 from pg_roles where rolname = '{rol}') then "
            f"create role {rol} login noinherit password '{verif}'; "
            f"else alter role {rol} login noinherit password '{verif}'; end if; end $$;\n"
            f"grant {svc} to {rol};")


SQL_VERIFICAR = ("select rolname from pg_roles where rolname in ({}) and (rolsuper or rolbypassrls or rolcreaterole "
                 "or rolcreatedb or rolinherit or not rolcanlogin)")


def ref_proyecto(env: dict) -> str:
    """Referencia del proyecto: de SUPABASE_PROJECT_URL (https://<ref>.supabase.co) o de PGUSER (postgres.<ref>)."""
    m = re.match(r'https://([a-z0-9]+)\.supabase\.co', (env.get('SUPABASE_PROJECT_URL') or '').strip())
    if m:
        return m.group(1)
    m = re.match(r'postgres\.([a-z0-9]+)$', (env.get('PGUSER') or '').strip())
    if m:
        return m.group(1)
    raise SystemExit('No pude deducir la referencia del proyecto: define SUPABASE_PROJECT_URL en el .env.')


def host_pooler(env: dict, indicado=None):
    """-> (host, aviso o None)."""
    host = (indicado or env.get('SUPABASE_POOLER_HOST') or '').strip()
    if host:
        return host, None
    if '.pooler.supabase.com' in (env.get('PGHOST') or ''):
        return env['PGHOST'].strip(), None
    return POOLER_POR_DEFECTO, (f'Uso el pooler {POOLER_POR_DEFECTO}; si tu región es otra, copia el host exacto de '
                                f'Supabase > Connect > Session pooler y pásalo con --host-pooler.')


def armar_dsn(servicio: str, clave: str, ref: str, host: str) -> str:
    return f'postgresql://llegueya_{servicio}.{ref}:{clave}@{host}:5432/postgres?sslmode=require'


def tareas_existente(ruta: Path):
    """TAREAS_CLAVE del archivo de salida anterior, si existe (para no cambiarla en cada ejecución)."""
    try:
        m = re.search(r'^TAREAS_CLAVE=(\S+)$', ruta.read_text(encoding='utf-8'), re.M)
    except OSError:
        return None
    return m.group(1) if m else None


def contenido_dsn(claves: dict, ref: str, host: str, tareas) -> str:
    lineas = ['# Pega cada línea en Render > llegueya-api > Environment (nombre = lo de antes del =, valor = lo de después).',
              '# CONTIENE SECRETOS: no la subas a Git ni la compartas. Bórrala cuando termines.', '']
    lineas += [f'DB_{s.upper()}_DSN={armar_dsn(s, claves[s], ref, host)}' for s in SERVICIOS]
    if tareas:
        lineas += ['', '# Debe ser el mismo valor que el secreto TAREAS_CLAVE del entorno «produccion» de GitHub.',
                   f'TAREAS_CLAVE={tareas}']
    return '\n'.join(lineas) + '\n'


def migraciones_validas(nombres) -> list:
    """Rutas de las migraciones indicadas (nombre o ruta); deben existir dentro de supabase/migrations."""
    carpeta = (RAIZ / 'supabase' / 'migrations').resolve()
    rutas = []
    for n in nombres:
        ruta = Path(n)
        if not ruta.exists():
            ruta = carpeta / Path(n).name
        ruta = ruta.resolve()
        if ruta.parent != carpeta or ruta.suffix != '.sql' or not ruta.exists():
            raise SystemExit(f'Migración no válida (debe estar en supabase/migrations): {n}')
        rutas.append(ruta)
    return rutas


def _motivo(e) -> str:
    """Mensaje del servidor (sin parámetros ni SQL) y código; nunca incluye contraseñas."""
    diag = getattr(e, 'diag', None)
    primario = getattr(diag, 'message_primary', None) or type(e).__name__
    return f'{primario} (SQLSTATE {getattr(e, "sqlstate", None) or "?"})'


def aplicar_migraciones(con, rutas, avisar=print):
    for ruta in rutas:
        try:
            # lock_timeout: si otra sesión tiene bloqueada una tabla, falla pronto en vez de dejar la web colgada.
            con.execute("set local lock_timeout = '10s';\n" + ruta.read_text(encoding='utf-8'))
            con.commit()
        except Exception as e:
            con.rollback()
            raise SystemExit(f'La migración {ruta.name} falló y se revirtió: {_motivo(e)}. '
                             f'No se aplicaron las siguientes.') from None
        avisar(f'  migración aplicada: {ruta.name}')


# --- catálogo: completar con los datos del código sin pisar nada ---------------------------------------------------
def _seed():
    """Módulo scripts/generar-seed-catalogo.py (mismas funciones q() y arreglo() que genera el seed oficial)."""
    spec = importlib.util.spec_from_file_location('generar_seed_catalogo', RAIZ / 'scripts' / 'generar-seed-catalogo.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def sql_catalogo(lugares_existentes: set, lugares=None, terminales=None) -> list:
    """Sentencias que completan el catálogo. Solo insertan lo que falta (lugares por slug, terminales por id, todo con
    `on conflict do nothing`), rellenan la entrada donde está vacía y NUNCA actualizan ni borran otra cosa.
    Las fotos solo se agregan a los lugares nuevos."""
    import json
    seed = _seed()
    q, arreglo = seed.q, seed.arreglo
    lugares = seed.LUGARES if lugares is None else lugares
    terminales = seed.TERMINALES_INICIALES if terminales is None else terminales
    out = []
    for d in sorted({l.destino for l in lugares if l.slug not in lugares_existentes}):
        out.append(f"insert into catalogo.destino(nombre, zona, estado) values ({q(d)}, 'Ayacucho', 'publicado') "
                   'on conflict (nombre, zona) do nothing;')
    for l in lugares:
        if l.slug not in lugares_existentes:
            out.append(
                'insert into catalogo.lugar(id, destino_id, tipo, nombre, descripcion, lat, lon, estado, fuente_url, revisado_en, '
                'slug, zona, resumen, como_llegar, recomendaciones, altitud_m) '
                f"select {q(l.id)}, d.id, {q(l.tipo)}, {q(l.nombre)}, {q(l.descripcion)}, {q(l.lat)}, {q(l.lon)}, 'publicado', "
                f"{q(l.fuente_url)}, {q(l.revisado_en.isoformat())}, {q(l.slug)}, {q(l.zona)}, {q(l.resumen)}, "
                f"{q(l.como_llegar)}, {arreglo(l.recomendaciones)}, {q(l.altitud_m)} "
                f"from catalogo.destino d where d.nombre={q(l.destino)} and d.zona='Ayacucho' on conflict (slug) do nothing;")
            for i, f in enumerate(l.fotos):
                out.append('insert into catalogo.foto_externa(lugar_id, orden, url, autor, licencia, fuente_url, descripcion) '
                           f"select id, {i}, {q(f.url)}, {q(f.autor)}, {q(f.licencia)}, {q(f.fuente_url)}, {q(f.descripcion)} "
                           f"from catalogo.lugar where slug = {q(l.slug)} on conflict (lugar_id, orden) do nothing;")
        if l.entrada_costo:
            out.append(f"update catalogo.lugar set entrada_costo = {q(l.entrada_costo)}, entrada_compra = {q(l.entrada_compra)}, "
                       f"entrada_url = {q(l.entrada_url)} where slug = {q(l.slug)} and entrada_costo = '';")
    for t in terminales:
        datos = json.dumps({k: v for k, v in t.__dict__.items() if k != 'id'}, ensure_ascii=False)
        out.append(f"insert into catalogo.terminal(id, nombre, datos) values ({q(t.id)}, {q(t.nombre)}, {q(datos)}::jsonb) "
                   'on conflict (id) do nothing;')
    return out


def sincronizar_catalogo(con, avisar=print):
    """Todo en una transacción: si algo falla no queda nada a medias."""
    try:
        existentes = {f[0] for f in con.execute('select slug from catalogo.lugar').fetchall()}
        sentencias = sql_catalogo(existentes)
        for s in sentencias:
            con.execute(s)
        con.commit()
    except Exception as e:
        con.rollback()
        raise SystemExit(f'La sincronización del catálogo falló y se revirtió: {_motivo(e)}.') from None
    seed = _seed()
    nuevos = [l.slug for l in seed.LUGARES if l.slug not in existentes]
    avisar(f'  catálogo: {len(nuevos)} lugar(es) nuevo(s) ({", ".join(nuevos) or "ninguno"}); '
           f'entrada completada solo donde estaba vacía; terminales faltantes agregadas; nada se borró ni se sobrescribió')


def aplicar_logins(con, claves: dict, avisar=print):
    """Crea o actualiza los cinco logins en una sola transacción y comprueba que no tengan privilegios de más."""
    try:
        for s in SERVICIOS:
            con.execute(sql_login(s, verificador(con, f'llegueya_{s}', claves[s])))
        malos = con.execute(SQL_VERIFICAR.format(', '.join(f"'llegueya_{s}'" for s in SERVICIOS))).fetchall()
        if malos:
            raise RuntimeError('Un login quedó con privilegios de más.')
        con.commit()
    except Exception as e:
        con.rollback()
        raise SystemExit(f'No se pudieron crear los logins y se revirtió ({type(e).__name__}, '
                         f'SQLSTATE {getattr(e, "sqlstate", None) or "?"}).') from None
    for s in SERVICIOS:
        avisar(f'  login listo: llegueya_{s}')


def conectar(env: dict):
    import psycopg
    datos = {'host': env.get('PGHOST'), 'port': env.get('PGPORT') or '5432', 'dbname': env.get('PGDATABASE') or 'postgres',
             'user': env.get('PGUSER'), 'password': env.get('PGPASSWORD'), 'sslmode': env.get('PGSSLMODE') or 'require'}
    if env.get('PGSSLROOTCERT'):
        datos['sslrootcert'] = env['PGSSLROOTCERT']
    if not all(datos[k] for k in ('host', 'user', 'password')):
        raise SystemExit('Faltan PGHOST, PGUSER o PGPASSWORD en el .env.')
    try:
        return psycopg.connect(**datos)
    except Exception as e:
        raise SystemExit(f'No pude conectarme a la base ({type(e).__name__}).') from None


def escribir_dsn(ruta: Path, texto: str):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(texto, encoding='utf-8')
    try:
        ruta.chmod(0o600)
    except OSError:
        pass


def main(argv=None, env=None, conexion=None, salida_por_defecto=None):
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--aplicar', action='store_true', help='ejecuta de verdad (sin esto solo muestra el plan)')
    p.add_argument('--migraciones', nargs='+', default=None, metavar='ARCHIVO',
                   help='migraciones a aplicar, en orden (por defecto: las pendientes de la base real)')
    p.add_argument('--sin-migraciones', action='store_true', help='no aplicar ninguna migración')
    p.add_argument('--sincronizar-catalogo', action='store_true',
                   help='completa lugares, terminales y entradas que falten, sin pisar ni borrar nada')
    p.add_argument('--sin-tareas', action='store_true', help='no escribir TAREAS_CLAVE en el archivo de salida')
    p.add_argument('--env', default=str(RAIZ / '.env'), help='archivo .env con PG* y SUPABASE_PROJECT_URL')
    p.add_argument('--host-pooler', default=None, help='host del Session pooler para las DSN')
    p.add_argument('--salida', default=str(salida_por_defecto or RAIZ / 'tmp' / 'dsn-render.txt'))
    a = p.parse_args(argv)
    if env is None:
        from dotenv import dotenv_values
        env = {k: v for k, v in dotenv_values(a.env).items() if v is not None}
    nombres = [] if a.sin_migraciones else (a.migraciones if a.migraciones is not None else MIGRACIONES_PENDIENTES)
    rutas = migraciones_validas(nombres)
    ref = ref_proyecto(env)
    host, aviso = host_pooler(env, a.host_pooler)
    salida = Path(a.salida)
    print('Plan:' if not a.aplicar else 'Aplicando:')
    for r in rutas:
        print(f'  1. aplicar migración {r.name} (en su propia transacción)')
    if a.sincronizar_catalogo:
        print('  2. catálogo: insertar solo los lugares y terminales que falten y rellenar la entrada donde esté vacía '
              '(nunca sobrescribe ni borra; una transacción)')
    for s in SERVICIOS:
        print(f'  3. login llegueya_{s}: crear o actualizar (login, noinherit) y dar svc_{s}; contraseña nueva (SCRAM)')
    print(f'  4. escribir las 5 DSN (usuario llegueya_<servicio>.{ref}, host {host})'
          + ('' if a.sin_tareas else ' y TAREAS_CLAVE (se conserva la que ya exista)') + f' en {salida}')
    if aviso:
        print('Aviso: ' + aviso)
    if not a.aplicar:
        print('Simulacro: no se conectó ni se escribió nada. Repite con --aplicar para ejecutarlo.')
        return 0
    con = conexion or conectar(env)
    try:
        aplicar_migraciones(con, rutas)
        if a.sincronizar_catalogo:
            sincronizar_catalogo(con)
        claves = {s: generar_clave() for s in SERVICIOS}
        aplicar_logins(con, claves)
    finally:
        con.close()
    tareas = None if a.sin_tareas else (tareas_existente(salida) or secrets.token_urlsafe(48))
    escribir_dsn(salida, contenido_dsn(claves, ref, host, tareas))
    print(f'Listo. Las DSN están en {salida} (no se muestran aquí). Pégalas en Render y bórralas después.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
