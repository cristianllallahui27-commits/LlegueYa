-- LlegueYa · Carta en archivo según el rubro, calificación con estrellas (Plus y Premium) y cobro con Link de Pago de Izipay.
-- Solo aditiva e idempotente: no borra ni cambia datos. La columna `testimonios` (experiencias de clientes) se conserva
-- con lo que ya tenga, pero la aplicación deja de leerla y de mostrarla.

-- 1) Carta en archivo (PDF o imagen) de un negocio: {url, nombre, tipo, bytes}. El archivo vive en el bucket llegueya-fotos.
alter table publicidad.solicitud_negocio add column if not exists carta_archivo jsonb;
do $$
begin
  if not exists (select 1 from pg_constraint where conname = 'solicitud_negocio_carta_archivo_objeto') then
    alter table publicidad.solicitud_negocio add constraint solicitud_negocio_carta_archivo_objeto
      check (carta_archivo is null or jsonb_typeof(carta_archivo) = 'object');
  end if;
end $$;

-- 2) Textos de los planes: solo si siguen siendo los de fábrica (si administración los editó, no se tocan).
-- `sembrar_planes` no actualiza planes existentes, por eso se actualiza aquí.
update publicidad.plan_negocio
   set descripcion = 'Anual. Todo completo: teléfono, horario, web, carta, servicios, habitaciones, carta en archivo y calificación con estrellas.',
       actualizado_en = now()
 where id = 'premium'
   and descripcion = 'Anual. Todo completo: teléfono, horario, web, carta, servicios, habitaciones y experiencias de clientes.';
update publicidad.plan_negocio
   set descripcion = 'Mensual. Más fotos, un video, tu WhatsApp, tu carta en archivo, calificación con estrellas y presencia en Inicio.',
       actualizado_en = now()
 where id = 'plus'
   and descripcion = 'Mensual. Más fotos, un video, tu WhatsApp y presencia en Inicio.';

-- 3) Calificación con estrellas: un voto por persona y negocio (puede cambiarlo o quitarlo).
create table if not exists publicidad.calificacion_negocio (
  negocio_id text not null references publicidad.solicitud_negocio(id) on delete cascade,
  usuario_id text not null check (char_length(usuario_id) between 1 and 80),
  estrellas smallint not null check (estrellas between 1 and 5),
  creado_en timestamptz not null default now(),
  actualizado_en timestamptz not null default now(),
  primary key (negocio_id, usuario_id)
);
create index if not exists calificacion_negocio_usuario_idx on publicidad.calificacion_negocio (usuario_id);

alter table publicidad.calificacion_negocio enable row level security;
alter table publicidad.calificacion_negocio force row level security;
revoke all on publicidad.calificacion_negocio from public;
grant select, insert, update, delete on publicidad.calificacion_negocio to svc_publicidad;
drop policy if exists calificacion_negocio_servicio on publicidad.calificacion_negocio;
-- Igual que las demás tablas del esquema: el servicio decide qué ve cada persona y la sesión se valida en la API.
create policy calificacion_negocio_servicio on publicidad.calificacion_negocio for all to svc_publicidad using (true) with check (true);

do $$
declare r text;
begin
  foreach r in array array['anon','authenticated','service_role'] loop
    if exists (select 1 from pg_roles where rolname = r) then
      execute format('revoke all on publicidad.calificacion_negocio from %I', r);
    end if;
  end loop;
end $$;

-- 4) El bucket de fotos también acepta PDF (cartas, hasta 8 MB; en la aplicación las fotos siguen limitadas a 5 MB).
-- Se UNEN los tipos ya permitidos (sin duplicados) y nunca se baja el límite, para convivir con otras migraciones en
-- cualquier orden. Un bucket sin lista de tipos o sin límite lo conserva así. Sin esquema storage (Docker local) no hace nada.
do $$
begin
  if to_regclass('storage.buckets') is not null then
    update storage.buckets
       set file_size_limit = case when file_size_limit is null then null else greatest(file_size_limit, 8388608) end,
           allowed_mime_types = case when allowed_mime_types is null then null else (
             select array_agg(distinct m order by m) from unnest(allowed_mime_types || array['application/pdf']) as m) end
     where id = 'llegueya-fotos';
  end if;
end
$$;

-- 5) Cobro con el «Link de Pago» de Izipay (sin claves de API).
-- Cada plan puede traer su link de monto fijo; el dueño paga, avisa con su número de operación (pago_reportado, «por verificar»)
-- y administración lo confirma o lo rechaza. Los links vencen como máximo cada 180 días: se cambian en Administración → Planes.
alter table publicidad.plan_negocio add column if not exists link_pago text;
do $$
begin
  if not exists (select 1 from pg_constraint where conname = 'plan_negocio_link_pago_izipay') then
    alter table publicidad.plan_negocio add constraint plan_negocio_link_pago_izipay
      check (link_pago is null or link_pago ~ '^https://checkout\.izipay\.pe/link/[A-Za-z0-9]{1,40}$');
  end if;
end $$;
alter table publicidad.solicitud_negocio add column if not exists pago_reportado jsonb;
do $$
begin
  if not exists (select 1 from pg_constraint where conname = 'solicitud_negocio_pago_reportado_objeto') then
    alter table publicidad.solicitud_negocio add constraint solicitud_negocio_pago_reportado_objeto
      check (pago_reportado is null or jsonb_typeof(pago_reportado) = 'object');
  end if;
end $$;
-- Los dos links creados en el panel de Izipay, solo en planes que aún no tienen uno y que siguen siendo los de fábrica (mismo precio, moneda y duración): no pisa lo que administración haya cambiado.
update publicidad.plan_negocio set link_pago = 'https://checkout.izipay.pe/link/2b3fe0rw4wqium', actualizado_en = now()
 where id = 'plus' and link_pago is null and precio = 25.00 and moneda = 'PEN' and duracion_dias = 30;
update publicidad.plan_negocio set link_pago = 'https://checkout.izipay.pe/link/2b3fe0e9xjbdt2', actualizado_en = now()
 where id = 'premium' and link_pago is null and precio = 59.00 and moneda = 'PEN' and duracion_dias = 365;
