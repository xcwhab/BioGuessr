-- Daily challenge leaderboard + friend requests.
-- Run in Supabase SQL Editor after schema.sql / admin.sql.

create table if not exists public.daily_scores (
  user_id uuid not null references auth.users (id) on delete cascade,
  day date not null,
  score integer not null default 0,
  name text,
  uid bigint,
  updated_at timestamptz not null default now(),
  primary key (user_id, day)
);

alter table public.daily_scores enable row level security;
revoke all on public.daily_scores from anon, authenticated;

create or replace function public.submit_daily_score(p_day date, p_score int)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  me uuid := auth.uid();
  p public.profiles;
  best int;
begin
  if me is null then raise exception 'not logged in'; end if;
  if p_day < current_date - 1 or p_day > current_date + 1 then
    raise exception 'invalid day';
  end if;
  select * into p from public.profiles where id = me;
  if p.id is null then raise exception 'profile not found'; end if;

  insert into public.daily_scores (user_id, day, score, name, uid, updated_at)
  values (me, p_day, greatest(0, least(10000, coalesce(p_score, 0))), p.name, p.uid, now())
  on conflict (user_id, day) do update
    set score = greatest(public.daily_scores.score, excluded.score),
        name = excluded.name,
        uid = excluded.uid,
        updated_at = now();

  select score into best from public.daily_scores where user_id = me and day = p_day;
  return jsonb_build_object('ok', true, 'score', best);
end;
$$;

create or replace function public.daily_leaderboard(p_day date)
returns table (rank bigint, uid bigint, name text, score int)
language sql
security definer
set search_path = public
as $$
  select rank() over (order by score desc, updated_at asc) as rank,
         uid, name, score
  from public.daily_scores
  where day = p_day
  order by score desc, updated_at asc
  limit 50;
$$;

grant execute on function public.submit_daily_score(date, int) to authenticated;
grant execute on function public.daily_leaderboard(date) to anon, authenticated;

create table if not exists public.friend_requests (
  id uuid primary key default gen_random_uuid(),
  from_id uuid not null references auth.users (id) on delete cascade,
  to_id uuid not null references auth.users (id) on delete cascade,
  status text not null default 'pending' check (status in ('pending', 'accepted', 'rejected')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (from_id, to_id)
);
create index if not exists friend_requests_to_idx on public.friend_requests (to_id, status);
create index if not exists friend_requests_from_idx on public.friend_requests (from_id, status);

alter table public.friend_requests enable row level security;
revoke all on public.friend_requests from anon, authenticated;

create or replace function public.find_user_by_uid(p_uid bigint)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  me uuid := auth.uid();
  p public.profiles;
begin
  if me is null then raise exception 'not logged in'; end if;
  select * into p from public.profiles where uid = p_uid;
  if p.id is null then return null; end if;
  return jsonb_build_object('uid', p.uid, 'name', p.name);
end;
$$;

create or replace function public.send_friend_request(p_uid bigint)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  me uuid := auth.uid();
  target public.profiles;
  existing public.friend_requests;
  reverse public.friend_requests;
begin
  if me is null then raise exception 'not logged in'; end if;
  select * into target from public.profiles where uid = p_uid;
  if target.id is null then raise exception '用户不存在'; end if;
  if target.id = me then raise exception '不能添加自己'; end if;

  select * into existing from public.friend_requests
   where ((from_id = me and to_id = target.id) or (from_id = target.id and to_id = me))
     and status = 'accepted' limit 1;
  if existing.id is not null then return jsonb_build_object('status', 'already'); end if;

  select * into reverse from public.friend_requests
   where from_id = target.id and to_id = me and status = 'pending' limit 1;
  if reverse.id is not null then
    update public.friend_requests set status = 'accepted', updated_at = now()
     where id = reverse.id;
    delete from public.friend_requests where from_id = me and to_id = target.id;
    return jsonb_build_object('status', 'accepted');
  end if;

  select * into existing from public.friend_requests
   where from_id = me and to_id = target.id limit 1;
  if existing.id is not null then
    if existing.status = 'pending' then
      return jsonb_build_object('status', 'pending');
    end if;
    update public.friend_requests
       set status = 'pending', created_at = now(), updated_at = now()
     where id = existing.id;
    return jsonb_build_object('status', 'pending');
  end if;

  insert into public.friend_requests (from_id, to_id) values (me, target.id);
  return jsonb_build_object('status', 'pending');
end;
$$;

create or replace function public.respond_friend_request(p_from_uid bigint, p_accept boolean)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  me uuid := auth.uid();
  from_profile public.profiles;
  req public.friend_requests;
begin
  if me is null then raise exception 'not logged in'; end if;
  select * into from_profile from public.profiles where uid = p_from_uid;
  if from_profile.id is null then raise exception '用户不存在'; end if;

  select * into req from public.friend_requests
   where from_id = from_profile.id and to_id = me and status = 'pending' limit 1;
  if req.id is null then raise exception '申请不存在'; end if;

  update public.friend_requests
     set status = case when p_accept then 'accepted' else 'rejected' end,
         updated_at = now()
   where id = req.id;
  if p_accept then
    delete from public.friend_requests
     where from_id = me and to_id = from_profile.id and status = 'pending';
  end if;
  return jsonb_build_object('ok', true, 'accepted', p_accept);
end;
$$;

create or replace function public.friend_overview()
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  me uuid := auth.uid();
  friends jsonb;
  requests jsonb;
begin
  if me is null then raise exception 'not logged in'; end if;

  select coalesce(jsonb_agg(jsonb_build_object(
           'uid', p.uid, 'name', p.name, 'since', f.updated_at
         ) order by f.updated_at desc), '[]'::jsonb)
    into friends
    from public.friend_requests f
    join public.profiles p on p.id = case when f.from_id = me then f.to_id else f.from_id end
   where f.status = 'accepted' and (f.from_id = me or f.to_id = me);

  select coalesce(jsonb_agg(jsonb_build_object(
           'uid', p.uid, 'name', p.name, 'created_at', f.created_at
         ) order by f.created_at desc), '[]'::jsonb)
    into requests
    from public.friend_requests f
    join public.profiles p on p.id = f.from_id
   where f.to_id = me and f.status = 'pending';

  return jsonb_build_object('friends', friends, 'requests', requests);
end;
$$;

grant execute on function public.find_user_by_uid(bigint) to authenticated;
grant execute on function public.send_friend_request(bigint) to authenticated;
grant execute on function public.respond_friend_request(bigint, boolean) to authenticated;
grant execute on function public.friend_overview() to authenticated;
