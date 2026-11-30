// SOUL AI - Smart Library Assistant: AI assistant and live OPAC for libraries running SOUL
// Copyright (C) 2025-2026 Ashish Kumar Srivastava, Central Library, Chhatrapati Shahu Ji Maharaj University, Kanpur
// SPDX-License-Identifier: AGPL-3.0-or-later
//
// This program is free software: you can redistribute it and/or modify it under the terms of the
// GNU Affero General Public License as published by the Free Software Foundation, either version 3
// of the License, or (at your option) any later version. It is distributed WITHOUT ANY WARRANTY;
// see the LICENSE file for details.
/* Shared member-login widget (v3.3): mobile / member ID / e-mail -> e-mail code or (on campus) date of birth.
   Usage:  LibLogin.mount(containerElement, { lang: "en"|"hi", onSuccess(token, profile), onStaff() })  */
window.LibLogin = (() => {
  const S = {
    en: {
      title: "Member login", sub: "Use the mobile number, member ID or e-mail registered with the library.",
      ident: "Mobile number / Member ID / E-mail", next: "Continue", back: "← Back",
      how: "How do you want to verify?", otp: "Send a one-time code to my e-mail", dob: "Enter my date of birth (campus only)",
      sent: (to, min) => `A 6-digit code has been sent to ${to}. It is valid for ${min} minutes. Check the spam folder too.`,
      code: "6-digit code", verify: "Verify & login", resend: "Send again", dobLabel: "Date of birth (DD-MM-YYYY)",
      choose: "This number is registered to more than one member. Which account is yours?", open: "Open",
      staff: "Library staff login", staffId: "Staff e-mail or mobile", staffGo: "Send me a code", staffOff: "Staff login works only from the campus network.",
      setup: "First-time setup: create the Librarian (admin) account", setupPass: "Setup password (STAFF_PASSWORD from .env)", setupName: "Your name", setupEmail: "Your e-mail", setupMobile: "Your mobile", setupGo: "Create admin account",
      setupDone: "Admin account created. Now log in below with that e-mail.", admin: "Admin page",
      noMail: "No e-mail on this server yet: codes cannot be sent. Please tell the library.", working: "Please wait…", server: "Server error. Please try again.",
      help: "No account? Membership is created at the circulation counter. Problems logging in: library@csjmu.ac.in"
    },
    hi: {
      title: "सदस्य लॉगिन", sub: "पुस्तकालय में पंजीकृत मोबाइल नंबर, सदस्य आईडी या ई-मेल दर्ज करें।",
      ident: "मोबाइल नंबर / सदस्य आईडी / ई-मेल", next: "आगे बढ़ें", back: "← पीछे",
      how: "सत्यापन कैसे करना चाहेंगे?", otp: "मेरे ई-मेल पर एक बार का कोड भेजें", dob: "जन्म तिथि दर्ज करूँगा/करूँगी (केवल कैंपस में)",
      sent: (to, min) => `6 अंकों का कोड ${to} पर भेजा गया है। यह ${min} मिनट तक मान्य है। स्पैम फ़ोल्डर भी देखें।`,
      code: "6 अंकों का कोड", verify: "सत्यापित करें व लॉगिन", resend: "फिर भेजें", dobLabel: "जन्म तिथि (DD-MM-YYYY)",
      choose: "यह नंबर एक से अधिक सदस्यों के नाम पंजीकृत है। आपका खाता कौन-सा है?", open: "खोलें",
      staff: "पुस्तकालय स्टाफ लॉगिन", staffId: "स्टाफ ई-मेल या मोबाइल", staffGo: "मुझे कोड भेजें", staffOff: "स्टाफ लॉगिन केवल कैंपस नेटवर्क से संभव है।",
      setup: "पहली बार: पुस्तकालयाध्यक्ष (admin) खाता बनाएँ", setupPass: "सेटअप पासवर्ड (.env का STAFF_PASSWORD)", setupName: "आपका नाम", setupEmail: "आपका ई-मेल", setupMobile: "आपका मोबाइल", setupGo: "Admin खाता बनाएँ",
      setupDone: "Admin खाता बन गया। अब नीचे उसी ई-मेल से लॉगिन करें।", admin: "Admin पेज",
      noMail: "इस सर्वर पर ई-मेल अभी सेट नहीं है, कोड नहीं भेजे जा सकते। कृपया पुस्तकालय को सूचित करें।", working: "कृपया प्रतीक्षा करें…", server: "सर्वर त्रुटि। फिर प्रयास करें।",
      help: "खाता नहीं है? सदस्यता परिसंचरण काउंटर पर बनती है। लॉगिन में समस्या: library@csjmu.ac.in"
    }
  };
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const post = async (u, b) => { const r = await fetch(u, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) }); let j = {}; try { j = await r.json(); } catch (e) {} return j; };

  function mount(el, opts) {
    const t = S[opts.lang === "hi" ? "hi" : "en"];
    let st = { step: "ident", ident: "", sid: "", challenge: null, methods: [], sentTo: "", minutes: 10, choose: null, info: null, err: "", busy: false, showStaff: false };
    fetch("/api/login/info").then((r) => r.json()).then((i) => {
      st.info = i;
      const f = el.querySelector("#ll-ident");
      if (f && f.value) st.ident = f.value;                       // keep anything already typed
      if (st.step === "ident") render();
    }).catch(() => {});

    function render() {
      const err = st.err ? `<div class="ll-err">${esc(st.err)}</div>` : "";
      let body = "";
      if (st.step === "ident") {
        body = `<p class="ll-sub">${t.sub}</p>
          <label>${t.ident}<input id="ll-ident" autocomplete="username" inputmode="text" value="${esc(st.ident)}" placeholder="98765 43210"></label>${err}
          <button class="ll-btn gold" id="ll-next">${t.next}</button>
          <p class="ll-help">${t.help}</p>
          ${st.info && st.info.staff_login_here ? `<details class="ll-staff"${st.showStaff ? " open" : ""}><summary>${t.staff}</summary>
             ${st.info.staff_setup_needed ? `<p class="ll-sub"><b>${t.setup}</b></p>
               <label>${t.setupPass}<input id="ll-bpass" type="password"></label>
               <label>${t.setupName}<input id="ll-bname"></label><label>${t.setupEmail}<input id="ll-bemail" type="email"></label><label>${t.setupMobile}<input id="ll-bmob" inputmode="numeric"></label>
               <div class="ll-err" id="ll-serr" hidden></div><button class="ll-btn gold" id="ll-bgo">${t.setupGo}</button>` :
             `<label>${t.staffId}<input id="ll-sid" autocomplete="username" value="${esc(st.sid || "")}"></label>
             <div class="ll-err" id="ll-serr" hidden></div><button class="ll-btn" id="ll-sgo">${t.staffGo}</button>`}</details>`
             : (st.info && st.info.staff_login_here === false ? `<p class="ll-help">${t.staffOff}</p>` : "")}`;
      } else if (st.step === "scode") {
        body = `<p class="ll-sub">${t.sent(esc(st.sentTo), st.minutes)}</p>
          <label>${t.code}<input id="ll-code" inputmode="numeric" maxlength="6" autocomplete="one-time-code" class="ll-code"></label>${err}
          <button class="ll-btn gold" id="ll-sverify">${t.verify}</button>
          <button class="ll-link" id="ll-back">${t.back}</button>`;
      } else if (st.step === "method") {
        body = `<p class="ll-sub">${t.how}</p>
          ${st.methods.map((m) => `<button class="ll-opt" data-m="${m.id}">${m.id === "otp" ? "✉️ " : "🎂 "}${esc(m.label)}</button>`).join("")}${err}
          ${st.info && st.info.email_configured === false && st.methods.some((m) => m.id === "otp") ? `<p class="ll-help">${t.noMail}</p>` : ""}
          <button class="ll-link" id="ll-back">${t.back}</button>`;
      } else if (st.step === "code") {
        body = `<p class="ll-sub">${t.sent(esc(st.sentTo), st.minutes)}</p>
          <label>${t.code}<input id="ll-code" inputmode="numeric" maxlength="6" autocomplete="one-time-code" class="ll-code"></label>${err}
          <button class="ll-btn gold" id="ll-verify">${t.verify}</button>
          <div class="ll-row"><button class="ll-link" id="ll-resend">${t.resend}</button><button class="ll-link" id="ll-back">${t.back}</button></div>`;
      } else if (st.step === "dob") {
        body = `<label>${t.dobLabel}<input id="ll-dob" inputmode="numeric" placeholder="15-08-2004" autocomplete="bday"></label>${err}
          <button class="ll-btn gold" id="ll-verify">${t.verify}</button>
          <button class="ll-link" id="ll-back">${t.back}</button>`;
      } else if (st.step === "choose") {
        body = `<p class="ll-sub">${t.choose}</p>
          ${st.choose.map((a) => `<button class="ll-opt" data-pick="${esc(a.mem_cd)}"><b>${esc(a.name)}</b><br><small>${esc(a.mem_id)} · ${esc(a.category)} · ${esc(a.department)}</small></button>`).join("")}${err}`;
      }
      el.innerHTML = `<div class="ll"><h3>${t.title}</h3>${body}</div>`;
      wire();
    }
    const go = (step) => { st.step = step; st.err = ""; st.busy = false; render(); const f = el.querySelector("input"); if (f) f.focus(); };
    const fail = (msg) => { st.err = msg || t.server; st.busy = false; render(); };
    // busy(): disable buttons and show "please wait" WITHOUT re-rendering, so typed values are never lost
    const busy = (on) => { st.busy = on; el.querySelectorAll("button").forEach((b) => (b.disabled = on));
      let w = el.querySelector(".ll-busy"); if (on && !w) { w = document.createElement("div"); w.className = "ll-busy"; w.textContent = t.working; el.querySelector(".ll").appendChild(w); } if (!on && w) w.remove(); };
    const _origGo = go;

    async function start() {
      st.ident = (el.querySelector("#ll-ident").value || "").trim(); if (!st.ident) return;
      busy(true);
      const r = await post("/api/login/start", { identifier: st.ident });
      busy(false);
      if (!r.ok) return fail(r.error);
      st.challenge = r.challenge; st.methods = r.methods;
      if (r.methods.length === 1 && r.methods[0].id === "otp") return sendCode();
      if (r.methods.length === 1 && r.methods[0].id === "dob") return go("dob");
      go("method");
    }
    async function sendCode() {
      busy(true);
      const r = await post("/api/login/send-code", { challenge: st.challenge });
      busy(false);
      if (!r.ok) return fail(r.error);
      st.sentTo = r.sent_to.join(", "); st.minutes = r.minutes; go("code");
    }
    async function verify(body) {
      busy(true);
      const r = await post("/api/login/verify", Object.assign({ challenge: st.challenge }, body));
      busy(false);
      if (!r.ok) return fail(r.error);
      if (r.choose) { st.choose = r.choose; st.challenge = r.challenge; return go("choose"); }
      opts.onSuccess(r.token, r.profile);
    }
    function wire() {
      const q = (s) => el.querySelector(s);
      const enter = (sel, fn) => { const i = q(sel); if (i) i.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); fn(); } }); };
      if (q("#ll-next")) { q("#ll-next").onclick = start; enter("#ll-ident", start); }
      if (q("#ll-back")) q("#ll-back").onclick = () => go("ident");
      el.querySelectorAll(".ll-opt[data-m]").forEach((b) => (b.onclick = () => (b.dataset.m === "otp" ? sendCode() : go("dob"))));
      if (q("#ll-resend")) q("#ll-resend").onclick = sendCode;
      if (q("#ll-verify")) {
        const fn = () => (st.step === "code" ? verify({ code: q("#ll-code").value }) : verify({ dob: q("#ll-dob").value }));
        q("#ll-verify").onclick = fn; enter("#ll-code", fn); enter("#ll-dob", fn);
      }
      el.querySelectorAll(".ll-opt[data-pick]").forEach((b) => (b.onclick = () => verify({ pick: b.dataset.pick })));
      if (q("#ll-sgo")) {
        const sfn = async () => {
          st.sid = (q("#ll-sid").value || "").trim();          // read BEFORE re-rendering (render() rebuilds the inputs)
          if (!st.sid) { q("#ll-serr").textContent = t.staffId; q("#ll-serr").hidden = false; return; }
          st.showStaff = true; busy(true);
          const r = await post("/api/staff/login/start", { identifier: st.sid });
          busy(false);
          if (!r.ok) { const e = el.querySelector("#ll-serr"); if (e) { e.textContent = r.error || t.server; e.hidden = false; } return; }
          st.challenge = r.challenge; st.sentTo = r.sent_to; st.minutes = r.minutes; go("scode");
        };
        q("#ll-sgo").onclick = sfn; enter("#ll-sid", sfn);
      }
      if (q("#ll-sverify")) {
        const vfn = async () => {
          const code = q("#ll-code").value; busy(true);
          const r = await post("/api/staff/login/verify", { challenge: st.challenge, code });
          busy(false);
          if (!r.ok) return fail(r.error);
          opts.onSuccess(r.token, r.profile);
        };
        q("#ll-sverify").onclick = vfn; enter("#ll-code", vfn);
      }
      if (q("#ll-bgo")) {
        q("#ll-bgo").onclick = async () => {
          const r = await post("/api/staff/bootstrap", { password: q("#ll-bpass").value, name: q("#ll-bname").value, email: q("#ll-bemail").value, mobile: q("#ll-bmob").value });
          if (!r.ok) { q("#ll-serr").textContent = r.error || t.server; q("#ll-serr").hidden = false; st.showStaff = true; return; }
          st.info.staff_setup_needed = false; st.showStaff = true; st.err = ""; render();
          const e = el.querySelector(".ll-staff summary"); if (e) e.insertAdjacentHTML("afterend", `<p class="ll-ok">${t.setupDone}</p>`);
        };
      }
    }
    render();
    return { reset: () => { st.step = "ident"; st.err = ""; render(); } };
  }
  return { mount };
})();
