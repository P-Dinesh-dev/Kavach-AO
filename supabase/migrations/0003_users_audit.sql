-- Round R4: named users with roles (analyst, admin) and an audit trail of critical actions.
-- Password hashes are bcrypt. Row level security is on for both tables, as in 0001: the browser has no policy
-- and the backend uses its BYPASSRLS login, so neither table can be read with the publishable key.

create table if not exists public.users (
  username text primary key,
  password_hash text not null,
  role text not null check (role in ('analyst', 'admin')),
  disabled boolean not null default false,
  created_at timestamptz default now()
);

create table if not exists public.audit_log (
  id bigint generated always as identity primary key,
  ts timestamptz default now(),
  username text,
  role text,
  action text not null,
  target text,
  ip text,
  status int,
  detail jsonb not null default '{}'::jsonb
);
create index if not exists audit_log_ts_idx on public.audit_log (ts desc);

alter table public.users enable row level security;
alter table public.audit_log enable row level security;

-- The backend's login role (kavach_app), if it exists. The audit log is append-only for the app: no update, no delete.
do $$ begin
  if exists (select 1 from pg_roles where rolname = 'kavach_app') then
    grant select, insert, update on public.users to kavach_app;
    grant select, insert on public.audit_log to kavach_app;
    grant usage on sequence public.audit_log_id_seq to kavach_app;
  end if;
end $$;

-- Default privileges in this project grant everything to kavach_app; take back what an append-only audit trail
-- (and a user table that is only ever disabled, never deleted) must not allow.
do $$ begin
  if exists (select 1 from pg_roles where rolname = 'kavach_app') then
    revoke update, delete, truncate on public.audit_log from kavach_app;
    revoke delete, truncate on public.users from kavach_app;
  end if;
end $$;
