// SOUL AI - Smart Library Assistant: AI assistant and live OPAC for libraries running SOUL
// Copyright (C) 2025-2026 Ashish Kumar Srivastava, Central Library, Chhatrapati Shahu Ji Maharaj University, Kanpur
// SPDX-License-Identifier: AGPL-3.0-or-later
//
// This program is free software: you can redistribute it and/or modify it under the terms of the
// GNU Affero General Public License as published by the Free Software Foundation, either version 3
// of the License, or (at your option) any later version. It is distributed WITHOUT ANY WARRANTY;
// see the LICENSE file for details.
/* CSJMU Central Library AI Assistant - front end */
(() => {
  const $ = (s) => document.querySelector(s);
  const chat = $("#chat"), chips = $("#chips"), form = $("#form"), input = $("#input");
  let sid = sessionStorage.getItem("lib_sid"); if (!sid) { sid = Math.random().toString(36).slice(2) + Date.now().toString(36); sessionStorage.setItem("lib_sid", sid); }
  const state = { lang: localStorage.getItem("lib_lang") || "en", token: sessionStorage.getItem("lib_token") || "", profile: null, sid };

  const T = {
    en: {
      welcome: "Namaste! 🙏 I am the official assistant of the **Central Library, CSJMU Kanpur**. I answer only from the library's website and its live library system. Ask me anything about the library, or search a book, e.g. *books on machine learning*, *books by Kotler*, *accession 150806*.",
      webBtn: "🌐 Search the web for this (unverified)", loginBtn: "🔐 Member login", placeholder: "Ask about the library, or search a book…",
      typing: "Assistant is typing…", loggedIn: "Logged in as", logout: "Logout", live: "Live library system", offline: "Offline catalogue",
      srcWebsite: "Source: Central Library website", srcLive: "Source: live library system (SOUL)", srcOffline: "Source: offline catalogue copy",
      copies: "copies", available: "available", issued: "issued", unknown: "availability unknown", location: "Location", accnos: "Accession numbers",
      acct: ["Title", "Acc. no.", "Issued", "Due", "Overdue (days)", "Est. fine (₹)"], noBooks: "No books are currently issued on your card.",
      welcomeBack: "Welcome back", excel: "⬇ Download Excel", staff: "Staff", staffOn: "Staff ✓", staffLogin: "🔐 Staff login"
    },
    hi: {
      welcome: "नमस्ते! 🙏 मैं **केंद्रीय पुस्तकालय, सीएसजेएमयू कानपुर** का आधिकारिक सहायक हूँ। मैं केवल पुस्तकालय की वेबसाइट और लाइव पुस्तकालय प्रणाली से उत्तर देता हूँ। पुस्तकालय के बारे में कुछ भी पूछें या किताब खोजें, जैसे *मशीन लर्निंग पर किताबें*, *books by Kotler*, *accession 150806*।",
      webBtn: "🌐 इसे वेब पर खोजें (असत्यापित)", loginBtn: "🔐 सदस्य लॉगिन", placeholder: "पुस्तकालय के बारे में पूछें या किताब खोजें…",
      typing: "सहायक लिख रहा है…", loggedIn: "लॉगिन:", logout: "लॉगआउट", live: "लाइव पुस्तकालय प्रणाली", offline: "ऑफ़लाइन कैटलॉग",
      srcWebsite: "स्रोत: केंद्रीय पुस्तकालय वेबसाइट", srcLive: "स्रोत: लाइव पुस्तकालय प्रणाली (SOUL)", srcOffline: "स्रोत: ऑफ़लाइन कैटलॉग प्रति",
      copies: "प्रतियाँ", available: "उपलब्ध", issued: "इश्यू", unknown: "उपलब्धता अज्ञात", location: "स्थान", accnos: "परिग्रहण संख्या",
      acct: ["शीर्षक", "परि. सं.", "इश्यू", "नियत तिथि", "विलंब (दिन)", "अनु. जुर्माना (₹)"], noBooks: "आपके कार्ड पर इस समय कोई पुस्तक इश्यू नहीं है।",
      welcomeBack: "स्वागत है", excel: "⬇ Excel डाउनलोड", staff: "स्टाफ", staffOn: "स्टाफ ✓", staffLogin: "🔐 स्टाफ लॉगिन"
    }
  };
  const t = (k) => T[state.lang][k];

  // ---------- tiny markdown -> html (bold, italic, links, lists, tables, line breaks) ----------
  const esc = (s) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  function inline(s) {
    s = esc(s);
    s = s.replace(/(https?:\/\/[^\s<)]+)/g, (u) => `<a href="${u}" target="_blank" rel="noopener">${u}</a>`);
    s = s.replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/(^|[^*])\*([^*]+)\*(?!\*)/g, "$1<em>$2</em>").replace(/_(.+?)_/g, "<em>$1</em>");
    return s;
  }
  function md(text) {
    const lines = (text || "").split("\n"); let html = "", list = false, table = [];
    const flushTable = () => {
      if (!table.length) return;
      const rows = table.filter((r) => !/^\|?\s*-{2,}/.test(r)).map((r) => r.replace(/^\||\|$/g, "").split("|").map((c) => c.trim()));
      html += "<table>" + rows.map((r, i) => "<tr>" + r.map((c) => (i ? `<td>${inline(c)}</td>` : `<th>${inline(c)}</th>`)).join("") + "</tr>").join("") + "</table>";
      table = [];
    };
    for (const raw of lines) {
      const l = raw.trimEnd();
      if (/^\|/.test(l.trim())) { table.push(l.trim()); continue; } else flushTable();
      if (/^\s*[-•]\s+/.test(l)) { if (!list) { html += "<ul>"; list = true; } html += `<li>${inline(l.replace(/^\s*[-•]\s+/, ""))}</li>`; continue; }
      if (list) { html += "</ul>"; list = false; }
      if (l.trim() === "") continue;
      html += `<p>${inline(l)}</p>`;
    }
    if (list) html += "</ul>"; flushTable();
    return html;
  }

  // ---------- rendering ----------
  function add(role, html) {
    const d = document.createElement("div"); d.className = "msg " + role; d.innerHTML = html; chat.appendChild(d);
    d.setAttribute("role", "article"); d.setAttribute("aria-label", role === "user" ? (state.lang === "hi" ? "आपका प्रश्न" : "Your question") : (state.lang === "hi" ? "सहायक का उत्तर" : "Assistant reply"));
    if (role === "bot") A11y.announce(d);
    chat.scrollTop = chat.scrollHeight; return d;
  }
  function typing(on) {
    let el = $("#typing");
    if (on && !el) { el = document.createElement("div"); el.id = "typing"; el.className = "typing"; el.setAttribute("role", "status"); el.textContent = t("typing"); chat.appendChild(el); chat.scrollTop = chat.scrollHeight; }
    if (!on && el) el.remove();
  }
  function bookCard(b, live) {
    let pill;
    if (live && b.available !== null) pill = b.available > 0 ? `<span class="pill ok">✔ ${b.available}/${b.copies} ${t("available")}</span>` : `<span class="pill no">✖ 0/${b.copies} ${t("available")}</span>`;
    else pill = `<span class="pill na">${b.copies} ${t("copies")} · ${t("unknown")}</span>`;
    const loc = b.locations && b.locations.length ? `<span class="pill">📍 ${esc(b.locations.join(", "))}</span>` : "";
    const cls = b.classno ? `<span class="pill">🔢 ${esc(b.classno)}</span>` : "";
    const sub = b.subject ? `<span class="pill">🏷 ${esc(b.subject)}</span>` : "";
    let det = "";
    if (b.copy_status && b.copy_status.length) det = b.copy_status.map((c) => `${esc(c.accno)} – ${esc(c.status)}${c.location ? " (" + esc(c.location) + ")" : ""}`).join("<br>");
    else if (b.accnos && b.accnos.length) det = esc(b.accnos.join(", "));
    return `<div class="book"><div class="t">${esc(b.title)}</div><div class="a">${esc(b.author || "")}</div>
      <div class="m">${pill}${cls}${loc}${sub}</div>
      ${det ? `<details><summary>${t("accnos")}</summary><div class="copies">${det}</div></details>` : ""}</div>`;
  }
  function accountTable(a) {
    if (!a.issued.length) return `<p>${t("noBooks")}</p>`;
    const h = t("acct");
    return `<div class="acct"><table><tr>${h.map((x) => `<th scope="col">${x}</th>`).join("")}</tr>` +
      a.issued.map((b) => `<tr class="${b.overdue_days > 0 ? "late" : ""}"><td>${esc(b.title)}</td><td>${esc(b.accno)}</td><td>${b.issued_on}</td><td>${b.due_on}</td><td>${b.overdue_days}</td><td>${b.estimated_fine}</td></tr>`).join("") + "</table></div>";
  }
  function dataTable(t) {
    const numCol = t.columns.map((_, i) => t.rows.every((r) => r[i] === null || r[i] === "" || typeof r[i] === "number"));
    const plain = t.columns.map((c) => /year|month|acc|no$|_no|id$|slip|code|member/i.test(String(c)));
    const lateIdx = t.columns.findIndex((c) => /overdue/i.test(c));
    return `<div class="dt" role="region" aria-label="${state.lang === "hi" ? "तालिका" : "Data table"}" tabindex="0"><table><thead><tr>${t.columns.map((c) => `<th scope="col">${esc(String(c).replace(/_/g, " "))}</th>`).join("")}</tr></thead><tbody>` +
      t.rows.map((r) => `<tr class="${lateIdx >= 0 && r[lateIdx] > 0 ? "late" : ""}">${r.map((v, i) => `<td class="${numCol[i] ? "num" : ""}">${v === null || v === undefined ? "" : esc(typeof v === "number" && !plain[i] ? v.toLocaleString("en-IN") : String(v))}</td>`).join("")}</tr>`).join("") +
      `</tbody></table></div>`;
  }
  function renderBot(r) {
    let html = md(r.reply);
    if (r.table && r.table.rows && r.table.rows.length) {
      html += dataTable(r.table);
      if (r.exportable) html += `<a class="exp" href="/api/export/last?session_id=${encodeURIComponent(state.sid)}" target="_blank">${t("excel")} (${r.table.rows.length})</a>`;
    }
    if (r.books && r.books.length) html += `<div class="books">${r.books.map((b) => bookCard(b, r.live)).join("")}</div>`;
    if (r.web && r.web.length) html += `<div class="webres">${r.web.map((w) => `<a href="${w.url}" target="_blank" rel="noopener"><b>${esc(w.title)}</b>${esc(w.snippet || "")}<br><small>${esc(w.url)}</small></a>`).join("")}</div>`;
    if (r.account) html += accountTable(r.account);
    // source line
    if (r.intent.startsWith("kb:") && r.sources && r.sources.length) html += `<div class="src">${t("srcWebsite")} · <a href="${r.sources[0]}" target="_blank" rel="noopener">${r.sources[0].replace("https://csjmu.ac.in/centrallibrary", "")||"/"}</a></div>`;
    else if (r.intent === "opac" || r.intent === "member") html += `<div class="src ${r.live ? "live" : ""}">${r.live ? t("srcLive") : t("srcOffline")}</div>`;
    else if (r.intent === "web") html += `<div class="src web">${state.lang === "hi" ? "स्रोत: खुला वेब – पुस्तकालय द्वारा सत्यापित नहीं" : "Source: open web – not verified by the library"}</div>`;
    add("bot", html);
    // chips
    chips.innerHTML = "";
    (r.suggestions || []).forEach((s) => chip(s.label, () => (s.text === "__staff_login__" ? openStaff() : send(s.text))));
    if (r.offer_web && r.web_query) chip(t("webBtn"), () => send(r.web_query, "web"), "web");
    if (r.need_login) chip(t("loginBtn"), openLogin, "login");
  }
  function chip(label, fn, cls = "") { const b = document.createElement("button"); b.type = "button"; b.className = "chip " + cls; b.textContent = label; b.onclick = fn; chips.appendChild(b); }
  A11y.roving(chips);

  // ---------- network ----------
  async function send(text, mode) {
    text = (text || "").trim(); if (!text) return;
    add("user", esc(text)); input.value = ""; chips.innerHTML = ""; typing(true);
    try {
      const res = await fetch("/api/chat", { method: "POST", headers: { "Content-Type": "application/json", "X-Member-Token": state.token },
        body: JSON.stringify({ message: text, lang: state.lang, mode: mode || null, session_id: state.sid }) });
      const r = await res.json(); typing(false); renderBot(r);
    } catch (e) { typing(false); add("bot", "<p>⚠️ Could not reach the assistant server. Please check your connection.</p>"); }
  }
  async function health() {
    try {
      const h = await (await fetch("/api/health")).json(); const s = $("#status");
      s.className = "status " + (h.soul_db === "connected" ? "live" : "off");
      s.querySelector("b").textContent = h.soul_db === "connected" ? t("live") : t("offline");
    } catch (e) {}
  }
  async function topics() {
    try {
      const d = await (await fetch("/api/topics")).json();
      const pick = ["timings", "borrow_limits", "membership", "eresources", "remote_access", "fines", "opac_help", "my_account"];
      chips.innerHTML = "";
      d.topics.filter((x) => pick.includes(x.id)).sort((a, b) => pick.indexOf(a.id) - pick.indexOf(b.id)).forEach((x) => chip(state.lang === "hi" ? x.topic_hi : x.topic, () => send(state.lang === "hi" ? x.topic_hi : x.topic)));
    } catch (e) {}
  }

  // ---------- member / staff login (shared widget) ----------
  const modal = $("#modal");
  let loginWidget = null;
  function onLogin(token, profile) {
    state.token = token; state.profile = profile; sessionStorage.setItem("lib_token", token); closeLogin(); setLoginUI();
    if (profile.role === "staff") {
      add("bot", md(state.lang === "hi" ? "स्टाफ मोड चालू। उदाहरण: *overdue list*, *top readers this year*, *department wise issues last month*, *who has 163824*, *report no dues*।" :
        "Staff mode on. Try: *overdue list*, *top readers this year*, *department wise issues last month*, *who has 163824*, *report no dues*."));
    } else {
      add("bot", md((state.lang === "hi" ? `${t("welcomeBack")}, **${profile.name}**! ` : `${t("welcomeBack")}, **${profile.name}**! `) +
        (state.lang === "hi" ? "अपनी पूरी जानकारी एक जगह देखने के लिए ऊपर **📚 मेरा पुस्तकालय** दबाएँ।" : "Press **📚 My Library** above to see everything about your account at a glance.")));
      send(state.lang === "hi" ? "मेरी इश्यू किताबें" : "my issued books");
    }
  }
  let lastFocus = null;
  function openLogin() {
    lastFocus = document.activeElement; modal.hidden = false;
    loginWidget = LibLogin.mount($("#loginBox"), { lang: state.lang, onSuccess: onLogin });
    const f = modal.querySelector("input"); if (f) f.focus();
  }
  function closeLogin() { modal.hidden = true; A11y.stop(); if (lastFocus && lastFocus.focus) lastFocus.focus(); }
  A11y.modalKeys(modal, closeLogin);
  const openStaff = openLogin;
  $("#loginBtn").onclick = () => { if (state.token) logout(); else openLogin(); };
  $("#loginCancel").onclick = closeLogin;
  async function logout() { await fetch("/api/logout", { method: "POST", headers: { "X-Member-Token": state.token } }); state.token = ""; state.profile = null; sessionStorage.removeItem("lib_token"); setLoginUI(); }
  $("#staffBtn").onclick = () => { if (state.profile && state.profile.role === "staff") logout(); else openLogin(); };
  function setLoginUI() {
    const isStaff = state.profile && state.profile.role === "staff";
    $("#staffBtn").textContent = isStaff ? t("staffOn") : t("staff"); $("#staffBtn").classList.toggle("on", !!isStaff);
    $("#loginBtn").textContent = (state.token && !isStaff) ? (state.profile ? `${state.profile.name.split(" ")[0]} · ${t("logout")}` : t("logout")) : t("loginBtn").replace("🔐 ", "");
    $("#loginBtn").style.display = isStaff ? "none" : "";
    $("#myLibBtn").textContent = isStaff ? "🛠 Staff & Admin" : (state.lang === "hi" ? "📚 मेरा पुस्तकालय" : "📚 My Library");
    $("#myLibBtn").href = isStaff ? "/admin" : "/me";
  }

  // ---------- language ----------
  document.querySelectorAll(".lang button").forEach((b) => (b.onclick = () => { state.lang = b.dataset.lang; localStorage.setItem("lib_lang", state.lang); applyLang(); }));
  function applyLang() {
    document.querySelectorAll(".lang button").forEach((b) => { b.classList.toggle("on", b.dataset.lang === state.lang); b.setAttribute("aria-pressed", String(b.dataset.lang === state.lang)); });
    document.documentElement.lang = state.lang;
    input.placeholder = t("placeholder"); setLoginUI(); health();
    if (!chat.children.length) { add("bot", md(t("welcome"))); } else { add("bot", md(t("welcome"))); }
    topics();
  }

  form.onsubmit = (e) => { e.preventDefault(); send(input.value); input.focus(); };
  A11y.skipLink("chat");
  A11y.toolbar($("#a11ySlot"));
  $("#micSlot").appendChild(A11y.micButton((text, final) => { input.value = text; if (final) send(text); }));
  applyLang();
  const preset = new URLSearchParams(location.search).get("q");   // /?q=membership from the portal page asks it straight away
  if (preset) setTimeout(() => send(preset), 400);
  if (state.token) fetch("/api/whoami", { headers: { "X-Member-Token": state.token } }).then((r) => r.json()).then((a) => { if (a && a.profile) { state.profile = a.profile; } else { state.token = ""; sessionStorage.removeItem("lib_token"); } setLoginUI(); });
})();
