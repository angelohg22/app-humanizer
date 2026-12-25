-- Solo si ya creaste la BD con una versión anterior de schema.sql.
-- Orden: primero migracion_001 (si no la corriste), luego esta.

alter table investigaciones add column if not exists borrador      text not null default '';
alter table investigaciones add column if not exists pulido        text not null default '';
alter table investigaciones add column if not exists pulido_base   text not null default '';
alter table investigaciones add column if not exists observaciones text not null default '';

alter table usos drop constraint if exists usos_tipo_uso_check;
alter table usos add constraint usos_tipo_uso_check
  check (tipo_uso in ('reescritura', 'tarjeta', 'resumen', 'sintesis', 'pulido'));
