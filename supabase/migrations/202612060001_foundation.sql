-- ASTRA Phase 1 identity, preferences, provider registry, and audit foundation.
-- Apply only to the intended Supabase project after reviewing the target database.

create table if not exists public.users (
  id uuid primary key references auth.users (id) on delete cascade,
  email text,
  display_name text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create or replace function public.astra_handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  insert into public.users (id, email)
  values (new.id, new.email)
  on conflict (id) do update set email = excluded.email;
  return new;
end;
$$;

revoke execute on function public.astra_handle_new_user()
  from public, anon, authenticated;

drop trigger if exists astra_auth_user_created on auth.users;
create trigger astra_auth_user_created
  after insert on auth.users
  for each row execute procedure public.astra_handle_new_user();

create table if not exists public.user_preferences (
  user_id uuid not null references public.users (id) on delete cascade,
  preference_key text not null check (length(preference_key) between 1 and 80),
  value jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  primary key (user_id, preference_key)
);

create table if not exists public.data_source_registry (
  id uuid primary key default gen_random_uuid(),
  provider_key text not null unique,
  display_name text not null,
  exchange text,
  product text,
  license_state text not null default 'not_configured'
    check (license_state in ('not_configured', 'pending', 'active', 'expired', 'revoked')),
  permitted_uses jsonb not null default '[]'::jsonb,
  terms_reference text,
  reviewed_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.audit_logs (
  id bigint generated always as identity primary key,
  actor_user_id uuid references public.users (id) on delete set null,
  action text not null,
  entity_type text not null,
  entity_id text,
  request_id text,
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);

create index if not exists audit_logs_actor_created_idx
  on public.audit_logs (actor_user_id, created_at desc);
create index if not exists data_source_registry_state_idx
  on public.data_source_registry (license_state, provider_key);

alter table public.users enable row level security;
alter table public.user_preferences enable row level security;
alter table public.data_source_registry enable row level security;
alter table public.audit_logs enable row level security;

drop policy if exists "users_read_own_profile" on public.users;
create policy "users_read_own_profile" on public.users
  for select to authenticated using ((select auth.uid()) = id);

drop policy if exists "users_update_own_profile" on public.users;
create policy "users_update_own_profile" on public.users
  for update to authenticated using ((select auth.uid()) = id)
  with check ((select auth.uid()) = id);

drop policy if exists "preferences_read_own" on public.user_preferences;
create policy "preferences_read_own" on public.user_preferences
  for select to authenticated using ((select auth.uid()) = user_id);
drop policy if exists "preferences_insert_own" on public.user_preferences;
create policy "preferences_insert_own" on public.user_preferences
  for insert to authenticated with check ((select auth.uid()) = user_id);
drop policy if exists "preferences_update_own" on public.user_preferences;
create policy "preferences_update_own" on public.user_preferences
  for update to authenticated using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id);
drop policy if exists "preferences_delete_own" on public.user_preferences;
create policy "preferences_delete_own" on public.user_preferences
  for delete to authenticated using ((select auth.uid()) = user_id);

drop policy if exists "data_sources_read_authenticated" on public.data_source_registry;
create policy "data_sources_read_authenticated" on public.data_source_registry
  for select to authenticated using (true);

drop policy if exists "audit_read_own" on public.audit_logs;
create policy "audit_read_own" on public.audit_logs
  for select to authenticated using ((select auth.uid()) = actor_user_id);
-- No client insert/update/delete policies: audit writes are server-side only.

-- Remove inherited/default API privileges first, then grant only each role's
-- intended table access. RLS does not protect TRUNCATE or other DDL privileges.
revoke all privileges on table public.users
  from public, anon, authenticated, service_role;
revoke all privileges on table public.user_preferences
  from public, anon, authenticated, service_role;
revoke all privileges on table public.data_source_registry
  from public, anon, authenticated, service_role;
revoke all privileges on table public.audit_logs
  from public, anon, authenticated, service_role;

grant select on public.users to authenticated;
grant update (display_name) on public.users to authenticated;
grant select, insert, update, delete on public.user_preferences to authenticated;
grant select on public.data_source_registry to authenticated;
grant select on public.audit_logs to authenticated;
grant insert on table public.audit_logs to service_role;

comment on table public.data_source_registry is
  'Phase 1 registry only. Provider license scope must be reviewed before use.';
comment on table public.audit_logs is
  'Append-only through application policy; clients have no write policy.';

