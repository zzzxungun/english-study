"""English Study 에이전트 — 기기(PC·맥)마다 상주하며 Supabase 작업 대기열을 처리한다.

사용법
  python tools/agent.py                 상주 모드 (30초마다 대기열 확인)
  python tools/agent.py --once          작업 하나만 처리하고 종료
  python tools/agent.py --check         설정 점검 (로그인, Claude Code, yt-dlp)
  python tools/agent.py local <URL>     DB 없이 레슨 하나 만들어 .cache/lessons/ 에 저장 (테스트용)
  python tools/agent.py import <레슨.json> <자막.json3>   기존 레슨 파일을 DB에 올리기
  python tools/agent.py deck --list|<세트> [--days 1-3] [--force]   기본 단어 세트 만들기 (tools/decks.py)

설정: 저장소 루트의 .env (tools/setup.py 가 만들어 줌, 커밋 금지)
  SUPABASE_URL, SUPABASE_ANON_KEY, AGENT_EMAIL, AGENT_PASSWORD, DEVICE_NAME, (선택) CLAUDE_BIN
"""
import datetime as dt
import glob
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lesson_lib as LL  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".cache"
PROMPTS = Path(__file__).resolve().parent / "prompts"
KST = dt.timezone(dt.timedelta(hours=9))
POLL_SEC = 30
UPDATE_EVERY_SEC = 6 * 3600
# Windows에서 pythonw로 돌 때 하위 프로그램 콘솔 창이 뜨지 않게
NOWIN = {"creationflags": 0x08000000} if os.name == "nt" else {}


