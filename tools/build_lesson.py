"""레슨 JSON 빌더.

사용법:
  python tools/build_lesson.py <자막.json3> <주석.json> <출력.json>
  python tools/build_lesson.py <자막.json3> --dump START END "화자1,화자2"   (구간 문장 미리보기, 초 단위)

- 자막: yt-dlp --write-subs --sub-format json3 로 받은 파일 (사람이 단 자막 권장, 없으면 자동 자막)
- 주석: lessons-src/<영상ID>.json  (메타, 구간, 핵심 문장, 표현 카드, 발음 가이드)
- 출력: docs/lessons/<영상ID>.json  (학습 페이지가 읽는 파일)

출력에는 주석에 적힌 구간의 문장만 들어간다 (대본 전체를 공개하지 않기 위해).
"""
import json
import re
import sys

def load_events(path):
    j = json.load(open(path, encoding="utf-8"))
    evs = []
    for e in j.get("events", []):
        if "segs" not in e:
            continue
        t = "".join(s.get("utf8", "") for s in e["segs"])
        t = t.replace("\xa0", " ").replace("\n", " ")
        t = re.sub(r"\s+", " ", t).strip()
        if t:
            evs.append((e["tStartMs"] / 1000.0, t))
    return evs


def char_timeline(evs):
    """이어 붙인 전체 텍스트와, 글자 위치 -> 시각 함수를 만든다."""
    text_parts, anchors = [], []  # anchors: (char_pos, start, next_start)
    pos = 0
    for k, (t, s) in enumerate(evs):
        nxt = evs[k + 1][0] if k + 1 < len(evs) else t + 4
        anchors.append((pos, len(s), t, nxt))
        text_parts.append(s)
        pos += len(s) + 1
    full = " ".join(text_parts)

    def time_at(p):
        for cp, ln, t, nxt in reversed(anchors):
            if p >= cp:
                frac = min(1.0, (p - cp) / max(1, ln))
                return t + frac * (nxt - t)
        return 0.0

    return full, time_at


def split_sentences(full, time_at, known_speakers):
    """화자 라벨과 문장부호로 나눈다. 반환: [{t, spk, text}]"""
    out = []
    spk = None
    # 화자 라벨 위치 (알려 준 이름만)
    pat = re.compile("(" + "|".join(re.escape(n) for n in sorted(known_speakers, key=len, reverse=True)) + r"):\s")
    labels = list(pat.finditer(full))
    cuts = [(m.start(), m.end(), m.group(1)) for m in labels]
    blocks = []
    prev_end, prev_spk = 0, None
    for st, en, name in cuts:
        if st > prev_end:
            blocks.append((prev_end, st, prev_spk))
        prev_end, prev_spk = en, name
    blocks.append((prev_end, len(full), prev_spk))

    sent_re = re.compile(r'.+?(?:[.?!]["”’]?(?=\s+["“‘(]?[A-Z0-9])|$)', re.S)
    for b0, b1, name in blocks:
        chunk = full[b0:b1]
        for m in sent_re.finditer(chunk):
            s = m.group(0).strip()
            if not s:
                continue
            lead = len(m.group(0)) - len(m.group(0).lstrip())
            p = b0 + m.start() + lead
            out.append({"t": round(time_at(p), 1), "spk": name, "text": s, "_p": p})
    return out


def find_segment(sents, start, end):
    return [s for s in sents if start - 0.5 <= s["t"] < end]


def build(sub_path, src_path, out_path):
    src = json.load(open(src_path, encoding="utf-8"))
    evs = load_events(sub_path)
    full, time_at = char_timeline(evs)
    speakers = set(src.get("speakers", {}).keys())
    sents = split_sentences(full, time_at, speakers)

    out_segments = []
    exprs = src.get("expressions", [])
    used_expr = set()
    for seg in src["segments"]:
        items = find_segment(sents, seg["start"], seg["end"])
        notes = seg.get("notes", {})
        sent_out = []
        for s in items:
            row = {"t": s["t"], "spk": src["speakers"].get(s["spk"], s["spk"]), "text": s["text"]}
            for key, note in notes.items():
                if key in s["text"]:
                    row.update(note)
            sent_out.append(row)
        # 주석 키가 실제 문장과 맞는지 검사
        for key in notes:
            if not any(key in s["text"] for s in items):
                print(f"[경고] 구간 '{seg['id']}' 주석 키를 문장에서 못 찾음: {key!r}", file=sys.stderr)
        seg_exprs = []
        for ex in exprs:
            hit = next((r for r in sent_out if ex["match"].lower() in r["text"].lower()), None)
            if hit and ex["phrase"] not in used_expr:
                e = dict(ex)
                e["t"] = hit["t"]
                seg_exprs.append(e)
                used_expr.add(ex["phrase"])
        o = {k: v for k, v in seg.items() if k != "notes"}
        o["sentences"] = sent_out
        o["expressions"] = seg_exprs
        out_segments.append(o)

    for ex in exprs:
        if ex["phrase"] not in used_expr:
            print(f"[경고] 표현을 어느 구간에서도 못 찾음: {ex['phrase']!r} (match={ex['match']!r})", file=sys.stderr)

    lesson = {k: v for k, v in src.items() if k not in ("segments", "expressions", "speakers")}
    lesson["segments"] = out_segments
    json.dump(lesson, open(out_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    n = sum(len(s["sentences"]) for s in out_segments)
    print(f"완료: {out_path}  구간 {len(out_segments)}개, 문장 {n}개, 표현 {len(used_expr)}개")


def dump(sub_path, start, end, speakers):
    evs = load_events(sub_path)
    full, time_at = char_timeline(evs)
    sents = split_sentences(full, time_at, set(speakers))
    for s in find_segment(sents, start, end):
        mm, ss = divmod(int(s["t"]), 60)
        print(f"{mm:02d}:{ss:02d} [{s['spk']}] {s['text']}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    if len(sys.argv) >= 3 and sys.argv[2] == "--dump":
        dump(sys.argv[1], float(sys.argv[3]), float(sys.argv[4]), sys.argv[5].split(","))
    elif len(sys.argv) == 4:
        build(*sys.argv[1:4])
    else:
        print(__doc__)
