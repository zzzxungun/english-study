"""기본 단어 세트 — 빈도순 단어 목록을 하루 50개 이하로 나누고, Claude Code로 카드(뜻·예문)를 만들어 Supabase에 올린다.

  python tools/agent.py deck --list              세트 목록
  python tools/agent.py deck phave               phave 세트 전체 (이미 만든 Day는 건너뜀)
  python tools/agent.py deck phave --days 1-3    Day 1~3만
  python tools/agent.py deck phave --force       이미 만든 Day도 다시
  python tools/agent.py deck --register          세트 목록만 DB에 등록 (카드는 Day를 열 때 에이전트가 1~2일치씩 만든다)
  python tools/agent.py deck phave --local       DB 없이 카드만 만들어 .cache/decks/cards/ 에 저장 (나중에 올리면 재사용)

목록 파일
  tools/decks/*.json     CC BY-SA 목록 (BSL·NAWL, 출처 표기 필요)
  .cache/decks/*.json    라이선스가 명시되지 않은 연구용 목록 (PHaVE·PHRASE). 공개 저장소에 올리지 않는다
"""
import json
import math
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROMPT = (Path(__file__).resolve().parent / "prompts" / "deck.md").read_text(encoding="utf-8")
DAY_MAX = 50
NGSL = "newgeneralservicelist.com · CC BY-SA 4.0"

DECKS = {
    "phave": {
        "name": "자주 쓰는 구동사", "sort": 1, "file": ".cache/decks/phave.json",
        "description": "가장 자주 쓰는 구동사 150개. 대화·팟캐스트에서 바로 들리는 것부터.",
        "hint": "가장 자주 쓰는 구동사. 대화에서 가장 흔한 뜻 위주로, 뜻이 여러 개면 자주 쓰는 순서로",
        "source": "PHaVE List — Garnier & Schmitt (2015)", "license": "연구자 공개 목록 · 개인 학습용",
    },
    "phrase": {
        "name": "관용 표현", "sort": 2, "file": ".cache/decks/phrase.json",
        "description": "단어만 보고는 뜻을 짐작하기 어려운, 자주 쓰는 표현 500여 개 (관용구·연결어 포함).",
        "hint": "단어 뜻의 합과 다른 뜻을 갖는 자주 쓰는 표현. 괄호 안 설명은 어떤 뜻의 쓰임인지 알려 준다 — w 는 그대로 두고 그 뜻으로 카드를 만든다",
        "source": "PHRASE List — Martinez & Schmitt (2012)", "license": "연구자 공개 목록 · 개인 학습용",
    },
    "us": {
        "name": "미국식 일상·회사 표현", "sort": 3, "file": "tools/decks/us.json",
        "description": "미국 사람들이 대화·회의에서 자주 쓰는 구어 표현 300개. 리액션 → 일상 → 회사·면접 순.",
        "hint": "미국 구어 표현. 입력의 hint 는 분류(리액션/일상 구어/회사·회의/스포츠 유래/감정·평가/면접). note 에는 언제 쓰면 어색한지(친구끼리만, 격식 자리 X, 회사에서 OK 등)를 꼭 쓴다",
        "source": "Claude가 고른 목록 (2026-12-01)", "license": "직접 만든 목록",
    },
    "bsl": {
        "name": "비즈니스 단어", "sort": 4, "file": "tools/decks/bsl.json",
        "description": "업무·면접 영어에 자주 나오는 단어. 기초 2,800단어(NGSL)를 안다고 보고 그 위의 단어들.",
        "hint": "비즈니스 영어 빈출 단어. 업무·회의·면접 상황의 뜻과 예문 위주로",
        "source": "Business Service List 1.20 — Browne & Culligan", "license": NGSL,
    },
    "nawl": {
        "name": "학술·토플 단어", "sort": 5, "file": "tools/decks/nawl.json",
        "description": "대학 강의·논문에 자주 나오는 단어. 토플 준비용.",
        "hint": "학술 영어 빈출 단어. 강의·논문·발표 상황의 뜻과 예문 위주로",
        "source": "New Academic Word List 1.2 — Browne, Culligan & Phillips", "license": NGSL,
    },
}

FIELDS = ["w", "ko", "en", "pos", "ipa", "ex", "ex_ko", "syn", "note"]
SCHEMA = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": {
        "type": "object",
        "properties": {k: {"type": "string"} for k in FIELDS},
        "required": FIELDS,
    }}},
    "required": ["items"],
}


def split_days(n, size=DAY_MAX):
    """n개를 하루 size개 이하로, Day마다 개수가 고르게 (차이 1 이하). [(day, start, end), ...]"""
    days = max(1, math.ceil(n / size))
    base, extra = divmod(n, days)
    out, s = [], 0
    for d in range(days):
        e = s + base + (1 if d < extra else 0)
        out.append((d + 1, s, e))
        s = e
    return out


def load_items(deck_id):
    raw = json.loads((ROOT / DECKS[deck_id]["file"]).read_text(encoding="utf-8"))
    items = []
    for x in raw:
        if isinstance(x, str):
            items.append({"w": x})
        else:
            hint = x.get("ex") or (f"분류: {x['cat']}" if x.get("cat") else "")
            items.append({"w": x["w"], **({"hint": hint} if hint else {})})
    return items


