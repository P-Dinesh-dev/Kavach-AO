-- Kavach core schema. Five plan tables + events (replay) + pages/campaigns (pgvector).
create extension if not exists vector with schema extensions;

create table if not exists public.domains (
  id bigint generated always as identity primary key,
  domain text not null unique,
  suffix text,
  organisation text,
  state text,
  sector text,
  first_seen timestamptz not null default now(),
  verified_owner boolean not null default false,
  ownership_token text
);

create table if not exists public.scans (
  id uuid primary key default gen_random_uuid(),
  domain text not null,
  target text not null,
  kind text not null default 'scan',            -- 'scan' | 'hunt'
  started timestamptz not null default now(),
  finished timestamptz,
  risk_score int check (risk_score between 0 and 100),
  level text,                                   -- green | amber | red | unknown
  headline text,
  status text not null default 'running'        -- running | done | failed
);
create index if not exists scans_domain_idx on public.scans (domain, started desc);

create table if not exists public.findings (
  id bigint generated always as identity primary key,
  scan_id uuid not null references public.scans(id) on delete cascade,
  agent text not null,
  kind text not null,
  severity int not null check (severity between 0 and 100),
  summary text not null,
  url text,
  data jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);
create index if not exists findings_scan_idx on public.findings (scan_id);

create table if not exists public.evidence (
  id bigint generated always as identity primary key,
  finding_id bigint references public.findings(id) on delete cascade,
  scan_id uuid references public.scans(id) on delete cascade,
  type text not null,                           -- screenshot | redirect_chain | search_result | url | html
  file_path text,
  content text,
  captured_at timestamptz not null default now()
);
create index if not exists evidence_scan_idx on public.evidence (scan_id);

create table if not exists public.watchlist (
  id bigint generated always as identity primary key,
  domain text not null unique,
  first_confirmed timestamptz not null default now(),
  last_checked timestamptz not null default now(),
  still_compromised boolean not null default true,
  reported_to_certin date,
  last_scan_id uuid references public.scans(id) on delete set null,
  notes text
);

create table if not exists public.scan_events (
  id text primary key,
  scan_id uuid not null references public.scans(id) on delete cascade,
  agent text not null,
  type text not null,
  message text not null default '',
  data jsonb not null default '{}'::jsonb,
  ts timestamptz not null
);
create index if not exists scan_events_scan_idx on public.scan_events (scan_id, ts);

-- Campaign analysis (Phase 4): one embedding per confirmed spam page.
create table if not exists public.campaigns (
  id bigint generated always as identity primary key,
  label text not null,
  template_hint text,
  created_at timestamptz not null default now()
);

create table if not exists public.spam_pages (
  id bigint generated always as identity primary key,
  url text not null unique,
  domain text not null,
  title text,
  text_excerpt text,
  outbound_domains text[] not null default '{}',
  embedding extensions.vector(768),
  campaign_id bigint references public.campaigns(id) on delete set null,
  captured_at timestamptz not null default now()
);
create index if not exists spam_pages_domain_idx on public.spam_pages (domain);

-- Twin Hunter (Phase 4)
create table if not exists public.lookalikes (
  id bigint generated always as identity primary key,
  domain text not null unique,
  resembles text not null,
  similarity real,
  age_days int,
  first_seen timestamptz not null default now(),
  verdict text,
  data jsonb not null default '{}'::jsonb
);

-- Row level security: the backend uses a BYPASSRLS role; the browser only reads aggregate data via the API.
alter table public.domains enable row level security;
alter table public.scans enable row level security;
alter table public.findings enable row level security;
alter table public.evidence enable row level security;
alter table public.watchlist enable row level security;
alter table public.scan_events enable row level security;
alter table public.campaigns enable row level security;
alter table public.spam_pages enable row level security;
alter table public.lookalikes enable row level security;
