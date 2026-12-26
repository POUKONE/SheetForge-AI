-- Lets a signed-in user close their own account, and only their own.
-- Run once in Supabase: SQL Editor > New query > paste > Run.
-- No secret key is needed on the SheetForge server.

create or replace function public.delete_my_account(confirmed boolean default false)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
begin
  if auth.uid() is null then
    raise exception 'Not signed in';
  end if;
  -- Without confirmation, it only answers that it is installed.
  if confirmed then
    delete from auth.users where id = auth.uid();
  end if;
  return coalesce(confirmed, false);
end;
$$;

revoke all on function public.delete_my_account(boolean) from public, anon;
grant execute on function public.delete_my_account(boolean) to authenticated;

notify pgrst, 'reload schema';
