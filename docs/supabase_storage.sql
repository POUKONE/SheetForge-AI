-- Stores the apps, their owners and the usage counters when SHEETFORGE_STORAGE=supabase.
-- Run in Supabase: SQL Editor > New query > paste > Run. It can be run again without losing data.
-- The tables are in a schema that the API does not expose. Only the server, with its
-- secret key, can call the functions. Browsers cannot.

create schema if not exists sheetforge;
revoke all on schema sheetforge from public, anon, authenticated;

create table if not exists sheetforge.apps (
  key text primary key,
  user_id text not null,
  title text not null,
  created double precision not null default extract(epoch from clock_timestamp()),
  version integer not null,
  data bytea not null
);
create index if not exists apps_by_user on sheetforge.apps (user_id);
-- The snapshots are already compressed.
alter table sheetforge.apps alter column data set storage external;

create table if not exists sheetforge.ai_calls (
  user_id text, day text, calls integer not null, primary key (user_id, day)
);
create table if not exists sheetforge.uses (
  user_id text, kind text, slot text not null, calls integer not null, primary key (user_id, kind)
);
alter table sheetforge.apps enable row level security;
alter table sheetforge.ai_calls enable row level security;
alter table sheetforge.uses enable row level security;

create or replace function public.sheetforge_app_owner(p_key text)
returns text language sql security definer set search_path = '' as $$
  select user_id from sheetforge.apps where key = p_key;
$$;

-- False when the key exists or when the account has reached its limit.
create or replace function public.sheetforge_attach_app(
  p_key text, p_user text, p_title text, p_limit integer, p_version integer, p_data text)
returns boolean language plpgsql security definer set search_path = '' as $$
begin
  -- One creation at a time per account, so that the limit is exact.
  perform pg_advisory_xact_lock(hashtextextended('sheetforge:' || p_user, 0));
  if p_limit is not null and (select count(*) from sheetforge.apps where user_id = p_user) >= p_limit then
    return false;
  end if;
  insert into sheetforge.apps (key, user_id, title, version, data)
    values (p_key, p_user, p_title, p_version, decode(p_data, 'base64'))
    on conflict do nothing;
  return found;
end;
$$;

-- Null when the app does not exist. The data is left out when the server already has this version.
create or replace function public.sheetforge_read_app(p_key text, p_known integer)
returns json language sql security definer set search_path = '' as $$
  select json_build_object('version', version,
    'data', case when version is distinct from p_known then encode(data, 'base64') end)
  from sheetforge.apps where key = p_key;
$$;

-- False when the app was changed or deleted since it was read.
create or replace function public.sheetforge_save_app(p_key text, p_old integer, p_new integer, p_data text)
returns boolean language plpgsql security definer set search_path = '' as $$
begin
  update sheetforge.apps set version = p_new, data = decode(p_data, 'base64')
    where key = p_key and version = p_old;
  return found;
end;
$$;

create or replace function public.sheetforge_rename_app(p_key text, p_title text)
returns boolean language plpgsql security definer set search_path = '' as $$
begin
  update sheetforge.apps set title = p_title where key = p_key;
  return found;
end;
$$;

create or replace function public.sheetforge_detach_app(p_key text)
returns boolean language plpgsql security definer set search_path = '' as $$
begin
  delete from sheetforge.apps where key = p_key;
  return found;
end;
$$;

create or replace function public.sheetforge_user_apps(p_user text)
returns json language sql security definer set search_path = '' as $$
  select coalesce(json_agg(json_build_object('key', key, 'title', title, 'created', created)
                           order by created desc), '[]'::json)
  from sheetforge.apps where user_id = p_user;
$$;

-- The AI calls of the day stay counted without the account, so that the shared limit does not rise.
create or replace function public.sheetforge_forget_user(p_user text)
returns boolean language plpgsql security definer set search_path = '' as $$
begin
  perform pg_advisory_xact_lock(hashtextextended('sheetforge:ai', 0));
  delete from sheetforge.apps where user_id = p_user;
  delete from sheetforge.uses where user_id = p_user;
  insert into sheetforge.ai_calls as c select '', day, calls from sheetforge.ai_calls where user_id = p_user
    on conflict (user_id, day) do update set calls = c.calls + excluded.calls;
  delete from sheetforge.ai_calls where user_id = p_user;
  return true;
end;
$$;

