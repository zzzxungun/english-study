// 공통: Supabase 연결, 로그인(이메일 코드), 주인 확인, 작은 도우미들
(() => {
  "use strict";
  const cfg = window.ES_CONFIG || {};
  const ES = (window.ES = {});
  ES.configured = !!(cfg.supabaseUrl && cfg.supabaseAnonKey);
  ES.sb = ES.configured
    ? window.supabase.createClient(cfg.supabaseUrl, cfg.supabaseAnonKey, { auth: { persistSession: true, detectSessionInUrl: true, flowType: "implicit" } })
    : null;

  /* 로그인 정보를 저장할 수 있는 브라우저인지 (저장이 막히면 페이지를 옮길 때마다 로그인이 풀린다) */
  ES.storageOk = (() => { try { localStorage.setItem("es-t", "1"); localStorage.removeItem("es-t"); return true; } catch (e) { return false; } })();
  ES.inApp = (() => {
    const ua = navigator.userAgent;
    return /KAKAOTALK/i.test(ua) ? "카카오톡" : /NAVER/i.test(ua) ? "네이버 앱" : /Instagram/i.test(ua) ? "인스타그램" : /FBAN|FBAV/i.test(ua) ? "페이스북" : /Line\//i.test(ua) ? "라인" : /GSA\//i.test(ua) ? "구글 앱" : "";
  })();
  /** 로그인이 유지되지 않는 브라우저면 이유와 해결 방법 (아니면 null) */
  ES.storageWarning = () => {
    if (ES.storageOk && !ES.inApp) return null;
    const why = !ES.storageOk
      ? "이 브라우저는 로그인 정보를 저장하지 못해요. 그래서 다른 화면으로 넘어갈 때마다 다시 로그인해야 해요."
      : `${ES.inApp} 안에서 열린 화면이에요. 앱 안 브라우저는 로그인이 자주 풀려요.`;
    const fix = !ES.storageOk
      ? "Safari: 설정 → 앱 → Safari → ‘모든 쿠키 차단’ 끄기. 또는 Chrome 일반 창(시크릿 X)에서 열어 주세요."
      : "오른쪽 위 메뉴에서 ‘다른 브라우저로 열기’(Safari·Chrome)를 눌러 주세요.";
    return ES.h("div", { class: "warn-box", role: "alert" }, ES.h("b", {}, why), ES.h("span", {}, fix));
  };

  /* 로그인이 풀리면(다른 곳에서 로그아웃, 계정 삭제, 토큰 갱신 실패) 지금 화면을 그대로 두지 말고 다시 열어 로그인 화면을 보인다 */
  if (ES.sb) {
    ES.sb.auth.onAuthStateChange((ev) => { if (ev === "SIGNED_OUT" && ES.uid) location.reload(); });
    // 뒤로 가기로 저장된 화면이 다시 보일 때: 로그인이 아직 있는지 확인
    addEventListener("pageshow", async (e) => {
      if (!e.persisted || !ES.uid) return;
      const { data } = await ES.sb.auth.getSession();
      if (!data.session || data.session.user.id !== ES.uid) location.reload();
    });
    // 오래 열어 둔 탭으로 돌아왔을 때도 같은 확인 (토큰이 만료됐으면 갱신을 시도하고, 실패하면 위 SIGNED_OUT 으로 다시 열림)
    document.addEventListener("visibilitychange", async () => {
      if (document.hidden || !ES.uid) return;
      const { data } = await ES.sb.auth.getSession();
      if (!data.session || data.session.user.id !== ES.uid) location.reload();
    });
  }

  ES.h = (tag, attrs = {}, ...kids) => {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k === "class") el.className = v;
      else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
      else el.setAttribute(k, v === true ? "" : v);
    }
    for (const c of kids.flat(Infinity)) if (c != null && c !== false) el.append(c.nodeType ? c : String(c));
    return el;
  };
  ES.fmt = (t) => {
    t = Math.max(0, Math.floor(t || 0));
    const hh = Math.floor(t / 3600), mm = Math.floor(t / 60) % 60, ss = t % 60;
    const p = (n) => String(n).padStart(2, "0");
    return hh ? `${hh}:${p(mm)}:${p(ss)}` : `${mm}:${p(ss)}`;
  };
  ES.parseTime = (s) => {
    s = String(s || "").trim();
    if (!s) return null;
    if (/^\d+$/.test(s)) return +s;
    const parts = s.split(":").map(Number);
    if (parts.some(isNaN) || parts.length > 3) return null;
    return parts.reduce((a, b) => a * 60 + b, 0);
  };
  ES.videoIdFrom = (url) => {
    const m = String(url).match(/(?:v=|youtu\.be\/|shorts\/|embed\/|live\/)([A-Za-z0-9_-]{11})/) || String(url).match(/^([A-Za-z0-9_-]{11})$/);
    return m ? m[1] : null;
  };
  /** 토스트. action = { label, fn } 을 주면 "되돌리기" 같은 버튼이 붙는다 */
  ES.toast = (msg, action) => {
    let t = document.getElementById("toast");
    if (!t) { t = ES.h("div", { id: "toast", class: "toast", role: "status", "aria-live": "polite" }); document.body.append(t); }
    t.replaceChildren(ES.h("span", {}, msg));
    if (action) t.append(ES.h("button", { type: "button", onclick: () => { t.hidden = true; action.fn(); } }, action.label));
    t.hidden = false;
    clearTimeout(ES.toast._t); ES.toast._t = setTimeout(() => (t.hidden = true), action ? 5000 : 2400);
  };

  /* 아이콘: 24px 격자, 선 굵기 2 (Lucide 모양을 참고해 직접 그림) */
  const ICONS = {
    play: '<path d="M7 4.5v15l12.5-7.5z"/>',
    pause: '<rect x="6" y="4.5" width="4" height="15" rx="1"/><rect x="14" y="4.5" width="4" height="15" rx="1"/>',
    repeat: '<path d="m17 2 4 4-4 4"/><path d="M3 11v-1a4 4 0 0 1 4-4h14"/><path d="m7 22-4-4 4-4"/><path d="M21 13v1a4 4 0 0 1-4 4H3"/>',
    sound: '<path d="M11 5 6 9H3v6h3l5 4z"/><path d="M15.5 8.5a5 5 0 0 1 0 7"/><path d="M18.5 5.5a9 9 0 0 1 0 13"/>',
    star: '<path d="m12 3 2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1-4.4-4.3 6.1-.9z"/>',
    check: '<path d="M20 6 9 17l-5-5"/>',
    circle: '<circle cx="12" cy="12" r="9"/>',
    done: '<circle cx="12" cy="12" r="9"/><path d="m8 12.5 2.8 2.8L16.5 9.6"/>',
    back: '<path d="m15 18-6-6 6-6"/>',
    more: '<circle cx="5" cy="12" r="1.2"/><circle cx="12" cy="12" r="1.2"/><circle cx="19" cy="12" r="1.2"/>',
    x: '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
    plus: '<path d="M12 5v14"/><path d="M5 12h14"/>',
    link: '<path d="M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-1.7 1.7"/><path d="M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l1.7-1.7"/>',
    spark: '<path d="M12 3v4"/><path d="M12 17v4"/><path d="M3 12h4"/><path d="M17 12h4"/><path d="m6 6 2.5 2.5"/><path d="m15.5 15.5 2.5 2.5"/><path d="m6 18 2.5-2.5"/><path d="m15.5 8.5 2.5-2.5"/>',
    trash: '<path d="M3 6h18"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6"/><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>',
    restart: '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/>',
    follow: '<path d="M12 5v14"/><path d="m19 12-7 7-7-7"/>',
    chevron: '<path d="m9 18 6-6-6-6"/>',
  };
  ES.icon = (name, { fill = false, size } = {}) => {
    const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("aria-hidden", "true");
    s.setAttribute("class", "ic" + (fill ? " fill" : ""));
    if (size) { s.style.width = s.style.height = size + "px"; }
    s.innerHTML = ICONS[name] || "";
    return s;
  };

  /* ── 아래 시트: 열기/닫기, 끌어내려 닫기, Esc ── */
  let sheetEls = null;
  function sheetSetup() {
    if (sheetEls) return sheetEls;
    const scrim = ES.h("div", { class: "scrim", hidden: true });
    const inner = ES.h("div", { class: "sheet-in" });
    const grab = ES.h("div", { class: "grab", "aria-hidden": "true" });
    const sheet = ES.h("div", { class: "sheet", hidden: true, role: "dialog", "aria-modal": "true", tabindex: "-1" }, grab, inner);
    document.body.append(scrim, sheet);
    scrim.addEventListener("click", () => ES.closeSheet());
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !sheet.hidden) ES.closeSheet(); });
    // 끌어내려 닫기: 맨 위까지 스크롤된 상태에서 아래로 끌면 시트가 따라 내려오고, 충분히 끌면 닫힘
    let y0 = null, t0 = 0, dy = 0, drag = false;
    sheet.addEventListener("touchstart", (e) => {
      if (e.touches.length !== 1 || e.target.closest(".wh, input, textarea, iframe")) { y0 = null; return; }
      if (sheet.scrollTop > 0 && !e.target.closest(".grab")) { y0 = null; return; }
      y0 = e.touches[0].clientY; t0 = Date.now(); dy = 0; drag = false;
    }, { passive: true });
    sheet.addEventListener("touchmove", (e) => {
      if (y0 == null) return;
      dy = e.touches[0].clientY - y0;
      if (!drag) {
        if (dy > 6) { drag = true; sheet.style.transition = "none"; }
        else if (dy < -6) { y0 = null; return; }
      }
      if (drag) { e.preventDefault(); sheet.style.transform = `translateY(${Math.max(0, dy)}px)`; }
    }, { passive: false });
    const end = () => {
      if (y0 == null) return;
      y0 = null;
      if (!drag) return;
      drag = false;
      const fast = dy > 40 && Date.now() - t0 < 250;
      sheet.style.transition = "transform .2s cubic-bezier(.2,.8,.2,1)";
      if (dy > Math.min(140, sheet.offsetHeight * 0.3) || fast) {
        sheet.style.transform = "translateY(100%)";
        setTimeout(() => ES.closeSheet(), 190);
      } else sheet.style.transform = "";
    };
    sheet.addEventListener("touchend", end);
    sheet.addEventListener("touchcancel", end);
    return (sheetEls = { scrim, sheet, inner });
  }
  /** kids를 시트에 그린다. opts.clear = 배경을 어둡게 하지 않음(뒤 영상을 보면서 고를 때) */
  ES.openSheet = (kids, opts = {}) => {
    const { scrim, sheet, inner } = sheetSetup();
    inner.replaceChildren(...[kids].flat(Infinity).filter((k) => k != null && k !== false));
    scrim.classList.toggle("clear", !!opts.clear);
    sheet.style.transition = ""; sheet.style.transform = "";
    sheet.scrollTop = 0;
    // 화면 읽기: 시트 이름 = 첫 제목, 열면 시트로 초점, 닫으면 원래 자리로
    const title = inner.querySelector("h3") || inner.querySelector(".kind");
    sheet.setAttribute("aria-label", opts.label || (title ? title.textContent : "상세"));
    ES.openSheet.returnTo = sheet.hidden ? document.activeElement : ES.openSheet.returnTo;
    sheet.hidden = false; scrim.hidden = false;
    if (!opts.clear) sheet.focus({ preventScroll: true });
    ES.openSheet.onClose = opts.onClose || null;
    return inner;
  };
  ES.closeSheet = () => {
    if (!sheetEls || sheetEls.sheet.hidden) return;
    sheetEls.sheet.hidden = true; sheetEls.scrim.hidden = true;
    sheetEls.sheet.style.transform = ""; sheetEls.sheet.style.transition = "";
    const f = ES.openSheet.onClose; ES.openSheet.onClose = null;
    const back = ES.openSheet.returnTo; ES.openSheet.returnTo = null;
    if (back && back.isConnected && back.focus) back.focus({ preventScroll: true });
    if (f) f();
  };

  /** 표현 종류 → 한글 */
  const KINDS = { word: "단어", "phrasal verb": "구동사", idiom: "관용구", collocation: "함께 쓰는 말", "discourse marker": "담화 표지" };
  ES.kindText = (k) => KINDS[String(k || "").toLowerCase()] || k || "";
  /** 억양 국기 → 글자 (윈도우에선 국기가 us/GB로 보임) */
  ES.accentText = (a) => {
    const s = String(a || "");
    if (!s) return "";
    if (s.includes("🇺🇸")) return "미국 발음";
    if (s.includes("🇬🇧")) return "영국 발음";
    if (s.includes("🇦🇺")) return "호주 발음";
    if (s.includes("🇨🇦")) return "캐나다 발음";
    return s === "기타" ? "기타 억양" : s;
  };
  /** 오류 → 사람이 읽을 한글 (원문은 콘솔로) */
  ES.errText = (e) => {
    const m = String((e && e.message) || e || "");
    console.error(e);
    if (/failed to fetch|network|load failed/i.test(m)) return "인터넷 연결을 확인해 주세요";
    if (/jwt|expired|not authenticated|invalid claim/i.test(m)) return "로그인이 만료됐어요. 새로고침해 주세요";
    if (/permission|row-level|rls|권한/i.test(m)) return "권한이 없어요 (로그인 계정을 확인해 주세요)";
    if (/duplicate|unique/i.test(m)) return "이미 있어요";
    if (/[가-힣]/.test(m) && m.length < 80) return m; // 이미 한글로 쓴 우리 메시지
    return "잠시 후 다시 시도해 주세요";
  };

  /** 난이도 ⭐ 개수 → 글자 (★는 '저장' 표시에만 쓴다) */
  ES.levelText = (lv) => {
    if (!lv) return "";
    const n = (String(lv).match(/⭐/g) || []).length;
    return n ? `난이도 ${["", "쉬움", "보통", "어려움", "어려움"][Math.min(n, 4)]}` : String(lv);
  };

  /** 브라우저 내장 읽어주기 (미국 영어) */
  ES.speak = (text, r = 0.9) => {
    if (!("speechSynthesis" in window)) return ES.toast("이 브라우저는 읽어주기를 지원하지 않아요");
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = "en-US"; u.rate = r;
    const v = speechSynthesis.getVoices().find((x) => x.lang === "en-US");
    if (v) u.voice = v;
    speechSynthesis.speak(u);
  };

  /** 학습 완료는 사람마다 따로 (lesson_progress). 레슨 목록의 meta.done_at 에 내 기록을 채워 넣는다 */
  ES.applyDone = async (lessons) => {
    const { data, error } = await ES.sb.from("lesson_progress").select("lesson_id,done_at");
    if (error) throw new Error(error.message);
    const map = new Map((data || []).map((r) => [r.lesson_id, r.done_at]));
    for (const l of lessons) {
      const m = { ...(l.meta || {}) };
      if (map.get(l.id)) m.done_at = map.get(l.id); else delete m.done_at;
      l.meta = m;
    }
    return lessons;
  };
  /** 레슨 학습 완료 표시. 성공하면 새 meta를 돌려준다 */
  ES.setLessonDone = async (id, meta, done) => {
    const next = { ...(meta || {}) };
    const q = ES.sb.from("lesson_progress");
    if (done) {
      next.done_at = new Date().toISOString();
      const { error } = await q.upsert({ user_id: ES.uid, lesson_id: id, done_at: next.done_at }, { onConflict: "user_id,lesson_id" });
      if (error) throw new Error(error.message);
    } else {
      delete next.done_at;
      const { error } = await q.delete().match({ user_id: ES.uid, lesson_id: id });
      if (error) throw new Error(error.message);
    }
    return next;
  };
  /** 레슨 삭제 (owner만): 내 ★도 같이 지운다 */
  ES.deleteLesson = async (id) => {
    const r1 = await ES.sb.from("stars").delete().eq("lesson_id", id).eq("user_id", ES.uid);
    if (r1.error) throw new Error(r1.error.message);
    const r2 = await ES.sb.from("lessons").delete().eq("id", id).select("id");
    if (r2.error) throw new Error(r2.error.message);
    if (!r2.data?.length) throw new Error("삭제되지 않았어요 (권한 확인 필요)");
  };

  /** 기본 단어 세트: total개를 days일로 고르게 나눈 범위 (tools/decks.py split_days 와 같은 규칙). idx는 1부터 */
  ES.deckDays = (total, days) => {
    const base = Math.floor(total / days), extra = total % days, out = [];
    let s = 1;
    for (let d = 1; d <= days; d++) { const n = base + (d <= extra ? 1 : 0); out.push({ day: d, from: s, to: s + n - 1, n }); s += n; }
    return out;
  };
  /** 1000줄 넘게 받아야 할 때 (Supabase 기본 상한) 나눠서 모두 받는다. q = () => 새 쿼리 */
  ES.fetchAll = async (q, page = 1000) => {
    const all = [];
    for (let from = 0; ; from += page) {
      const { data, error } = await q().range(from, from + page - 1);
      if (error) throw new Error(error.message);
      all.push(...(data || []));
      if (!data || data.length < page) return all;
    }
  };
  /** 기본 단어 세트 진행: 오늘 할 Day = 아직 다 못 본 첫 Day */
  ES.deckSummary = (deck, prog) => {
    const days = ES.deckDays(deck.total, deck.days || 1);
    const per = days.map((d) => {
      let seen = 0, miss = 0, last = "";
      for (let i = d.from; i <= d.to; i++) { const p = prog.get(i); if (p) { seen++; if (!p.ok) miss++; if (p.at > last) last = p.at; } }
      return { ...d, seen, miss, last, done: seen >= d.n };
    });
    const next = per.find((d) => !d.done) || null;
    const seen = per.reduce((a, d) => a + d.seen, 0), known = per.reduce((a, d) => a + d.seen - d.miss, 0);
    return { days: per, next, seen, known, doneDays: per.filter((d) => d.done).length };
  };

  ES.ago = (iso) => {
    const s = (Date.now() - new Date(iso).getTime()) / 1000;
    if (s < 60) return "방금";
    if (s < 3600) return `${Math.floor(s / 60)}분 전`;
    if (s < 86400) return `${Math.floor(s / 3600)}시간 전`;
    return `${Math.floor(s / 86400)}일 전`;
  };
  ES.todayKST = () => new Date(Date.now() + 9 * 3600e3).toISOString().slice(0, 10);

  /** YouTube IFrame API 플레이어. 처음 한 번만 API를 불러온다. */
  let ytApi = null;
  ES.ytPlayer = (el, videoId, opts = {}) => {
    ytApi = ytApi || new Promise((resolve) => {
      if (window.YT && window.YT.Player) return resolve();
      const prev = window.onYouTubeIframeAPIReady;
      window.onYouTubeIframeAPIReady = () => { if (prev) prev(); resolve(); };
      document.head.append(ES.h("script", { src: "https://www.youtube.com/iframe_api" }));
    });
    return ytApi.then(() => new Promise((resolve, reject) => {
      const p = new YT.Player(el, {
        videoId,
        playerVars: { playsinline: 1, rel: 0, start: Math.floor(opts.start || 0) },
        events: { onReady: () => resolve(p), onError: (e) => reject(new Error("영상을 불러오지 못했어요 (" + e.data + ")")) },
      });
    }));
  };

  /**
   * 구간 선택기: 타이핑 없이 시간 휠을 굴려서 시작/끝을 고른다.
   * host = { duration(): 영상 길이(초), seek(t) }
   * 반환: { el, value(): {start, end} }
   */
  ES.rangePicker = (host, { start = 0, end = null, maxLen = 600, minLen = 15, label = "" } = {}) => {
    const { h } = ES;
    const dur = () => { const d = Math.floor(host.duration() || 0); return d > 0 ? d : 3600; }; // 영상 로딩 전엔 1시간으로 가정
    let a = Math.floor(start), b = Math.floor(end ?? start + 180);
    const clamp = () => {
      const D = dur();
      a = Math.max(0, Math.min(a, D - minLen));
      b = Math.max(a + minLen, Math.min(b, D, a + maxLen));
    };
    const side = (which) => {
      const set = (v, seek = true) => {
        if (which === "a") { a = v; if (b - a > maxLen) b = a + maxLen; if (b < a + minLen) b = a + minLen; }
        else { b = v; if (b - a > maxLen) a = b - maxLen; if (b < a + minLen) a = b - minLen; }
        clamp(); paint();
        if (seek) host.seek(which === "a" ? a : b);
      };
      const wheel = timeWheel((v) => set(v), which === "a" ? "시작" : "끝");
      const el = h("div", { class: "rp-side" }, h("div", { class: "rp-label" }, which === "a" ? "시작" : "끝"), wheel.el);
      return { el, paint: (smooth) => wheel.show(which === "a" ? a : b, dur(), smooth) };
    };
    const ra = side("a"), rb = side("b");
    const len = h("span", { class: "rp-len" });
    function paint(smooth = true) { ra.paint(smooth); rb.paint(smooth); const L = b - a; len.textContent = `구간 길이 ${Math.floor(L / 60)}분 ${L % 60}초 (최대 ${Math.floor(maxLen / 60)}분)`; }
    clamp(); paint(false);
    const el = h("div", { class: "rp" }, label ? h("div", { class: "rp-title" }, label) : null,
      h("div", { class: "rp-pair" }, ra.el, rb.el), h("div", { class: "rp-foot" }, len));
    return { el, value: () => ({ start: a, end: b }), refresh: () => { clamp(); paint(false); } };
  };

  /* 아이폰 알람처럼 굴려서 고르는 시간 휠: [시] : 분 : 초. 멈추면 onChange(초) */
  const ITEM = 40;
  function wheelCol(onSettle, aria) {
    const col = ES.h("div", { class: "wh-col", role: "listbox", "aria-label": aria, tabindex: "0" });
    let cur = 0, n = 0, timer = null, quietUntil = 0;
    const mark = () => col.querySelectorAll(".wh-item").forEach((it, i) => it.classList.toggle("sel", i === cur));
    col.addEventListener("scroll", () => {
      if (Date.now() < quietUntil) return; // 코드가 움직이는 중
      clearTimeout(timer);
      timer = setTimeout(() => { const i = Math.max(0, Math.min(n - 1, Math.round(col.scrollTop / ITEM))); if (i !== cur) { cur = i; mark(); onSettle(i); } }, 140);
    });
    col.addEventListener("click", (e) => { const it = e.target.closest(".wh-item"); if (it) { cur = +it.dataset.i; api.to(cur, true); onSettle(cur); } });
    col.addEventListener("keydown", (e) => {
      const d = e.key === "ArrowUp" ? -1 : e.key === "ArrowDown" ? 1 : 0;
      if (d) { e.preventDefault(); const i = Math.max(0, Math.min(n - 1, cur + d)); cur = i; api.to(i, true); onSettle(i); }
    });
    const api = {
      el: col,
      fill(count, label) {
        if (count === n) return;
        n = count;
        col.replaceChildren(ES.h("div", { class: "wh-pad" }),
          ...Array.from({ length: n }, (_, i) => ES.h("div", { class: "wh-item", "data-i": i, role: "option" }, label(i))),
          ES.h("div", { class: "wh-pad" }));
      },
      to(i, smooth) {
        cur = i; mark();
        let tries = 0;
        const apply = () => {
          // 화면에 붙기 전(또는 숨김 상태)에는 스크롤이 먹지 않으니 붙을 때까지 기다린다
          if (!col.isConnected || !col.clientHeight) { if (tries++ < 600) requestAnimationFrame(apply); return; }
          if (cur !== i || Math.abs(col.scrollTop - i * ITEM) < 1) return;
          quietUntil = Date.now() + (smooth ? 450 : 120);
          col.scrollTo({ top: i * ITEM, behavior: smooth ? "smooth" : "auto" });
        };
        apply();
      },
    };
    return api;
  }
  function timeWheel(onChange, aria) {
    const p2 = (i) => String(i).padStart(2, "0");
    const hC = wheelCol((i) => emit("h", i), aria + " 시"), mC = wheelCol((i) => emit("m", i), aria + " 분"), sC = wheelCol((i) => emit("s", i), aria + " 초");
    const hSep = ES.h("span", { class: "wh-sep" }, ":");
    const el = ES.h("div", { class: "wh" }, hC.el, hSep, mC.el, ES.h("span", { class: "wh-sep" }, ":"), sC.el);
    let hh = 0, mm = 0, ss = 0, hasH = false;
    function emit(which, i) {
      if (which === "h") hh = i; else if (which === "m") mm = i; else ss = i;
      onChange(hasH ? hh * 3600 + mm * 60 + ss : mm * 60 + ss);
    }
    return {
      el,
      show(v, D, smooth) {
        hasH = D >= 3600;
        hC.el.hidden = hSep.hidden = !hasH;
        if (hasH) { hC.fill(Math.floor(D / 3600) + 1, (i) => String(i)); mC.fill(60, p2); }
        else mC.fill(Math.floor(D / 60) + 1, p2);
        sC.fill(60, p2);
        hh = Math.floor(v / 3600); mm = hasH ? Math.floor(v / 60) % 60 : Math.floor(v / 60); ss = v % 60;
        if (hasH) hC.to(hh, smooth);
        mC.to(mm, smooth); sC.to(ss, smooth);
      },
    };
  }

  /** Edge Function 호출. 실패하면 사람이 읽을 수 있는 메시지로 throw */
  ES.callFn = async (name, body) => {
    const { data, error } = await ES.sb.functions.invoke(name, { body });
    if (error) {
      let msg = "요청이 실패했어요";
      try { msg = (await error.context.json()).error || msg; } catch (e) { /* 본문 없음 */ }
      throw new Error(msg);
    }
    return data;
  };

  /** 로그인 + 학습자(owner·member) 확인. 통과하면 session을 돌려주고 ES.role·ES.uid를 채운다.
   *  아니면 mount에 로그인 화면을 그린다. */
  ES.requireOwner = async (mount) => {
    if (!ES.configured) {
      mount.replaceChildren(ES.h("div", { class: "login" },
        ES.h("h1", {}, "설정이 필요해요"),
        ES.h("p", {}, "docs/config.js 에 Supabase 주소와 anon 키를 넣어 주세요.")));
      throw new Error("not configured");
    }
    const { data } = await ES.sb.auth.getSession();
    if (!data.session) { renderLogin(mount); throw new Error("login required"); }
    const { data: me, error } = await ES.sb.from("app_users").select("role").eq("user_id", data.session.user.id).maybeSingle();
    if (error || !["owner", "member"].includes(me?.role)) {
      mount.replaceChildren(ES.h("div", { class: "login" },
        ES.h("h1", {}, "권한이 없는 계정이에요"),
        ES.h("p", {}, `${data.session.user.email} 계정은 이 페이지를 쓸 수 없어요.`),
        ES.h("button", { class: "pill", onclick: async () => { await ES.sb.auth.signOut(); location.reload(); } }, "로그아웃")));
      throw new Error("not owner");
    }
    ES.role = me.role;
    ES.uid = data.session.user.id;
    const w = ES.storageWarning();
    if (w) { w.classList.add("top"); document.body.prepend(w); }
    return data.session;
  };

  /** 메일 발송 제한 안내. 같은 주소 연속 요청(초 단위)과 프로젝트 전체 시간당 한도를 구분한다 */
  function mailLimitText(ex) {
    const m = String(ex?.message || ""), code = String(ex?.code || "");
    const sec = m.match(/after (\d+) seconds?/i);
    if (sec) return `${sec[1]}초 뒤에 다시 눌러 주세요 (같은 이메일은 1분에 한 번)`;
    if (/email rate limit|over_email_send_rate_limit/i.test(m + code))
      return "이번 시간에 보낼 수 있는 로그인 메일을 다 썼어요. 1시간쯤 뒤에 다시 시도해 주세요. (여러 번 누르면 더 늦어질 수 있어요)";
    if (/rate|too many/i.test(m)) return "요청이 너무 많아요. 잠시 뒤 다시 시도해 주세요.";
    return "";
  }

  /* 로그인: 이메일 → 로그인 링크 메일 → 링크를 누르면 이 페이지로 돌아와 로그인 (코드 입력 없음) */
  function renderLogin(mount) {
    let email = "";
    try { email = localStorage.getItem("es-email") || ""; } catch (e) { /* 저장소 없음 */ }
    const err = ES.h("div", { class: "err", role: "alert" });
    const emailIn = ES.h("input", { id: "login-email", type: "email", inputmode: "email", autocomplete: "email", required: true, value: email, placeholder: "me@example.com" });
    const btn = ES.h("button", { class: "pill primary wide", type: "submit" }, "로그인 링크 받기");
    const form = ES.h("form", {}, ES.h("label", { class: "field" }, "이메일", emailIn), btn, err);
    const box = ES.h("div", { class: "login" });
    const intro = [ES.h("h1", {}, "Speaking 로그인"),
      ES.h("p", {}, "등록된 이메일로 로그인 링크를 보내 드려요. 한 번 로그인하면 이 브라우저에서 계속 유지돼요."),
      ES.storageWarning()].filter(Boolean);

    async function send(em) {
      const { error } = await ES.sb.auth.signInWithOtp({ email: em, options: { shouldCreateUser: false, emailRedirectTo: location.href.split("#")[0] } });
      if (error) throw error;
    }
    function sentView(em) {
      let left = 60, timer = null;
      const again = ES.h("button", { class: "pill wide", type: "button", disabled: true });
      const err2 = ES.h("div", { class: "err", role: "alert" });
      const tick = () => {
        again.textContent = left > 0 ? `다시 보내기 (${left}초 뒤)` : "메일 다시 보내기";
        again.disabled = left > 0 || null;
        if (left-- <= 0) clearInterval(timer);
      };
      timer = setInterval(tick, 1000); tick();
      again.addEventListener("click", async () => {
        err2.textContent = ""; again.disabled = true;
        try { await send(em); left = 60; clearInterval(timer); timer = setInterval(tick, 1000); tick(); ES.toast("다시 보냈어요"); }
        catch (ex) { err2.textContent = mailLimitText(ex) || `보내지 못했어요: ${ES.errText(ex)}`; again.disabled = false; }
      });
      box.replaceChildren(
        ES.h("h1", {}, "메일을 확인해 주세요"),
        ES.h("p", {}, ES.h("b", { style: "color:var(--ink)" }, em), " 으로 로그인 링크를 보냈어요."),
        ES.h("ol", { class: "steps" },
          ES.h("li", {}, "메일 앱에서 ‘Your sign-in link’ 메일을 열고"),
          ES.h("li", {}, "‘Log In’ 링크를 누르면"),
          ES.h("li", {}, "이 페이지가 열리면서 로그인돼요")),
        ES.h("p", { class: "small" }, "메일이 안 보이면 스팸함도 확인해 주세요. 링크는 이 폰의 Safari에서 열어야 로그인이 유지돼요."),
        again, err2,
        ES.h("button", { class: "link-btn", type: "button", onclick: () => { clearInterval(timer); box.replaceChildren(...intro, form); emailIn.focus(); } }, "다른 이메일로"));
    }
    form.addEventListener("submit", async (e) => {
      e.preventDefault(); err.textContent = ""; btn.disabled = true; btn.textContent = "보내는 중…";
      const em = emailIn.value.trim();
      try {
        try { localStorage.setItem("es-email", em); } catch (e2) { /* 무시 */ }
        await send(em);
        sentView(em);
      } catch (ex) {
        err.textContent = /signups not allowed|not found|otp_disabled/i.test(ex.message) ? "등록되지 않은 이메일이에요."
          : mailLimitText(ex) || `보내지 못했어요: ${ES.errText(ex)}`;
      } finally { btn.disabled = false; btn.textContent = "로그인 링크 받기"; }
    });
    box.replaceChildren(...intro, form);
    mount.replaceChildren(box);
  }
})();
