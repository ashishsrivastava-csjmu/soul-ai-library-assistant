// SOUL AI - Smart Library Assistant: AI assistant and live OPAC for libraries running SOUL
// Copyright (C) 2025-2026 Ashish Kumar Srivastava, Central Library, Chhatrapati Shahu Ji Maharaj University, Kanpur
// SPDX-License-Identifier: AGPL-3.0-or-later
//
// This program is free software: you can redistribute it and/or modify it under the terms of the
// GNU Affero General Public License as published by the Free Software Foundation, either version 3
// of the License, or (at your option) any later version. It is distributed WITHOUT ANY WARRANTY;
// see the LICENSE file for details.
/* Staff & Admin page: member search / view / edit (admin), data-quality lists, staff accounts (admin). */
(() => {
  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const fmt = (iso) => { if (!iso) return "—"; const [y, m, d] = iso.split("-"); return `${d}-${MON[+m - 1]}-${y}`; };
  const dmy = (iso) => { if (!iso) return ""; const [y, m, d] = iso.split("-"); return `${d}-${m}-${y}`; };
  let token = sessionStorage.getItem("lib_token") || "", who = null, canEdit = false;
  const api = async (url, opts = {}) => {
    const r = await fetch(url, { ...opts, headers: { "Content-Type": "application/json", "X-Member-Token": token, ...(opts.headers || {}) } });
    let b = {}; try { b = await r.json(); } catch (e) {} return { status: r.status, body: b };
  };
  const show = (id, on) => ($(id).hidden = !on);
  const notice = (t, bad) => { const m = $("#msg"); m.textContent = t || ""; m.className = "notice" + (bad ? " bad" : ""); m.hidden = !t; };

  async function init() {
    if (token) { const r = await api("/api/whoami"); who = r.body && r.body.profile; if (!who) { token = ""; sessionStorage.removeItem("lib_token"); } }
    route();
  }
  function route() {
    const staff = who && who.role === "staff";
    show("#loginView", !staff); show("#app", !!staff); show("#logoutBtn", !!who); show("#whoami", !!staff);
    if (who && who.role === "member") { notice("You are logged in as a member. This page is for library staff; please log out and log in as staff.", true); }
    if (!staff) { LibLogin.mount($("#loginBox"), { lang: localStorage.getItem("lib_lang") || "en", onSuccess: (t, p) => { token = t; sessionStorage.setItem("lib_token", t); who = p; notice(""); route(); } }); return; }
    const role = who.staff_role || "admin";
    $("#whoami").textContent = `${who.name} · ${role}`;
    const admin = role === "admin";
    show("#tabStaff", admin); show("#tabLog", admin);
    canEdit = admin;
    if (admin) { loadStaff(); }
  }
  $("#logoutBtn").onclick = async () => { await api("/api/logout", { method: "POST" }); token = ""; who = null; sessionStorage.removeItem("lib_token"); route(); };
  document.querySelectorAll(".tab").forEach((t) => { t.setAttribute("role", "tab"); t.setAttribute("aria-selected", t.classList.contains("on") ? "true" : "false"); t.setAttribute("aria-controls", "tab-" + t.dataset.tab); });
  document.querySelectorAll(".tabpane").forEach((p) => p.setAttribute("role", "tabpanel"));
  A11y.roving(document.querySelector(".tabs"));
  document.querySelectorAll(".tab").forEach((t) => (t.onclick = () => {
    document.querySelectorAll(".tab").forEach((x) => { x.classList.toggle("on", x === t); x.setAttribute("aria-selected", String(x === t)); });
    document.querySelectorAll(".tabpane").forEach((p) => (p.hidden = p.id !== "tab-" + t.dataset.tab));
    if (t.dataset.tab === "log") loadLog();
  }));

  // ---------- members ----------
  const probs = (m) => m.problems.length ? m.problems.map((p) => `<span class="prob">${esc(p)}</span>`).join("") : '<span class="prob ok">ok</span>';
  $("#sForm").onsubmit = async (e) => {
    e.preventDefault();
    $("#sOut").innerHTML = '<p class="muted">Searching…</p>';
    const r = await api(`/api/admin/members?q=${encodeURIComponent($("#sQ").value.trim())}&field=${$("#sField").value}&status=${$("#sStatus").value}`);
    if (r.status !== 200) { $("#sOut").innerHTML = `<p class="err">${esc(r.body.error || "Search failed")}</p>`; return; }
    canEdit = !!r.body.can_edit; const rows = r.body.results || [];
    if (!rows.length) { $("#sOut").innerHTML = '<p class="muted">No member found.</p>'; return; }
    $("#sOut").innerHTML = `<p class="muted" style="margin:8px 0">${rows.length} match${rows.length > 1 ? "es" : ""}${rows.length >= 100 ? " (first 100; refine your search)" : ""}.</p>
      <div class="tbl"><table><tr><th scope="col">Member ID</th><th scope="col">Name</th><th scope="col">Category</th><th scope="col">Program</th><th scope="col">Mobile</th><th scope="col">E-mail</th><th scope="col">DOB</th><th scope="col">Valid till</th><th scope="col">Checks</th><th scope="col"></th></tr>
      ${rows.map((m) => `<tr class="${m.active ? "" : "late"}"><td class="mono">${esc(m.mem_id || m.mem_cd)}</td><td><b>${esc(m.name)}</b></td><td>${esc(m.category)}</td><td>${esc(m.program)}</td>
        <td class="mono">${esc(m.mobile)}</td><td>${esc(m.email)}</td><td class="d">${fmt(m.dob)}</td><td class="d">${fmt(m.valid_upto)}</td><td>${probs(m)}</td>
        <td><button class="btn sm" data-open="${esc(m.mem_cd)}">${canEdit ? "View / Edit" : "View"}</button></td></tr>`).join("")}</table></div>`;
    wireOpen($("#sOut"));
  };
  function wireOpen(root) { root.querySelectorAll("[data-open]").forEach((b) => (b.onclick = () => openMember(b.dataset.open))); }

  async function openMember(cd) {
    const r = await api(`/api/admin/members/${encodeURIComponent(cd)}`);
    if (r.status !== 200) return notice(r.body.error || "Could not load member", true);
    renderDrawer(r.body.member, !!r.body.can_edit);
  }
  function renderDrawer(m, edit, note) {
    const kv = [["Member ID", m.mem_id], ["Code", m.mem_cd], ["Category", m.category], ["Program", m.program], ["Department", m.department], ["Branch", m.branch],
      ["Gender", m.gender], ["Registered", fmt(m.registered)], ["Valid till", fmt(m.valid_upto) + (m.active ? "" : " (expired)")], ["Other phone", m.phone2]];
    $("#dBody").innerHTML = `<h3 style="color:var(--navy)">${esc(m.name)}</h3><div style="margin:6px 0">${probs(m)}</div>
      <dl class="kv">${kv.map(([k, v]) => `<dt>${k}</dt><dd>${esc(v || "—")}</dd>`).join("")}</dl>
      <div class="editbox"><h4>Contact details ${edit ? "(editable)" : ""}</h4>
        ${edit ? `<label class="muted">E-mail<input id="eEmail" value="${esc(m.email)}" type="email"></label>
          <label class="muted">Mobile (10 digits; two numbers with a comma)<input id="eMobile" value="${esc(m.mobile)}" inputmode="numeric"></label>
          <label class="muted">Date of birth (DD-MM-YYYY)<input id="eDob" value="${esc(dmy(m.dob))}" inputmode="numeric" placeholder="15-08-2004"></label>
          <div id="eErr" class="err" hidden></div>
          <button id="eSave" class="btn gold" style="margin-top:10px">Save changes</button>
          <a class="btn sm" style="margin-left:8px" href="/me?mem=${encodeURIComponent(m.mem_cd)}" target="_blank">Open account page</a>
          ${note ? `<div class="ok-note">${esc(note)}</div>` : ""}
          <p class="muted" style="margin-top:10px">Only these three fields can be changed here; everything else is maintained in SOUL. Every change is logged with your name.</p>`
        : `<dl class="kv"><dt>E-mail</dt><dd>${esc(m.email || "—")}</dd><dt>Mobile</dt><dd>${esc(m.mobile || "—")}</dd><dt>Date of birth</dt><dd>${fmt(m.dob)}</dd></dl>
           <a class="btn sm" href="/me?mem=${encodeURIComponent(m.mem_cd)}" target="_blank">Open account page</a>
           <p class="muted" style="margin-top:10px">Editing needs the Admin role.</p>`}
      </div>`;
    $("#drawer").hidden = false; $("#drawer").setAttribute("role", "dialog"); $("#drawer").setAttribute("aria-modal", "true"); $("#drawer").setAttribute("aria-label", m.name);
    $("#dClose").focus();
    if (edit) $("#eSave").onclick = async () => {
      $("#eErr").hidden = true;
      const r = await api(`/api/admin/members/${encodeURIComponent(m.mem_cd)}`, { method: "POST", body: JSON.stringify({ email: $("#eEmail").value, mobile: $("#eMobile").value, dob: $("#eDob").value }) });
      if (!r.body.ok) { $("#eErr").textContent = r.body.error || "Save failed"; $("#eErr").hidden = false; return; }
      renderDrawer(r.body.member, true, r.body.changed.length ? `Saved: ${r.body.changed.join(", ")} updated in SOUL.` : "Nothing changed.");
    };
  }
  $("#dClose").onclick = () => ($("#drawer").hidden = true);
  A11y.modalKeys($("#drawer"), () => ($("#drawer").hidden = true));
  $("#drawer").addEventListener("click", (e) => { if (e.target === $("#drawer")) $("#drawer").hidden = true; });

  // ---------- data quality ----------
  let dq = null;
  $("#dqGo").onclick = async () => {
    $("#dqOut").innerHTML = '<p class="muted">Loading…</p>'; $("#dqCsv").hidden = true;
    const r = await api(`/api/admin/dq?which=${$("#dqWhich").value}`);
    if (r.status !== 200) { $("#dqOut").innerHTML = `<p class="err">${esc(r.body.error || "Failed")}</p>`; return; }
    dq = r.body; const ci = dq.columns.indexOf("Code");
    $("#dqCount").textContent = `${dq.rows.length.toLocaleString("en-IN")} members`; $("#dqCsv").hidden = !dq.rows.length;
    $("#dqOut").innerHTML = `<div class="tbl"><table><tr>${dq.columns.map((c) => `<th scope="col">${esc(c)}</th>`).join("")}<th scope="col"></th></tr>
      ${dq.rows.map((row) => `<tr>${row.map((v) => `<td>${esc(v)}</td>`).join("")}<td><button class="btn sm" data-open="${esc(row[ci])}">${dq.can_edit ? "Edit" : "View"}</button></td></tr>`).join("")}</table></div>`;
    wireOpen($("#dqOut"));
  };
  $("#dqCsv").onclick = () => {
    const q = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
    const blob = new Blob(["﻿" + [dq.columns, ...dq.rows].map((r) => r.map(q).join(",")).join("\r\n")], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = `${$("#dqWhich").value}_cleanup.csv`; a.click();
  };

  // ---------- staff accounts ----------
  async function loadStaff() {
    const r = await api("/api/admin/staff");
    if (r.status !== 200) return;
    $("#stRole").innerHTML = r.body.roles.map((x) => `<option value="${x.id}">${esc(x.label)}</option>`).join("");
    $("#stRole").value = "circulation";
    const me = r.body.me;
    $("#stOut").innerHTML = `<div class="tbl"><table><tr><th scope="col">Name</th><th scope="col">E-mail</th><th scope="col">Mobile</th><th scope="col">Role</th><th scope="col">Status</th><th scope="col">Last login</th><th scope="col"></th></tr>
      ${r.body.staff.map((s) => `<tr><td><b>${esc(s.name)}</b>${s.id === me ? " (you)" : ""}</td><td>${esc(s.email)}</td><td class="mono">${esc(s.mobile || "")}</td>
        <td><select data-role="${s.id}"><option value="admin"${s.role === "admin" ? " selected" : ""}>Admin</option><option value="reports"${s.role === "reports" ? " selected" : ""}>Reports</option><option value="circulation"${s.role === "circulation" ? " selected" : ""}>Circulation</option></select></td>
        <td>${s.active ? '<span class="badge-on">active</span>' : '<span class="badge-off">disabled</span>'}</td><td class="d">${esc(s.last_login || "never")}</td>
        <td><button class="btn sm" data-toggle="${s.id}" data-active="${s.active ? 1 : 0}">${s.active ? "Disable" : "Enable"}</button></td></tr>`).join("")}</table></div>`;
    $("#stOut").querySelectorAll("[data-role]").forEach((sel) => (sel.onchange = async () => {
      const r2 = await api("/api/admin/staff/update", { method: "POST", body: JSON.stringify({ id: sel.dataset.role, role: sel.value }) });
      if (!r2.body.ok) notice(r2.body.error, true); loadStaff();
    }));
    $("#stOut").querySelectorAll("[data-toggle]").forEach((b) => (b.onclick = async () => {
      const r2 = await api("/api/admin/staff/update", { method: "POST", body: JSON.stringify({ id: b.dataset.toggle, active: b.dataset.active !== "1" }) });
      if (!r2.body.ok) notice(r2.body.error, true); else notice(""); loadStaff();
    }));
  }
  $("#stForm").onsubmit = async (e) => {
    e.preventDefault(); $("#stErr").hidden = true;
    const r = await api("/api/admin/staff", { method: "POST", body: JSON.stringify({ name: $("#stName").value, email: $("#stEmail").value, mobile: $("#stMobile").value, role: $("#stRole").value, member_code: $("#stMem").value }) });
    if (!r.body.ok) { $("#stErr").textContent = r.body.error; $("#stErr").hidden = false; return; }
    $("#stForm").reset(); loadStaff();
  };
  async function loadLog() { const r = await api("/api/admin/edits"); $("#logOut").textContent = (r.body.lines || []).join("\n") || "No edits yet."; }

  init();
})();