create or replace function public.sheetforge_take_use(p_user text, p_kind text, p_slot text, p_limit integer)
returns boolean language plpgsql security definer set search_path = '' as $$
begin
  if p_limit < 1 then
    return false;
  end if;
  insert into sheetforge.uses as u values (p_user, p_kind, p_slot, 1)
    on conflict (user_id, kind) do update
      set calls = case when u.slot = excluded.slot then u.calls + 1 else 1 end, slot = excluded.slot
      where u.slot <> excluded.slot or u.calls < p_limit;
  return found;
end;
$$;

create or replace function public.sheetforge_uses(p_user text, p_kind text, p_slot text)
returns integer language sql security definer set search_path = '' as $$
  select coalesce((select calls from sheetforge.uses where user_id = p_user and kind = p_kind and slot = p_slot), 0);
$$;

create or replace function public.sheetforge_take_call(p_user text, p_day text, p_limit integer, p_total integer)
returns boolean language plpgsql security definer set search_path = '' as $$
begin
  if p_limit < 1 or p_total < 1 then
    return false;
  end if;
  -- One reservation at a time: the total covers all accounts.
  perform pg_advisory_xact_lock(hashtextextended('sheetforge:ai', 0));
  delete from sheetforge.ai_calls where day < p_day;
  if (select coalesce(sum(calls), 0) from sheetforge.ai_calls where day = p_day) >= p_total then
    return false;
  end if;
  insert into sheetforge.ai_calls as c values (p_user, p_day, 1)
    on conflict (user_id, day) do update set calls = c.calls + 1 where c.calls < p_limit;
  return found;
end;
$$;

create or replace function public.sheetforge_give_back(p_user text, p_day text)
returns boolean language plpgsql security definer set search_path = '' as $$
begin
  update sheetforge.ai_calls set calls = calls - 1 where user_id = p_user and day = p_day and calls > 0;
  return found;
end;
$$;

-- All accounts together when p_user is null.
create or replace function public.sheetforge_calls(p_user text, p_day text)
returns integer language sql security definer set search_path = '' as $$
  select coalesce(sum(calls), 0)::integer from sheetforge.ai_calls
  where day = p_day and (p_user is null or user_id = p_user);
$$;

-- For sauvegarde.py. The e-mail finds the account again if the Supabase project is ever recreated.
create or replace function public.sheetforge_list_apps()
returns json language sql security definer set search_path = '' as $$
  select coalesce(json_agg(json_build_object('key', a.key, 'user_id', a.user_id, 'email', u.email, 'title', a.title,
                                             'created', a.created) order by a.created), '[]'::json)
  from sheetforge.apps a left join auth.users u on u.id::text = a.user_id;
$$;

-- Adds a missing app and never changes an existing one. Answers 'added', 'exists' or 'no_account'.
-- An app whose account was deleted is not brought back. Without p_confirmed, nothing is written.
create or replace function public.sheetforge_restore_app(
  p_key text, p_user text, p_email text, p_title text, p_created double precision,
  p_version integer, p_data text, p_confirmed boolean)
returns text language plpgsql security definer set search_path = '' as $$
declare
  v_owner text;
begin
  if exists (select 1 from sheetforge.apps where key = p_key) then
    return 'exists';
  end if;
  select id::text into v_owner from auth.users where id::text = p_user;
  if v_owner is null then
    -- Only a confirmed address proves that it is the same person.
    select id::text into v_owner from auth.users
      where lower(email) = lower(p_email) and email_confirmed_at is not null limit 1;
  end if;
  if v_owner is null then
    return 'no_account';
  end if;
  if p_confirmed then
    insert into sheetforge.apps (key, user_id, title, created, version, data)
      values (p_key, v_owner, p_title, p_created, p_version, decode(p_data, 'base64'))
      on conflict do nothing;
    if not found then
      return 'exists';
    end if;
  end if;
  return 'added';
end;
$$;

-- PostgreSQL lets everyone run a new function: close them all, then open them to the server.
do $$
declare f regprocedure;
begin
  for f in select p.oid::regprocedure from pg_proc p
           where p.pronamespace = 'public'::regnamespace and starts_with(p.proname, 'sheetforge_') loop
    execute format('revoke all on function %s from public, anon, authenticated', f);
    execute format('grant execute on function %s to service_role', f);
  end loop;
end;
$$;

notify pgrst, 'reload schema';
