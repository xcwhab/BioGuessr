-- Party rooms: invite one friend and play the same server-authoritative match
-- used by online matchmaking.
--
-- Run in the Supabase SQL Editor after:
--   supabase/schema.sql
--   supabase/online.sql
--   supabase/friends_daily.sql
--
-- A party rooms row is only a lobby object (invite -> accept -> match). The
-- game itself reuses public.matches / public.match_rounds / get_match, so the
-- online page keeps working unchanged.

create table if not exists public.party_rooms (
  id uuid primary key default gen_random_uuid(),
  host uuid not null references auth.users (id) on delete cascade,
  guest uuid references auth.users (id) on delete cascade,
  host_name text,
  host_uid bigint,
  guest_name text,
  guest_uid bigint,
  diff text not null default 'hard',
  status text not null default 'open',
  match_id uuid references public.matches (id) on delete set null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  expires_at timestamptz not null default now() + interval '5 minutes'
);

-- Older installs created before a column existed keep working.
alter table public.party_rooms add column if not exists diff text not null default 'hard';
alter table public.party_rooms add column if not exists status text not null default 'open';
alter table public.party_rooms add column if not exists match_id uuid references public.matches (id) on delete set null;
alter table public.party_rooms add column if not exists expires_at timestamptz not null default now() + interval '5 minutes';

-- Party matches are friendly: submit_guess skips the ELO update for them.
alter table public.matches add column if not exists rated boolean not null default true;

create index if not exists party_rooms_host_idx on public.party_rooms (host, status);
create index if not exists party_rooms_guest_idx on public.party_rooms (guest, status);
create index if not exists party_rooms_expires_idx on public.party_rooms (expires_at);

alter table public.party_rooms enable row level security;
revoke all on public.party_rooms from anon, authenticated;

-- Housekeeping: an invite lives 5 minutes; a match nobody touched for 15
-- minutes is treated as abandoned (same rule as join_queue).
create or replace function public.party_sweep()
returns void
language plpgsql
security definer
set search_path = public
as $$
begin
  update public.party_rooms
     set status = 'expired', updated_at = now()
   where status = 'open' and expires_at < now();

  update public.matches
     set status = 'finished', updated_at = now()
   where status = 'playing' and updated_at < now() - interval '15 minutes';
end;
$$;

-- Host side: invite exactly one friend.
create or replace function public.party_invite(p_uid bigint, p_diff text default 'hard')
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  me uuid := auth.uid();
  my_profile public.profiles;
  target public.profiles;
  is_friend boolean := false;
  diff_mode text;
  room public.party_rooms;
  busy uuid;
begin
  if me is null then raise exception 'not logged in'; end if;
  diff_mode := case when p_diff = 'simple' then 'simple' else 'hard' end;

  select * into my_profile from public.profiles where id = me;
  if my_profile.id is null then raise exception '个人资料不存在'; end if;

  select * into target from public.profiles where uid = p_uid;
  if target.id is null then raise exception '用户不存在'; end if;
  if target.id = me then raise exception '不能邀请自己'; end if;

  select exists (
    select 1
      from public.friend_requests f
     where f.status = 'accepted'
       and ((f.from_id = me and f.to_id = target.id)
         or (f.from_id = target.id and f.to_id = me))
  ) into is_friend;
  if not is_friend then raise exception '只能邀请好友'; end if;

  perform public.party_sweep();

  select id into busy
    from public.matches
   where status = 'playing' and (p1 = target.id or p2 = target.id)
   order by created_at desc
   limit 1;
  if busy is not null then raise exception '对方正在对局中'; end if;

  select id into busy
    from public.matches
   where status = 'playing' and (p1 = me or p2 = me)
   order by created_at desc
   limit 1;
  if busy is not null then raise exception '你还有未结束的对局'; end if;

  -- Only one pending invite per host; the latest replaces the previous one.
  update public.party_rooms
     set status = 'cancelled', updated_at = now()
   where host = me and status = 'open';

  insert into public.party_rooms
    (host, guest, host_name, host_uid, guest_name, guest_uid, diff, status, expires_at)
  values
    (me, target.id, my_profile.name, my_profile.uid, target.name, target.uid,
     diff_mode, 'open', now() + interval '5 minutes')
  returning * into room;

  return jsonb_build_object(
    'room_id', room.id,
    'status', room.status,
    'diff', room.diff,
    'role', 'host',
    'guest', jsonb_build_object('uid', target.uid, 'name', target.name),
    'expires_in', 300
  );
