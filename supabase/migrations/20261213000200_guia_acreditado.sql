-- LlegueYa · Guía de turismo acreditado.
-- 1) Publicidad: la acreditación del guía (carné o credencial en PDF o imagen) se guarda en la solicitud; el archivo es privado
--    (solo el dueño y administración lo leen desde el backend).
-- 2) Catálogo: los lugares que propone un guía acreditado (arqueología o naturaleza) llevan quién y cuándo los aportó.
-- Aditiva e idempotente; no borra ni cambia datos existentes.

alter table publicidad.solicitud_negocio add column if not exists acreditacion jsonb;
do $$
begin
  if not exists (select 1 from pg_constraint where conname = 'solicitud_negocio_acreditacion_objeto') then
    alter table publicidad.solicitud_negocio add constraint solicitud_negocio_acreditacion_objeto
      check (acreditacion is null or jsonb_typeof(acreditacion) = 'object');
  end if;
end $$;

alter table catalogo.lugar add column if not exists aportado_por text;
alter table catalogo.lugar add column if not exists aportado_nombre text not null default '';
alter table catalogo.lugar add column if not exists aportado_en timestamptz;
alter table catalogo.lugar drop constraint if exists lugar_aportado_nombre_check;
alter table catalogo.lugar add constraint lugar_aportado_nombre_check check (char_length(aportado_nombre) <= 160);
create index if not exists lugar_aportado_por_idx on catalogo.lugar (aportado_por) where aportado_por is not null;

-- Las escribe el backend (con app.es_admin fijado tras comprobar que es administración o un guía acreditado).
grant insert, update (aportado_por, aportado_nombre, aportado_en) on catalogo.lugar to svc_catalogo;
