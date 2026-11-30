-- BioGuessr cloud save schema (Supabase SQL Editor -> Run)

create table if not exists public.profiles (
  id uuid primary key references auth.users (id) on delete cascade,
  name text not null default '观察员',
  score integer not null default 1000,
  coins integer not null default 50,
  role text not null default 'user',
  state jsonb not null default '{}'::jsonb,
  updated_at timestamptz not null default now()
);

-- Human-friendly 8-digit user id (shown in the profile, used for matchmaking).
create sequence if not exists public.profile_uid_seq start 10000001;

alter table public.profiles add column if not exists uid bigint;
update public.profiles set uid = nextval('public.profile_uid_seq') where uid is null;
alter table public.profiles alter column uid set default nextval('public.profile_uid_seq');
alter table public.profiles alter column uid set not null;
create unique index if not exists profiles_uid_key on public.profiles (uid);

alter sequence public.profile_uid_seq owned by public.profiles.uid;
grant usage, select on sequence public.profile_uid_seq to authenticated, anon;

alter table public.profiles enable row level security;

grant usage on schema public to anon, authenticated;
grant select, insert, update, delete on public.profiles to authenticated;

drop policy if exists "profiles_own" on public.profiles;
create policy "profiles_own" on public.profiles
  for all
  using (auth.uid() = id)
  with check (auth.uid() = id);

-- Create a profile row automatically after signup.
create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = public
as $$
begin
  insert into public.profiles (id, name)
  values (new.id, coalesce(new.raw_user_meta_data ->> 'name', '观察员'))
  on conflict (id) do nothing;

  -- The first account (UID 10000001) is the developer.
  update public.profiles
     set role = 'dev'
   where id = new.id
     and uid = 10000001
     and not exists (
       select 1 from public.profiles where role = 'dev' and id <> new.id
     );

  return new;
end;
$$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
  after insert on auth.users
  for each row execute function public.handle_new_user();

-- Server-side coin credit. The client calls this immediately after a reward
-- so closing the page before the debounced cloud push cannot lose coins.
create or replace function public.add_coins(p_amount int)
returns int
language plpgsql
security definer
set search_path = public
as $$
declare
  new_coins int;
begin
  if auth.uid() is null then raise exception 'not logged in'; end if;

  if p_amount is null or p_amount <= 0 then
    select coins into new_coins from public.profiles where id = auth.uid();
    return coalesce(new_coins, 0);
  end if;

  update public.profiles
     set coins = coins + least(100000, p_amount)
   where id = auth.uid()
   returning coins into new_coins;

  return coalesce(new_coins, 0);
end;
$$;

grant execute on function public.add_coins(int) to authenticated;

create or replace function public.spend_coins(p_amount int)
returns int
language plpgsql
security definer
set search_path = public
as $$
declare
  new_coins int;
begin
  if auth.uid() is null then raise exception 'not logged in'; end if;
  update public.profiles
     set coins = greatest(0, coins - least(100000, coalesce(p_amount, 0)))
   where id = auth.uid()
   returning coins into new_coins;
  return coalesce(new_coins, 0);
end;
$$;

grant execute on function public.spend_coins(int) to authenticated;