end;
$$;

-- Either side polls the room while waiting.
create or replace function public.party_state(p_room uuid)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  me uuid := auth.uid();
  room public.party_rooms;
  host_profile public.profiles;
  guest_profile public.profiles;
  live_status text;
begin
  if me is null then raise exception 'not logged in'; end if;

  select * into room from public.party_rooms where id = p_room;
  if room.id is null then raise exception '房间不存在'; end if;
  if not (me = room.host or me = room.guest) then
    raise exception '无权查看该房间';
  end if;

  live_status := room.status;
  if live_status = 'open' and room.expires_at < now() then
    update public.party_rooms
       set status = 'expired', updated_at = now()
     where id = p_room;
    live_status := 'expired';
  end if;

  select * into host_profile from public.profiles where id = room.host;
  if room.guest is not null then
    select * into guest_profile from public.profiles where id = room.guest;
  end if;

  return jsonb_build_object(
    'room_id', room.id,
    'status', live_status,
    'diff', room.diff,
    'role', case when me = room.host then 'host' else 'guest' end,
    'match_id', room.match_id,
    'host', jsonb_build_object(
      'uid', coalesce(host_profile.uid, room.host_uid),
      'name', coalesce(host_profile.name, room.host_name)
    ),
    'guest', jsonb_build_object(
      'uid', coalesce(guest_profile.uid, room.guest_uid),
      'name', coalesce(guest_profile.name, room.guest_name)
    ),
    'expires_in', greatest(0, floor(extract(epoch from (room.expires_at - now()))))::int
  );
end;
$$;

-- Guest side: accept the invite. Creating the match here means both players
-- open the very same online.html?match=... game page.
create or replace function public.party_accept(p_room uuid)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  me uuid := auth.uid();
  room public.party_rooms;
  host_profile public.profiles;
  guest_profile public.profiles;
  m public.matches;
  busy uuid;
begin
  if me is null then raise exception 'not logged in'; end if;

  select * into room from public.party_rooms where id = p_room for update;
  if room.id is null then raise exception '房间不存在'; end if;
  if room.guest is distinct from me then raise exception '你不是被邀请者'; end if;

  -- Opening the room twice must not create a second match.
  if room.status = 'matched' and room.match_id is not null then
    return jsonb_build_object(
      'match_id', room.match_id, 'diff', room.diff, 'role', 'p2', 'already', true
    );
  end if;
  if room.status <> 'open' then raise exception '邀请已失效'; end if;
  if room.expires_at < now() then
    update public.party_rooms
       set status = 'expired', updated_at = now()
     where id = p_room;
    raise exception '邀请已过期';
  end if;

  perform public.party_sweep();

  select id into busy
    from public.matches
   where status = 'playing' and (p1 = room.host or p2 = room.host)
   order by created_at desc
   limit 1;
  if busy is not null then raise exception '对方正在对局中'; end if;

  select id into busy
    from public.matches
   where status = 'playing' and (p1 = me or p2 = me)
   order by created_at desc
   limit 1;
  if busy is not null then raise exception '你还有未结束的对局'; end if;

  select * into host_profile from public.profiles where id = room.host;
  select * into guest_profile from public.profiles where id = me;

  insert into public.matches
    (p1, p2, p1_name, p2_name, p1_uid, p2_uid, status, diff, rated)
  values
    (room.host, me,
     coalesce(host_profile.name, room.host_name), coalesce(guest_profile.name, room.guest_name),
     coalesce(host_profile.uid, room.host_uid), coalesce(guest_profile.uid, room.guest_uid),
     'playing', room.diff, false)
  returning * into m;

  update public.party_rooms
     set status = 'matched', match_id = m.id, guest = me, updated_at = now()
   where id = p_room;

  -- Any other invite for this guest is void now that a match has started.
  update public.party_rooms
     set status = 'expired', updated_at = now()
   where guest = me and status = 'open' and id <> p_room;

  return jsonb_build_object(
    'match_id', m.id,
    'diff', m.diff,
    'role', 'p2',
    'opponent', coalesce(host_profile.name, room.host_name)
  );
