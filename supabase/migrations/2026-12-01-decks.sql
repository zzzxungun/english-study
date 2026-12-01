-- 2026-12-01 기본 단어 세트 (decks · deck_words · deck_progress) + 작업 종류 build_deck
-- schema.sql 에 이미 들어 있다. 이미 운영 중인 DB에는 이 파일만 SQL Editor에서 한 번 실행하면 된다 (여러 번 실행해도 안전).
-- 주의: jobs 의 kind 제한(jobs_kind_check)도 여기서 build_deck 을 받게 바꾼다.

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

grant select, insert, update, delete on public.decks, public.deck_words, public.deck_progress to authenticated;
revoke all on public.decks, public.deck_words, public.deck_progress from anon;
