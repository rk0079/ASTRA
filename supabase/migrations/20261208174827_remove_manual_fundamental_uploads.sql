begin;

-- Storage forbids direct bucket-table deletion. This bucket has no files and
-- becomes inert after its access policies are removed.
drop policy if exists fundamental_filings_storage_read_own on storage.objects;
drop policy if exists fundamental_filings_storage_insert_own on storage.objects;

drop trigger if exists fundamental_reviews_validate_before_write on public.fundamental_reviews;
drop trigger if exists astra_fundamental_filings_set_updated_at on public.fundamental_filings;
drop trigger if exists astra_fundamental_reviews_set_updated_at on public.fundamental_reviews;
drop function if exists public.astra_validate_fundamental_review();
drop table if exists public.fundamental_reviews;
drop table if exists public.fundamental_filings;

commit;
