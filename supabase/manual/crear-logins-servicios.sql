-- ATENCIÓN: en este archivo la contraseña viaja en TEXTO PLANO y puede quedar en el registro de la base
-- (log_statement=ddl, pg_stat_statements). Para producción usa mejor `scripts/preparar-credenciales-supabase.py --aplicar`,
-- que envía solo el verificador SCRAM-SHA-256 y escribe las DSN en tmp/dsn-render.txt. Si usas este archivo, rota las
-- contraseñas después (alter role ... password ...) o ejecútalo solo en una base que no registre sentencias.
-- Logins de conexión por servicio (ejecutar UNA vez en Supabase → SQL Editor; se puede repetir: solo crea los que faltan).
-- Reemplaza cada <<CONTRASEÑA_...>> por una contraseña larga generada en tu gestor
-- de contraseñas (sin comillas simples, @, : ni /). NO guardes este archivo con contraseñas reales ni lo subas a Git.
-- Cada login solo hereda su rol svc_* (sin superusuario ni BYPASSRLS).
-- Antes hay que haber aplicado las migraciones (crean los roles svc_*), incl. 20261203000100 y 20261203000200.

do $$ begin
  if not exists (select 1 from pg_roles where rolname = 'llegueya_catalogo') then
    create role llegueya_catalogo login password '<<CONTRASEÑA_CATALOGO>>' noinherit;
  end if;
  if not exists (select 1 from pg_roles where rolname = 'llegueya_comunidad') then
    create role llegueya_comunidad login password '<<CONTRASEÑA_COMUNIDAD>>' noinherit;
  end if;
  if not exists (select 1 from pg_roles where rolname = 'llegueya_eventos') then
    create role llegueya_eventos login password '<<CONTRASEÑA_EVENTOS>>' noinherit;
  end if;
  if not exists (select 1 from pg_roles where rolname = 'llegueya_publicidad') then
    create role llegueya_publicidad login password '<<CONTRASEÑA_PUBLICIDAD>>' noinherit;
  end if;
  if not exists (select 1 from pg_roles where rolname = 'llegueya_notificaciones') then
    create role llegueya_notificaciones login password '<<CONTRASEÑA_NOTIFICACIONES>>' noinherit;
  end if;
end $$;
grant svc_catalogo to llegueya_catalogo;
grant svc_comunidad to llegueya_comunidad;
grant svc_eventos to llegueya_eventos;
grant svc_publicidad to llegueya_publicidad;
grant svc_notificaciones to llegueya_notificaciones;

-- El backend hace «set local role svc_*» en cada transacción, así que el login
-- por sí solo no tiene permisos sobre tablas.
-- DSN (Session pooler IPv4, usuario con sufijo del proyecto), una por servicio, p. ej.:
-- DB_CATALOGO_DSN=postgresql://llegueya_catalogo.<proyecto>:<contraseña>@aws-0-us-east-1.pooler.supabase.com:5432/postgres?sslmode=require
-- DB_COMUNIDAD_DSN, DB_EVENTOS_DSN, DB_PUBLICIDAD_DSN y DB_NOTIFICACIONES_DSN: igual, con su login y su contraseña.
