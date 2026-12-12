-- LlegueYa · Ajustes globales (música de bienvenida de la puerta de acceso). Solo aditiva.
-- catalogo.ajuste guarda pares clave/valor; las claves «musica_puerta» y «sonido_aviso» apuntan al archivo que subió administración
-- (el audio vive en el bucket privado llegueya-fotos y lo sirve el backend).
create table if not exists catalogo.ajuste (
  clave text primary key check (clave ~ '^[a-z0-9_.-]{1,60}$'),
  valor jsonb not null,
  actualizado timestamptz not null default now()
);

alter table catalogo.ajuste enable row level security;
alter table catalogo.ajuste force row level security;
revoke all on catalogo.ajuste from public;
grant select, insert, update, delete on catalogo.ajuste to svc_catalogo;

-- Cualquiera puede leer los ajustes; solo administración (app.es_admin) puede cambiarlos.
drop policy if exists ajuste_lectura on catalogo.ajuste;
create policy ajuste_lectura on catalogo.ajuste for select to svc_catalogo using (true);
drop policy if exists ajuste_admin on catalogo.ajuste;
create policy ajuste_admin on catalogo.ajuste for all to svc_catalogo
  using (current_setting('app.es_admin', true) = 'true')
  with check (current_setting('app.es_admin', true) = 'true');

-- El bucket de fotos también acepta audio y video MP4 (hasta 20 MB; las fotos siguen limitadas a 5 MB en la aplicación).
-- Se UNEN los tipos ya permitidos y se conserva el límite mayor, para convivir con otras migraciones en cualquier orden.
-- En un PostgreSQL sin esquema storage (Docker local) no hace nada.
do $$
begin
  if to_regclass('storage.buckets') is not null then
    update storage.buckets
       set file_size_limit = case when file_size_limit is null then null else greatest(file_size_limit, 20971520) end,
           allowed_mime_types = case when allowed_mime_types is null then null else (
             select array_agg(distinct m order by m)
               from unnest(allowed_mime_types
                           || array['image/jpeg', 'image/png', 'image/webp',
                                    'audio/mpeg', 'audio/mp4', 'audio/ogg', 'audio/webm', 'video/mp4']) as m) end
     where id = 'llegueya-fotos';
  end if;
end
$$;
