-- LlegueYa · Persistencia de Publicidad (negocios, planes, fotos, pagos) y Notificaciones (la campana).
-- Hasta ahora vivían en memoria y se perdían al reiniciar el servidor. Idempotente: se puede aplicar más de una vez.
-- No toca las tablas de campañas de 20261030000600 (otro modelo, aún sin uso): estas tablas guardan el modelo actual.

-- ---------------------------------------------------------------------------------------------------------------
-- Publicidad
-- ---------------------------------------------------------------------------------------------------------------
create table if not exists publicidad.plan_negocio (
  id text primary key check (char_length(id) between 1 and 80),
  orden bigint generated always as identity,
  nombre text not null check (char_length(nombre) between 1 and 120),
  descripcion text not null default '',
  precio numeric not null check (precio >= 0),
  duracion_dias integer not null check (duracion_dias between 1 and 365),
  destacado boolean not null default false,
  activo boolean not null default true,
  gratuidad_inicial boolean not null default false,
  nivel text not null check (nivel in ('basico','plus','premium')),
  moneda text not null check (moneda in ('PEN','USD')),
  creado_en timestamptz not null default now(),
  actualizado_en timestamptz not null default now()
);

create table if not exists publicidad.solicitud_negocio (
  id text primary key check (char_length(id) between 1 and 80),
  orden bigint generated always as identity,
  usuario_id text not null,
  solicitante text not null,
  negocio text not null,
  rubro text not null,
  descripcion text not null default '',
  contacto text not null default '',
  plan_id text not null,
  creada_en timestamptz not null,
  enlace text not null default '',
  lugar_slug text,
  estado text not null default 'pendiente' check (estado in ('pendiente','aprobada','rechazada')),
  requisitos jsonb not null default '{}' check (jsonb_typeof(requisitos) = 'object'),
  pago text not null default 'pendiente',
  referencia_pago text not null default '',
  monto numeric not null default 0,
  motivo text not null default '',
  inicio timestamptz,
  fin timestamptz,
  direccion text not null default '',
  lat double precision,
  lon double precision,
  ruc text not null default '',
  ofertas jsonb not null default '[]' check (jsonb_typeof(ofertas) = 'array'),
  fotos jsonb not null default '[]' check (jsonb_typeof(fotos) = 'array'),
  videos jsonb not null default '[]' check (jsonb_typeof(videos) = 'array'),
  whatsapp text not null default '',
  horario text not null default '',
  carta jsonb not null default '[]' check (jsonb_typeof(carta) = 'array'),
  servicios jsonb not null default '[]' check (jsonb_typeof(servicios) = 'array'),
  habitaciones integer,
  capacidad integer,
  testimonios jsonb not null default '[]' check (jsonb_typeof(testimonios) = 'array'),
  nivel text not null default 'basico',
  plan_siguiente_id text,
  cambio_tipo text not null default '',
  cambio_pago text not null default '',
  cambio_referencia text not null default '',
  cambio_id text not null default '',
  aplica_desde timestamptz,
  plan_vencido_id text,
  vencido_en timestamptz,
  version bigint not null default 1,
  actualizado_en timestamptz not null default now()
);
-- Control optimista: cada cambio sube la versión y solo se guarda si nadie más cambió el negocio desde que se leyó.
alter table publicidad.solicitud_negocio add column if not exists version bigint not null default 1;
create index if not exists solicitud_negocio_usuario_idx on publicidad.solicitud_negocio (usuario_id);

-- Un comprobante de pago solo vale una vez: la referencia (normalizada) es la clave primaria.
create table if not exists publicidad.referencia_pago (
  referencia text primary key check (char_length(referencia) between 1 and 200),
  solicitud_id text not null,
  cambio text not null default '',
  creado_en timestamptz not null default now()
);

-- Fotos de negocio subidas (el archivo vive en Supabase Storage o en disco); aquí solo quién la subió.
create table if not exists publicidad.foto_negocio (
  nombre text primary key check (char_length(nombre) between 1 and 200),
  usuario_id text not null,
  creado_en timestamptz not null default now()
);
create index if not exists foto_negocio_usuario_idx on publicidad.foto_negocio (usuario_id);

do $$
declare t text;
begin
  foreach t in array array['plan_negocio','solicitud_negocio','referencia_pago','foto_negocio'] loop
    execute format('alter table publicidad.%I enable row level security', t);
    execute format('alter table publicidad.%I force row level security', t);
    execute format('revoke all on publicidad.%I from public', t);
    execute format('grant select, insert, update, delete on publicidad.%I to svc_publicidad', t);
    execute format('drop policy if exists %I on publicidad.%I', t || '_servicio', t);
    -- El servicio decide qué ve cada usuario (directorio público, «mis negocios», administración): la sesión se valida en la API.
    execute format('create policy %I on publicidad.%I for all to svc_publicidad using (true) with check (true)', t || '_servicio', t);
  end loop;
end $$;

-- ---------------------------------------------------------------------------------------------------------------
-- Notificaciones (esquema y rol propios, como los demás servicios)
-- ---------------------------------------------------------------------------------------------------------------
create schema if not exists notificaciones;
revoke all on schema notificaciones from public;
do $$ begin
  if not exists (select 1 from pg_roles where rolname = 'svc_notificaciones') then
    create role svc_notificaciones nologin nosuperuser nocreatedb nocreaterole noinherit nobypassrls;
  end if;
end $$;
grant usage on schema notificaciones to svc_notificaciones;

create table if not exists notificaciones.aviso (
  id text primary key check (char_length(id) between 1 and 80),
  usuario_id text not null check (char_length(usuario_id) between 1 and 60),
  tipo text not null check (char_length(tipo) between 1 and 40),
  titulo text not null check (char_length(titulo) between 1 and 120),
  texto text not null check (char_length(texto) between 1 and 400),
  enlace text not null default '',
  leida boolean not null default false,
  clave text not null default '',
  creada timestamptz not null
);
create index if not exists aviso_usuario_idx on notificaciones.aviso (usuario_id, creada desc);
-- Deduplicación por hito: el mismo aviso (clave) para el mismo usuario existe una sola vez.
create unique index if not exists aviso_usuario_clave_uq on notificaciones.aviso (usuario_id, clave) where clave <> '';

alter table notificaciones.aviso enable row level security;
alter table notificaciones.aviso force row level security;
revoke all on notificaciones.aviso from public;
grant select, insert, update, delete on notificaciones.aviso to svc_notificaciones;
drop policy if exists aviso_propio on notificaciones.aviso;
-- Cada operación fija app.usuario_id con el dueño del aviso; sin ese contexto no se ve ni se escribe nada.
create policy aviso_propio on notificaciones.aviso for all to svc_notificaciones
  using (usuario_id = nullif(current_setting('app.usuario_id', true), ''))
  with check (usuario_id = nullif(current_setting('app.usuario_id', true), ''));

-- Ningún rol de la Data API de Supabase llega a estos esquemas (igual que los demás servicios).
do $$
declare r text;
begin
  foreach r in array array['anon','authenticated','service_role'] loop
    if exists (select 1 from pg_roles where rolname = r) then
      execute format('revoke all on schema notificaciones from %I', r);
      execute format('revoke all on all tables in schema notificaciones from %I', r);
      execute format('revoke all on all tables in schema publicidad from %I', r);
    end if;
  end loop;
end $$;
