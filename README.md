# English Study — 팟캐스트 기반 영어 스피킹 학습 시스템

> 이 문서는 설계 메모입니다. 새 Claude 세션(VS Code 등)에서 이어서 작업할 때
> "README.md 읽고 이어서 하자"라고 하면 여기서부터 시작합니다.
> 작성일: 2026-12-01

---

## 1. 목표

- **나**: 미국 유학 경험. 듣기·읽기는 되지만 말하기를 잊어버림.
- **목표**: 영어 면접(메인) + 일상 대화를 원어민처럼 자연스럽게.
- **시간**: 하루 최대 30분.
- **방식**: 튜터 없이 혼자. 유료 앱은 사용 가능.
- **용도**: 개인 학습용 (서비스 출시 아님).

핵심 원칙: 단어를 처음부터 다시 외우지 않는다. **이미 아는 영어(수동 어휘)를 입으로 나오는 영어(능동 어휘)로 바꾸는 것**에 집중한다.
단어 대신 **덩어리 표현(chunk)**, 구동사(phrasal verbs), 담화 표지(`I mean`, `the thing is`)를 우선한다.

---

## 2. 전체 구조 (2026-12-01 v2: Supabase + 기기 에이전트)

```
📱 폰 브라우저 (GitHub Pages: 화면만 공개, 데이터는 로그인해야 보임)
   ├─ Home (docs/index.html)      학습 중(체크 → 학습 완료, ⋯ → 삭제) · 진행 중 작업 · 새 레슨([추천 받기]/[링크로 만들기]) · 학습 완료(접힘)
   ├─ 단어장 (docs/words.html)    모든 레슨의 ★ 단어·문장, 뜻 가리기 복습, 영상으로 바로가기, 카드 세트 → cards.html
   └─ Lesson (docs/lesson.html)   플레이어 + 구간 대본 + ★ + 단어 뜻 + 구간 직접 추가
          │ 이메일 링크 로그인 (owner·member 계정만)
          ▼
Supabase (무료 플랜)
   ├─ DB: lessons(전체 대본 포함) · recommendations · jobs(작업 대기열) · devices · stars · word_cache
   ├─ 권한 규칙(RLS): owner(나) / member(같이 공부) / agent(기기) 계정만 접근
   └─ Edge Functions: word(단어 뜻, Claude Haiku 5.5) · annotate(직접 추가한 구간 주석, Claude Opus 5.5)
          ▲ 30초마다 대기열 확인 + 하트비트
          │
🖥️ 기기 에이전트 (tools/agent.py) — 집 PC / 맥북 / (Mac mini) 중 켜진 기기가 처리
   ├─ build_lesson: yt-dlp 자막 → Claude Code(헤드리스)가 구간·주석 작성 → DB 저장
   └─ recommend   : Claude Code가 웹 검색으로 후보 찾기 → yt-dlp로 확인 → DB 저장 (Home의 [추천 받기]를 눌렀을 때만)
```

| 위치 | 저장되는 것 | 비고 |
|---|---|---|
| GitHub 저장소 (공개) | 코드만: 페이지, 에이전트, SQL, Edge Function, 프롬프트 | 대본·비밀값 없음 (`.gitignore`: `.env`, `.cache/`) |
| GitHub Pages | Home, Lesson 화면 | 로그인 전엔 빈 화면 |
| Supabase | 레슨(전체 대본), 추천, 작업, ★, 단어 캐시 | owner·member·agent 계정만 (★·세트·학습 완료는 사람마다 따로) |
| 각 기기 `.env` | Supabase 주소·anon 키, 에이전트 계정 | 기기마다 `tools/setup.py`로 생성 |
| 각 기기 `.cache/` | 자막 원본, 로그, 테스트 레슨 | 커밋 안 함 |
| Notion | 학습 기록, 문장 노트, 단어장 | ★ 복사 → Claude 앱으로 저장 (아직 수동) |

