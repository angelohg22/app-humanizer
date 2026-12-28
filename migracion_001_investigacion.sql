-- Solo si ya ejecutaste la versión anterior de schema.sql.
-- Si vas a crear la BD desde cero, usa schema.sql y omite este archivo.

alter table usos drop constraint if exists usos_tipo_uso_check;
alter table usos add constraint usos_tipo_uso_check
  check (tipo_uso in ('reescritura', 'tarjeta', 'resumen', 'sintesis'));

create table if not exists investigaciones (
  id          bigint generated always as identity primary key,
  titulo      text not null unique,
  consigna    text not null default '',
  sintesis    text not null default '',
  creado      timestamptz not null default now(),
  actualizado timestamptz not null default now()
);

create table if not exists fuentes (
  id               bigint generated always as identity primary key,
  investigacion_id bigint not null references investigaciones(id) on delete cascade,
  url              text not null default '',
  titulo           text not null default '',
  autor            text not null default '',
  anio             text not null default 's.f.',
  referencia       text not null default '',
  resumen          text not null default '',
  texto            text not null default '',
  creado           timestamptz not null default now()
);

create index if not exists fuentes_inv_idx on fuentes (investigacion_id);

alter table investigaciones enable row level security;
alter table fuentes         enable row level security;

-- Mismos permisos que en schema.sql.
revoke all on table investigaciones, fuentes from anon, authenticated;
grant select, insert, update, delete on table investigaciones, fuentes to service_role;
