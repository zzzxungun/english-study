-- English Study — Supabase 스키마
-- Supabase 대시보드 → SQL Editor 에 전체를 붙여넣고 Run. 여러 번 실행해도 안전하게 작성했다.
--
-- 역할
--   owner  : 나 (폰·브라우저에서 로그인). 모든 데이터 읽기, 작업 요청, ★, 구간 추가, 레슨 삭제
--   member : 같이 공부하는 사람. 레슨·추천은 같이 보고, ★(단어장)·카드 세트·학습 완료는 사람마다 따로.
--            세트는 shared=true 로 공유하면 다른 사람도 카드로 공부할 수 있다. 레슨 삭제는 못 한다.
--   agent  : 기기(PC·맥)에서 도는 에이전트 전용 계정. 작업 처리, 레슨·추천 저장
-- 계정은 대시보드 Authentication → Users 에서 만들고, 맨 아래 "역할 등록"으로 연결한다.

-- ───────── 역할 ─────────
create table if not exists public.app_users (
  user_id uuid primary key references auth.users(id) on delete cascade,
  role text not null check (role in ('owner', 'agent', 'member'))
);
-- 예전 표(owner·agent만 허용)도 member를 받게
alter table public.app_users drop constraint if exists app_users_role_check;
alter table public.app_users add constraint app_users_role_check check (role in ('owner', 'agent', 'member'));
alter table public.app_users enable row level security;
drop policy if exists "read own role" on public.app_users;
create policy "read own role" on public.app_users for select using (user_id = auth.uid());

create or replace function public.has_role(r text) returns boolean
language sql stable security definer set search_path = public as $$
  select exists (select 1 from public.app_users where user_id = auth.uid() and role = r)
$$;
create or replace function public.is_member() returns boolean
language sql stable security definer set search_path = public as $$
  select exists (select 1 from public.app_users where user_id = auth.uid())
$$;
-- 학습자: 폰에서 공부하는 사람 (owner 또는 member)
create or replace function public.is_learner() returns boolean
language sql stable security definer set search_path = public as $$
  select exists (select 1 from public.app_users where user_id = auth.uid() and role in ('owner', 'member'))
$$;
revoke all on function public.has_role(text) from public, anon;
revoke all on function public.is_member() from public, anon;
revoke all on function public.is_learner() from public, anon;
grant execute on function public.has_role(text) to authenticated;
grant execute on function public.is_member() to authenticated;
grant execute on function public.is_learner() to authenticated;