> 결정 기록
> - claude.ai 페이지는 YouTube iframe을 막아서 GitHub Pages로 (플레이어 제어가 핵심)
> - "나만 쓰기" + API 키 숨기기 + 기기 연동을 위해 Supabase. Cloudflare·자체 서버 대신 고른 이유: 페이지 호스팅 유지, 무료, PC 꺼져도 공부 가능
> - 에이전트는 클라우드가 아니라 **내 기기**에서: YouTube가 데이터센터 IP의 자막 요청을 막고, Claude Code 구독으로 비용 없이 돌기 때문
> - 회사 노트북은 보안 정책 확인 전까지 에이전트 설치 안 함

---

## 3. 하루 흐름

| 단계 | 하는 일 | 어디서 |
|---|---|---|
| ① | Home에서 **[추천 받기]** → 몇 분 뒤 후보 3개 (또는 YouTube 링크를 붙여넣고 구간을 정해 바로 ③으로) | 폰 |
| ② | 후보를 **미리 보기**로 보고 **[이걸로 학습]** → 작업 대기열에 등록 (별로면 [별로예요]) | 폰 |
| ③ | 켜진 기기가 레슨 생성 (5~15분) → Home에 [열기] | 자동 |
| ④ | 학습 페이지에서 공부, 문장·단어 **★**, 모르는 단어 누르면 뜻 | 폰 |
| ⑤ | ★ 모아보기 → **Claude용으로 복사** → Claude 앱에 붙여넣고 "오늘 공부 저장해줘" | 폰 |
| ⑥ | Notion 단어장·문장 노트로 복습 | 폰 |

- 켜진 기기가 없으면 작업은 대기열에 남았다가 기기가 켜지면 처리된다
- 처리 중 기기가 잠들면 10분 뒤 다른 기기가 이어받는다 (최대 3번)

### 하루 30분 배분
- 5분: Notion 단어장·문장 복습
- 15분: 학습 페이지 (구간 듣기 → 쉐도잉 → 내 말로 요약)
- 10분: 면접 답변 말하기 (AI 음성 모드 / 스픽)

---

## 4. 학습 페이지

주소: `lesson.html?id=<영상ID>#s3` (`#s3` = 구간 3). 데이터는 Supabase `lessons` 표.

### 구현된 것
- 위: 고정 플레이어 / 아래: 엄지 영역 조작 바(← 홈, 지금 문장, 1×↔0.75×, 따라가기, ★ 개수)
- 구간 탭 → 구간 설명, 면접 연결, 대본(화자별), 표현 카드 목록 (말하기 미션은 2026-12-01에 뺌)
- 문장 누르기 → 그 시점부터 재생 + 패널: 반복(끝나면 멈춤), 또박또박(브라우저 TTS), 해석, 발음, 닫기
- 아래 시트(표현·단어·★·구간 추가)는 아래로 끌어내리면 닫힘
- 맨 아래 [이 레슨 학습 완료] → Home의 ‘학습 완료’로 이동 (`lesson_progress` 표, 사람마다 따로)

