"""레슨 조립 라이브러리 (에이전트와 수동 도구가 같이 쓴다).

흐름
  자막(json3) ──▶ transcript: [[t, spk, text], ...]  (영상 전체 문장)
  transcript + Claude가 만든 plan ──▶ segments (학습 페이지가 그리는 형식)
"""
import json
import re
from collections import Counter

from build_lesson import char_timeline, load_events, split_sentences

LABEL_RE = re.compile(r"(?:^|(?<=[.?!\"”]\s))([A-Z][a-zA-Z'\-]+(?: [A-Z][a-zA-Z'\-]+){1,2}):\s")


# ───────── 자막 → 문장 ─────────
def detect_speakers(full_text, min_count=3):
    """'Tim Ferriss: ' 같은 화자 라벨을 찾는다. 3번 이상 나온 이름만."""
    c = Counter(m.group(1) for m in LABEL_RE.finditer(full_text))
    return [n for n, k in c.most_common(6) if k >= min_count]


def transcript_manual(sub_path):
    """사람이 단 자막: 문장부호와 화자 라벨이 있다."""
    evs = load_events(sub_path)
    full, time_at = char_timeline(evs)
    speakers = detect_speakers(full)
    if speakers:
        sents = split_sentences(full, time_at, set(speakers))
    else:
        sents = split_sentences(full, time_at, {"\u0000never"})
    return [[s["t"], s["spk"], s["text"]] for s in sents], speakers


def transcript_auto(sub_path):
    """자동 자막(en-orig): 문장부호가 없다. 단어 시각과 쉬는 간격으로 덩어리를 만든다.
    문장부호·대소문자는 나중에 Claude가 구간 안에서만 고쳐 쓴다(clean)."""
    j = json.load(open(sub_path, encoding="utf-8"))
    words = []
    for e in j.get("events", []):
        if "segs" not in e:
            continue
        base = e["tStartMs"]
        for s in e["segs"]:
            w = s.get("utf8", "").replace("\n", " ").strip()
            if w:
                words.append(((base + s.get("tOffsetMs", 0)) / 1000.0, w))
    out, cur, start, last_t = [], [], None, None
    for t, w in words:
        gap = (t - last_t) if last_t is not None else 0
        if cur and (gap >= 0.9 or len(cur) >= 28 or (len(cur) >= 12 and gap >= 0.45)):
            out.append([round(start, 1), None, " ".join(cur)])
            cur, start = [], None
        if start is None:
            start = t
        cur.append(w)
        last_t = t
    if cur:
        out.append([round(start, 1), None, " ".join(cur)])
    return out, []


def transcript_for_prompt(transcript):
    """Claude에게 줄 대본: 한 줄에 [번호] 시각 화자: 문장"""
    lines = []
    for i, (t, spk, text) in enumerate(transcript):
        mm, ss = divmod(int(t), 60)
        hh, mm = divmod(mm, 60)
        ts = f"{hh}:{mm:02d}:{ss:02d}" if hh else f"{mm:02d}:{ss:02d}"
        lines.append(f"[{i}] {ts} {spk + ': ' if spk else ''}{text}")
    return "\n".join(lines)


# ───────── plan 검사와 조립 ─────────
def validate_plan(plan, transcript, auto, user_ranges=False):
    """문제가 있으면 사람이 읽을 수 있는 문장 목록으로 돌려준다 (Claude에게 다시 보낼 때 씀)."""
    errs = []
    n = len(transcript)
    segs = plan.get("segments") or []
    lo, max_len = (1, 640) if user_ranges else (2, 420)
    if not lo <= len(segs) <= 6:
        errs.append(f"segments 개수가 {len(segs)}개. {'학습자가 정한 개수' if user_ranges else '3~5개'}여야 함")
    for k, sg in enumerate(segs):
        a, b = sg.get("first", -1), sg.get("last", -1)
        if not (0 <= a <= b < n):
            errs.append(f"구간 {k + 1}: first/last 범위 오류 ({a}, {b}), 문장 번호는 0~{n - 1}")
            continue
        dur = (transcript[b + 1][0] if b + 1 < n else transcript[b][0] + 5) - transcript[a][0]
        if not 10 <= dur <= max_len:
            errs.append(f"구간 {k + 1}: 길이 {int(dur)}초. {max_len // 60}분 이하여야 함")
        idx = {s.get("i") for s in sg.get("sentences", [])}
        bad = [i for i in idx if i is None or not a <= i <= b]
        if bad:
            errs.append(f"구간 {k + 1}: sentences.i가 구간 밖 {bad[:5]}")
        if auto:
            missing = [i for i in range(a, b + 1) if i not in idx]
            if missing:
                errs.append(f"구간 {k + 1}: 자동 자막이라 모든 문장에 clean이 필요한데 빠진 번호 {missing[:8]}")
        keys = sum(1 for s in sg.get("sentences", []) if s.get("key"))
        if keys < 3:
            errs.append(f"구간 {k + 1}: 핵심 문장(key)이 {keys}개. 5개 이상 권장")
        for e in sg.get("expressions", []):
            i = e.get("i")
            if i is None or not a <= i <= b:
                errs.append(f"구간 {k + 1}: 표현 '{e.get('phrase')}'의 i가 구간 밖")
                continue
            clean = next((s.get("clean") for s in sg.get("sentences", []) if s.get("i") == i and s.get("clean")), None)
            text = clean or transcript[i][2]
            if e.get("match", "").lower() not in text.lower():
                errs.append(f"구간 {k + 1}: 표현 '{e.get('phrase')}'의 match '{e.get('match')}'가 문장 [{i}]에 없음: {text[:80]}")
    return errs


