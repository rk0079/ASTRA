begin;

-- Refresh updated_at on mutable ASTRA records. audit_logs is append-only and
-- intentionally has no updated_at column or update trigger.
create or replace function public.astra_set_updated_at()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  new.updated_at := pg_catalog.now();
  return new;
end;
$$;

revoke execute on function public.astra_set_updated_at()
  from public, anon, authenticated, service_role;

drop trigger if exists astra_users_set_updated_at on public.users;
create trigger astra_users_set_updated_at
  before update on public.users
  for each row execute function public.astra_set_updated_at();

drop trigger if exists astra_user_preferences_set_updated_at on public.user_preferences;
create trigger astra_user_preferences_set_updated_at
  before update on public.user_preferences
  for each row execute function public.astra_set_updated_at();

drop trigger if exists astra_data_source_registry_set_updated_at on public.data_source_registry;
create trigger astra_data_source_registry_set_updated_at
  before update on public.data_source_registry
  for each row execute function public.astra_set_updated_at();

commit;