### 단어장 (docs/words.html)
- Home 오른쪽 위 [★ 단어장] → 모든 레슨의 ★를 한곳에 (단어·표현 / 문장 탭)
- 찾기(영어·한글), **뜻 가리기**(복습: 누르면 뜻이 보임, 설정은 그 브라우저에 기억)
- 항목을 누르면 영어 뜻·유의어·예문(듣기)·영상 속 문장, [발음] [영상에서](`lesson.html?id=…&t=초` → 그 문장이 열린 채로) [지우기](되돌리기 가능)
- [Claude용으로 복사] → 지금 보이는 목록을 Notion 저장용 텍스트로
- **카드 세트** 탭: 내 세트(골라서 만들기·편집·삭제, Supabase `study_sets` 표) + 자동 세트(단어 전체, 문장 전체, 레슨별). 세트 편집에서 [다른 사람과 공유하기]를 켜면 다른 학습자의 ‘공유받은 세트’에 보이고 카드로 공부할 수 있다(편집·삭제는 만든 사람만, 공유받은 쪽 결과는 저장 안 함)
- 카드 화면(docs/cards.html): 누르면 뒤집힘(뒷면 = 한글 뜻·영어 뜻·예문), 오른쪽으로 넘기면 알아요 / 왼쪽은 모르겠어요, 되돌리기, 끝나면 [모르는 것만 다시]. 앞면 영어/한글, 섞기 선택
- 재생 중인 문장 노란색 표시 + 자동 스크롤(따라가기 끄면 멈춤)
- 핵심 문장 = 굵은 밑줄, 표현 = 점선(누르면 카드), 담화 표지 = 초록
- **단어 뜻**: 문장을 누른 뒤 아무 단어나 누르기 → 이 문장에서의 뜻, 한글 뜻, 영어 뜻, 품사·발음, 유의어, 예문+해석 (Edge Function `word`, 캐시됨)
- **구간 직접 추가**: [+ 구간] → 시작·끝 입력([지금 위치] 버튼) → 저장된 전체 대본에서 바로 구간 생성 → AI 주석 자동 생성 (Edge Function `annotate`)
- **★는 DB에 저장** (어느 기기에서 열어도 같음). "Claude용으로 복사"는 Notion 저장용

### 기본 단어 세트 (docs/deck.html, tools/decks.py)
단어장 → 카드 세트 탭 맨 위 ‘단어 공부’, 홈의 ‘오늘의 단어’에서 연다. 빈도순 목록을 **하루 50개 이하(Day)** 로 고르게 나누고, Day 10개 = 1단계.

| id | 이름 | 개수 | Day | 출처 · 라이선스 | 목록 파일 |
|---|---|---|---|---|---|
| phave | 자주 쓰는 구동사 | 150 | 3 | PHaVE List (Garnier & Schmitt 2015) · 라이선스 명시 없음 → 개인 학습용 | `.cache/decks/phave.json` (저장소에 안 올림) |
| phrase | 관용 표현 | 506 | 11 | PHRASE List (Martinez & Schmitt 2012) · 위와 같음 | `.cache/decks/phrase.json` (저장소에 안 올림) |
| bsl | 비즈니스 단어 | 1,744 | 35 | Business Service List 1.20 · CC BY-SA 4.0 | `tools/decks/bsl.json` |
| nawl | 학술·토플 단어 | 957 | 20 | New Academic Word List 1.2 · CC BY-SA 4.0 | `tools/decks/nawl.json` |

- 카드 내용(한글 뜻·영어 뜻·품사·발음기호·예문+번역·비슷한 말·쓰임 메모)은 에이전트가 Claude Code(Max)로 **Day 하나씩** 만든다 (Day당 약 1~2분). 프롬프트: `tools/prompts/deck.md`
- **버튼으로 하나씩**: 카드가 없는 Day는 [Day N 카드 만들기] 버튼(오늘 할 Day 칸, Day 시트, ‘다음 Day 미리 만들기’)을 눌러야 만든다. 버튼 → `build_deck` 작업 → 에이전트가 그 Day만 만들어 `deck_words`에 올리고 `decks.ready`에 Day 번호 추가
- 만든 카드는 `.cache/decks/cards/<id>/dayNN.json`에도 남아서 다시 올릴 때 Claude를 또 부르지 않는다
- 외운 기록은 사람마다 `deck_progress`(알아요/모르겠어요, 횟수). Day 완료 = 그 Day 단어를 한 번씩 다 봄. 끝나면 [모르는 것만 다시]·[다음: Day N]
- PHaVE·PHRASE 원본: 저자 사이트 norbertschmitt.co.uk(자동 다운로드 막힘, 브라우저로 받기). NGSL 계열: newgeneralservicelist.com 의 `*_stats.csv`(순위 열로 정렬)
- 토익 단어(TSL)는 2026-12-01에 뺐다 (비즈니스 단어와 절반쯤 겹침). 다시 넣으려면 newgeneralservicelist.com 의 TSL_12_stats.csv
- 명령: `python tools/agent.py deck --list` · `deck --register`(세트 정보만 등록) · `deck phave --days 1-3`(직접 만들기) · `--local`(DB 없이 캐시에만)