-- ───────── 레슨 ─────────
-- transcript: 영상 전체 문장 [[t, spk, text], ...]  (비공개라 전체 저장)
-- segments  : 학습 페이지가 그리는 구간들 (문장 + 핵심 표시 + 해석 + 발음 + 표현 카드)
create table if not exists public.lessons (
  id text primary key,                 -- YouTube 영상 ID
  title text not null,
  meta jsonb not null default '{}',
  transcript jsonb not null default '[]',
  segments jsonb not null default '[]',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
alter table public.lessons enable row level security;
drop policy if exists "members read lessons" on public.lessons;
drop policy if exists "agent writes lessons" on public.lessons;
drop policy if exists "agent updates lessons" on public.lessons;
drop policy if exists "owner updates lessons" on public.lessons;
drop policy if exists "learners update lessons" on public.lessons;
drop policy if exists "owner deletes lessons" on public.lessons;
create policy "members read lessons" on public.lessons for select using (public.is_member());
create policy "agent writes lessons" on public.lessons for insert with check (public.has_role('agent'));
create policy "agent updates lessons" on public.lessons for update using (public.has_role('agent'));
create policy "learners update lessons" on public.lessons for update using (public.is_learner());  -- 구간 추가
create policy "owner deletes lessons" on public.lessons for delete using (public.has_role('owner'));

-- ───────── 추천 후보 ─────────
-- status: new(고를 수 있음) → chosen(레슨으로 만듦) / skipped(별로예요) / expired(후보가 10개를 넘어 오래된 순으로 정리). Home의 [추천 받기]로만 채운다
create table if not exists public.recommendations (
  id bigint generated always as identity primary key,
  for_date date not null,
  video_id text not null,
  url text not null,
  title text not null,
  show text,
  category text,                       -- Tech / Business / 일상
  level text,                          -- ⭐⭐
  accent text,                         -- 🇺🇸 / 🇬🇧 / 기타
  seg_start int,                       -- 추천 구간 (초)
  seg_end int,
  reason text,
  preview text,                        -- 미리 볼 표현
  mission text,                        -- 말하기 미션
  subs text,                           -- manual / auto
  status text not null default 'new' check (status in ('new', 'chosen', 'skipped', 'expired')),
  created_at timestamptz not null default now()
);
create index if not exists recommendations_date on public.recommendations (for_date desc);
alter table public.recommendations enable row level security;
drop policy if exists "members read recs" on public.recommendations;
drop policy if exists "agent writes recs" on public.recommendations;
drop policy if exists "owner updates recs" on public.recommendations;
drop policy if exists "learners update recs" on public.recommendations;
drop policy if exists "owner deletes recs" on public.recommendations;
create policy "members read recs" on public.recommendations for select using (public.is_member());
create policy "agent writes recs" on public.recommendations for insert with check (public.has_role('agent'));
create policy "learners update recs" on public.recommendations for update using (public.is_learner());
create policy "owner deletes recs" on public.recommendations for delete using (public.has_role('owner'));
-- 예전 표: expired 상태 추가 + 에이전트가 오래된 후보를 expired 로 바꿀 수 있게
alter table public.recommendations drop constraint if exists recommendations_status_check;
alter table public.recommendations add constraint recommendations_status_check check (status in ('new', 'chosen', 'skipped', 'expired'));
drop policy if exists "agent expires recs" on public.recommendations;
create policy "agent expires recs" on public.recommendations for update using (public.has_role('agent')) with check (status = 'expired');

-- ───────── 작업 대기열 ─────────
-- build_lesson : {url, video_id, start?, end?, rec_id?}  → 레슨 생성
-- recommend    : {need, auto?}                             → 추천 후보 채우기 (후보는 내가 보고 골라야 레슨이 됨)
-- build_deck   : {deck, days: "3-4", name?}                 → 기본 단어 세트의 Day 카드 만들기 (tools/decks.py)
create table if not exists public.jobs (
  id bigint generated always as identity primary key,
  kind text not null check (kind in ('build_lesson', 'recommend', 'build_deck')),
  payload jsonb not null default '{}',
  status text not null default 'queued' check (status in ('queued', 'running', 'done', 'error', 'cancelled')),
  device text,
  attempts int not null default 0,
  progress text,
  result jsonb,
  error text,
  created_at timestamptz not null default now(),
  claimed_at timestamptz,
  heartbeat_at timestamptz,
  finished_at timestamptz
);
create index if not exists jobs_status on public.jobs (status, created_at);
-- 기기가 자동으로 만드는 "추천 후보 채우기" 작업은 동시에 하나만 (여러 기기가 겹쳐 만들지 않게)
drop index if exists public.jobs_one_recommend_per_day;
drop index if exists public.jobs_one_auto_recommend_per_day;
create unique index if not exists jobs_one_active_auto_recommend on public.jobs (kind)
  where kind = 'recommend' and payload->>'auto' = 'true' and status in ('queued', 'running');
alter table public.jobs enable row level security;
drop policy if exists "members read jobs" on public.jobs;
drop policy if exists "members queue jobs" on public.jobs;
drop policy if exists "members update jobs" on public.jobs;
create policy "members read jobs" on public.jobs for select using (public.is_member());
create policy "members queue jobs" on public.jobs for insert with check (public.is_member() and status = 'queued');
create policy "members update jobs" on public.jobs for update using (public.is_member());

-- 작업 하나를 한 기기만 가져가도록. 10분 넘게 소식 없는 작업은 다시 대기열로(최대 3번).
create or replace function public.claim_job(p_device text)
returns setof public.jobs
language plpgsql security definer set search_path = public as $$
declare j public.jobs;
begin
  if not public.has_role('agent') then
    raise exception 'agent only';
  end if;
  update public.jobs set status = 'queued', device = null, progress = '다른 기기에서 이어서 처리'
   where status = 'running' and heartbeat_at < now() - interval '10 minutes' and attempts < 3;
  update public.jobs set status = 'error', error = '3번 시도했지만 끝나지 않음', finished_at = now()
   where status = 'running' and heartbeat_at < now() - interval '10 minutes' and attempts >= 3;
  select * into j from public.jobs
   where status = 'queued' order by created_at
   for update skip locked limit 1;
  if not found then return; end if;
  update public.jobs
     set status = 'running', device = p_device, attempts = attempts + 1,
         claimed_at = now(), heartbeat_at = now(), progress = '시작'
   where id = j.id returning * into j;
  return next j;
end $$;
revoke all on function public.claim_job(text) from public, anon;
grant execute on function public.claim_job(text) to authenticated;

-- ───────── 기기 상태 (하트비트) ─────────
create table if not exists public.devices (
  name text primary key,
  platform text,
  version text,
  last_seen timestamptz not null default now(),
  current_job bigint
);
alter table public.devices enable row level security;
drop policy if exists "members read devices" on public.devices;
drop policy if exists "agent writes devices" on public.devices;
drop policy if exists "agent updates devices" on public.devices;
drop policy if exists "owner deletes devices" on public.devices;
create policy "members read devices" on public.devices for select using (public.is_member());
create policy "agent writes devices" on public.devices for insert with check (public.has_role('agent'));
create policy "agent updates devices" on public.devices for update using (public.has_role('agent'));
create policy "owner deletes devices" on public.devices for delete using (public.has_role('owner'));

-- ───────── ★ 저장 ─────────
create table if not exists public.stars (
  id bigint generated always as identity primary key,
  user_id uuid default auth.uid() references auth.users(id) on delete cascade,
  lesson_id text not null,
  kind text not null check (kind in ('s', 'w')),   -- s: 문장, w: 단어·표현
  key text not null,
  data jsonb not null default '{}',
  created_at timestamptz not null default now(),
  notion_saved_at timestamptz,
  unique (user_id, lesson_id, kind, key)
);
-- 예전 표: 사람 칸이 없었다 → 칸을 만들고 기존 ★는 owner 것으로
alter table public.stars add column if not exists user_id uuid default auth.uid() references auth.users(id) on delete cascade;
update public.stars set user_id = (select user_id from public.app_users where role = 'owner' limit 1) where user_id is null;
do $$ declare c text; begin
  -- 사람 칸 없는 예전 unique(lesson_id, kind, key)는 이름과 상관없이 지운다
  for c in select conname from pg_constraint
            where conrelid = 'public.stars'::regclass and contype = 'u'
              and conname <> 'stars_user_id_lesson_id_kind_key_key' loop
    execute format('alter table public.stars drop constraint %I', c);
  end loop;
  if not exists (select 1 from pg_constraint where conname = 'stars_user_id_lesson_id_kind_key_key') then
    alter table public.stars add constraint stars_user_id_lesson_id_kind_key_key unique (user_id, lesson_id, kind, key);
  end if;
end $$;
alter table public.stars enable row level security;
drop policy if exists "owner manages stars" on public.stars;
drop policy if exists "read own or shared stars" on public.stars;
drop policy if exists "insert own stars" on public.stars;
drop policy if exists "update own stars" on public.stars;
drop policy if exists "delete own stars" on public.stars;

-- ───────── 단어 뜻 캐시 (Edge Function word) ─────────
create table if not exists public.word_cache (
  key text primary key,                -- 소문자 단어 | 문장 해시
  word text not null,
  data jsonb not null,
  created_at timestamptz not null default now()
);
alter table public.word_cache enable row level security;
drop policy if exists "owner manages word cache" on public.word_cache;
drop policy if exists "learners use word cache" on public.word_cache;
create policy "learners use word cache" on public.word_cache for all
  using (public.is_learner()) with check (public.is_learner());

-- ───────── 카드 세트 (단어장) ─────────
-- items: ["lesson_id|kind|key", ...]  (세트 만든 사람의 stars 한 줄을 가리킴)
-- shared: true 면 다른 학습자도 보고 카드로 공부할 수 있다 (편집·삭제는 만든 사람만)
create table if not exists public.study_sets (
  id bigint generated always as identity primary key,
  user_id uuid default auth.uid() references auth.users(id) on delete cascade,
  name text not null,
  items jsonb not null default '[]',
  shared boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
alter table public.study_sets add column if not exists user_id uuid default auth.uid() references auth.users(id) on delete cascade;
alter table public.study_sets add column if not exists shared boolean not null default false;
update public.study_sets set user_id = (select user_id from public.app_users where role = 'owner' limit 1) where user_id is null;
alter table public.study_sets enable row level security;
drop policy if exists "owner manages sets" on public.study_sets;
drop policy if exists "read own or shared sets" on public.study_sets;
drop policy if exists "manage own sets" on public.study_sets;
create policy "read own or shared sets" on public.study_sets for select
  using (public.is_learner() and (user_id = auth.uid() or shared));
create policy "manage own sets" on public.study_sets for all
  using (public.is_learner() and user_id = auth.uid()) with check (public.is_learner() and user_id = auth.uid());

-- ★ 규칙 (세트 표가 있어야 해서 여기). 내 ★ + 공유된 세트에 든 남의 ★는 읽기만
create policy "read own or shared stars" on public.stars for select using (
  public.is_learner() and (
    user_id = auth.uid()
    or exists (select 1 from public.study_sets s
                where s.shared and s.user_id = stars.user_id
                  and s.items ? (stars.lesson_id || '|' || stars.kind || '|' || stars.key))));
create policy "insert own stars" on public.stars for insert with check (public.is_learner() and user_id = auth.uid());
create policy "update own stars" on public.stars for update using (public.is_learner() and user_id = auth.uid());
create policy "delete own stars" on public.stars for delete using (public.is_learner() and user_id = auth.uid());

-- ───────── 학습 완료 (사람마다 따로) ─────────
create table if not exists public.lesson_progress (
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  lesson_id text not null references public.lessons(id) on delete cascade,
  done_at timestamptz,
  primary key (user_id, lesson_id)
);
alter table public.lesson_progress enable row level security;
drop policy if exists "manage own progress" on public.lesson_progress;
create policy "manage own progress" on public.lesson_progress for all
  using (public.is_learner() and user_id = auth.uid()) with check (public.is_learner() and user_id = auth.uid());
-- 예전 방식(lessons.meta.done_at, 모두 공용)의 완료 기록을 owner 것으로 옮긴다
insert into public.lesson_progress (user_id, lesson_id, done_at)
  select (select user_id from public.app_users where role = 'owner' limit 1), id, (meta->>'done_at')::timestamptz
    from public.lessons
   where meta ? 'done_at' and exists (select 1 from public.app_users where role = 'owner')
  on conflict do nothing;
update public.lessons set meta = meta - 'done_at' where meta ? 'done_at' and exists (select 1 from public.app_users where role = 'owner');

-- ───────── 기본 단어 세트 (토익·비즈니스·구동사 …) ─────────
-- 빈도순 목록을 하루 50개 이하(Day)로 나눈 것. 카드 내용은 에이전트가 Claude Code로 만든다 (tools/decks.py).
-- 모두 같이 보고, 외운 기록(deck_progress)은 사람마다 따로.
create table if not exists public.decks (
  id text primary key,                 -- phave, phrase, bsl, tsl, nawl
  name text not null,
  description text,
  source text,
  license text,
  sort int not null default 100,
  total int not null default 0,
  days int not null default 0,
  ready int[] not null default '{}',   -- 카드가 만들어진 Day (필요할 때 1~2일치씩 만든다)
  updated_at timestamptz not null default now()
);
alter table public.decks add column if not exists ready int[] not null default '{}';
-- 예전 표의 작업 종류 제한에 build_deck 추가
alter table public.jobs drop constraint if exists jobs_kind_check;
alter table public.jobs add constraint jobs_kind_check check (kind in ('build_lesson', 'recommend', 'build_deck'));
create table if not exists public.deck_words (
  deck_id text not null references public.decks(id) on delete cascade,
  idx int not null,                    -- 빈도 순위 (1부터)
  day int not null,
  word text not null,
  data jsonb not null default '{}',    -- {w, ko, en, pos, ipa, ex, ex_ko, syn, note}
  primary key (deck_id, idx)
);
create index if not exists deck_words_day on public.deck_words (deck_id, day);
create table if not exists public.deck_progress (
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  deck_id text not null references public.decks(id) on delete cascade,
  idx int not null,
  ok boolean not null,                 -- 마지막 답: 알아요 / 모르겠어요
  hits int not null default 0,
  misses int not null default 0,
  at timestamptz not null default now(),
  primary key (user_id, deck_id, idx)
);
alter table public.decks enable row level security;
alter table public.deck_words enable row level security;
alter table public.deck_progress enable row level security;
drop policy if exists "members read decks" on public.decks;
drop policy if exists "agent writes decks" on public.decks;
drop policy if exists "members read deck words" on public.deck_words;
drop policy if exists "agent writes deck words" on public.deck_words;
drop policy if exists "manage own deck progress" on public.deck_progress;
create policy "members read decks" on public.decks for select using (public.is_member());
create policy "agent writes decks" on public.decks for all
  using (public.has_role('agent') or public.has_role('owner')) with check (public.has_role('agent') or public.has_role('owner'));
create policy "members read deck words" on public.deck_words for select using (public.is_member());
create policy "agent writes deck words" on public.deck_words for all
  using (public.has_role('agent') or public.has_role('owner')) with check (public.has_role('agent') or public.has_role('owner'));
create policy "manage own deck progress" on public.deck_progress for all
  using (public.is_learner() and user_id = auth.uid()) with check (public.is_learner() and user_id = auth.uid());

-- ───────── 표 권한 (GRANT) ─────────
-- 프로젝트에서 "새 표 자동 노출"이 꺼져 있으면 표 권한이 아예 없다.
-- 로그인한 사용자(authenticated)에게만 표 권한을 주고, 누가 무엇을 볼지는 위의 RLS 규칙이 거른다.
-- 로그인 안 한 사용자(anon)에게는 아무 권한도 주지 않는다.
grant usage on schema public to authenticated;
grant select, insert, update, delete on
  public.app_users, public.lessons, public.recommendations, public.jobs,
  public.devices, public.stars, public.word_cache, public.study_sets, public.lesson_progress,
  public.decks, public.deck_words, public.deck_progress
  to authenticated;
revoke all on
  public.app_users, public.lessons, public.recommendations, public.jobs,
  public.devices, public.stars, public.word_cache, public.study_sets, public.lesson_progress,
  public.decks, public.deck_words, public.deck_progress
  from anon;

-- ───────── 역할 등록 (계정을 만든 뒤 한 번 실행) ─────────
-- 대시보드 Authentication → Users 에서 두 계정을 만들고 이메일을 바꿔서 실행:
--
-- insert into public.app_users (user_id, role)
--   select id, 'owner' from auth.users where email = '내-이메일@example.com'
--   on conflict (user_id) do update set role = excluded.role;
-- insert into public.app_users (user_id, role)
--   select id, 'agent' from auth.users where email = 'agent@내-도메인-아무거나.local'
--   on conflict (user_id) do update set role = excluded.role;
--
-- 같이 공부할 사람(member) 추가: Users 에서 계정을 만든 뒤
-- insert into public.app_users (user_id, role)
--   select id, 'member' from auth.users where email = '그-사람-이메일@example.com'
--   on conflict (user_id) do update set role = excluded.role;
