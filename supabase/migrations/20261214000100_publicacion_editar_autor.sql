-- LlegueYa · El autor edita (texto y lugar) y elimina (baja lógica) sus propias publicaciones.
-- Solo aditiva e idempotente: no borra ni cambia datos existentes. Las publicaciones ya publicadas quedan editables por su autor
-- sin migrar nada (todo se decide por autor_id).

alter table comunidad.publicacion add column if not exists editado_en timestamptz;

-- Columnas mínimas que puede tocar el servicio: texto, lugar y fecha de edición (estado ya tiene grant desde 20261118000100).
grant update (texto, lugar_slug, editado_en, estado) on comunidad.publicacion to svc_comunidad;

-- Edición: solo el autor, solo mientras la publicación está publicada o en revisión, y sin cambiar su estado.
drop policy if exists publicacion_autor_edicion on comunidad.publicacion;
create policy publicacion_autor_edicion on comunidad.publicacion for update to svc_comunidad
  using (autor_id = nullif(current_setting('app.usuario_id', true), '')::uuid and estado in ('publicado', 'en_revision'))
  with check (autor_id = nullif(current_setting('app.usuario_id', true), '')::uuid and estado in ('publicado', 'en_revision', 'retirado'));

-- Baja lógica: el autor solo puede pasar la suya a «retirado» (nunca a otro estado, como pasar a «publicado» saltándose la revisión).
drop policy if exists publicacion_autor_baja on comunidad.publicacion;
create policy publicacion_autor_baja on comunidad.publicacion for update to svc_comunidad
  using (autor_id = nullif(current_setting('app.usuario_id', true), '')::uuid and estado in ('publicado', 'en_revision'))
  with check (autor_id = nullif(current_setting('app.usuario_id', true), '')::uuid and estado = 'retirado');

-- Las políticas de UPDATE se combinan con OR y no ven el estado anterior: este disparador impide que quien no es administrador
-- (el servicio de Comunidad, rol svc_comunidad; los demás roles y el propietario de migraciones no se ven afectados) cambie el estado a otro distinto de «retirado» (p. ej. de «en_revision» a «publicado»).
create or replace function comunidad.validar_edicion_publicacion() returns trigger language plpgsql set search_path='' as $$
begin
  if current_user = 'svc_comunidad' and coalesce(current_setting('app.es_admin', true), '') <> 'true'
     and new.estado is distinct from old.estado and new.estado <> 'retirado' then
    raise exception 'Solo administración cambia el estado de una publicación (el autor solo puede retirarla)' using errcode = '42501';
  end if;
  return new;
end $$;
drop trigger if exists publicacion_validar_edicion on comunidad.publicacion;
create trigger publicacion_validar_edicion before update on comunidad.publicacion
  for each row execute function comunidad.validar_edicion_publicacion();