### 에이전트가 레슨을 만드는 방법 (tools/agent.py)
1. `yt-dlp -J`로 영상 정보, 자막 선택: 사람 자막 우선 → 자동 자막과 단어 겹침이 35% 미만이면 잘못 붙은 자막으로 보고 자동 자막 사용
2. `lesson_lib.py`가 전체 대본을 문장으로 나눔 (사람 자막: 문장부호+화자 라벨 자동 감지 / 자동 자막: 쉬는 간격으로 덩어리)
3. `claude -p` + `--json-schema`(구조 강제) + `tools/prompts/lesson.md` → 구간 3~5개, 핵심 문장·해석·발음, 표현 카드
   - 자동 자막이면 구간 문장을 Claude가 문장부호·오타까지 고쳐 씀(`clean`)
4. 검사(`validate_plan`) → 문제 있으면 오류 목록을 붙여 한 번 더 요청 → 그래도 안 맞는 항목은 버림
5. DB `lessons`에 저장 (전체 대본 + 구간)

테스트 (DB 없이): `python tools/agent.py local <YouTube URL>` → `.cache/lessons/<ID>.json`
기존 레슨 올리기: `python tools/agent.py import .cache/legacy/C1H3d4V655I.json .cache/subs/C1H3d4V655I.en.json3`

### 원래 명세

### 필수
- **상단 고정 유튜브 플레이어**: 공식 IFrame API로 재생 (정책 준수, 아래 6절 참고)
- **추천 구간 3~5개**: 2~5분짜리. 면접 답변에 가까운 부분(경험 이야기, 의견 설명) 우선
- **대본**: 화자 구분(진행자/게스트), 문단·문장 단위로 읽기 좋게 정리
  - 자동 자막은 문장부호가 없으므로 Claude가 문장을 다시 나누고 오류를 고친다
  - 전체 대본은 접어 두고 추천 구간을 먼저 보여준다
- **문장을 누르면 해당 시점으로 이동** (`seekTo`)
- **단어·표현 카드** (아래에서 올라오는 시트)
  - 한글 뜻, 영어 뜻, 유의어(synonyms), 예문, 발음 듣기(브라우저 TTS)
- **AI 추천 핵심 문장** 밑줄 표시 (구간마다 10~15개 후보)
- **★ 선택**: 문장·단어를 누르면 ☆ → ★. AI 추천이 아닌 문장도 선택 가능
  - ★ 상태는 페이지 자체에 저장 → Claude가 나중에 읽어서 Notion에 저장
  - (첫 페이지에서 실제 동작 확인 필요)
- **담화 표지 표시**: `you know`, `I mean`, `the thing is` 등 따로 표시

### 스피킹 연습 모드 (문장 옆 버튼)
- 🔁 **구간 반복**: 그 문장만 재생 후 멈춤, 누를 때마다 다시 재생
- 🐢 **0.75배속**
- **발음 가이드**
  - 강세: **LEAN**-ing to-**WARDS**
  - 연음·축약: `want to` → wanna, `kind of` → kinda
  - 미국식 T (flap T): `better` → "베러"
  - 억양 ↗ / ↘
  - 한국인이 자주 틀리는 부분 팁
- **녹음 기능은 없음** (들으면서 따라 말하기만)

### 정책상 하지 않는 것 (YouTube API 개발자 정책)
- 플레이어 **위에 겹쳐서** 자막·버튼 표시 금지 → 아래·옆 패널에 표시
- 오디오만 재생 / 백그라운드 재생 금지 (플레이어가 화면에 보여야 함)
- 영상·음성 다운로드·저장 금지
- 플레이어 최소 200×200px
- 화면에 보이기 전 자동재생 금지

---

## 5. Notion 구조

