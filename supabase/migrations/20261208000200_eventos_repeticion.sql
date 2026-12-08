-- LlegueYa · Fiestas que se repiten solas cada año (portada siempre con la próxima).
-- Solo aditiva e idempotente: no borra ni sobrescribe datos. Se ejecuta con el dueño de la tabla (omite RLS);
-- svc_eventos ya tiene los permisos de la tabla completa, que cubren la columna nueva.
--   'no'     no se repite (por defecto)
--   'anual'  misma fecha cada año
--   'pascua' fecha móvil según el Domingo de Pascua (Semana Santa, Carnaval)

alter table eventos.calendario add column if not exists repeticion text not null default 'no';

do $$
begin
  if not exists (select 1 from pg_constraint where conname = 'calendario_repeticion_check' and conrelid = 'eventos.calendario'::regclass) then
    alter table eventos.calendario add constraint calendario_repeticion_check check (repeticion in ('no','anual','pascua'));
  end if;
end $$;

-- Los datos iniciales se aplican una sola vez (marca en calendario_siembra): si luego el administrador
-- cambia la repetición o borra el Carnaval, volver a ejecutar esta migración no lo deshace.
do $migracion$
begin
  insert into eventos.calendario_siembra(clave) values ('repeticion-2026') on conflict do nothing;
  if not found then
    return;
  end if;

-- Solo la columna nueva, y solo si el administrador no la cambió (sigue en 'no').
  update eventos.calendario set repeticion = 'anual'
   where repeticion = 'no' and titulo in ('Aniversario de la Batalla de Ayacucho', 'Aniversario de la fundación de Huamanga', 'Vilcas Raymi', 'Yaku Raymi');
  update eventos.calendario set repeticion = 'pascua'
   where repeticion = 'no' and titulo = 'Semana Santa en Ayacucho';
  
  -- Carnaval Ayacuchano (fechas referenciales de 2027; Pascua 2027 es el 28 de marzo). Solo si no existe uno con ese título.
  insert into eventos.calendario(id, titulo, descripcion, lugar_texto, lugar_slug, inicio, fin, estado, fecha_referencial,
                                 fuente, fuente_url, foto_url, historia, programa, repeticion)
  select 'e0000001-0000-4000-8000-000000000006', 'Carnaval Ayacuchano',
         'Fiesta popular de febrero con comparsas, coplas y contrapunteo en las calles de Huamanga. Su fecha cambia cada año según la Pascua.',
         'Huamanga', 'plaza-mayor-huamanga', date '2027-02-06', date '2027-02-09', 'confirmado', true,
         'Guía del viajero Ayacucho · PROMPERÚ',
         'https://cdn.www.gob.pe/uploads/document/file/5534841/4924195-guia-del-viajero-ayacucho-espanol.pdf', null,
         'El Carnaval Ayacuchano es una de las fiestas populares más importantes de la región, celebrada en febrero con comparsas, coplas, el contrapunteo y la participación de los barrios de Huamanga. Fue declarado Patrimonio Cultural de la Nación. Sus fechas exactas se confirman cada año.',
         '[]'::jsonb, 'pascua'
   where not exists (select 1 from eventos.calendario where titulo = 'Carnaval Ayacuchano' or id = 'e0000001-0000-4000-8000-000000000006');
end
$migracion$;
