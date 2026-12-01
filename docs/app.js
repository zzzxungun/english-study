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