```
📚 영어 공부 (페이지 — Claude 연결 시 이 페이지만 접근 허용)
 ├─ 📅 학습 기록   하루 후보 3개 → 선택 1개
 ├─ 💬 문장 노트   ★한 문장
 └─ 📝 단어장     ★한 단어·표현
       (문장·단어는 학습 기록과 relation으로 연결: 어느 날, 어느 영상에서 나왔는지)
```

### 📅 학습 기록 속성
| 속성 | 타입 | 예 |
|---|---|---|
| 제목 | title | Lenny's Podcast — 커리어 전환 이야기 |
| 날짜 | date | 2026-12-02 |
| 선택 | checkbox | ☑ |
| 상태 | select | 🆕 추천됨 / ⏭ 건너뜀 / 📖 공부 중 / ✅ 완료 |
| 분야 | select | Tech / Business / 일상 |
| 팟캐스트 | select | Lenny's Podcast |
| 영상 링크 | url | 공부 구간 시작 시간 포함 링크 |
| 공부 구간 | text | 12:30~18:10 |
| 난이도 | select | ⭐⭐ |
| 억양 | select | 🇺🇸 / 🇬🇧 / 기타 |
| 공식 대본 | checkbox | ☑ |
| 추천 이유 | text | 면접 "Why career change?" 답변 구조와 비슷 |
| 미리 볼 표현 | text | pivot into, in hindsight, the turning point was |
| 학습 페이지 | url | claude.ai 학습 페이지 링크 |

### 💬 문장 노트 속성
문장(title), 해석, 발음 포인트, 영상 시간 링크(url), 출처(relation → 학습 기록), 분야(면접/일상), 복습 상태(select: 복습 필요 / 외움)

### 📝 단어장 속성
단어·표현(title), 한글 뜻, 영어 뜻, 유의어, 예문, 영상 시간 링크, 출처(relation → 학습 기록), 종류(phrasal verb / idiom / collocation / discourse marker / 단어), 복습 상태

---

## 6. 레슨 만드는 두 가지 방법

> 2026-12-01 변경: 자동 추천(매일 06시 → 후보 3개 유지)은 **없앴다**. Home 버튼을 눌렀을 때만 동작한다.
> 이유: 안 볼 후보·레슨에 사용량을 쓰지 않고, 언제 무엇이 도는지 예측하기 쉽게.

### A. [추천 받기]
- Home의 [추천 받기] → 켜진 기기가 후보 3개를 찾아 옴 (`claude -p` + WebSearch/WebFetch + `tools/prompts/recommend.md` → 5개 → yt-dlp로 존재·영어 자막·구간 길이 확인 → 3개 저장)
- 후보 카드 [▶ 미리 보기] → 카드 안에서 추천 구간 재생 → [이걸로 학습](추천 구간 + Claude가 고른 구간 몇 개로 레슨) 또는 [별로예요]
- 프롬프트에 지난 레슨, 지금 후보, **별로예요로 뺀 후보**(비슷한 채널·주제 줄이기)를 넣고, 면접(Tech/Business)과 일상이 섞이게 한다
- 영상 전체가 아니라 5~10분 구간, 레슨 20개 전까지 ⭐⭐ 위주, 영어 자막 있는 영상만

### B. 링크로 레슨 만들기
1. YouTube 링크 붙여넣기 → 그 자리에 플레이어가 열림
2. 공부할 구간: **[자동으로 골라 줘]**(Claude가 3~5개) 또는 **[내가 정할게]**
3. 내가 정할 때는 **타이핑 없이** 구간 선택기로: 큰 시간 표시(누르면 그 시점으로 이동), 슬라이더(끌면 영상도 이동), −30/−5/+5/+30초 버튼, ⏱ 지금(재생 위치로), ▶ 이 구간 재생. 구간은 최대 3개, 구간당 최대 10분
4. [레슨 만들기] → 작업 대기열 → 켜진 기기가 처리. 내가 정한 구간이면 그 구간으로만 만든다 (`payload.segments`)

