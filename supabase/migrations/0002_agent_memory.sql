-- Round 14: long-term agent memory (spam pages seen before, per-site history, notes). Content is short plain text
-- with PII masked before it is stored. The embedding uses the pgvector extension created in 0001.

create table if not exists public.agent_memory (
  id bigint generated always as identity primary key,
  kind text not null,             -- 'spam_page' | 'site_history' | 'note'
  subject text not null,          -- usually a host
  agent text not null,
  content text not null,          -- short plain-text memory (<= 1000 chars), no PII
  content_hash text not null,
  data jsonb not null default '{}'::jsonb,
  embedding extensions.vector(768),
  created_at timestamptz not null default now(),
  last_seen timestamptz not null default now(),
  hits int not null default 1,
  unique (kind, subject, content_hash)
);

create index if not exists agent_memory_subject_idx on public.agent_memory (subject);
create index if not exists agent_memory_embedding_idx on public.agent_memory using hnsw (embedding extensions.vector_cosine_ops);
alter table public.agent_memory enable row level security;

-- The backend's login role (kavach_app) must be able to use the vector type, which lives in the extensions schema.
-- USAGE only: it can reference the type and its functions, not create anything there. Applied 14 Dec 2026.
do $$ begin
  if exists (select 1 from pg_roles where rolname = 'kavach_app') then
    grant usage on schema extensions to kavach_app;
  end if;
end $$;
