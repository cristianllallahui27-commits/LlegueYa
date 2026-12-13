-- LlegueYa · El plan Básico no tiene fecha límite: su duración es 0 (sin fecha). Los planes de pago siguen de 1 a 365 días.
-- Aditiva e idempotente: solo cambia la regla de duración y la fila de los planes de nivel básico; no borra datos.
-- Las solicitudes ya aprobadas en Básico no cambian (su fin ya es nulo).

alter table publicidad.plan_negocio drop constraint if exists plan_negocio_duracion_dias_check;
alter table publicidad.plan_negocio drop constraint if exists plan_negocio_duracion_por_nivel;

update publicidad.plan_negocio set duracion_dias = 0, actualizado_en = now()
 where nivel = 'basico' and duracion_dias <> 0;

alter table publicidad.plan_negocio add constraint plan_negocio_duracion_por_nivel
  check ((nivel = 'basico' and duracion_dias = 0) or (nivel <> 'basico' and duracion_dias between 1 and 365));
