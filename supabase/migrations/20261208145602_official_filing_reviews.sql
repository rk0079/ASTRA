begin;

create table public.fundamental_filings (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users (id) on delete cascade,
  symbol text not null check (symbol = upper(symbol) and symbol ~ '^[A-Z0-9][A-Z0-9.&_-]{0,31}$'),
  exchange text not null check (exchange in ('NSE', 'BSE')),
  company_name text,
  report_period_end date not null,
  filing_type text not null check (filing_type in (
    'annual_report', 'quarterly_results', 'shareholding_pattern',
    'corporate_announcement', 'other_official_filing'
  )),
  source_url text not null check (source_url like 'https://%'),
  official_source_confirmed boolean not null default false,
  storage_path text not null unique,
  file_name text not null check (length(file_name) between 1 and 255),
  mime_type text not null check (mime_type = 'application/pdf'),
  file_size_bytes bigint not null check (file_size_bytes between 1 and 20971520),
  extraction_status text not null check (extraction_status in ('extracted', 'needs_ocr', 'failed')),
  extracted_pages integer not null default 0 check (extracted_pages >= 0),
  extracted_characters integer not null default 0 check (extracted_characters >= 0),
  extraction_error text,
  evidence_excerpts jsonb not null default '{}'::jsonb
    check (jsonb_typeof(evidence_excerpts) = 'object'),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index fundamental_filings_owner_symbol_period_idx
  on public.fundamental_filings (user_id, symbol, exchange, report_period_end desc);

create table public.fundamental_reviews (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users (id) on delete cascade,
  symbol text not null check (symbol = upper(symbol) and symbol ~ '^[A-Z0-9][A-Z0-9.&_-]{0,31}$'),
  exchange text not null check (exchange in ('NSE', 'BSE')),
  checks jsonb not null default '{}'::jsonb check (jsonb_typeof(checks) = 'object'),
  review_state text not null default 'pending' check (review_state in ('pending', 'complete')),
  verified_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (user_id, symbol, exchange)
);

create index fundamental_reviews_owner_state_idx
  on public.fundamental_reviews (user_id, review_state, updated_at desc);

create or replace function public.astra_validate_fundamental_review()
returns trigger
language plpgsql
set search_path = ''
as $$
declare
  required_check text;
  check_item jsonb;
  has_valid_filing boolean;
  is_complete boolean := true;
  required_checks text[] := array[
    'filing_recency', 'income_trend', 'balance_sheet', 'cash_flow_quality',
    'profitability', 'valuation_peers', 'shareholding_dilution',
    'corporate_actions', 'auditor_governance'
  ];
begin
  foreach required_check in array required_checks loop
    check_item := new.checks -> required_check;
    if jsonb_typeof(check_item) is distinct from 'object'
       or check_item ->> 'verified' is distinct from 'true'
       or coalesce(check_item ->> 'assessment', '') not in ('positive', 'neutral', 'negative')
       or length(trim(coalesce(check_item ->> 'evidence_excerpt', ''))) < 10
       or coalesce((check_item ->> 'page_number')::integer, 0) < 1
       or jsonb_typeof(check_item -> 'filing_ids') is distinct from 'array'
       or jsonb_array_length(coalesce(check_item -> 'filing_ids', '[]'::jsonb)) = 0 then
      is_complete := false;
      exit;
    end if;

    select exists (
      select 1
      from jsonb_array_elements_text(check_item -> 'filing_ids') as cited(id)
      join public.fundamental_filings filing
        on filing.id::text = cited.id
       and filing.user_id = new.user_id
       and filing.symbol = new.symbol
       and filing.exchange = new.exchange
       and filing.extraction_status = 'extracted'
       and filing.official_source_confirmed
    ) into has_valid_filing;

    if not has_valid_filing then
      is_complete := false;
      exit;
    end if;
  end loop;

  new.review_state := case when is_complete then 'complete' else 'pending' end;
  new.verified_at := case
    when is_complete then coalesce(new.verified_at, pg_catalog.now())
    else null
  end;
  return new;
exception when invalid_text_representation or numeric_value_out_of_range then
  new.review_state := 'pending';
  new.verified_at := null;
  return new;
end;
$$;

revoke execute on function public.astra_validate_fundamental_review()
  from public, anon, authenticated, service_role;

create trigger fundamental_reviews_validate_before_write
  before insert or update on public.fundamental_reviews
  for each row execute function public.astra_validate_fundamental_review();

create trigger astra_fundamental_filings_set_updated_at
  before update on public.fundamental_filings
  for each row execute function public.astra_set_updated_at();

create trigger astra_fundamental_reviews_set_updated_at
  before update on public.fundamental_reviews
  for each row execute function public.astra_set_updated_at();

alter table public.fundamental_filings enable row level security;
alter table public.fundamental_reviews enable row level security;

create policy fundamental_filings_read_own on public.fundamental_filings
  for select to authenticated using ((select auth.uid()) = user_id);
create policy fundamental_filings_insert_own on public.fundamental_filings
  for insert to authenticated with check ((select auth.uid()) = user_id);
create policy fundamental_filings_update_own on public.fundamental_filings
  for update to authenticated using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id);
create policy fundamental_filings_delete_own on public.fundamental_filings
  for delete to authenticated using ((select auth.uid()) = user_id);

create policy fundamental_reviews_read_own on public.fundamental_reviews
  for select to authenticated using ((select auth.uid()) = user_id);
create policy fundamental_reviews_insert_own on public.fundamental_reviews
  for insert to authenticated with check ((select auth.uid()) = user_id);
create policy fundamental_reviews_update_own on public.fundamental_reviews
  for update to authenticated using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id);
create policy fundamental_reviews_delete_own on public.fundamental_reviews
  for delete to authenticated using ((select auth.uid()) = user_id);

revoke all privileges on table public.fundamental_filings
  from public, anon, authenticated, service_role;
revoke all privileges on table public.fundamental_reviews
  from public, anon, authenticated, service_role;
grant select, insert, update, delete on table public.fundamental_filings to authenticated;
grant select, insert, update, delete on table public.fundamental_reviews to authenticated;

insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('fundamental-filings', 'fundamental-filings', false, 20971520, array['application/pdf'])
on conflict (id) do update set
  name = excluded.name,
  public = false,
  file_size_limit = excluded.file_size_limit,
  allowed_mime_types = excluded.allowed_mime_types;

create policy fundamental_filings_storage_read_own on storage.objects
  for select to authenticated
  using (
    bucket_id = 'fundamental-filings'
    and (storage.foldername(name))[1] = (select auth.uid())::text
  );
create policy fundamental_filings_storage_insert_own on storage.objects
  for insert to authenticated
  with check (
    bucket_id = 'fundamental-filings'
    and (storage.foldername(name))[1] = (select auth.uid())::text
  );

comment on table public.fundamental_filings is
  'Private user-uploaded official filings with text extraction and source-page evidence.';
comment on table public.fundamental_reviews is
  'User-verified fundamental checklist. A review completes only when all required checks cite extracted, user-confirmed official filings.';

commit;

