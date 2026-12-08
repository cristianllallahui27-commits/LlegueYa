-- LlegueYa · Borrar comentario propio y reportar comentarios; avisos a administradores.
-- Solo aditiva e idempotente (no borra ni cambia datos). El borrado es lógico: el comentario pasa a estado «retirado».

-- El autor puede retirar su propio comentario (nunca el ajeno ni cambiarlo a otro estado).
-- La columna estado ya tiene grant de update desde 20261118000100_administracion.sql; se repite por si falta.
grant update (estado) on comunidad.comentario to svc_comunidad;
drop policy if exists comentario_autor_baja on comunidad.comentario;
create policy comentario_autor_baja on comunidad.comentario for update to svc_comunidad
  using (autor_id = nullif(current_setting('app.usuario_id', true), '')::uuid)
  with check (autor_id = nullif(current_setting('app.usuario_id', true), '')::uuid and estado = 'retirado');

-- Reportes de comentario: reporte.objetivo_tipo es texto libre ('publicacion' | 'comentario'); no cambia el esquema.
-- Avisos a administradores: se guardan en notificaciones.aviso con usuario_id = 'rol:admin' (columna de texto existente)
-- y cada administrador recibe su copia al abrir la campana; no hace falta ninguna columna nueva.

-- Borrar (retirar) un comentario cuyo padre es de otra persona y ya está retirado: el trigger buscaba el padre bajo RLS
-- también en UPDATE y fallaba con 23503. Ahora el padre se valida solo al insertar; en UPDATE padre, raíz, objetivo,
-- autor y profundidad siguen siendo inmutables (primer bloque), así que no hay nada nuevo que validar.
create or replace function comunidad.validar_hilo() returns trigger language plpgsql set search_path='' as $$
declare padre comunidad.comentario;
begin
 if tg_op='UPDATE' then
   if (new.padre_id,new.raiz_id,new.objetivo_tipo,new.objetivo_id,new.autor_id,new.profundidad)
      is distinct from
      (old.padre_id,old.raiz_id,old.objetivo_tipo,old.objetivo_id,old.autor_id,old.profundidad)
   then raise exception 'La identidad y el enlace del comentario son inmutables' using errcode='23514'; end if;
   return new;
 end if;
 if new.padre_id is not null then
   select * into padre from comunidad.comentario where id=new.padre_id;
   if not found then raise exception 'Padre inexistente' using errcode='23503'; end if;
   if (new.objetivo_tipo,new.objetivo_id) is distinct from (padre.objetivo_tipo,padre.objetivo_id)
     or new.raiz_id<>coalesce(padre.raiz_id,padre.id)
     or new.profundidad<>padre.profundidad+1
   then raise exception 'Hilo, raíz o profundidad incorrectos' using errcode='23514'; end if;
 end if;
 return new;
end $$;

-- Un solo reporte pendiente por persona y comentario, también con peticiones simultáneas.
-- Parcial a los reportes de comentario (nuevos): no choca con datos existentes.
create unique index if not exists reporte_comentario_pendiente_uq
  on comunidad.reporte (autor_id, objetivo_id) where objetivo_tipo = 'comentario' and estado = 'pendiente';
