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

## 2. 전체 구조

```
[이 폴더 = GitHub 저장소]                [GitHub Pages]              [Notion]
 docs/lesson.html  (학습 페이지 엔진) ──▶ 학습 페이지 (영상마다 1개) ──★ 복사 → Claude──▶ 문장 노트 / 단어장
 docs/lessons/*.json (레슨 데이터)
 lessons-src/*.json (주석 원본)  ─┐
 subs/*.json3 (자막, 커밋 안 함) ─┴ tools/build_lesson.py
 SKILL.md        ──업로드──▶ [claude.ai] 스킬
 daily-prompt.md ──등록────▶ [claude.ai] 매일 추천 예약 ─────────────────────▶ 학습 기록 (후보 3개)
```

| 위치 | 저장되는 것 | 다른 PC·폰에서 |
|---|---|---|
| 이 폴더 = GitHub 저장소 | 페이지 엔진, 레슨 데이터, 빌드 도구, 스킬 문서, 설계 문서 | git으로 이어짐 |
| GitHub Pages | 학습 페이지 (공개 URL) | 폰 브라우저로 열기 |
| 폰 브라우저 | ★ 선택 (localStorage, 그 기기에만) | 안 이어짐 → 복사해서 Claude로 |
| claude.ai | 업로드한 스킬, 클라우드 예약 | 자동으로 이어짐 |
| Notion | 학습 기록, 문장 노트, 단어장 | 자동으로 이어짐 |

> **2026-12-01 변경**: 처음엔 학습 페이지를 claude.ai에 게시하려 했지만, claude.ai 페이지는 외부 iframe(YouTube 플레이어)을 막는다.
> 플레이어 제어(문장 → 이동, 구간 반복, 0.75배속)가 핵심이라 **GitHub Pages로 호스팅**하기로 결정.
> 대가: 페이지가 공개 URL이 됨 → **추천 구간 대본만** 올린다. ★ 저장은 "복사 → Claude 앱에 붙여넣기"로 바뀜.

---

## 3. 하루 흐름 (모두 폰에서)

| 단계 | 하는 일 | 화면 |
|---|---|---|
| 07:00 | 🤖 클라우드 예약이 Notion에 **추천 후보 3개** 생성 | (자동) |
| ① | 후보 중 하나를 **☑ 선택** | 폰 Notion 앱 |
| ② | "오늘 선택한 걸로 학습 페이지 만들어줘" | 폰 Claude 앱 (현재는 PC에서) |
| ③ | 학습 페이지에서 공부하며 **문장·단어 ★ 선택** | 폰 브라우저 |
| ④ | ★ 모아보기 → **Claude용으로 복사** → Claude 앱에 붙여넣고 "오늘 공부 저장해줘" | 폰 Claude 앱 |
| ⑤ | 단어장·문장 노트로 복습 (`복습 필요` 필터) | 폰 Notion 앱 |

- **PC가 필요한 경우**: 유튜브 자동 자막만 있는 영상. 클라우드에서는 유튜브가 자막 요청을 막을 수 있음
  → PC를 켜 두고 Remote Control로 폰에서 요청.
