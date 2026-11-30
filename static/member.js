// SOUL AI - Smart Library Assistant: AI assistant and live OPAC for libraries running SOUL
// Copyright (C) 2025-2026 Ashish Kumar Srivastava, Central Library, Chhatrapati Shahu Ji Maharaj University, Kanpur
// SPDX-License-Identifier: AGPL-3.0-or-later
//
// This program is free software: you can redistribute it and/or modify it under the terms of the
// GNU Affero General Public License as published by the Free Software Foundation, either version 3
// of the License, or (at your option) any later version. It is distributed WITHOUT ANY WARRANTY;
// see the LICENSE file for details.
/* My Library: member dashboard (members see their own account; staff can look up any member). */
(() => {
  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const LIMITS = { student: [4, 30], faculty: [6, 90], officer: [4, 30], staff: [2, 30] };
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const fmt = (iso) => { if (!iso) return "—"; const [y, m, d] = iso.split("-"); return `${d}-${MON[+m - 1]}-${y}`; };
  const rs = (n) => "₹" + Number(n || 0).toLocaleString("en-IN", { maximumFractionDigits: 0 });
  let token = sessionStorage.getItem("lib_token") || "";
  let who = null, data = null;

  const api = async (url, opts = {}) => {
    const res = await fetch(url, { ...opts, headers: { "Content-Type": "application/json", "X-Member-Token": token, ...(opts.headers || {}) } });
    let body = {}; try { body = await res.json(); } catch (e) { /* ignore */ }
    return { status: res.status, body };
  };
  const show = (id, on) => ($(id).hidden = !on);
  function notice(text, bad) { const m = $("#msg"); m.textContent = text || ""; m.className = "notice" + (bad ? " bad" : ""); m.hidden = !text; }

  // ---------------- auth ----------------
  async function init() {
    if (token) {
      const r = await api("/api/whoami");
      who = r.body && r.body.profile;
      if (!who) { token = ""; sessionStorage.removeItem("lib_token"); }
    }
    route();
  }
  function route() {
    show("#logoutBtn", !!who); show("#printBtn", false);
    show("#loginView", !who); show("#searchView", !!who && who.role === "staff"); show("#dash", false);
    if (!who) {
      $("#pageTitle").textContent = "My Library · मेरा पुस्तकालय";
      widget = LibLogin.mount($("#loginBox"), { lang: localStorage.getItem("lib_lang") || "en", onSuccess: onLogin });
      return;
    }
    if (who.role === "staff") {
      $("#pageTitle").textContent = "Member lookup · Staff";
      const mem = new URLSearchParams(location.search).get("mem");
      if (mem) load(mem);
    } else load();
  }
  function onLogin(tok, profile) { token = tok; sessionStorage.setItem("lib_token", token); who = profile; route(); }
  let widget = null;
  $("#logoutBtn").onclick = async () => {
    await api("/api/logout", { method: "POST" }); token = ""; who = null; data = null; sessionStorage.removeItem("lib_token");
    history.replaceState(null, "", "/me"); notice(""); route();
  };
  $("#printBtn").onclick = () => window.print();

  // ---------------- staff search ----------------
  $("#searchForm").onsubmit = async (e) => {
    e.preventDefault();
    const q = $("#searchQ").value.trim(); if (q.length < 2) return;
    $("#searchOut").innerHTML = '<p class="muted">Searching…</p>';
    const r = await api("/api/staff/members?q=" + encodeURIComponent(q));
    const rows = (r.body && r.body.results) || [];
    if (r.status !== 200) { $("#searchOut").innerHTML = `<p class="err">${esc(r.body.error || "Search failed")}</p>`; return; }
    if (!rows.length) { $("#searchOut").innerHTML = '<p class="muted">No member found.</p>'; return; }
    if (rows.length === 1) { $("#searchOut").innerHTML = ""; return load(rows[0].mem_cd); }
    $("#searchOut").innerHTML = `<p class="muted" style="margin-bottom:8px">${rows.length} matches${rows.length >= 60 ? " (first 60 shown, refine the name)" : ""}. Click a row to open.</p>
      <div class="tbl"><table><tr><th scope="col">Member ID</th><th scope="col">Name</th><th scope="col">Program</th><th scope="col">Branch</th><th scope="col">Category</th></tr>
      ${rows.map((m) => `<tr class="click" data-mem="${esc(m.mem_cd)}"><td class="mono">${esc(m.mem_id || m.mem_cd)}</td><td><b>${esc(m.name)}</b></td><td>${esc(m.program)}</td><td>${esc(m.branch)}</td><td>${esc(m.category)}</td></tr>`).join("")}
      </table></div>`;
    $("#searchOut").querySelectorAll("tr.click").forEach((tr) => (tr.onclick = () => load(tr.dataset.mem)));
  };

  // ---------------- dashboard ----------------
  async function load(mem) {
    notice(""); show("#dash", false); show("#loading", true);
    const r = await api("/api/member/dashboard" + (mem ? "?mem=" + encodeURIComponent(mem) : ""));
    show("#loading", false);
    if (r.status === 401) { who = null; token = ""; sessionStorage.removeItem("lib_token"); notice("Your session has expired. Please log in again.", true); return route(); }
    if (r.status !== 200) return notice(r.body.error || "Could not load the account.", true);
    data = r.body;
    if (mem) history.replaceState(null, "", "/me?mem=" + encodeURIComponent(mem));
    render(); show("#dash", true); show("#printBtn", true);
    if (mem) $("#dash").scrollIntoView({ behavior: "smooth", block: "start" });
  }

  // ---- personal welcome: greeting, days since last visit, dues, new books in the member's subject (spoken) ----
  let welcomeText = "", welcomeLang = "en";
  async function loadWelcome() {
    const hi = (localStorage.getItem("lib_lang") || "en").startsWith("hi");
    const box = $("#welcome"); if (!box) return;
    box.hidden = true; box.innerHTML = "";
    let w;
    try {
      const q = new URLSearchParams(location.search).get("mem");
      const r = await api(`/api/member/welcome?lang=${hi ? "hi" : "en"}${q ? "&mem=" + encodeURIComponent(q) : ""}`);
      if (r.status !== 200) return; w = r.body;
    } catch { return; }
    if (!w || !w.text) return;
    welcomeText = w.text; welcomeLang = w.lang;
    const muted = localStorage.getItem("lib_welcome_mute") === "1";
    const arrivals = w.arrivals && w.arrivals.count ? `<div class="wc-arrivals"><b>${hi ? "आपके विषय में नई पुस्तकें" : "New in your subject"} (${esc(w.arrivals.subject)})</b>
        <ul>${w.arrivals.items.map((it) => `<li>${esc(it.title)}${it.author ? ` <span class="muted">— ${esc(it.author)}</span>` : ""} <span class="muted">· Acc. ${esc(it.accno)}</span></li>`).join("")}</ul></div>` : "";
    box.innerHTML = `<div class="wc-text">${w.lines.slice(0, w.arrivals && w.arrivals.count ? -(w.arrivals.items.length + 2) : -1).map(esc).join(" ")}</div>${arrivals}
      <div class="read-row">
        <button type="button" class="btn" id="wcPlay">🔊 ${hi ? "फिर से सुनें" : "Listen"}</button>
        <button type="button" class="btn" id="wcStop">⏹ ${hi ? "रोकें" : "Stop"}</button>
        <button type="button" class="btn" id="wcMute" aria-pressed="${muted}">${muted ? (hi ? "🔔 स्वतः सुनाना चालू करें" : "🔔 Read automatically") : (hi ? "🔕 स्वतः न सुनाएँ" : "🔕 Don't read automatically")}</button>
      </div>`;
    box.hidden = false;
    $("#wcPlay").onclick = () => window.A11y && A11y.speak(welcomeText, welcomeLang);
    $("#wcStop").onclick = () => window.A11y && A11y.stop();
    $("#wcMute").onclick = () => { const m = localStorage.getItem("lib_welcome_mute") === "1"; localStorage.setItem("lib_welcome_mute", m ? "0" : "1"); if (!m && window.A11y) A11y.stop(); loadWelcome(); };
    const kiosk = new URLSearchParams(location.search).get("kiosk") === "1";
    const firstTime = !sessionStorage.getItem("lib_welcomed_" + (w.name || ""));
    sessionStorage.setItem("lib_welcomed_" + (w.name || ""), "1");
    if (window.Talk) {
      // two-way voice conversation: auto-starts (with the greeting) in kiosk mode, otherwise on the "Talk to me" button
      Talk.mount(box, { data, welcome: w, greeting: kiosk && firstTime && !muted ? welcomeText : "", lang: welcomeLang,
        token, memId: data.profile.mem_id, kiosk: kiosk && firstTime && !muted });
      if (kiosk && firstTime && !muted) return;           // Talk speaks the greeting itself, then listens
    }
    if (!muted && window.A11y && firstTime) setTimeout(() => A11y.speak(welcomeText, welcomeLang), 600);
  }

  function render() {
    const p = data.profile, s = data.summary, kind = p.category_kind || "student", [limit, days] = LIMITS[kind] || LIMITS.student;
    // profile
    const initials = p.name.split(/\s+/).filter(Boolean).map((w) => w[0]).slice(0, 2).join("").toUpperCase();
    const left = p.valid_days_left;
    const vcls = left == null ? "" : left < 0 ? "bad" : left < 60 ? "warn" : "";
    const vpct = left == null ? 0 : Math.max(3, Math.min(100, (left / 365) * 100));
    const rows = [["Program", p.program], ["Branch", p.branch], ["Department", p.department], ["Email", p.email], ["Mobile", p.mobile],
      ["Member since", fmt(p.registered)]].filter((r) => r[1]);
    $("#profile").innerHTML = `
      <div class="pf-head">
        ${p.photo ? `<img class="avatar" src="${p.photo}" alt="">` : `<div class="avatar">${esc(initials)}</div>`}
        <div><div class="pf-name">${esc(p.name)}</div><div class="pf-id">${esc(p.mem_id)}${p.mem_cd && p.mem_cd !== p.mem_id ? " · code " + esc(p.mem_cd) : ""}</div>
        <span class="tag">${esc(p.course_type || kind)}</span></div>
      </div>
      <dl class="pf-list">${rows.map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join("")}</dl>
      <div class="validity"><div class="row"><span>Membership valid till <b>${fmt(p.valid_upto)}</b></span>
        <b class="${left < 0 ? "c-bad" : left < 60 ? "c-warn" : "c-ok"}">${left == null ? "" : left < 0 ? "Expired" : left + " days left"}</b></div>
        <div class="meter ${vcls}"><i style="width:${vpct}%"></i></div></div>
      ${data.staff_view ? '<p class="muted">Staff view: full contact details shown.</p>' : ""}`;

    // alerts
    const al = [];
    if (s.overdue_now) al.push(["bad", `⚠ ${s.overdue_now} book${s.overdue_now > 1 ? "s are" : " is"} overdue. Estimated fine so far ${rs(s.est_overdue_fine)}. Please return at the circulation counter.`]);
    if (s.dues_total > 0) al.push(["warn", `₹ Dues of ${rs(s.dues_total)} are recorded on your account.`]);
    if (left != null && left < 0) al.push(["bad", "Your library membership has expired. Please renew it at the library."]);
    else if (left != null && left < 30) al.push(["warn", `Your membership expires in ${left} days (${fmt(p.valid_upto)}).`]);
    if (!s.overdue_now && !s.dues_total && (left == null || left >= 30)) al.push(["ok", "✓ All clear: nothing overdue and no dues."]);
    $("#alerts").innerHTML = al.map(([c, t]) => `<div class="alert ${c}">${esc(t)}</div>`).join("");
    loadWelcome();

    // KPIs
    const k = (cls, l, v, sub) => `<div class="kpi ${cls}"><div class="l">${l}</div><div class="v">${v}</div><div class="s">${sub || ""}</div></div>`;
    $("#kpis").innerHTML = [
      k(s.issued_now >= limit ? "warn" : "", "Books with me", `${s.issued_now}<small class="kpi-of"> / ${limit}</small>`, `${Math.max(0, limit - s.issued_now)} more allowed`),
      k(s.overdue_now ? "bad" : "ok", "Overdue", s.overdue_now, s.overdue_now ? "est. fine " + rs(s.est_overdue_fine) : "none"),
      k("gold", "Next due date", s.next_due ? fmt(s.next_due).slice(0, 6) : "—", s.next_due ? fmt(s.next_due) : "no book due"),
      k(s.dues_total ? "warn" : "ok", "Dues payable", rs(s.dues_total), `fines paid till date ${rs(s.fines_paid)}`),
      k("", "Total borrowed", s.total_borrowed.toLocaleString("en-IN"), "books since joining"),
      k("", "Visits this month", s.visits_this_month, `${s.visits_total} recorded · last ${s.last_visit ? fmt(s.last_visit) : "—"}`),
      k("", "Avg time in library", s.avg_visit_minutes == null ? "—" : (s.avg_visit_minutes >= 60 ? `${Math.floor(s.avg_visit_minutes / 60)}h ${s.avg_visit_minutes % 60}m` : s.avg_visit_minutes + " min"), "per visit"),
      k(s.on_time_rate == null ? "" : s.on_time_rate >= 80 ? "ok" : "warn", "Returned on time", s.on_time_rate == null ? "—" : s.on_time_rate + "%", "of returned books"),
    ].join("");

    // current books
    $("#loanNote").textContent = `Limit ${limit} books · ${days} days`;
    $("#current").innerHTML = data.current.length ? data.current.map((b) => {
      const span = b.issued && b.due ? Math.max(1, (new Date(b.due) - new Date(b.issued)) / 864e5) : days;
      const used = b.issued ? (Date.now() - new Date(b.issued)) / 864e5 : 0;
      const pct = Math.max(3, Math.min(100, (used / span) * 100));
      const pill = b.overdue_days > 0 ? `<span class="pill bad">${b.overdue_days} days overdue</span>`
        : b.days_left != null && b.days_left <= 3 ? `<span class="pill warn">${b.days_left === 0 ? "Due today" : "Due in " + b.days_left + " d"}</span>`
        : `<span class="pill ok">${b.days_left != null ? b.days_left + " days left" : "Issued"}</span>`;
      return `<div class="book"><div class="ic">📘</div><div class="b"><div class="t">${esc(b.title || "(title not available)")}</div>
        <div class="m">Acc. no. <b>${esc(b.accno)}</b> · issued ${fmt(b.issued)} · due <b>${fmt(b.due)}</b>${b.est_fine ? ` · est. fine <b class="c-bad">${rs(b.est_fine)}</b>` : ""}</div>
        <div class="meter ${b.overdue_days > 0 ? "bad" : b.days_left != null && b.days_left <= 3 ? "warn" : ""}"><i style="width:${pct}%"></i></div></div>${pill}</div>`;
    }).join("") : '<div class="empty">No book is issued to you right now.</div>';

    // money
    const fined = data.fined || [];
    $("#money").innerHTML = `
      <div class="money-row"><span>Estimated fine on overdue books</span><b class="${s.est_overdue_fine ? "c-bad" : ""}">${rs(s.est_overdue_fine)}</b></div>
      <div class="money-row"><span>Dues recorded (t_memdue)</span><b>${rs(s.dues_total)}</b></div>
      <div class="money-row total"><span><b>Payable now (approx.)</b></span><b>${rs(s.est_overdue_fine + s.dues_total)}</b></div>
      <div class="money-row"><span>Fines paid till date</span><b>${rs(s.fines_paid)}</b></div>
      ${data.dues.length ? `<div class="sub">Dues slips</div><div class="tbl"><table><tr><th scope="col">Slip no.</th><th scope="col">Date</th><th scope="col">Amount</th></tr>
        ${data.dues.map((d) => `<tr><td class="mono">${esc(d.slip)}</td><td class="d">${fmt(d.date)}</td><td class="n">${rs(d.amount)}</td></tr>`).join("")}</table></div>` : ""}
      ${fined.length ? `<div class="sub">Books returned late (${fined.length})</div><div class="tbl" style="max-height:200px"><table><tr><th scope="col">Acc. no.</th><th scope="col">Title</th><th scope="col">Fine</th><th scope="col">Slip</th></tr>
        ${fined.map((h) => `<tr><td class="mono">${esc(h.accno)}</td><td>${esc(h.title)}</td><td class="n">${rs(h.fine)}</td><td class="mono">${esc(h.slip)}</td></tr>`).join("")}</table></div>` : ""}
      <div class="rule"><b>Fine rule:</b> ${esc(data.fine_rule)} The estimate counts from the due date; the counter's receipt is final.</div>`;

    // charts
    const yrs = Object.entries(data.per_year || {}).slice(-10), ymax = Math.max(1, ...yrs.map(([, n]) => n));
    $("#years").innerHTML = yrs.length ? yrs.map(([y, n]) => `<div class="c"><i style="height:${(n / ymax) * 100}%"><b>${n}</b></i><span>${y}</span></div>`).join("")
      : '<div class="empty" style="width:100%">No borrowing yet.</div>';
    const subs = data.subjects || [], smax = Math.max(1, ...subs.map((x) => x.count));
    $("#subjects").innerHTML = subs.length ? subs.map((x) => `<div class="r"><span title="${esc(x.subject)}">${esc(x.subject)}</span><div><i style="width:${(x.count / smax) * 100}%"></i></div><b>${x.count}</b></div>`).join("")
      : '<div class="empty">Subjects appear here once you borrow catalogued books.</div>';

    // history filters
    const years = [...new Set(data.history.map((h) => h.issued.slice(0, 4)).filter(Boolean))].sort().reverse();
    $("#hYear").innerHTML = '<option value="">All years</option>' + years.map((y) => `<option>${y}</option>`).join("");
    $("#hQ").value = ""; $("#hFined").checked = false; $("#vFrom").value = ""; $("#vTo").value = "";
    $("#nHist").textContent = data.history.length; $("#nVis").textContent = data.visits.length;
    drawHistory(); drawVisits();
    $("#foot").textContent = `Live from SOUL · as of ${data.as_of}. Contact the circulation counter for any correction.`;
  }

  function histRows() {
    const q = $("#hQ").value.trim().toLowerCase(), y = $("#hYear").value, f = $("#hFined").checked;
    return data.history.filter((h) => (!q || h.title.toLowerCase().includes(q) || h.accno.includes(q)) && (!y || h.issued.startsWith(y)) && (!f || h.fine > 0));
  }
  function drawHistory() {
    const rows = histRows();
    $("#hTable").innerHTML = `<tr><th scope="col">#</th><th scope="col">Acc. no.</th><th scope="col">Title</th><th scope="col">Issued</th><th scope="col">Due</th><th scope="col">Returned</th><th scope="col">Fine</th><th scope="col">Fine slip</th></tr>` +
      (rows.length ? rows.map((h, i) => {
        const late = h.returned && h.due && h.returned > h.due;
        return `<tr class="${late ? "late" : ""}"><td class="n">${i + 1}</td><td class="mono">${esc(h.accno)}</td><td>${esc(h.title)}</td><td class="d">${fmt(h.issued)}</td><td class="d">${fmt(h.due)}</td>
          <td class="d">${h.returned ? fmt(h.returned) : '<span class="pill warn">with member</span>'}</td><td class="n">${h.fine ? rs(h.fine) : ""}</td><td class="mono">${esc(h.slip)}</td></tr>`;
      }).join("") : '<tr><td colspan="8" class="empty">No matching books.</td></tr>');
  }
  function visRows() {
    const a = $("#vFrom").value, b = $("#vTo").value;
    return data.visits.filter((v) => (!a || v.date >= a) && (!b || v.date <= b));
  }
  function drawVisits() {
    const rows = visRows(), mins = rows.map((v) => v.minutes).filter((m) => m != null);
    const tot = mins.reduce((x, y) => x + y, 0);
    $("#vSum").textContent = `${rows.length} visits · ${new Set(rows.map((v) => v.date)).size} days · ${Math.round(tot / 60)} h in library`;
    $("#vTable").innerHTML = `<tr><th scope="col">Date</th><th scope="col">Visit ID</th><th scope="col">In</th><th scope="col">Out</th><th scope="col">Duration</th></tr>` +
      (rows.length ? rows.map((v) => `<tr><td class="d">${fmt(v.date)}</td><td class="mono">${esc(v.id)}</td><td class="d">${esc(v.in)}</td><td class="d">${v.out ? esc(v.out) : '<span class="pill warn">no OUT</span>'}</td>
        <td class="n">${v.minutes == null ? "" : v.minutes >= 60 ? `${Math.floor(v.minutes / 60)}h ${v.minutes % 60}m` : v.minutes + " min"}</td></tr>`).join("")
        : '<tr><td colspan="5" class="empty">No visits in this period.</td></tr>');
  }
  ["#hQ", "#hYear", "#hFined"].forEach((id) => $(id).addEventListener("input", drawHistory));
  ["#vFrom", "#vTo"].forEach((id) => $(id).addEventListener("input", drawVisits));
  $("#vClear").onclick = () => { $("#vFrom").value = ""; $("#vTo").value = ""; drawVisits(); };
  document.querySelectorAll(".tab").forEach((t) => { t.setAttribute("role", "tab"); t.setAttribute("aria-selected", t.classList.contains("on") ? "true" : "false"); t.setAttribute("aria-controls", "tab-" + t.dataset.tab); });
  document.querySelectorAll(".tabpane").forEach((p) => p.setAttribute("role", "tabpanel"));
  document.querySelectorAll(".tab").forEach((t) => (t.onclick = () => {
    document.querySelectorAll(".tab").forEach((x) => { x.classList.toggle("on", x === t); x.setAttribute("aria-selected", String(x === t)); });
    show("#tab-history", t.dataset.tab === "history"); show("#tab-visits", t.dataset.tab === "visits");
  }));
  A11y.roving(document.querySelector(".tabs"));

  function csv(name, head, rows) {
    const q = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
    const blob = new Blob(["﻿" + [head, ...rows].map((r) => r.map(q).join(",")).join("\r\n")], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = `${name}_${data.profile.mem_id}.csv`; a.click(); URL.revokeObjectURL(a.href);
  }
  $("#hCsv").onclick = () => csv("borrowing_history", ["Acc no", "Title", "Issued", "Due", "Returned", "Fine", "Fine slip"], histRows().map((h) => [h.accno, h.title, h.issued, h.due, h.returned, h.fine || "", h.slip]));
  $("#vCsv").onclick = () => csv("library_visits", ["Date", "Visit ID", "In", "Out", "Minutes"], visRows().map((v) => [v.date, v.id, v.in, v.out, v.minutes ?? ""]));

  init();
})();
