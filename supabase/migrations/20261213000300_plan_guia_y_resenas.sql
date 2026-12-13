-- Plan Guía (S/ 20 al año, exclusivo del rubro «guía de turismo»), ficha del guía y reseñas con comentario.
-- Aditiva: no borra ni modifica datos existentes. Se puede ejecutar más de una vez.

-- 1) Ficha del guía: UN jsonb compacto dentro de la solicitud (apodo, servicios, experiencia, libro, lugares, plus, numero, local).
--    Un jsonb por solicitud evita una tabla por cada lista corta (servicios, lugares) y sus uniones; solo los guías la llenan
--    (null en los demás negocios, que no ocupan espacio). Los límites de longitud los valida la aplicación.
alter table publicidad.solicitud_negocio add column if not exists ficha jsonb;
do $$ begin
  if not exists (select 1 from pg_constraint where conname = 'solicitud_negocio_ficha_objeto') then
    alter table publicidad.solicitud_negocio add constraint solicitud_negocio_ficha_objeto
      check (ficha is null or (jsonb_typeof(ficha) = 'object' and pg_column_size(ficha) <= 4096));
  end if;
end $$;

-- 2) Reseñas: comentario corto opcional y nombre público guardado (nunca el nombre real ni el correo).
alter table publicidad.calificacion_negocio add column if not exists comentario text;
alter table publicidad.calificacion_negocio add column if not exists autor_nombre text;
do $$ begin
  if not exists (select 1 from pg_constraint where conname = 'calificacion_comentario_largo') then
    alter table publicidad.calificacion_negocio add constraint calificacion_comentario_largo
      check (comentario is null or char_length(comentario) <= 200);
  end if;
  if not exists (select 1 from pg_constraint where conname = 'calificacion_autor_largo') then
    alter table publicidad.calificacion_negocio add constraint calificacion_autor_largo
      check (autor_nombre is null or char_length(autor_nombre) <= 100);
  end if;
end $$;
create index if not exists calificacion_negocio_recientes_idx on publicidad.calificacion_negocio (negocio_id, actualizado_en desc);

-- 3) Planes de guía: niveles nuevos 'guia_prueba' (20 días gratis, una sola vez por persona) y 'guia' (365 días, S/ 20).
alter table publicidad.plan_negocio drop constraint if exists plan_negocio_nivel_check;
alter table publicidad.plan_negocio add constraint plan_negocio_nivel_check check (nivel in ('basico', 'plus', 'premium', 'guia_prueba', 'guia'));
insert into publicidad.plan_negocio (id, nombre, descripcion, precio, moneda, duracion_dias, destacado, activo, gratuidad_inicial, nivel)
values ('guia_prueba', 'Prueba Guía', 'Gratis por 20 días, una sola vez. Lo básico de tu ficha de guía; al terminar, paga el Plan Guía para seguir visible.',
        0, 'PEN', 20, false, true, false, 'guia_prueba')
on conflict (id) do nothing;
insert into publicidad.plan_negocio (id, nombre, descripcion, precio, moneda, duracion_dias, destacado, activo, gratuidad_inicial, nivel, link_pago)
values ('guia', 'Plan Guía', 'Anual. Solo para guías de turismo acreditados: ficha con 6 fotos, reseñas y propuestas de lugares.',
        20, 'PEN', 365, false, true, false, 'guia', 'https://checkout.izipay.pe/link/2b3fe0zoz4gq7a')
on conflict (id) do nothing;
-- Si el plan ya existía sin link, se lo ponemos (solo si está vacío: no pisa uno que administración haya cambiado).
update publicidad.plan_negocio set link_pago = 'https://checkout.izipay.pe/link/2b3fe0zoz4gq7a', actualizado_en = now()
 where id = 'guia' and link_pago is null;
