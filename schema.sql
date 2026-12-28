-- Ejecuta esto una vez en Supabase: SQL Editor → New query → pegar → Run.

create table if not exists perfiles (
  id          bigint generated always as identity primary key,
  nombre      text not null unique,
  tarjeta     text not null default '',
  muestras    text not null default '',
  notas       text not null default '',
  actualizado timestamptz not null default now()
);

create table if not exists usos (
  id              bigint generated always as identity primary key,
  creado          timestamptz not null default now(),
  perfil_id       bigint references perfiles(id) on delete set null,
  tipo_uso        text not null check (tipo_uso in ('reescritura', 'tarjeta', 'resumen', 'sintesis', 'pulido')),
  modelo          text not null,
  tokens_entrada  integer not null default 0,
  tokens_salida   integer not null default 0,
  costo_usd       numeric(12, 6) not null default 0,
  nivel           text,
  tipo_trabajo    text,
  texto_original  text not null default '',
  texto_resultado text not null default ''
);

create index if not exists usos_creado_idx on usos (creado desc);

-- Investigaciones: una por trabajo, con su consigna, la última síntesis y el borrador propio.
create table if not exists investigaciones (
  id          bigint generated always as identity primary key,
  titulo      text not null unique,
  consigna    text not null default '',
  sintesis    text not null default '',
  borrador      text not null default '',
  pulido        text not null default '',
  pulido_base   text not null default '',
  observaciones text not null default '',
  creado      timestamptz not null default now(),
  actualizado timestamptz not null default now()
);

-- Fuentes: una ficha-resumen por link o texto pegado.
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


-- Seguridad: activamos RLS sin políticas, así la clave pública (anon) NO puede
-- leer ni escribir nada. La app usa la clave secreta (rol service_role), que solo
-- vive en los secrets de Streamlit y salta RLS.
alter table perfiles enable row level security;
alter table usos     enable row level security;
alter table investigaciones enable row level security;
alter table fuentes  enable row level security;

-- Permisos: desde 2026 los proyectos nuevos de Supabase no dan acceso automático a
-- las tablas creadas por SQL. Solo se lo damos al rol de la app; anon queda fuera.
revoke all on table perfiles, usos, investigaciones, fuentes from anon, authenticated;
grant select, insert, update, delete on table perfiles, usos, investigaciones, fuentes to service_role;
