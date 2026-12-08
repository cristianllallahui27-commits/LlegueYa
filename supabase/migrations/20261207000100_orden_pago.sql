-- LlegueYa · Órdenes de pago en línea (Izipay y su simulador) para cobrar los planes de negocio.
-- Cada intento de cobro es una fila: la pasarela recibe solo su id (vads_order_id) y su trans_id de 6 dígitos.
-- No confundir con publicidad.pago (20261030000600): ese modelo viejo de campañas sigue sin uso.
-- Idempotente: se puede aplicar más de una vez.

create table if not exists publicidad.orden_pago (
  id uuid primary key,
  solicitud_id text not null check (char_length(solicitud_id) between 1 and 80),
  usuario_id text not null check (char_length(usuario_id) between 1 and 80),
  tipo text not null check (tipo in ('inicial','cambio')),
  cambio_id text,
  plan_id text not null check (char_length(plan_id) between 1 and 80),
  monto numeric not null check (monto > 0),
  moneda text not null check (moneda in ('PEN','USD')),
  proveedor text not null check (proveedor in ('izipay','simulador')),
  trans_id text not null check (trans_id ~ '^[0-9]{6}$'),
  trans_fecha timestamptz not null,
  -- «revisar»: la pasarela cobró pero el pago no se pudo aplicar al plan; administración lo resuelve (o reembolsa).
  estado text not null default 'creada' check (estado in ('creada','en_proceso','pagada','rechazada','revisar')),
  trans_uuid text check (trans_uuid is null or char_length(trans_uuid) between 1 and 64),
  creada_en timestamptz not null default now(),
  actualizada_en timestamptz not null default now()
);
-- Izipay exige trans_id único por día (UTC) y tienda.
create unique index if not exists orden_pago_trans_uq on publicidad.orden_pago (((trans_fecha at time zone 'UTC')::date), trans_id);
create index if not exists orden_pago_solicitud_idx on publicidad.orden_pago (solicitud_id, creada_en desc);

alter table publicidad.orden_pago enable row level security;
alter table publicidad.orden_pago force row level security;
revoke all on publicidad.orden_pago from public;
grant select, insert, update, delete on publicidad.orden_pago to svc_publicidad;
drop policy if exists orden_pago_servicio on publicidad.orden_pago;
-- El servicio decide quién ve cada orden (solo su dueño): la sesión se valida en la API.
create policy orden_pago_servicio on publicidad.orden_pago for all to svc_publicidad using (true) with check (true);

-- Ningún rol de la Data API de Supabase llega a esta tabla (igual que las demás de Publicidad).
do $$
declare r text;
begin
  foreach r in array array['anon','authenticated','service_role'] loop
    if exists (select 1 from pg_roles where rolname = r) then
      execute format('revoke all on publicidad.orden_pago from %I', r);
    end if;
  end loop;
end $$;
