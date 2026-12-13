-- LlegueYa · Un guía acreditado propone lugares SIN permisos de administración y SIN publicar.
-- El backend, tras comprobar que la sesión es de un guía acreditado, fija app.guia_id (su id) y solo puede INSERTAR:
-- lugares arqueológicos o naturales a su nombre en estado 'en_revision' (invisibles al público: las políticas de lectura solo
-- muestran 'publicado'), su destino (si no existía) y las fotos de ese lugar. Administración los publica o los rechaza con un motivo.
-- Aditiva: no borra datos; solo amplía los estados que administración puede escribir.

alter table catalogo.lugar add column if not exists motivo_rechazo text not null default '';
alter table catalogo.lugar drop constraint if exists lugar_motivo_rechazo_check;
alter table catalogo.lugar add constraint lugar_motivo_rechazo_check check (char_length(motivo_rechazo) <= 200);
grant insert, update (motivo_rechazo) on catalogo.lugar to svc_catalogo;

-- Administración ahora también escribe propuestas en revisión o rechazadas (antes solo publicado/retirado).
drop policy if exists lugar_admin on catalogo.lugar;
create policy lugar_admin on catalogo.lugar for all to svc_catalogo
  using (current_setting('app.es_admin', true) = 'true')
  with check (current_setting('app.es_admin', true) = 'true' and estado in ('publicado', 'retirado', 'en_revision', 'rechazado'));

drop policy if exists destino_guia on catalogo.destino;
create policy destino_guia on catalogo.destino for insert to svc_catalogo
  with check (coalesce(current_setting('app.guia_id', true), '') <> '' and estado = 'publicado' and zona = 'Ayacucho');

drop policy if exists lugar_guia on catalogo.lugar;
create policy lugar_guia on catalogo.lugar for insert to svc_catalogo
  with check (coalesce(current_setting('app.guia_id', true), '') <> ''
              and aportado_por = current_setting('app.guia_id', true)
              and tipo in ('arqueologico', 'natural')
              and estado = 'en_revision');

-- La foto de una propuesta: el lugar aún no es público, por eso se comprueba contra la propia fila del guía
-- (la política de lectura no la muestra; se permite leer SOLO la fila propia para esta comprobación).
drop policy if exists lugar_guia_propio on catalogo.lugar;
create policy lugar_guia_propio on catalogo.lugar for select to svc_catalogo
  using (coalesce(current_setting('app.guia_id', true), '') <> '' and aportado_por = current_setting('app.guia_id', true));

drop policy if exists foto_guia on catalogo.foto_externa;
create policy foto_guia on catalogo.foto_externa for insert to svc_catalogo
  with check (coalesce(current_setting('app.guia_id', true), '') <> ''
              and exists (select 1 from catalogo.lugar l where l.id = lugar_id and l.aportado_por = current_setting('app.guia_id', true)
                          and l.estado = 'en_revision'));
