-- 2026-12-02 추천 후보 최대 10개: 넘치면 에이전트가 오래된 것부터 expired 로 정리
alter table public.recommendations drop constraint if exists recommendations_status_check;
alter table public.recommendations add constraint recommendations_status_check check (status in ('new', 'chosen', 'skipped', 'expired'));
drop policy if exists "agent expires recs" on public.recommendations;
create policy "agent expires recs" on public.recommendations for update using (public.has_role('agent')) with check (status = 'expired');
