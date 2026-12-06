-- Online matchmaking schema + server-authoritative scoring.
-- Run in Supabase SQL Editor after supabase/schema.sql.

create table if not exists public.match_queue (
  user_id uuid primary key references auth.users (id) on delete cascade,
  name text,
  uid bigint,
  rating int not null default 1000,
  diff text not null default 'hard',
  created_at timestamptz not null default now(),
  last_seen timestamptz not null default now()
);

alter table public.match_queue add column if not exists rating int not null default 1000;
alter table public.match_queue add column if not exists last_seen timestamptz not null default now();
alter table public.match_queue add column if not exists diff text not null default 'hard';

create table if not exists public.matches (
  id uuid primary key default gen_random_uuid(),
  p1 uuid references auth.users (id) on delete cascade,
  p2 uuid references auth.users (id) on delete cascade,
  p1_name text,
  p2_name text,
  p1_uid bigint,
  p2_uid bigint,
  status text not null default 'playing',
  round int not null default 1,
  p1_hp int not null default 1500,
  p2_hp int not null default 1500,
  p1_total int not null default 0,
  p2_total int not null default 0,
  p1_mult numeric not null default 1,
  p2_mult numeric not null default 1,
  p1_delta int not null default 0,
  p2_delta int not null default 0,
  diff text not null default 'hard',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

alter table public.matches add column if not exists p1_delta int not null default 0;
alter table public.matches add column if not exists p2_delta int not null default 0;
alter table public.matches add column if not exists diff text not null default 'hard';
-- false = friendly match (party rooms): no ELO change for either side.
alter table public.matches add column if not exists rated boolean not null default true;

create table if not exists public.match_rounds (
  match_id uuid references public.matches (id) on delete cascade,
  round int not null,
  node_id text,
  name text,
  sci text,
  img text,
  path jsonb,
  genus text,
  options jsonb,
  p1_choice text,
  p2_choice text,
  p1_guess jsonb,
  p2_guess jsonb,
  p1_species text,
  p2_species text,
  p1_score int,
  p2_score int,
  p1_bonus int default 0,
  p2_bonus int default 0,
  p1_hp_after int,
  p2_hp_after int,
  p1_hit boolean default false,
  p2_hit boolean default false,
  p1_done boolean default false,
  p2_done boolean default false,
  p1_ready boolean default false,
  p2_ready boolean default false,
  p1_loaded boolean default false,
  p2_loaded boolean default false,
  revealed boolean default false,
  started_at timestamptz default now(),
  primary key (match_id, round)
);

alter table public.match_rounds add column if not exists p1_bonus int default 0;
alter table public.match_rounds add column if not exists p2_bonus int default 0;
alter table public.match_rounds add column if not exists p1_hp_after int;
alter table public.match_rounds add column if not exists p2_hp_after int;
alter table public.match_rounds add column if not exists options jsonb;
alter table public.match_rounds add column if not exists p1_choice text;
alter table public.match_rounds add column if not exists p2_choice text;
alter table public.match_rounds add column if not exists p1_loaded boolean default false;
alter table public.match_rounds add column if not exists p2_loaded boolean default false;

-- Existing ratings are clamped to the 800-2400 range.
update public.profiles set score = greatest(800, least(2400, score));

alter table public.match_queue enable row level security;
alter table public.matches enable row level security;
alter table public.match_rounds enable row level security;
revoke all on public.match_queue from anon, authenticated;
revoke all on public.matches from anon, authenticated;
revoke all on public.match_rounds from anon, authenticated;

-- Rating-aware queue. The acceptable rating gap starts at ±80 and grows by
-- +20 every 10s of waiting, capped at ±600. Players only pair within the
-- same difficulty (simple / hard).
drop function if exists public.join_queue(text, bigint);

create or replace function public.join_queue(p_name text, p_uid bigint, p_diff text default 'hard')
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  me uuid := auth.uid();
  my_rating int := 1000;
  my_wait numeric := 0;
  my_tol numeric;
  other public.match_queue;
  m public.matches;
  existing uuid;
  diff_mode text;
begin
  if me is null then raise exception 'not logged in'; end if;
  diff_mode := case when p_diff = 'simple' then 'simple' else 'hard' end;

  update public.matches set status = 'finished', updated_at = now()
   where status = 'playing' and updated_at < now() - interval '15 minutes';

  select id into existing from public.matches
   where status = 'playing' and (p1 = me or p2 = me)
   order by created_at desc limit 1;
  if existing is not null then
    return jsonb_build_object('match_id', existing, 'waiting', false);
  end if;

  delete from public.match_queue where last_seen < now() - interval '300 seconds';

  select coalesce(score, 1000) into my_rating from public.profiles where id = me;
  my_rating := coalesce(my_rating, 1000);

  select extract(epoch from (now() - created_at)) into my_wait
    from public.match_queue where user_id = me;
  my_wait := coalesce(my_wait, 0);
  my_tol := least(600, 80 + 20 * floor(my_wait / 10));

  select * into other
    from public.match_queue q
   where q.user_id <> me
     and q.diff = diff_mode
     and abs(q.rating - my_rating) <= greatest(
       my_tol,
       least(600, 80 + 20 * floor(extract(epoch from (now() - q.created_at)) / 10))
     )
   order by abs(q.rating - my_rating) asc, q.created_at asc
   limit 1
   for update;

  if other.user_id is not null then
    insert into public.matches (p1, p2, p1_name, p2_name, p1_uid, p2_uid, status, diff)
    values (other.user_id, me, other.name, p_name, other.uid, p_uid, 'playing', diff_mode)
    returning * into m;
    delete from public.match_queue where user_id in (me, other.user_id);
    return jsonb_build_object(
      'match_id', m.id, 'waiting', false, 'initiator', true, 'gap', my_tol, 'diff', diff_mode
    );
  end if;

  insert into public.match_queue (user_id, name, uid, rating, last_seen, diff)
  values (me, p_name, p_uid, my_rating, now(), diff_mode)
  on conflict (user_id) do update
    set name = excluded.name,
        uid = excluded.uid,
        rating = excluded.rating,
        last_seen = now(),
        diff = excluded.diff;

  return jsonb_build_object('waiting', true, 'gap', my_tol, 'waited', floor(my_wait), 'diff', diff_mode);
end;
$$;

create or replace function public.leave_queue()
returns void
language plpgsql
security definer
set search_path = public
as $$
begin
  delete from public.match_queue where user_id = auth.uid();
end;
$$;

-- The player who paired the match initializes the 5 rounds.
create or replace function public.init_rounds(p_match uuid, p_rounds jsonb)
returns void
language plpgsql
security definer
set search_path = public
as $$
declare
  me uuid := auth.uid();
  m public.matches;
begin
  select * into m from public.matches where id = p_match;
  if m.id is null then raise exception 'match not found'; end if;
  if me not in (m.p1, m.p2) then raise exception 'not a player'; end if;
  if exists (select 1 from public.match_rounds where match_id = p_match) then
    return;
  end if;

  insert into public.match_rounds
    (match_id, round, node_id, name, sci, img, path, genus, options, started_at)
  select
    p_match,
    (item->>'round')::int,
    item->>'node_id',
    item->>'name',
    item->>'sci',
    item->>'img',
    item->'path',
    item->>'genus',
    item->'options',
    null
  from jsonb_array_elements(p_rounds) item;

  update public.matches set status = 'playing', round = 1, updated_at = now() where id = p_match;
end;
$$;

create or replace function public.get_match(p_match uuid)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  me uuid := auth.uid();
  m public.matches;
  r public.match_rounds;
  result jsonb;
begin
  select * into m from public.matches where id = p_match;
  if m.id is null then raise exception 'match not found'; end if;
  if me not in (m.p1, m.p2) then raise exception 'not a player'; end if;

  select * into r from public.match_rounds where match_id = p_match and round = m.round;

  result := jsonb_build_object(
    'id', m.id,
    'role', case when me = m.p1 then 'p1' else 'p2' end,
    'status', m.status,
    'diff', m.diff,
    'rated', coalesce(m.rated, true),
    'round', m.round,
    'p1', jsonb_build_object(
      'name', m.p1_name, 'uid', m.p1_uid, 'hp', m.p1_hp, 'total', m.p1_total, 'mult', m.p1_mult,
      'delta', m.p1_delta,
      'done', coalesce(r.p1_done, false), 'ready', coalesce(r.p1_ready, false),
      'choice', case when r.revealed then r.p1_choice else null end,
      'score', case when r.revealed then r.p1_score else null end,
      'guess', case when r.revealed then r.p1_guess else null end,
      'species', case when r.revealed then r.p1_species else null end,
      'hit', case when r.revealed then r.p1_hit else null end
    ),
    'p2', jsonb_build_object(
      'name', m.p2_name, 'uid', m.p2_uid, 'hp', m.p2_hp, 'total', m.p2_total, 'mult', m.p2_mult,
      'delta', m.p2_delta,
      'done', coalesce(r.p2_done, false), 'ready', coalesce(r.p2_ready, false),
      'choice', case when r.revealed then r.p2_choice else null end,
      'score', case when r.revealed then r.p2_score else null end,
      'guess', case when r.revealed then r.p2_guess else null end,
      'species', case when r.revealed then r.p2_species else null end,
      'hit', case when r.revealed then r.p2_hit else null end
    ),
    'round_data', case when r.match_id is null then null else jsonb_build_object(
      'img', r.img,
      'options', r.options,
      'p1_loaded', coalesce(r.p1_loaded, false),
      'p2_loaded', coalesce(r.p2_loaded, false),
      'revealed', coalesce(r.revealed, false),
      'answer', case when r.revealed then jsonb_build_object(
        'name', r.name, 'sci', r.sci, 'genus', r.genus, 'path', r.path
      ) else null end
    ) end
  );

  if m.status = 'finished' then
    result := result || jsonb_build_object(
      'winner', case
        when m.p1_hp > m.p2_hp then 'p1'
        when m.p2_hp > m.p1_hp then 'p2'
        else 'draw' end,
      'rounds', (
        select jsonb_agg(jsonb_build_object(
          'round', x.round, 'name', x.name, 'sci', x.sci, 'img', x.img, 'path', x.path,
          'p1_score', x.p1_score, 'p2_score', x.p2_score,
          'p1_bonus', x.p1_bonus, 'p2_bonus', x.p2_bonus,
          'p1_hp_after', x.p1_hp_after, 'p2_hp_after', x.p2_hp_after,
          'p1_guess', x.p1_guess, 'p2_guess', x.p2_guess,
          'p1_choice', x.p1_choice, 'p2_choice', x.p2_choice,
          'p1_species', x.p1_species, 'p2_species', x.p2_species,
          'p1_hit', x.p1_hit, 'p2_hit', x.p2_hit,
          'p1_ready', x.p1_ready, 'p2_ready', x.p2_ready,
          'revealed', x.revealed
        ) order by x.round)
        from public.match_rounds x
        where x.match_id = p_match and x.revealed
      )
    );
  end if;

  return result;
end;
$$;

drop function if exists public.submit_guess(uuid, int, jsonb, text);
drop function if exists public.submit_guess(uuid, int, jsonb, text, int);

create or replace function public.submit_guess(
  p_match uuid,
  p_round int,
  p_guess jsonb,
  p_species text,
  p_bonus int default 0,
  p_choice text default null
)
returns void
language plpgsql
security definer
set search_path = public
as $$
declare
  me uuid := auth.uid();
  m public.matches;
  r public.match_rounds;
  g text[];
  a text[];
  shared int := 0;
  i int;
  base int := 0;
  factor numeric := 1;
  elapsed numeric;
  mult numeric := 1;
  score int;
  hit boolean := false;
  damage int;
  damage_mult numeric;
  bonus int;
  is_p1 boolean;
  correct boolean := false;
  winner text;
  r1 int;
  r2 int;
  e1 numeric;
  s1 numeric;
  n1 int;
  n2 int;
begin
  select * into m from public.matches where id = p_match;
  if m.id is null then raise exception 'match not found'; end if;
  if me not in (m.p1, m.p2) then raise exception 'not a player'; end if;
  if m.status <> 'playing' or m.round <> p_round then raise exception 'round not active'; end if;

  is_p1 := (me = m.p1);
  bonus := greatest(0, least(500, coalesce(p_bonus, 0)));

  select * into r from public.match_rounds where match_id = p_match and round = p_round;
  if r.match_id is null then raise exception 'round not found'; end if;
  if (is_p1 and r.p1_done) or (not is_p1 and r.p2_done) then raise exception 'already submitted'; end if;

  g := array(select jsonb_array_elements_text(coalesce(p_guess, '[]'::jsonb)));
  a := array(select jsonb_array_elements_text(coalesce(r.path, '[]'::jsonb)));

  elapsed := greatest(0, extract(epoch from (now() - coalesce(r.started_at, now()))));

  if m.diff = 'simple' then
    if elapsed <= 5 then factor := 1;
    elsif elapsed >= 30 then factor := 0.5;
    else factor := 1 - 0.5 * (elapsed - 5) / 25;
    end if;

    mult := case when is_p1 then m.p1_mult else m.p2_mult end;
    correct := coalesce(p_choice, '') = coalesce(r.node_id, '');
    score := case when correct then (round(1000 * factor * mult))::int else 0 end;
    hit := false;
  else
    if array_length(g, 1) is not null and array_length(a, 1) is not null then
      for i in 1..least(array_length(g, 1), array_length(a, 1)) loop
        exit when g[i] <> a[i];
        shared := shared + 1;
      end loop;
    end if;

    if shared >= 6 then base := 1000;
    elsif shared >= 1 then base := (100 + 900 * power((shared - 1) / 5.0, 1.3))::int;
    else base := 0;
    end if;

    if elapsed <= 25 then factor := 1;
    elsif elapsed >= 60 then factor := 0.5;
    else factor := 1 - 0.5 * (elapsed - 25) / 35;
    end if;

    mult := case when is_p1 then m.p1_mult else m.p2_mult end;

    if array_length(g, 1) is not null and g[array_length(g, 1)] = r.genus then
      hit := lower(coalesce(p_species, '')) = lower(coalesce(r.name, ''))
          or lower(coalesce(p_species, '')) = lower(coalesce(r.sci, ''))
          or lower(coalesce(p_species, '')) = lower(regexp_replace(coalesce(r.sci, ''), '^.*[[:space:]]', ''));
    end if;

    score := (round(base * factor * mult))::int + case when hit then 200 else 0 end;
  end if;

  if is_p1 then
    update public.match_rounds
       set p1_guess = p_guess, p1_species = p_species, p1_score = score,
           p1_bonus = bonus, p1_hit = hit, p1_done = true, p1_choice = p_choice
     where match_id = p_match and round = p_round;
  else
    update public.match_rounds
       set p2_guess = p_guess, p2_species = p_species, p2_score = score,
           p2_bonus = bonus, p2_hit = hit, p2_done = true, p2_choice = p_choice
     where match_id = p_match and round = p_round;
  end if;

  select * into r from public.match_rounds where match_id = p_match and round = p_round;

  if r.p1_done and r.p2_done then
    damage_mult := 1 + greatest(0, m.round - 3) * 0.5;
    damage := (round(abs(r.p1_score - r.p2_score) * damage_mult))::int;
    if r.p1_score > r.p2_score then
      damage := damage + coalesce(r.p1_bonus, 0);
    elsif r.p2_score > r.p1_score then
      damage := damage + coalesce(r.p2_bonus, 0);
    end if;

    update public.matches
       set p1_hp = greatest(0, p1_hp - case when r.p1_score < r.p2_score then damage else 0 end),
           p2_hp = greatest(0, p2_hp - case when r.p2_score < r.p1_score then damage else 0 end),
           p1_total = p1_total + r.p1_score,
           p2_total = p2_total + r.p2_score,
           p1_mult = p1_mult + case when r.p1_hit then 0.5 else 0 end,
           p2_mult = p2_mult + case when r.p2_hit then 0.5 else 0 end,
           updated_at = now()
     where id = p_match;

    update public.match_rounds set revealed = true where match_id = p_match and round = p_round;

    select * into m from public.matches where id = p_match;
    update public.match_rounds
       set p1_hp_after = m.p1_hp, p2_hp_after = m.p2_hp
     where match_id = p_match and round = p_round;

    if m.p1_hp <= 0 or m.p2_hp <= 0 or m.round >= 40 then
      winner := case
        when m.p1_hp > m.p2_hp then 'p1'
        when m.p2_hp > m.p1_hp then 'p2'
        else 'draw' end;

      if not coalesce(m.rated, true) then
        -- Friendly matches (party rooms) never move the rating.
        update public.matches
           set status = 'finished',
               p1_delta = 0,
               p2_delta = 0,
               updated_at = now()
         where id = p_match;
      else
        -- Qualify the column: this block also declares a `score` variable, so a
        -- bare `score` here is an ambiguous reference at runtime.
        select coalesce(p.score, 1000) into r1 from public.profiles p where p.id = m.p1;
        select coalesce(p.score, 1000) into r2 from public.profiles p where p.id = m.p2;
        r1 := coalesce(r1, 1000);
        r2 := coalesce(r2, 1000);

        e1 := 1.0 / (1.0 + power(10, (r2 - r1) / 400.0));
        s1 := case winner when 'p1' then 1 when 'p2' then 0 else 0.5 end;
        n1 := greatest(800, least(2400, (round(r1 + 32 * (s1 - e1)))::int));
        n2 := greatest(800, least(2400, (round(r2 + 32 * ((1 - s1) - (1 - e1))))::int));

        update public.profiles set score = n1 where id = m.p1;
        update public.profiles set score = n2 where id = m.p2;
        update public.matches
           set status = 'finished',
               p1_delta = n1 - r1,
             p2_delta = n2 - r2,
             updated_at = now()
       where id = p_match;
      end if;
    end if;
  end if;
end;
$$;

create or replace function public.ready_next(p_match uuid, p_round int)
returns void
language plpgsql
security definer
set search_path = public
as $$
declare
  me uuid := auth.uid();
  m public.matches;
  r public.match_rounds;
begin
  select * into m from public.matches where id = p_match;
  if m.id is null then raise exception 'match not found'; end if;
  if me not in (m.p1, m.p2) then raise exception 'not a player'; end if;

  if me = m.p1 then
    update public.match_rounds set p1_ready = true where match_id = p_match and round = p_round;
  else
    update public.match_rounds set p2_ready = true where match_id = p_match and round = p_round;
  end if;

  select * into r from public.match_rounds where match_id = p_match and round = p_round;

  if m.status = 'playing' and r.revealed and r.p1_ready and r.p2_ready then
    update public.matches set round = round + 1, updated_at = now()
     where id = p_match and round = p_round;
    update public.match_rounds set started_at = null
     where match_id = p_match and round = p_round + 1;
  end if;
end;
$$;

create or replace function public.round_loaded(p_match uuid, p_round int)
returns void
language plpgsql
security definer
set search_path = public
as $$
declare
  me uuid := auth.uid();
  m public.matches;
  r public.match_rounds;
begin
  select * into m from public.matches where id = p_match;
  if m.id is null then raise exception 'match not found'; end if;
  if me not in (m.p1, m.p2) then raise exception 'not a player'; end if;

  if me = m.p1 then
    update public.match_rounds set p1_loaded = true
     where match_id = p_match and round = p_round;
  else
    update public.match_rounds set p2_loaded = true
     where match_id = p_match and round = p_round;
  end if;

  select * into r from public.match_rounds where match_id = p_match and round = p_round;
  if r.p1_loaded and r.p2_loaded and r.started_at is null then
    update public.match_rounds set started_at = now()
     where match_id = p_match and round = p_round;
  end if;
end;
$$;

grant execute on function public.join_queue(text, bigint, text) to authenticated;
grant execute on function public.leave_queue() to authenticated;
grant execute on function public.init_rounds(uuid, jsonb) to authenticated;
grant execute on function public.get_match(uuid) to authenticated;
grant execute on function public.submit_guess(uuid, int, jsonb, text, int, text) to authenticated;
grant execute on function public.ready_next(uuid, int) to authenticated;
grant execute on function public.round_loaded(uuid, int) to authenticated;

-- Server-side coin credit (also defined in schema.sql).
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