- 그래서 추천 시 **공식 대본이 있는 에피소드를 우선**한다 (Lenny's Podcast, NPR 계열 등).

### 하루 30분 배분
- 5분: Notion 단어장·문장 복습
- 15분: 학습 페이지 (구간 듣기 → 쉐도잉 → 내 말로 요약)
- 10분: 면접 답변 말하기 (AI 음성 모드 / 스픽)

---

## 4. 학습 페이지 (docs/lesson.html) 기능 명세

모바일 우선. 엔진 1개(`docs/lesson.html`)가 `docs/lessons/<영상ID>.json`을 읽는다.
주소: `lesson.html?id=<영상ID>#s3` (`#s3` = 구간 3). 목록: `docs/index.html`.

### 새 레슨 만드는 법 (PC)
1. 자막 받기 (영상은 받지 않음):
   `python -m yt_dlp --skip-download --write-subs --write-auto-subs --sub-langs "en.*,en" --sub-format json3 -o "subs/%(id)s.%(ext)s" <URL>`
   - `en.json3`(사람이 단 자막)이 있으면 그걸 쓰고, 없으면 `en-orig`(자동 자막)
2. 구간 미리보기: `python tools/build_lesson.py subs/<ID>.en.json3 --dump 시작초 끝초 "진행자,게스트"`
3. `lessons-src/<ID>.json` 작성: 메타, 구간, `notes`(문장 일부 → 핵심 표시·해석·발음), `expressions`(표현 카드)
4. 빌드: `python tools/build_lesson.py subs/<ID>.en.json3 lessons-src/<ID>.json docs/lessons/<ID>.json`
   - 주석이 문장과 안 맞으면 `[경고]`가 나온다
5. `docs/lessons/index.json`에 한 줄 추가 → 커밋·푸시
6. 로컬 확인: `docs`에서 `python -m http.server 8765` → `http://127.0.0.1:8765/lesson.html?id=<ID>`
   (file://로 열면 YouTube 플레이어와 fetch가 안 됨)

### 구현된 것 (v1, 2026-12-01)
- 상단 고정 플레이어, 아래 컨트롤 바(🐢 0.75×, 따라가기, ★ 개수)
- 구간 탭 → 구간 설명, 면접 연결, 대본(화자별), 표현 카드 목록, 말하기 미션(🔊 질문 듣기, ⏱ 1분 타이머)
- 문장 누르기 → 그 시점부터 재생 + 패널: 🔁 이 문장만(끝나면 멈춤), 🐢 속도, 🔊 또박또박(브라우저 TTS), 해석, 발음
- 재생 중인 문장 노란색 표시 + 자동 스크롤(따라가기 끄면 멈춤)
- 핵심 문장 = 굵은 밑줄, 표현 = 점선(누르면 카드), 담화 표지 = 초록
- 활성 문장의 아무 단어나 누르기 → 단어 카드(TTS, 네이버·Cambridge 링크, ★). 뜻은 저장할 때 Claude가 채움
- ★ 모아보기 → "Claude용으로 복사"(Notion 속성에 맞춘 텍스트), 개별 삭제, 모두 지우기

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
| 말하기 미션 | text | "Tell me about a turning point in your career." 1분 답하기 |
| 학습 페이지 | url | claude.ai 학습 페이지 링크 |

### 💬 문장 노트 속성
문장(title), 해석, 발음 포인트, 영상 시간 링크(url), 출처(relation → 학습 기록), 분야(면접/일상), 복습 상태(select: 복습 필요 / 외움)

### 📝 단어장 속성
단어·표현(title), 한글 뜻, 영어 뜻, 유의어, 예문, 영상 시간 링크, 출처(relation → 학습 기록), 종류(phrasal verb / idiom / collocation / discourse marker / 단어), 복습 상태

---

## 6. 매일 추천 (daily-prompt.md → 클라우드 예약)

- **실행**: 클라우드 예약 (claude.ai/code/routines에서 관리). PC가 꺼져 있어도 실행
- **시간**: 미정 (예: 매일 07:00 KST = 22:00 UTC, cron `0 22 * * *`)
- **매번 기억 없이 시작** → Notion 학습 기록을 먼저 읽고 중복 제외·취향 반영
- **규칙**
  - 후보 3개/일, 하나를 사용자가 선택
  - 요일별 분야: 월·수·금 Tech/Business(면접), 화·목 일상, 주말 휴식/복습
  - 영상 전체가 아니라 **5~10분 구간** 추천 (30분 예산)
  - 처음 한 달은 난이도 ⭐⭐ 위주, 이후 점진적으로 상향
  - 공식 대본이 있는 에피소드 우선
  - 억양 표시
  - 지난 선택 기록을 보고 자주 고른 분야 비중을 늘림
- **필요한 연결**: claude.ai에 Notion 커넥터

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

### 검토한 영상
- ✅ **첫 레슨** [Elan Lee (Exploding Kittens) — The Tim Ferriss Show](https://www.youtube.com/watch?v=C1H3d4V655I) (2:05:50, 사람이 단 자막 + 화자 표시, 공식 대본 tim.blog). 🇺🇸 둘 다. 구간 5개: 혹평 피드백 / 러시안 룰렛 설명 / 킥스타터 7분 펀딩 / "넌 최악의 프로듀서야" / 러시아 세관
- ❌ How I Built This — Exploding Kittens (2025-12): YouTube에 없음 (오디오 전용). 그래서 위 영상으로 대체
- ✅ [Sundar Pichai — Big Technology Podcast](https://www.youtube.com/watch?v=F3ItSTZNtT0) (45분, 영어 자동 자막만 있음 → PC 필요). 면접 화법 교재로 최적. 피차이는 인도식 억양 약간, 진행자는 미국식
- ❌ [Tech Bridge — Simon Willison 한국어 요약](https://www.youtube.com/watch?v=jqlpwDyO9B4): 한국어 요약 영상이라 제외
- ✅ 원본: [Coding is solved: Now what do we do? — Lenny's Podcast](https://www.youtube.com/watch?v=izuAcwXLDso) (73분, 공식 대본 있음). Simon Willison은 🇬🇧

---

## 8. 결정 사항

- 서비스 출시는 하지 않음 → 개인 학습용
- 별도 서버·앱 개발 없음. **Claude(스킬) + GitHub Pages 학습 페이지 + Notion + 클라우드 예약**으로 구성
- 학습 페이지는 GitHub Pages (claude.ai는 YouTube iframe 차단 → 2절 참고)
- 공부는 **폰**, 세팅·수정은 **PC (VS Code + Claude Code 확장)**
- 개인 학습 목적의 자막 사용, 정리, 노트 작성은 OK. 영상 다운로드나 대본 전체 공개는 하지 않음
  → 공개 페이지에는 추천 구간 대본만. 원본 자막(`subs/`)은 `.gitignore`
- 자막 받기는 PC의 yt-dlp (사용자 계정에 설치됨: `python -m yt_dlp`)

## 9. 할 일

- [ ] Notion을 claude.ai 커넥터로 연결 (직접) — https://claude.ai/customize/connectors
- [ ] GitHub 저장소 만들고 Pages 켜기 (무료 계정은 공개 저장소여야 Pages 가능)
- [x] 학습 페이지 엔진 `docs/lesson.html` + 첫 레슨 (Elan Lee) — 로컬에서 동작 확인
- [ ] 폰에서 확인 (플레이어 재생, 문장 이동, 반복, ★ 복사)
- [x] ★ 저장 → localStorage + "Claude용으로 복사"로 결정
- [ ] `SKILL.md` 작성 (레슨 만들기 절차 = 4절 "새 레슨 만드는 법" + 저장 텍스트 → Notion) → claude.ai에 업로드
- [ ] Notion 데이터베이스 3개 생성
- [ ] `daily-prompt.md` 작성 → 클라우드 예약 등록 (시간 결정)
- [ ] 클라우드에서 공식 대본 가져오기 / 학습 페이지 게시가 되는지 테스트