학습 페이지의 [+ 구간]도 같은 구간 선택기를 쓴다 (위 고정 플레이어를 보면서).

---

## 7. 채널 목록 (초기)

| 분야 | 팟캐스트 | 난이도 | 비고 |
|---|---|---|---|
| Tech | Lenny's Podcast | ⭐⭐ | 공식 대본 공개, 면접 활용도 높음 |
| Tech | Big Technology Podcast | ⭐⭐ | Sundar Pichai 편 등 CEO 인터뷰 |
| Tech | Lex Fridman Podcast | ⭐⭐ | 느린 말투, 매우 김 |
| Tech | Decoder (The Verge) | ⭐⭐⭐ | CEO 인터뷰 |
| Tech | Hard Fork (NYT) | ⭐⭐⭐ | 대화체 |
| Tech | Acquired | ⭐⭐⭐⭐ | 정보 밀도 높음 |
| Tech | All-In | ⭐⭐⭐⭐⭐ | 상급 |
| Business | How I Built This (NPR) | ⭐⭐ | 경험 스토리텔링 → STAR 답변 |
| Business | HBR IdeaCast | ⭐⭐ | 직장 주제, 짧음 |
| Business | Planet Money / The Indicator (NPR) | ⭐⭐ | 표준 발음 |
| Business | The Diary of a CEO | ⭐⭐⭐ | 진행자 🇬🇧 |
| Business | Masters of Scale | ⭐⭐⭐ | |
| Business | My First Million | ⭐⭐⭐⭐ | 빠른 구어체 |
| 일상 | Hidden Brain (NPR) | ⭐⭐ | 설명 화법 |
| 일상 | Armchair Expert | ⭐⭐⭐ | 자연스러운 구어체 |
| 일상 | Conan O'Brien Needs a Friend | ⭐⭐⭐⭐ | |
| 일상 | SmartLess | ⭐⭐⭐⭐⭐ | |
| 일상 | Hot Ones / 심야 토크쇼 클립 | ⭐⭐⭐ | 짧은 클립 |
| Tech | **AI Engineer** (컨퍼런스 강연) | ⭐⭐⭐⭐ | AI·데이터 실무 강연 20~30분. 사용자가 특히 유용하다고 함 (2026-12-03) → Tech 추천에 자주 |
| Tech | Hard Fork / The Vergecast / Waveform (MKBHD) | ⭐⭐⭐ | 수다형 테크 뉴스·리뷰 (2026-12-02 추가) |
| Business | Morning Brew Daily | ⭐⭐⭐ | 25~30분 경제 뉴스 수다, 매일 |
| Business | WorkLife with Adam Grant (TED) | ⭐⭐ | 직장 심리, 또박또박 |
| Business | The Prof G Pod | ⭐⭐⭐ | 직설적인 의견 화법 |
| 일상 | Good Hang with Amy Poehler | ⭐⭐⭐ | 유명인 게스트 |
| 일상 | The Moth | ⭐⭐ | 5~10분 경험 이야기 → 면접 답변 구조 |
| 표현 | All Ears English | ⭐ | 미국 표현 강의형 |