end;
$$;

create or replace function public.party_decline(p_room uuid)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  me uuid := auth.uid();
begin
  if me is null then raise exception 'not logged in'; end if;
  update public.party_rooms
     set status = 'declined', updated_at = now()
   where id = p_room and guest = me and status = 'open';
  return jsonb_build_object('ok', true);
end;
$$;

create or replace function public.party_cancel(p_room uuid)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  me uuid := auth.uid();
begin
  if me is null then raise exception 'not logged in'; end if;
  update public.party_rooms
     set status = 'cancelled', updated_at = now()
   where id = p_room and host = me and status = 'open';
  return jsonb_build_object('ok', true);
end;
$$;

-- Lobby polling for the invited player (also used for the home screen badge).
create or replace function public.party_incoming()
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  me uuid := auth.uid();
  list jsonb;
begin
  if me is null then raise exception 'not logged in'; end if;

  perform public.party_sweep();

  select coalesce(jsonb_agg(jsonb_build_object(
           'room_id', r.id,
           'host_uid', coalesce(p.uid, r.host_uid),
           'host_name', coalesce(p.name, r.host_name),
           'diff', r.diff,
           'created_at', r.created_at,
           'expires_in', greatest(0, floor(extract(epoch from (r.expires_at - now()))))::int
         ) order by r.created_at desc), '[]'::jsonb)
    into list
    from public.party_rooms r
    left join public.profiles p on p.id = r.host
   where r.guest = me and r.status = 'open' and r.expires_at > now();

  return list;
end;
$$;

-- Lets a host reopen the page and resume waiting (or jump into the match).
create or replace function public.party_outgoing()
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  me uuid := auth.uid();
  list jsonb;
begin
  if me is null then raise exception 'not logged in'; end if;

  perform public.party_sweep();

  select coalesce(jsonb_agg(jsonb_build_object(
           'room_id', r.id,
           'status', r.status,
           'diff', r.diff,
           'match_id', r.match_id,
           'guest_uid', coalesce(p.uid, r.guest_uid),
           'guest_name', coalesce(p.name, r.guest_name),
           'created_at', r.created_at,
           'expires_in', greatest(0, floor(extract(epoch from (r.expires_at - now()))))::int
         ) order by r.created_at desc), '[]'::jsonb)
    into list
    from public.party_rooms r
    left join public.profiles p on p.id = r.guest
    left join public.matches m on m.id = r.match_id
   where r.host = me
     and r.created_at > now() - interval '2 hours'
     -- matched rooms only while that match is still running; a finished one
     -- must not block the next invite.
     and ((r.status = 'matched' and coalesce(m.status, 'finished') = 'playing')
       or (r.status = 'open' and r.expires_at > now()));

  return list;
end;
$$;

grant execute on function public.party_invite(bigint, text) to authenticated;
grant execute on function public.party_state(uuid) to authenticated;
grant execute on function public.party_accept(uuid) to authenticated;
grant execute on function public.party_decline(uuid) to authenticated;
grant execute on function public.party_cancel(uuid) to authenticated;
grant execute on function public.party_incoming() to authenticated;
grant execute on function public.party_outgoing() to authenticated;
