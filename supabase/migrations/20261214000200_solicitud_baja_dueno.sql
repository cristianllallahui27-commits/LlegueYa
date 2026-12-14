-- LlegueYa · Baja lógica de un negocio o guía por su dueño: nuevo estado «retirada» en publicidad.solicitud_negocio.
-- Solo amplía el CHECK (no borra ni cambia filas) y es idempotente.
do $$
declare c text;
begin
  for c in select conname from pg_constraint
           where conrelid = 'publicidad.solicitud_negocio'::regclass and contype = 'c'
             and pg_get_constraintdef(oid) like '%estado%pendiente%aprobada%rechazada%' and pg_get_constraintdef(oid) not like '%retirada%'
  loop
    execute format('alter table publicidad.solicitud_negocio drop constraint %I', c);
  end loop;
  if not exists (select 1 from pg_constraint where conrelid = 'publicidad.solicitud_negocio'::regclass and conname = 'solicitud_negocio_estado_check') then
    alter table publicidad.solicitud_negocio add constraint solicitud_negocio_estado_check
      check (estado in ('pendiente', 'aprobada', 'rechazada', 'retirada'));
  end if;
end $$;