### 검토한 영상
- ✅ **첫 레슨** [Elan Lee (Exploding Kittens) — The Tim Ferriss Show](https://www.youtube.com/watch?v=C1H3d4V655I) (2:05:50, 사람이 단 자막 + 화자 표시, 공식 대본 tim.blog). 🇺🇸 둘 다. 구간 5개: 혹평 피드백 / 러시안 룰렛 설명 / 킥스타터 7분 펀딩 / "넌 최악의 프로듀서야" / 러시아 세관
- ❌ How I Built This — Exploding Kittens (2025-12): YouTube에 없음 (오디오 전용). 그래서 위 영상으로 대체
- ✅ [Sundar Pichai — Big Technology Podcast](https://www.youtube.com/watch?v=F3ItSTZNtT0) (45분, 영어 자동 자막만 있음 → PC 필요). 면접 화법 교재로 최적. 피차이는 인도식 억양 약간, 진행자는 미국식
- ❌ [Tech Bridge — Simon Willison 한국어 요약](https://www.youtube.com/watch?v=jqlpwDyO9B4): 한국어 요약 영상이라 제외
- ✅ 원본: [Coding is solved: Now what do we do? — Lenny's Podcast](https://www.youtube.com/watch?v=izuAcwXLDso) (73분, 공식 대본 있음). Simon Willison은 🇬🇧

---

## 8. 결정 사항

- 2026-12-01 impeccable 검토 2회 (25 → 29/40) 후 수정. 로그인은 메일 링크만 (코드 입력 없음)
- 2026-12-01 UI 정리 (impeccable 기준 검토): 서체 Pretendard 하나 + 시간만 고정폭, 이모지 아이콘 → SVG, 학습 페이지 조작 바를 아래(엄지 영역)로, 터치 영역 44px, 말하기 미션 제거, 레슨 완료/삭제 추가
- 서비스 출시는 하지 않음 → 개인 학습용
- 구성: **GitHub Pages(화면) + Supabase(로그인·DB·Edge Function) + 기기 에이전트(Claude Code) + Notion**
- 학습 페이지는 GitHub Pages (claude.ai는 YouTube iframe 차단 → 2절)
- 공부는 **폰**, 세팅·수정은 **PC (VS Code + Claude Code 확장)**. 개발은 이 PC에서 하고 GitHub에 올리면 다른 기기 에이전트가 6시간마다 자동 pull
- 개인 학습 목적의 자막 사용, 정리, 노트 작성은 OK. 영상 다운로드는 하지 않음. 대본은 로그인해야 보이는 Supabase에만
- Claude API 사용처: 단어 뜻(Haiku 5.5), 직접 추가한 구간 주석(Opus 5.5). 레슨 생성·추천은 Claude Code 구독
- 회사 노트북은 보안 정책 확인 전까지 에이전트 설치 안 함

## 9. 설치 (처음 한 번)

### Supabase (직접)
1. https://supabase.com 가입 → New project (Region: Northeast Asia (Seoul)) → DB 비밀번호는 아무 데나 안전하게 보관
2. **SQL Editor** → `supabase/schema.sql` 전체 붙여넣고 Run
3. **Authentication → Sign In / Providers**: "Allow new users to sign up" **끄기** (나 말고 아무도 가입 못 하게)
4. **Authentication → Users → Add user** 두 번
   - 내 이메일 (Auto Confirm 체크)
   - 에이전트 계정: 아무 이메일(예: `agent@english-study.local`) + 긴 비밀번호 (Auto Confirm 체크)
5. SQL Editor에서 `schema.sql` 맨 아래 "역할 등록" 두 줄을 이메일만 바꿔서 실행
   - 같이 공부할 사람 추가: Authentication → Users → Add user → Create new user (이메일, 비밀번호는 아무거나, Auto Confirm 체크) → `schema.sql` 맨 아래 member 줄을 그 이메일로 실행. 레슨·추천은 같이 보고, 단어장·세트·학습 완료는 따로. 레슨 삭제는 owner만
6. 메일 템플릿은 무료 플랜에선 SMTP 없이 수정 불가 → 기본 메일의 **링크로 로그인**
   **Authentication → URL Configuration**: Site URL = `https://zzzxungun.github.io/english-study/`, Redirect URLs에 `http://127.0.0.1:8765/**` 추가
7. **Project Settings → API**: Project URL, anon key → `docs/config.js`에 넣고 커밋 (공개돼도 되는 값)
8. Edge Functions 배포 (PC, Node 필요):
   ```
   npx supabase@3.2.0 login
   npx supabase@3.2.0 link --project-ref <프로젝트ID>
   npx supabase@3.2.0 secrets set ANTHROPIC_API_KEY=sk-ant-...   ← 키는 채팅에 붙이지 말고 터미널에 직접
   npx supabase@3.2.0 functions deploy word
   npx supabase@3.2.0 functions deploy annotate
   ```

### 기기마다 (집 PC, 맥북 …)
```
git clone https://github.com/zzzxungun/english-study.git
cd english-study
python tools/setup.py        # 프로그램 확인 → .env 생성 → 연결 테스트 → 자동 실행 등록
```
- Claude Code가 설치·로그인되어 있어야 함 (VS Code 확장에 들어 있는 것도 자동으로 찾음)
- 해제: `python tools/setup.py --uninstall`. 로그: `.cache/agent.log`

## 10. 할 일

- [x] Supabase 프로젝트 만들기 + 9절 설치 → `docs/config.js` 채우기
- [x] Anthropic API 키 발급 → Edge Function secret 등록, `word`·`annotate` 배포 (2026-12-01)
- [ ] **API 키 만료: 2026-12-31 (30일 키)** → 새 키 발급 후 `npx.cmd supabase@3.2.0 secrets set ANTHROPIC_API_KEY=새키 --project-ref fgumzabhyzajbzorvpia` (재배포 불필요)
- [x] 첫 레슨(Elan Lee) DB에 올리기: `python tools/agent.py import …` (4절)
- [ ] 폰에서 확인 (로그인, 플레이어, 문장 이동, 반복, ★, 단어 뜻, 구간 추가)
- [x] 기본 단어 세트 (2026-12-01 밤까지): 구동사 3/3 · 관용 표현 11/11 · 비즈니스 35/35 · 학술·토플 20/20 · 미국식 일상·회사 표현 6일치 생성 중(23:15 시작, 몇 분이면 끝). 토익은 뺐음
- [ ] **내일 이어서 (2026-12-02~)**: ① ~~미국식 표현 6/6 확인~~ (2026-12-02 확인: 5개 세트 모두 완료, 75일치) ② 폰에서 단어 세트·카드 직접 써 보고 고칠 점 정리 ③ 두 번째 계정 로그인 확인 (메일 한도 → Gmail SMTP 연결 검토) ④ 아래 ‘나중에 추가할 단어 세트’는 사용자가 말할 때
- [ ] 폰에서 단어 세트 확인 (단어장 → 카드 세트 → ‘단어 공부’, 홈 ‘오늘의 단어’)
- [x] 집 PC 에이전트 자동 실행 등록 (2026-12-01): `시작프로그램\english-study-agent.vbs` → Windows 로그인 때 창 없이 켜짐. 끄려면 `python tools/setup.py` → 해제, 또는 그 파일 삭제
- [ ] **나중에 추가할 상위 레벨 단어 세트** (2026-12-01 기록만, 아직 파일·라이선스 확인 전). 넣을 때: 목록 받기 → 라이선스 확인 → `tools/decks.py` DECKS에 추가 → `deck --register` → 화면의 [Day N 카드 만들기] 또는 build_deck 작업
  - Academic Spoken Word List (Dang, Coxhead & Webb 2017): 대학 강의·발표에서 자주 들리는 단어 약 1,700개. 말하기·토플 듣기용 → **1순위**
  - BNC/COCA 4,000~9,000 단어대 (Paul Nation): 빈도순 1,000개 묶음, 단계별로 하나씩 올리기 좋음
  - Academic Collocation List (Pearson, 2,469개 단어 짝): 라이선스 명시 없음 → 개인 학습용, 공개 저장소에 원본 올리지 않기
  - GRE/SAT: 공개 목록 없음, 대화에 거의 안 써서 보류
- [ ] 맥북에 에이전트 설치 (`tools/setup.py`), 두 기기 동시 동작 확인
- [ ] 공개 저장소 정리: 예전 커밋에 구간 대본이 남아 있음 → 저장소 새로 만들기
- [ ] Notion을 claude.ai 커넥터로 연결 (직접) — https://claude.ai/customize/connectors
- [ ] Notion 데이터베이스 3개 생성, ★ → Notion 저장 자동화 (지금은 복사 → Claude 앱)
