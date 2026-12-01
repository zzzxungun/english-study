// 공통: Supabase 연결, 로그인(이메일 코드), 주인 확인, 작은 도우미들
(() => {
  "use strict";
  const cfg = window.ES_CONFIG || {};
  const ES = (window.ES = {});
  ES.configured = !!(cfg.supabaseUrl && cfg.supabaseAnonKey);
  ES.sb = ES.configured
    ? window.supabase.createClient(cfg.supabaseUrl, cfg.supabaseAnonKey, { auth: { persistSession: true, detectSessionInUrl: true, flowType: "implicit" } })
    : null;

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
  ES.toast = (msg) => {
    let t = document.getElementById("toast");
    if (!t) { t = ES.h("div", { id: "toast", class: "toast" }); document.body.append(t); }
    t.textContent = msg; t.hidden = false;
    clearTimeout(ES.toast._t); ES.toast._t = setTimeout(() => (t.hidden = true), 2400);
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
   * 구간 선택기: 타이핑 없이 슬라이더·버튼으로 시작/끝을 고른다.
   * host = { now(): 현재 재생 시각 | null, duration(): 영상 길이(초), seek(t), playRange(a, b) }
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
      const now = h("button", { class: "rp-now", type: "button", onclick: () => {
        const t = host.now(); if (t == null) return ES.toast("플레이어 준비 중이에요"); set(Math.floor(t), false);
      } }, "⏱ 지금");
      const el = h("div", { class: "rp-side" }, h("div", { class: "rp-label" }, which === "a" ? "시작" : "끝"), wheel.el, now);
      return { el, paint: (smooth) => wheel.show(which === "a" ? a : b, dur(), smooth) };
    };
    const ra = side("a"), rb = side("b");
    const len = h("span", { class: "rp-len" });
    const play = h("button", { class: "pill", type: "button", onclick: () => host.playRange(a, b) }, "▶ 이 구간 재생");
    function paint(smooth = true) { ra.paint(smooth); rb.paint(smooth); const L = b - a; len.textContent = `${Math.floor(L / 60)}분 ${L % 60}초`; }
    clamp(); paint(false);
    const el = h("div", { class: "rp" }, label ? h("div", { class: "rp-title" }, label) : null,
      h("div", { class: "rp-pair" }, ra.el, rb.el), h("div", { class: "rp-foot" }, len, play));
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

  /** 로그인 + owner 확인. 통과하면 session을 돌려주고, 아니면 mount에 로그인 화면을 그린다. */
  ES.requireOwner = async (mount) => {
    if (!ES.configured) {
      mount.replaceChildren(ES.h("div", { class: "login" },
        ES.h("h1", {}, "설정이 필요해요"),
        ES.h("p", {}, "docs/config.js 에 Supabase 주소와 anon 키를 넣어 주세요.")));
      throw new Error("not configured");
    }
    const { data } = await ES.sb.auth.getSession();
    if (!data.session) { renderLogin(mount); throw new Error("login required"); }
    const { data: ok, error } = await ES.sb.rpc("has_role", { r: "owner" });
    if (error || ok !== true) {
      mount.replaceChildren(ES.h("div", { class: "login" },
        ES.h("h1", {}, "권한이 없는 계정이에요"),
        ES.h("p", {}, `${data.session.user.email} 계정은 이 페이지를 쓸 수 없어요.`),
        ES.h("button", { class: "pill", onclick: async () => { await ES.sb.auth.signOut(); location.reload(); } }, "로그아웃")));
      throw new Error("not owner");
    }
    return data.session;
  };

  function renderLogin(mount) {
    let email = "";
    try { email = localStorage.getItem("es-email") || ""; } catch (e) { /* 저장소 없음 */ }
    const err = ES.h("div", { class: "err", role: "alert" });
    const emailIn = ES.h("input", { id: "login-email", type: "email", autocomplete: "email", required: true, value: email, placeholder: "me@example.com" });
    const codeIn = ES.h("input", { id: "login-code", inputmode: "numeric", autocomplete: "one-time-code", pattern: "[0-9]*", maxlength: "8", placeholder: "123456" });
    const codeBox = ES.h("label", { class: "field", hidden: true }, "메일로 받은 코드", codeIn);
    const btn = ES.h("button", { class: "pill primary", type: "submit" }, "코드 받기");
    let sent = false;
    const form = ES.h("form", {}, ES.h("label", { class: "field" }, "이메일", emailIn), codeBox, btn, err);
    form.addEventListener("submit", async (e) => {
      e.preventDefault(); err.textContent = ""; btn.disabled = true;
      try {
        if (!sent) {
          const em = emailIn.value.trim();
          try { localStorage.setItem("es-email", em); } catch (e2) { /* 무시 */ }
          const { error } = await ES.sb.auth.signInWithOtp({ email: em, options: { shouldCreateUser: false, emailRedirectTo: location.href.split("#")[0] } });
          if (error) throw error;
          sent = true; codeBox.hidden = false; emailIn.readOnly = true; btn.textContent = "로그인"; codeIn.focus();
          ES.toast("메일을 확인하세요. 코드를 넣거나 메일의 링크를 눌러도 돼요.");
        } else {
          const { error } = await ES.sb.auth.verifyOtp({ email: emailIn.value.trim(), token: codeIn.value.trim(), type: "email" });
          if (error) throw error;
          location.reload();
        }
      } catch (ex) {
        err.textContent = /signups not allowed|not found/i.test(ex.message) ? "등록되지 않은 이메일이에요." : `로그인 실패: ${ex.message}`;
      } finally { btn.disabled = false; }
    });
    mount.replaceChildren(ES.h("div", { class: "login" },
      ES.h("div", { class: "eyebrow" }, "English Study"),
      ES.h("h1", {}, "로그인"),
      ES.h("p", {}, "등록된 이메일로 코드를 보내 드려요. 나만 쓰는 공부방이에요."),
      form));
  }
})();
