-- Roles, UID repair and admin RPCs.
-- Run in Supabase SQL Editor after schema.sql / online.sql.

alter table public.profiles add column if not exists role text not null default 'user';

-- 10000001 is the developer account.
update public.profiles set role = 'dev' where uid = 10000001;

-- Rebuild UIDs in registration order, keeping 10000001 for the developer.
drop index if exists public.profiles_uid_key;
alter table public.profiles alter column uid drop not null;

do $$
declare
  dev_id uuid;
begin
  select id into dev_id from public.profiles where role = 'dev' order by uid limit 1;

  update public.profiles set uid = null;

  if dev_id is not null then
    update public.profiles set uid = 10000001 where id = dev_id;
  end if;

  with ordered as (
    select p.id, row_number() over (order by u.created_at nulls last, p.id) as rn
    from public.profiles p
    join auth.users u on u.id = p.id
    where p.id <> coalesce(dev_id, '00000000-0000-0000-0000-000000000000'::uuid)
  )
  update public.profiles p
     set uid = 10000001 + o.rn
    from ordered o
   where p.id = o.id;

  -- Profiles without an auth.users row (should be rare) go after the rest.
  with ordered2 as (
    select id, row_number() over (order by updated_at, id) as rn
    from public.profiles where uid is null
  )
  update public.profiles p
     set uid = coalesce((select max(uid) from public.profiles), 10000001) + o.rn
    from ordered2 o
   where p.id = o.id;
end $$;

alter table public.profiles alter column uid set not null;
create unique index if not exists profiles_uid_key on public.profiles (uid);

create sequence if not exists public.profile_uid_seq start 10000001;
alter table public.profiles alter column uid set default nextval('public.profile_uid_seq');
alter sequence public.profile_uid_seq increment by 1;
select setval('public.profile_uid_seq',
  coalesce((select max(uid) from public.profiles), 10000000), true);

alter table public.profiles drop constraint if exists profiles_role_check;
alter table public.profiles add constraint profiles_role_check
  check (role in ('dev', 'admin', 'user'));

-- Users may edit their own name/score/coins, but never their role or UID.
create or replace function public.guard_profile_identity()
returns trigger
language plpgsql
security definer
set search_path = public
as $$
begin
  if auth.uid() is not null then
    if new.uid is distinct from old.uid then
      new.uid := old.uid;
    end if;
    if new.role is distinct from old.role then
      if not exists (
        select 1 from public.profiles where id = auth.uid() and role = 'dev'
      ) then
        -- Allow the bootstrap promotion of UID 10000001 only when no dev exists.
        if not (
          new.role = 'dev'
          and new.uid = 10000001
          and old.role = 'user'
          and not exists (select 1 from public.profiles where role = 'dev')
        ) then
          new.role := old.role;
        end if;
      end if;
    end if;
  end if;
  return new;
end;
$$;

drop trigger if exists guard_profile_identity on public.profiles;
create trigger guard_profile_identity
  before update on public.profiles
  for each row execute function public.guard_profile_identity();

-- List every user for dev/admin.
create or replace function public.admin_list_users()
returns table (
  uid bigint,
  name text,
  role text,
  score int,
  coins int,
  registered_at timestamptz
)
language plpgsql
security definer
set search_path = public
as $$
declare
  me_role text;
begin
  select p.role into me_role from public.profiles p where p.id = auth.uid();
  if me_role is null or me_role not in ('dev', 'admin') then
    raise exception '没有管理权限';
  end if;

  return query
    select p.uid, p.name, p.role, p.score, p.coins,
           coalesce(u.created_at, p.updated_at) as registered_at
    from public.profiles p
    left join auth.users u on u.id = p.id
    order by p.uid;
end;
$$;

-- Only the dev can appoint admins.
create or replace function public.appoint_admin(p_uid bigint)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  me_role text;
  target public.profiles;
begin
  select role into me_role from public.profiles where id = auth.uid();
  if me_role is distinct from 'dev' then
    raise exception '仅开发者可以任命管理员';
  end if;

  select * into target from public.profiles where uid = p_uid;
  if target.id is null then raise exception '用户不存在'; end if;
  if target.role = 'dev' then raise exception '不能修改开发者'; end if;

  update public.profiles set role = 'admin' where id = target.id;
  return jsonb_build_object('uid', target.uid, 'name', target.name, 'role', 'admin');
end;
$$;

grant execute on function public.admin_list_users() to authenticated;
grant execute on function public.appoint_admin(bigint) to authenticated;