# ───────── 공통 ─────────
def log(*a):
    line = f"{dt.datetime.now().strftime('%m-%d %H:%M:%S')} " + " ".join(str(x) for x in a)
    if sys.stdout:
        try:
            print(line, flush=True)
        except UnicodeEncodeError:
            print(line.encode("ascii", "replace").decode(), flush=True)
    CACHE.mkdir(exist_ok=True)
    f = CACHE / "agent.log"
    try:
        if f.exists() and f.stat().st_size > 2_000_000:
            f.replace(CACHE / "agent.log.1")
        with open(f, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


def load_env():
    env = {}
    p = ROOT / ".env"
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    for k in ("SUPABASE_URL", "SUPABASE_ANON_KEY", "AGENT_EMAIL", "AGENT_PASSWORD", "DEVICE_NAME", "CLAUDE_BIN"):
        if os.environ.get(k):
            env[k] = os.environ[k]
    env.setdefault("DEVICE_NAME", socket.gethostname())
    return env


def now_iso():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def git(*args, check=False):
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", **NOWIN)
    if check and r.returncode:
        raise RuntimeError(r.stderr.strip())
    return r.stdout.strip()


def version():
    try:
        return git("rev-parse", "--short", "HEAD") or "dev"
    except OSError:
        return "dev"


# ───────── Supabase (REST, 표준 라이브러리만) ─────────
class SupaError(Exception):
    def __init__(self, status, body):
        super().__init__(f"{status}: {body}")
        self.status, self.body = status, body


class Supa:
    def __init__(self, env):
        self.url = env["SUPABASE_URL"].rstrip("/")
        self.anon = env["SUPABASE_ANON_KEY"]
        self.email, self.password = env["AGENT_EMAIL"], env["AGENT_PASSWORD"]
        self.token = self.refresh_token = None
        self.expires_at = 0
        self.lock = threading.Lock()

    def _http(self, method, path, body=None, headers=None):
        h = {"apikey": self.anon, "Content-Type": "application/json"}
        if self.token:
            h["Authorization"] = f"Bearer {self.token}"
        h.update(headers or {})
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.url + path, data=data, method=method, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read().decode("utf-8")
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as e:
            raise SupaError(e.code, e.read().decode("utf-8", "replace")) from None

    def _auth(self, grant, body):
        self.token = None
        r = self._http("POST", f"/auth/v1/token?grant_type={grant}", body)
        self.token, self.refresh_token = r["access_token"], r["refresh_token"]
        self.expires_at = time.time() + int(r.get("expires_in", 3600))

    def ensure(self):
        with self.lock:
            if self.token and time.time() < self.expires_at - 300:
                return
            if self.refresh_token:
                try:
                    self._auth("refresh_token", {"refresh_token": self.refresh_token})
                    return
                except SupaError:
                    pass
            self._auth("password", {"email": self.email, "password": self.password})

    def rest(self, method, table, query="", body=None, prefer=None):
        self.ensure()
        h = {"Prefer": prefer} if prefer else {}
        return self._http(method, f"/rest/v1/{table}{'?' + query if query else ''}", body, h)

    def rpc(self, name, args):
        self.ensure()
        return self._http("POST", f"/rest/v1/rpc/{name}", args)


# ───────── 외부 도구 ─────────
def find_claude(env):
    if env.get("CLAUDE_BIN") and Path(env["CLAUDE_BIN"]).exists():
        return env["CLAUDE_BIN"]
    w = shutil.which("claude")
    if w:
        return w
    home = Path.home()
    exe = "claude.exe" if os.name == "nt" else "claude"
    cands = []
    for ed in (".vscode", ".vscode-insiders", ".cursor", ".windsurf"):
        cands += glob.glob(str(home / ed / "extensions" / "anthropic.claude-code-*" / "resources" / "native-binary" / exe))
    cands += [str(home / ".local" / "bin" / exe), str(home / ".claude" / "local" / exe)]
    cands = [c for c in cands if Path(c).exists()]
    cands.sort(key=lambda c: Path(c).stat().st_mtime, reverse=True)
    return cands[0] if cands else None


def run_claude(env, prompt, stdin_text, schema, tools="", timeout=1800):
    bin_ = find_claude(env)
    if not bin_:
        raise RuntimeError("Claude Code를 찾지 못함. .env에 CLAUDE_BIN=경로 를 넣어 주세요")
    # 지시문은 명령줄이 아니라 표준 입력으로 보낸다. Windows 명령줄은 약 3만 2천 자가 한계라,
    # 이전 결과를 붙여 "고쳐 줘"라고 다시 부를 때 넘쳐서 실패했었다 (WinError 206).
    stdin_text = prompt + "\n\n===== 입력 =====\n" + stdin_text
    cmd = [bin_, "-p", "표준 입력의 지시를 따르고, 그 아래 '입력'을 재료로 답하세요.",
           "--output-format", "json", "--json-schema", json.dumps(schema, ensure_ascii=False), "--tools", tools]
    if tools:
        cmd += ["--allowedTools", *tools.split(",")]
    work = CACHE / "claude-work"
    work.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(cmd, input=stdin_text, capture_output=True, text=True, encoding="utf-8", timeout=timeout, cwd=work, **NOWIN)
    try:
        out = json.loads(r.stdout)
    except json.JSONDecodeError:
        raise RuntimeError(f"Claude Code 응답을 읽지 못함 (exit {r.returncode}): {(r.stderr or r.stdout)[-500:]}") from None
    if out.get("is_error") or out.get("structured_output") is None:
        raise RuntimeError(f"Claude Code 오류: {out.get('subtype')} {str(out.get('result'))[:300]}")
    log(f"  Claude Code 완료: {out.get('num_turns')}턴, {int(out.get('duration_ms', 0) / 1000)}초")
    return out["structured_output"]


def ytdlp(*args, timeout=300):
    r = subprocess.run([sys.executable, "-m", "yt_dlp", "--no-warnings", *args], capture_output=True, text=True, encoding="utf-8", timeout=timeout, **NOWIN)
    if r.returncode:
        raise RuntimeError(f"yt-dlp 실패: {r.stderr.strip()[-400:]}")
    return r.stdout


def video_info(url):
    return json.loads(ytdlp("-J", "--skip-download", url))


def sub_choice(info):
    manual = [k for k in (info.get("subtitles") or {}) if k == "en" or k.startswith("en-")]
    auto = info.get("automatic_captions") or {}
    if manual:
        return "manual", ("en" if "en" in manual else manual[0])
    for k in ("en-orig", "en"):
        if k in auto:
            return "auto", k
    return None, None


def _download_sub(info, kind, lang):
    d = CACHE / "subs"
    d.mkdir(parents=True, exist_ok=True)
    flag = "--write-subs" if kind == "manual" else "--write-auto-subs"
    ytdlp("--skip-download", flag, "--sub-langs", lang, "--sub-format", "json3", "-o", str(d / "%(id)s.%(ext)s"), info["webpage_url"])
    path = d / f"{info['id']}.{lang}.json3"
    if not path.exists():
        raise RuntimeError("자막 파일이 만들어지지 않았어요")
    return path


def _words(path, limit=600):
    import re
    text = " ".join(t for _, t in LL.load_events(path))
    return set(re.findall(r"[a-z']{4,}", text.lower())[:limit])


def fetch_subs(info):
    kind, lang = sub_choice(info)
    if not kind:
        raise RuntimeError("이 영상에는 영어 자막이 없어요")
    path = _download_sub(info, kind, lang)
    auto = info.get("automatic_captions") or {}
    auto_lang = "en-orig" if "en-orig" in auto else ("en" if "en" in auto else None)
    if kind == "manual" and auto_lang:
        # 업로더가 다른 영상 자막을 잘못 붙인 경우가 있다 → 자동 자막과 앞부분 단어가 겹치는지 확인
        auto_path = _download_sub(info, "auto", auto_lang)
        a, b = _words(path), _words(auto_path)
        overlap = len(a & b) / max(1, min(len(a), len(b)))
        log(f"  사람 자막과 자동 자막 단어 겹침 {overlap:.0%}")
        if overlap < 0.35:
            log("  사람 자막이 이 영상과 맞지 않아 보여서 자동 자막을 씀")
            return auto_path, "auto"
    return path, kind


def hms(sec):
    sec = int(sec or 0)
    h, m, s = sec // 3600, sec // 60 % 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


# ───────── 작업: 레슨 만들기 ─────────
def make_lesson(env, url, req_start=None, req_end=None, progress=print, ranges=None):
    progress("영상 정보 확인")
    info = video_info(url)
    progress("자막 받는 중")
    path, kind = fetch_subs(info)
    if kind == "manual":
        tr, speakers = LL.transcript_manual(path)
    else:
        tr, speakers = LL.transcript_auto(path)
    if len(tr) < 30:
        raise RuntimeError(f"자막이 너무 짧아요 ({len(tr)}문장)")
    log(f"  자막 {kind}, 문장 {len(tr)}개, 화자 {speakers}")

    if ranges:
        lst = ", ".join(f"{k + 1}) {hms(r['start'])}~{hms(r['end'])}" for k, r in enumerate(ranges))
        rng = (f"**학습자가 정한 구간만 만든다: {lst}.** 다른 구간을 더 고르지 말 것. 순서도 이대로. "
               "first/last는 이 시간에 가장 가까운 문장 경계로 (시작 문장이 중간에서 잘렸으면 그 문장부터)")
    elif req_start is not None and req_end is not None:
        rng = f"학습자가 고른 추천 구간 {hms(req_start)}~{hms(req_end)} 를 **첫 번째 구간**으로 넣고(경계는 문장 단위로 다듬기), 나머지는 영상 전체에서 고른다"
    else:
        rng = "구간 순서는 영상 시간 순서대로"
    auto_rule = (
        "- **자막이 자동 자막이라 문장부호가 없다.** 고른 구간의 **모든 문장**을 `sentences`에 넣고 `clean`에 "
        "문장부호·대소문자·잘못 들린 단어를 고친 문장을 쓴다(뜻은 바꾸지 말 것). 화자가 바뀌면 clean 앞에 '이름: '을 붙이지 말고 그대로 둔다. "
        "`match`는 clean 문장 기준."
        if kind == "auto" else "- 자막은 사람이 단 것이라 `clean`은 비워 둔다(null)."
    )
    prompt = (PROMPTS / "lesson.md").read_text(encoding="utf-8").replace("{{REQUESTED_RANGE}}", rng).replace("{{AUTO_RULE}}", auto_rule)
    chapters = "\n".join(f"- {hms(c['start_time'])} {c['title']}" for c in (info.get("chapters") or []))
    header = (f"영상: {info.get('title')}\n채널: {info.get('channel')}\n길이: {hms(info.get('duration'))}\n"
              f"자막: {'사람이 단 자막' if kind == 'manual' else '자동 자막'}\n" + (f"챕터:\n{chapters}\n" if chapters else "") + "\n대본:\n")
    stdin_text = header + LL.transcript_for_prompt(tr)

    progress("Claude가 구간과 주석을 만드는 중 (5~15분)")
    plan = run_claude(env, prompt, stdin_text, LL.PLAN_SCHEMA)
    user = bool(ranges)
    errs = LL.validate_plan(plan, tr, kind == "auto", user)
    if errs:
        log("  검사 문제:", errs[:6])
        progress("주석 다듬는 중")
        fix_prompt = (prompt + "\n\n## 이전 답의 문제 (고쳐서 전체를 다시 답할 것)\n- " + "\n- ".join(errs[:30])
                      + "\n\n## 이전 답\n" + json.dumps(plan, ensure_ascii=False))
        plan = run_claude(env, fix_prompt, stdin_text, LL.PLAN_SCHEMA)
        errs = LL.validate_plan(plan, tr, kind == "auto", user)
        if errs:
            log("  남은 문제(해당 항목은 버림):", errs[:6])
    plan = sanitize(plan, tr)

    segments = LL.assemble(plan, tr)
    up = info.get("upload_date") or ""
    meta = {
        "videoId": info["id"],
        "videoTitle": info.get("title"),
        "show": info.get("channel") or info.get("uploader"),
        "published": f"{up[:4]}-{up[4:6]}-{up[6:]}" if len(up) == 8 else "",
        "duration": hms(info.get("duration")),
        "category": plan.get("category"),
        "level": plan.get("level"),
        "accent": plan.get("accent"),
        "host": plan.get("host"),
        "guest": plan.get("guest"),
        "summary": plan.get("summary"),
        "subs": kind,
        "transcriptSource": "YouTube 업로더 자막 (사람이 작성)" if kind == "manual" else "YouTube 자동 자막 (구간 문장은 Claude가 다듬음)",
    }
    return {"id": info["id"], "title": plan.get("title") or info.get("title"), "meta": meta, "transcript": tr, "segments": segments}


def sanitize(plan, tr):
    """검사를 통과 못 한 항목은 버린다 (레슨 전체를 실패시키지 않기 위해)."""
    n = len(tr)
    keep = []
    for sg in plan.get("segments", []):
        a, b = sg.get("first", -1), sg.get("last", -1)
        if not (0 <= a <= b < n):
            continue
        sg["sentences"] = [s for s in sg.get("sentences", []) if s.get("i") is not None and a <= s["i"] <= b]
        cleans = {s["i"]: s.get("clean") for s in sg["sentences"]}
        ex = []
        for e in sg.get("expressions", []):
            i = e.get("i")
            if i is None or not a <= i <= b:
                continue
            text = cleans.get(i) or tr[i][2]
            if e.get("match", "").lower() in text.lower():
                ex.append(e)
        sg["expressions"] = ex
        keep.append(sg)
    if not keep:
        raise RuntimeError("쓸 수 있는 구간이 없어요")
    keep.sort(key=lambda s: s["first"])
    plan["segments"] = keep
    return plan


# ───────── 작업: 추천 후보 찾기 (Home의 [추천 받기] 버튼으로만) ─────────
POOL_SIZE = 5  # 한 번에 찾는 후보 수
POOL_MAX = 10  # 고를 수 있는 후보는 최대 이만큼. 넘으면 오래된 것부터 expired


def make_recommendations(env, db, need=POOL_SIZE, progress=print):
    """추천 후보를 need개 찾아 recommendations 표에 넣는다 (status=new)."""
    need = max(1, min(int(need or POOL_SIZE), 5))
    lessons = db.rest("GET", "lessons", "select=id,title,meta&order=created_at.desc&limit=60") or []
    recs = db.rest("GET", "recommendations", "select=video_id,title,show,category,status&order=id.desc&limit=200") or []
    pool = [r for r in recs if r["status"] == "new"]
    skipped = [r for r in recs if r["status"] == "skipped"][:20]

    # 면접(Tech/Business)과 일상이 섞이도록: 지금 후보에 적은 쪽을 우선
    interview = sum(1 for r in pool if r.get("category") in ("Tech", "Business"))
    daily = sum(1 for r in pool if r.get("category") == "일상")
    if interview <= daily:
        mix = f"{need}개 중 면접(Tech/Business) {need - need // 2}개, 일상 {need // 2}개"
    else:
        mix = f"{need}개 중 일상 {need - need // 2}개, 면접(Tech/Business) {need // 2}개"
    level = "⭐⭐ 위주, 가끔 ⭐⭐⭐" if len(lessons) < 20 else "⭐⭐⭐ 위주, 가끔 ⭐⭐⭐⭐"
    # 유명인 영상: 한 번에 받는 후보 중 최소 1개 (확인에서 떨어질 것을 대비해 2개 이상 찾게 한다)
    famous_rule = f"후보 중 최소 2개는 유명인이 나오는 영상으로 (최종 {need}개 중 1개 이상이 유명인이 되도록). 나머지는 유명인이 아니어도 된다."
    # 분야 섞기: 5개면 3:2
    past_ids = {x["id"] for x in lessons} | {x["video_id"] for x in recs}
    past = "; ".join(f"{x['title']} ({x['id']})" for x in lessons[:40]) or "아직 없음"
    pool_txt = "; ".join(f"{r['title']} [{r.get('show')}]" for r in pool) or "없음"
    skip_txt = "; ".join(f"{r['title']} [{r.get('show')}, {r.get('category')}]" for r in skipped) or "없음"
    ask = need + 2  # 확인에서 떨어질 것을 대비해 조금 더
    prompt = ((PROMPTS / "recommend.md").read_text(encoding="utf-8")
              .replace("{{COUNT}}", str(ask)).replace("{{MIX_RULE}}", mix)
              .replace("{{LEVEL_RULE}}", level).replace("{{PAST}}", past)
              .replace("{{POOL}}", pool_txt).replace("{{SKIPPED}}", skip_txt).replace("{{FAMOUS_RULE}}", famous_rule))
    progress("Claude가 영상 찾는 중 (웹 검색)")
    out = run_claude(env, prompt, "추천 후보를 찾아 주세요.", LL.RECOMMEND_SCHEMA, tools="WebSearch,WebFetch", timeout=1800)
    today = dt.datetime.now(KST).date().isoformat()
    cands = out.get("candidates", [])
    is_famous = lambda c: bool((c.get("famous") or "").strip())  # noqa: E731

    def check(c):
        """실제로 있고, 자막이 있고, 겹치지 않고, 구간이 맞는 후보만 표 한 줄로 바꾼다."""
        try:
            info = video_info(c["url"])
        except Exception as e:  # noqa: BLE001
            log("  후보 탈락(영상 없음):", c.get("url"), str(e)[:120])
            return None
        if "🇮🇳" in (c.get("accent") or "") or "인도" in (c.get("accent") or ""):
            log("  후보 탈락(인도 억양):", c.get("title"))
            return None
        kind, _ = sub_choice(info)
        dur = info.get("duration") or 0
        if not kind or info["id"] in past_ids or c["seg_end"] > dur + 5 or c["seg_end"] <= c["seg_start"]:
            log("  후보 탈락(자막/중복/구간):", info.get("title"))
            return None
        past_ids.add(info["id"])
        up = info.get("upload_date") or ""  # YYYYMMDD
        try:
            age = (dt.date.today() - dt.date(int(up[:4]), int(up[4:6]), int(up[6:8]))).days
        except ValueError:
            age = 9999
        return {
            "_recent": age <= 365,
            "for_date": today, "video_id": info["id"], "url": f"https://www.youtube.com/watch?v={info['id']}",
            "title": c["title"] or info.get("title"), "show": c.get("show") or info.get("channel"),
            "category": c.get("category"), "level": c.get("level"), "accent": c.get("accent"),
            "seg_start": int(c["seg_start"]), "seg_end": int(c["seg_end"]),
            "reason": c.get("reason"), "preview": c.get("preview"), "subs": kind,
        }

    # 후보를 모두 확인한 뒤 고른다: 1) 유명인 1개 확보 2) 나머지는 최근 1년 영상을 조금 우선 (없으면 오래된 것도 OK)
    ok = []
    for k, c in enumerate(cands):
        progress(f"후보 확인 중 ({k + 1}/{len(cands)})")
        row = check(c)
        if row:
            ok.append((k, row, is_famous(c), row.pop("_recent")))
    rank = lambda x: (not x[3], x[0])  # noqa: E731  최근 영상 먼저, 그다음 Claude가 준 순서
    rows, famous_ok = [], False
    fam = sorted((x for x in ok if x[2]), key=rank)
    if fam:
        rows.append(fam[0]); famous_ok = True
    for x in sorted(ok, key=rank):
        if len(rows) >= need:
            break
        if x not in rows:
            rows.append(x)
    log(f"  최근 1년 영상 {sum(1 for x in rows if x[3])}개 / {len(rows)}개")
    rows = [x[1] for x in rows]
    log(f"  유명인 후보 포함: {'예' if famous_ok else '아니오 (확인된 유명인 영상이 없었음)'}")
    if not rows:
        raise RuntimeError("확인된 후보가 없어요")
    db.rest("POST", "recommendations", body=rows, prefer="return=minimal")
    # 고를 수 있는 후보는 최대 POOL_MAX개: 넘치면 오래된 것부터 expired (기록은 남아 다시 추천되지 않음)
    pool_now = db.rest("GET", "recommendations", "select=id&status=eq.new&order=id.desc") or []
    old = [r["id"] for r in pool_now[POOL_MAX:]]
    if old:
        db.rest("PATCH", "recommendations", f"id=in.({','.join(map(str, old))})", {"status": "expired"}, "return=minimal")
        log(f"  오래된 후보 {len(old)}개 정리")
    return {"count": len(rows), "expired": len(old)}


# ───────── 상주 루프 ─────────
class Agent:
    def __init__(self, env):
        self.env = env
        self.db = Supa(env)
        self.device = env["DEVICE_NAME"]
        self.ver = version()
        self.job = None
        self.progress_text = None
        self.last_update_check = 0

    def beat(self):
        self.db.rest("POST", "devices?on_conflict=name", body={
            "name": self.device, "platform": f"{platform.system()} {platform.release()}", "version": self.ver,
            "last_seen": now_iso(), "current_job": self.job["id"] if self.job else None,
        }, prefer="resolution=merge-duplicates,return=minimal")

    def set_progress(self, text):
        self.progress_text = text
        log(f"  [{self.job['id'] if self.job else '-'}] {text}")
        if self.job:
            try:
                self.db.rest("PATCH", "jobs", f"id=eq.{self.job['id']}", {"progress": text, "heartbeat_at": now_iso()}, "return=minimal")
            except Exception as e:  # noqa: BLE001
                log("  진행 상황 기록 실패:", e)

    def _heartbeat_loop(self, stop):
        while not stop.wait(45):
            try:
                self.db.rest("PATCH", "jobs", f"id=eq.{self.job['id']}", {"heartbeat_at": now_iso()}, "return=minimal")
                self.beat()
            except Exception as e:  # noqa: BLE001
                log("  하트비트 실패:", e)

    def run_job(self, job):
        self.job = job
        log(f"작업 #{job['id']} {job['kind']} 시작 {json.dumps(job['payload'], ensure_ascii=False)}")
        stop = threading.Event()
        threading.Thread(target=self._heartbeat_loop, args=(stop,), daemon=True).start()
        try:
            p = job["payload"] or {}
            if job["kind"] == "build_lesson":
                url = p.get("url") or f"https://www.youtube.com/watch?v={p['video_id']}"
                lesson = make_lesson(self.env, url, p.get("start"), p.get("end"), self.set_progress, p.get("segments"))
                self.set_progress("저장 중")
                self.db.rest("POST", "lessons?on_conflict=id", body={**lesson, "updated_at": now_iso()},
                             prefer="resolution=merge-duplicates,return=minimal")
                # 추천 후보 표시는 폰에서 이미 chosen 으로 바꾼다. 에이전트 쪽 표시는 덤이라 실패해도 레슨은 성공으로 둔다
                # (에이전트는 후보를 expired 로만 바꿀 수 있다 — RLS)
                if p.get("rec_id"):
                    try:
                        self.db.rest("PATCH", "recommendations", f"id=eq.{int(p['rec_id'])}&status=eq.new", {"status": "chosen"}, "return=minimal")
                    except SupaError as e:
                        log("  추천 후보 표시 건너뜀:", str(e)[:120])
                result = {"lesson_id": lesson["id"], "segments": len(lesson["segments"])}
            elif job["kind"] == "recommend":
                result = make_recommendations(self.env, self.db, p.get("need"), self.set_progress)
            elif job["kind"] == "build_deck":
                import decks
                self.set_progress(f"Day {p.get('days')} 카드 만드는 중")
                result = decks.build(self.env, self.db, run_claude, p["deck"], str(p.get("days") or "1"),
                                     log=lambda t: self.set_progress(t.strip()) if "저장" in t else log(t), workers=2)
                if result.get("failed"):
                    raise RuntimeError(f"Day {result['failed']} 카드를 만들지 못함")
            else:
                raise RuntimeError(f"모르는 작업 종류: {job['kind']}")
            self.db.rest("PATCH", "jobs", f"id=eq.{job['id']}",
                         {"status": "done", "result": result, "progress": "완료", "finished_at": now_iso()}, "return=minimal")
            log(f"작업 #{job['id']} 완료 {result}")
        except Exception as e:  # noqa: BLE001
            log(f"작업 #{job['id']} 실패: {e}\n{traceback.format_exc()[-1500:]}")
            try:
                self.db.rest("PATCH", "jobs", f"id=eq.{job['id']}",
                             {"status": "error", "error": str(e)[:1000], "finished_at": now_iso()}, "return=minimal")
            except Exception as e2:  # noqa: BLE001
                log("  실패 기록도 실패:", e2)
        finally:
            stop.set()
            self.job = None
            self.progress_text = None

    def maybe_update(self):
        """저장소가 깨끗하고 원격에 새 커밋이 있으면 pull 후 재시작."""
        if not (ROOT / ".git").exists():
            return
        try:
            git("fetch", "--quiet")
            if git("rev-parse", "HEAD") == git("rev-parse", "@{u}"):
                return
            if git("status", "--porcelain", "--untracked-files=no"):
                log("새 버전이 있지만 로컬 수정이 있어서 업데이트를 건너뜀")
                return
            git("pull", "--ff-only", "--quiet", check=True)
            log("새 버전 받음 → 재시작")
            os.execv(sys.executable, [sys.executable, *sys.argv])
        except Exception as e:  # noqa: BLE001
            log("업데이트 확인 실패:", e)

    def loop(self, once=False):
        log(f"에이전트 시작: {self.device} ({platform.system()}), 버전 {self.ver}")
        while True:
            try:
                if not once and time.time() - self.last_update_check > UPDATE_EVERY_SEC:
                    self.last_update_check = time.time()
                    self.maybe_update()
                self.beat()
                jobs = self.db.rpc("claim_job", {"p_device": self.device}) or []
                if jobs:
                    self.run_job(jobs[0])
                    continue
                if once:
                    log("처리할 작업이 없어요")
                    return
            except SupaError as e:
                log("Supabase 오류:", e)
            except urllib.error.URLError as e:
                log("네트워크 오류:", e.reason)
            except Exception as e:  # noqa: BLE001
                log("오류:", e)
            if once:
                return
            time.sleep(POLL_SEC)


# ───────── 명령 ─────────
def cmd_check(env):
    ok = True
    print(f"기기 이름: {env['DEVICE_NAME']}")
    c = find_claude(env)
    print(f"Claude Code: {c or '찾지 못함 → .env에 CLAUDE_BIN 지정'}")
    ok &= bool(c)
    try:
        print("yt-dlp:", ytdlp("--version").strip())
    except Exception as e:  # noqa: BLE001
        print("yt-dlp: 없음 →", e)
        ok = False
    missing = [k for k in ("SUPABASE_URL", "SUPABASE_ANON_KEY", "AGENT_EMAIL", "AGENT_PASSWORD") if not env.get(k)]
    if missing:
        print("Supabase: .env에 없음", missing)
        return False
    try:
        db = Supa(env)
        db.ensure()
        role = db.rpc("has_role", {"r": "agent"})
        print("Supabase 로그인: 성공, agent 역할:", "있음" if role else "없음 → schema.sql 맨 아래 '역할 등록' 실행")
        ok &= bool(role)
    except Exception as e:  # noqa: BLE001
        print("Supabase 로그인 실패:", e)
        ok = False
    return ok


def cmd_local(env, url):
    lesson = make_lesson(env, url, progress=lambda t: log("  " + t))
    out = CACHE / "lessons"
    out.mkdir(parents=True, exist_ok=True)
    p = out / f"{lesson['id']}.json"
    p.write_text(json.dumps(lesson, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"저장: {p}  구간 {len(lesson['segments'])}개")


def cmd_import(env, lesson_path, sub_path):
    """docs/lessons 형식(옛 정적 레슨) + 자막 → DB"""
    L = json.load(open(lesson_path, encoding="utf-8"))
    tr, _ = LL.transcript_manual(sub_path)
    meta = {k: v for k, v in L.items() if k not in ("id", "title", "segments")}
    row = {"id": L["id"], "title": L["title"], "meta": meta, "transcript": tr, "segments": L["segments"], "updated_at": now_iso()}
    db = Supa(env)
    db.rest("POST", "lessons?on_conflict=id", body=row, prefer="resolution=merge-duplicates,return=minimal")
    print(f"올림: {L['id']} (문장 {len(tr)}개, 구간 {len(L['segments'])}개)")


def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except AttributeError:
            pass
    env = load_env()
    a = sys.argv[1:]
    if a[:1] == ["--check"]:
        sys.exit(0 if cmd_check(env) else 1)
    if a[:1] == ["local"] and len(a) == 2:
        return cmd_local(env, a[1])
    if a[:1] == ["import"] and len(a) == 3:
        return cmd_import(env, a[1], a[2])
    if a[:1] == ["deck"]:
        import decks
        if a[1:2] == ["--register"]:
            return decks.register_all(Supa(env), log=log)
        if len(a) < 2 or a[1] == "--list":
            for k, d in decks.DECKS.items():
                n = len(decks.load_items(k)) if (ROOT / d["file"]).exists() else 0
                print(f"{k:7} {d['name']}  ({n}개, {len(decks.split_days(n)) if n else 0}일)  {d['source']}")
            return
        days = a[a.index("--days") + 1] if "--days" in a else None
        return decks.build(env, None if "--local" in a else Supa(env), run_claude, a[1], days, force="--force" in a, log=log)
    if a and a[0] not in ("--once",):
        print(__doc__)
        return
    Agent(env).loop(once="--once" in a)


if __name__ == "__main__":
    main()