def assemble(plan, transcript):
    """plan + transcript → 학습 페이지용 segments"""
    out = []
    for k, sg in enumerate(plan["segments"]):
        a, b = sg["first"], sg["last"]
        notes = {s["i"]: s for s in sg.get("sentences", [])}
        sents = []
        for i in range(a, b + 1):
            t, spk, text = transcript[i]
            n = notes.get(i, {})
            row = {"t": t, "spk": spk or "", "text": n.get("clean") or text}
            for f in ("key", "ko", "fix", "pron"):
                if n.get(f):
                    row[f] = n[f]
            sents.append(row)
        exprs = []
        for e in sg.get("expressions", []):
            e = {kk: v for kk, v in e.items() if v not in (None, "", [])}
            e["t"] = transcript[e.pop("i")][0]
            exprs.append(e)
        end = transcript[b + 1][0] if b + 1 < len(transcript) else transcript[b][0] + 5
        out.append({
            "id": f"s{k + 1}",
            "title": sg.get("title", ""),
            "titleKo": sg.get("titleKo", ""),
            "start": transcript[a][0],
            "end": round(end, 1),
            "context": sg.get("context", ""),
            "why": sg.get("why", ""),
            "mission": sg.get("mission"),
            "sentences": sents,
            "expressions": exprs,
        })
    return out


# Claude Code --json-schema 로 넘기는 plan 형식
PRON = {
    "type": ["object", "null"],
    "properties": {
        "stress": {"type": "string"},
        "sound": {"type": "array", "items": {"type": "string"}},
        "tone": {"type": "string"},
        "tip": {"type": "string"},
    },
}
PLAN_SCHEMA = {
    "type": "object",
    "required": ["title", "summary", "category", "level", "accent", "segments"],
    "properties": {
        "title": {"type": "string", "description": "짧은 제목. 예: 'Elan Lee — Exploding Kittens'"},
        "summary": {"type": "string", "description": "한국어 2~3문장 소개"},
        "category": {"type": "string", "enum": ["Tech", "Business", "일상"]},
        "level": {"type": "string", "description": "⭐ 1~5개"},
        "accent": {"type": "string", "description": "🇺🇸 / 🇬🇧 / 기타 국기"},
        "host": {"type": ["string", "null"]},
        "guest": {"type": ["string", "null"]},
        "segments": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["first", "last", "title", "titleKo", "context", "why", "mission", "sentences", "expressions"],
                "properties": {
                    "first": {"type": "integer"},
                    "last": {"type": "integer"},
                    "title": {"type": "string"},
                    "titleKo": {"type": "string"},
                    "context": {"type": "string"},
                    "why": {"type": "string"},
                    "mission": {
                        "type": "object",
                        "required": ["q", "hint"],
                        "properties": {"q": {"type": "string"}, "hint": {"type": "string"}},
                    },
                    "sentences": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "required": ["i"],
                            "properties": {
                                "i": {"type": "integer"},
                                "clean": {"type": ["string", "null"]},
                                "key": {"type": ["boolean", "null"]},
                                "ko": {"type": ["string", "null"]},
                                "fix": {"type": ["string", "null"]},
                                "pron": PRON,
                            },
                        },
                    },
                    "expressions": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "required": ["phrase", "i", "match", "kind", "ko", "en", "syn", "ex"],
                            "properties": {
                                "phrase": {"type": "string"},
                                "i": {"type": "integer"},
                                "match": {"type": "string"},
                                "kind": {"type": "string", "enum": ["word", "phrasal verb", "idiom", "collocation", "discourse marker"]},
                                "ko": {"type": "string"},
                                "en": {"type": "string"},
                                "syn": {"type": "array", "items": {"type": "string"}},
                                "ex": {"type": "string"},
                                "note": {"type": ["string", "null"]},
                            },
                        },
                    },
                },
            },
        },
    },
}

RECOMMEND_SCHEMA = {
    "type": "object",
    "required": ["candidates"],
    "properties": {
        "candidates": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["url", "title", "show", "category", "level", "accent", "seg_start", "seg_end", "reason", "preview", "mission"],
                "properties": {
                    "url": {"type": "string"},
                    "title": {"type": "string"},
                    "show": {"type": "string"},
                    "category": {"type": "string", "enum": ["Tech", "Business", "일상"]},
                    "level": {"type": "string"},
                    "accent": {"type": "string"},
                    "seg_start": {"type": "integer", "description": "추천 구간 시작(초)"},
                    "seg_end": {"type": "integer", "description": "추천 구간 끝(초)"},
                    "reason": {"type": "string"},
                    "preview": {"type": "string"},
                    "mission": {"type": "string"},
                },
            },
        }
    },
}
