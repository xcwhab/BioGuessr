-- BioGuessr cloud save schema (Supabase SQL Editor -> Run)

create table if not exists public.profiles (
  id uuid primary key references auth.users (id) on delete cascade,
  name text not null default '观察员',
  score integer not null default 1000,
  coins integer not null default 50,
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
  return new;
end;
$$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
  after insert on auth.users
  for each row execute function public.handle_new_user();