def _now():
    import datetime as dt
    return dt.datetime.now(dt.timezone.utc).isoformat()


def _norm(s):
    return " ".join(str(s).lower().split())


def make_cards(run_claude, env, deck, chunk):
    """chunk: [{w, hint?}] → 같은 순서의 카드 목록. 빠진 항목은 한 번 더 요청한다."""
    prompt = PROMPT.replace("{deck_name}", deck["name"]).replace("{deck_hint}", deck["hint"])
    got = {}
    todo = chunk
    for _ in range(2):
        out = run_claude(env, prompt, json.dumps(todo, ensure_ascii=False), SCHEMA, timeout=1500)
        for c in out.get("items", []):
            got.setdefault(_norm(c.get("w", "")), c)
        todo = [x for x in chunk if _norm(x["w"]) not in got]
        if not todo:
            break
    if todo:
        raise RuntimeError(f"카드를 못 만든 항목: {[x['w'] for x in todo][:10]}")
    cards = []
    for x in chunk:
        c = dict(got[_norm(x["w"])])
        c["w"] = x["w"]
        cards.append({k: str(c.get(k, "")).strip() for k in FIELDS})
    return cards


def parse_days(spec, total_days):
    if not spec:
        return set(range(1, total_days + 1))
    out = set()
    for part in spec.split(","):
        a, _, b = part.partition("-")
        out.update(range(int(a), int(b or a) + 1))
    return out


CARDS = ROOT / ".cache" / "decks" / "cards"


def register(db, deck_id):
    """세트 정보(이름·개수·Day 수)를 DB에 올린다. 카드는 만들지 않는다. 이미 만든 Day 목록(ready)을 돌려준다."""
    deck = DECKS[deck_id]
    items = load_items(deck_id)
    db.rest("POST", "decks?on_conflict=id", body={
        "id": deck_id, "name": deck["name"], "description": deck["description"], "source": deck["source"],
        "license": deck["license"], "sort": deck["sort"], "total": len(items), "days": len(split_days(len(items))),
    }, prefer="resolution=merge-duplicates,return=minimal")
    row = (db.rest("GET", "decks", f"id=eq.{deck_id}&select=ready") or [{}])[0]
    return set(row.get("ready") or [])


def register_all(db, log=print):
    for k in DECKS:
        if (ROOT / DECKS[k]["file"]).exists():
            register(db, k)
            log(f"등록: {k} {DECKS[k]['name']}")
        else:
            log(f"건너뜀: {k} (목록 파일 없음: {DECKS[k]['file']})")


def build(env, db, run_claude, deck_id, days_spec=None, force=False, log=print, workers=3):
    """db=None 이면 카드만 만들어 캐시에 저장한다."""
    if deck_id not in DECKS:
        raise SystemExit(f"모르는 세트: {deck_id}  (있는 것: {', '.join(DECKS)})")
    deck = DECKS[deck_id]
    items = load_items(deck_id)
    plan = split_days(len(items))
    have = register(db, deck_id) if db else set()
    cache = CARDS / deck_id
    cache.mkdir(parents=True, exist_ok=True)
    want = parse_days(days_spec, len(plan))
    jobs = [(d, s, e) for d, s, e in plan if d in want and (force or d not in have)]
    log(f"{deck['name']}: {len(items)}개 → {len(plan)}일. 만들 Day {len(jobs)}개" + (f" (이미 있음 {len(have)}개 건너뜀)" if have and not force else ""))
    lock = threading.Lock()
    done = [0]

    def one(job):
        d, s, e = job
        f = cache / f"day{d:02d}.json"
        if f.exists() and not force:
            cards = json.loads(f.read_text(encoding="utf-8"))
        else:
            cards = make_cards(run_claude, env, deck, items[s:e])
            f.write_text(json.dumps(cards, ensure_ascii=False, indent=0), encoding="utf-8")
        if not db:
            with lock:
                done[0] += 1
                log(f"  Day {d} 카드 준비 ({e - s}개) · {done[0]}/{len(jobs)}")
            return
        rows = [{"deck_id": deck_id, "idx": s + i + 1, "day": d, "word": c["w"], "data": c} for i, c in enumerate(cards)]
        db.rest("POST", "deck_words?on_conflict=deck_id,idx", body=rows, prefer="resolution=merge-duplicates,return=minimal")
        with lock:
            have.add(d)
            db.rest("PATCH", "decks", f"id=eq.{deck_id}", {"ready": sorted(have), "updated_at": _now()}, "return=minimal")
            done[0] += 1
            log(f"  Day {d} 저장 ({e - s}개) · {done[0]}/{len(jobs)}")

    errors = []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for job, fut in [(j, ex.submit(one, j)) for j in jobs]:
            try:
                fut.result()
            except Exception as err:  # noqa: BLE001
                errors.append(job[0])
                log(f"  Day {job[0]} 실패: {err}")
    if errors:
        log(f"실패한 Day: {sorted(errors)} → 같은 명령을 다시 실행하면 그것만 다시 만들어요")
    return {"deck": deck_id, "days": len(plan), "built": len(jobs) - len(errors), "failed": sorted(errors)}
