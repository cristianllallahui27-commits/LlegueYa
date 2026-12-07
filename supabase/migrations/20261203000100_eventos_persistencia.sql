-- LlegueYa · Persistencia del calendario de eventos (foto, historia y programa por día).
-- El servicio de eventos guardaba todo en memoria y se perdía al reiniciar. Estas tablas guardan el evento
-- público tal como lo maneja el dominio. Idempotente: se puede aplicar más de una vez.

create table if not exists eventos.calendario (
  id uuid primary key,
  titulo text not null check (char_length(titulo) between 1 and 200),
  descripcion text not null default '',
  lugar_texto text not null default '',
  lugar_slug text,
  inicio date not null,
  fin date not null,
  estado text not null check (estado in ('confirmado','cancelado','finalizado')),
  fecha_referencial boolean not null default false,
  fuente text not null default '',
  fuente_url text not null default '',
  foto_url text,
  historia text not null default '' check (char_length(historia) <= 1200),
  programa jsonb not null default '[]' check (jsonb_typeof(programa) = 'array'),
  creado_en timestamptz not null default now(),
  actualizado_en timestamptz not null default now(),
  check (fin >= inicio)
);

create table if not exists eventos.calendario_suscripcion (
  usuario_id uuid not null,
  evento_id uuid not null references eventos.calendario(id) on delete cascade,
  creado_en timestamptz not null default now(),
  primary key (usuario_id, evento_id)
);

-- Marca de que los eventos iniciales ya se sembraron una vez (si el admin los borra, no reaparecen).
create table if not exists eventos.calendario_siembra (
  clave text primary key,
  creado_en timestamptz not null default now()
);

alter table eventos.calendario enable row level security;
alter table eventos.calendario force row level security;
alter table eventos.calendario_suscripcion enable row level security;
alter table eventos.calendario_suscripcion force row level security;
alter table eventos.calendario_siembra enable row level security;
alter table eventos.calendario_siembra force row level security;
revoke all on eventos.calendario, eventos.calendario_suscripcion, eventos.calendario_siembra from public;

grant select, insert, update, delete on eventos.calendario to svc_eventos;
grant select, insert, delete on eventos.calendario_suscripcion to svc_eventos;
grant select, insert on eventos.calendario_siembra to svc_eventos;

-- Cualquiera ve el calendario; solo administración (app.es_admin) lo cambia.
drop policy if exists calendario_lectura on eventos.calendario;
create policy calendario_lectura on eventos.calendario for select to svc_eventos using (true);
drop policy if exists calendario_admin on eventos.calendario;
create policy calendario_admin on eventos.calendario for all to svc_eventos
  using (current_setting('app.es_admin', true) = 'true')
  with check (current_setting('app.es_admin', true) = 'true');

-- Cada usuario ve y cambia solo sus suscripciones.
drop policy if exists suscripcion_propia on eventos.calendario_suscripcion;
create policy suscripcion_propia on eventos.calendario_suscripcion for all to svc_eventos
  using (usuario_id = nullif(current_setting('app.usuario_id', true), '')::uuid)
  with check (usuario_id = nullif(current_setting('app.usuario_id', true), '')::uuid);

drop policy if exists siembra_admin on eventos.calendario_siembra;
create policy siembra_admin on eventos.calendario_siembra for all to svc_eventos
  using (current_setting('app.es_admin', true) = 'true')
  with check (current_setting('app.es_admin', true) = 'true');
