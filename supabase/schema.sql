-- Run this once in Supabase: SQL Editor > New query > paste > Run.
-- Row Level Security makes the database itself enforce that users see only their own rows.

create table public.files (
  user_id uuid not null default auth.uid() references auth.users on delete cascade,
  path text not null check (char_length(path) between 1 and 300 and path !~ '(^/|(^|/)\.|/$|//|\\)'),
  content text not null default '' check (char_length(content) <= 200000),
  primary key (user_id, path)
);
create table public.backups (like public.files including all);
alter table public.backups add foreign key (user_id) references auth.users on delete cascade;

create table public.history (
  id bigint generated always as identity primary key,
  user_id uuid not null default auth.uid() references auth.users on delete cascade,
  entry text not null check (char_length(entry) <= 400)
);
create table public.memory (
  id bigint generated always as identity primary key,
  user_id uuid not null default auth.uid() references auth.users on delete cascade,
  text text not null check (char_length(text) <= 4000),
  vector jsonb check (char_length(vector::text) <= 100000)
);

-- At most 100 files (and 100 backups) per user.
create function public.limit_files() returns trigger language plpgsql as $$
declare total int; present boolean;
begin
  execute format('select count(*), coalesce(bool_or(path = $2), false) from public.%I where user_id = $1', tg_table_name)
    into total, present using new.user_id, new.path;
  if total >= 100 and not present then
    raise exception 'File limit reached (100).' using errcode = 'check_violation';
  end if;
  return new;
end $$;
create trigger files_limit before insert on public.files for each row execute function public.limit_files();
create trigger backups_limit before insert on public.backups for each row execute function public.limit_files();

-- Keep only the newest 200 history and memory rows per user.
create function public.trim_rows() returns trigger language plpgsql as $$
begin
  execute format('delete from public.%I where user_id = $1 and id not in
    (select id from public.%I where user_id = $1 order by id desc limit 200)', tg_table_name, tg_table_name)
    using new.user_id;
  return null;
end $$;
create trigger history_trim after insert on public.history for each row execute function public.trim_rows();
create trigger memory_trim after insert on public.memory for each row execute function public.trim_rows();

do $$
declare t text;
begin
  foreach t in array array['files', 'backups', 'history', 'memory'] loop
    execute format('alter table public.%I enable row level security', t);
    execute format('create policy own_rows on public.%I for all to authenticated
      using (user_id = auth.uid()) with check (user_id = auth.uid())', t);
    execute format('revoke all on public.%I from anon', t);
    execute format('grant select, insert, update, delete on public.%I to authenticated', t);
  end loop;
end $$;

-- Daily AI limits. Users cannot read or reset this table directly.
create table public.usage (
  user_id uuid not null references auth.users on delete cascade,
  day date not null,
  used int not null default 0,
  primary key (user_id, day)
);
alter table public.usage enable row level security;
revoke all on public.usage from anon, authenticated;

create function public.use_ai_quota(cost int) returns boolean
language plpgsql security definer set search_path = '' as $$
declare
  per_user constant int := 30;   -- change these two numbers to adjust the limits
  everyone constant int := 300;
  today date := (now() at time zone 'utc')::date;
  n int := least(greatest(coalesce(cost, 1), 1), 4);
  mine int; total int;
begin
  if auth.uid() is null then return false; end if;
  perform pg_advisory_xact_lock(727001);
  select coalesce(sum(used), 0), coalesce(sum(used) filter (where user_id = auth.uid()), 0)
    into total, mine from public.usage where day = today;
  if mine + n > per_user or total + n > everyone then return false; end if;
  insert into public.usage values (auth.uid(), today, n)
    on conflict (user_id, day) do update set used = public.usage.used + n;
  return true;
end $$;
revoke all on function public.use_ai_quota(int) from public, anon;
grant execute on function public.use_ai_quota(int) to authenticated;
